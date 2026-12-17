"""Tests for the Calendar-First Career Hub: current_date, monthly grid, eval tests, wildcards & mid-season entry."""
from __future__ import annotations

from backend.db import db_session


def _create_test_career(client, year: int = 2010) -> tuple[int, int]:
    """Create a Rookie career with a starter car and return (career_id, starter_car_id)."""
    dealer = client.get("/api/career/dealership?starter_only=true&ownership=all").json()
    starter_car = dealer["cars"][0]
    car_id = int(starter_car["car_id"])
    res = client.post(
        "/api/career/profiles",
        json={
            "driver_name": "Test Driver",
            "discipline": "sports_car",
            "starter_car_id": car_id,
            "start_year": year,
            "driver_world_mode": "fictional",
        },
    )
    assert res.status_code == 200, res.json()
    return int(res.json()["profile"]["id"]), car_id


def test_backward_compat_current_date_and_filters(api_client):
    client, _ = api_client
    career_id, car_id = _create_test_career(client, year=2010)

    # Mark starter car evaluated and create an enrolled championship with a May 23, 2010 round
    with db_session() as conn:
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 1 WHERE career_id = ? AND car_id = ?",
            (career_id, car_id),
        )
        # Ensure career has enough balance for entry fee
        conn.execute(
            'UPDATE career_profiles SET money_balance = 50000, "current_date" = NULL WHERE id = ?',
            (career_id,),
        )

    c_res = client.post(
        "/api/championships",
        json={
            "name": "Club Cup 2010",
            "discipline": "Road",
            "car_id": car_id,
            "season_year": 2010,
            "career_id": career_id,
            "rounds": [
                {"track_id": 145, "month": 5, "day": 23},
                {"track_id": 341, "month": 6, "day": 20},
            ],
            "fetch_online_weather": False,
        },
    )
    assert c_res.status_code == 200, c_res.json()

    # Reset current_date to NULL to test backward compatibility on existing careers
    with db_session() as conn:
        conn.execute('UPDATE career_profiles SET "current_date" = NULL WHERE id = ?', (career_id,))

    # Default availability=my_schedule should initialize current_date to next upcoming round (2010-05-23)
    cal = client.get(
        f"/api/career/profiles/{career_id}/calendar?year=2010&month=5&availability=my_schedule"
    ).json()
    assert cal["current_date"] == "2010-05-23"
    enrolled = [e for e in cal["events"] if e["kind"] == "enrolled_race"]
    ghosts = [e for e in cal["events"] if e["kind"] == "ghost_race"]
    assert len(enrolled) == 1
    assert enrolled[0]["date"] == "2010-05-23"
    assert len(ghosts) == 0

    # availability=all should surface ghost pills for non-enrolled series in May 2010
    cal_all = client.get(
        f"/api/career/profiles/{career_id}/calendar?year=2010&month=5&availability=all&license_class=ALL"
    ).json()
    all_ghosts = [e for e in cal_all["events"] if e["kind"] == "ghost_race"]
    assert len(all_ghosts) > 0


def test_eval_test_gate_wildcard_and_midseason_entry(api_client):
    client, _ = api_client
    career_id, car_id = _create_test_career(client, year=2010)

    # Pick a non-enrolled series active in 2010 that has a matching car
    cal_all = client.get(
        f"/api/career/profiles/{career_id}/calendar?year=2010&month=6&availability=all&license_class=ALL"
    ).json()
    ghosts = [e for e in cal_all["events"] if e["kind"] == "ghost_race" and e.get("required_car")]
    assert len(ghosts) > 0
    target = ghosts[0]
    req_car_id = int(target["required_car"]["car_id"])
    sid = target["series_id"]
    r_num = int(target["round_number"])

    # Put required car in garage as UNEVALUATED and give plenty of money
    with db_session() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO career_garage (
                career_id, car_id, acquisition_type, is_evaluated,
                eval_test_count, eval_rating, raced_count, acquired_year, created_at
            ) VALUES (?, ?, 'bought', 0, 0, NULL, 0, 2010, '2010-03-01T00:00:00Z')
            """,
            (career_id, req_car_id),
        )
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 0 WHERE career_id = ? AND car_id = ?",
            (career_id, req_car_id),
        )
        conn.execute(
            'UPDATE career_profiles SET money_balance = 100000, "current_date" = \'2010-06-01\' WHERE id = ?',
            (career_id,),
        )

    # Both Wildcard and Mid-Season MUST fail before car is evaluated
    wc_fail = client.post(
        f"/api/career/profiles/{career_id}/enter-wildcard",
        json={"series_id": sid, "round_number": r_num, "car_id": req_car_id},
    )
    assert wc_fail.status_code == 400

    ms_fail = client.post(
        f"/api/career/profiles/{career_id}/join-midseason",
        json={"series_id": sid, "car_id": req_car_id},
    )
    assert ms_fail.status_code == 400

    # Schedule a mid-week Eval Test for the car
    sched = client.post(
        f"/api/career/profiles/{career_id}/schedule-eval-test",
        json={"car_id": req_car_id, "before_date": target["date"]},
    )
    assert sched.status_code == 200, sched.json()
    sched_date = sched.json()["scheduled_date"]
    assert sched_date

    # Advance to next event should pause on the scheduled Eval Test
    adv = client.post(f"/api/career/profiles/{career_id}/advance-date")
    assert adv.status_code == 200, adv.json()
    assert adv.json()["paused_for"]["kind"] == "eval_test"
    assert adv.json()["current_date"] == sched_date

    # Now mark the car evaluated (as if the player passed the 50% Eval Test)
    with db_session() as conn:
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 1, eval_rating = 68.0 WHERE career_id = ? AND car_id = ?",
            (career_id, req_car_id),
        )

    # Enter One-Off Wildcard -> succeeds, deducts fee, does NOT consume a full-season slot
    wc_ok = client.post(
        f"/api/career/profiles/{career_id}/enter-wildcard",
        json={"series_id": sid, "round_number": r_num, "car_id": req_car_id},
    )
    assert wc_ok.status_code == 200, wc_ok.json()
    assert wc_ok.json()["entry_fee"] > 0
    assert wc_ok.json()["round_id"] is not None

    # Verify full-season count is still 0 (wildcard doesn't consume a full-season slot)
    hub = client.get(f"/api/career/profiles/{career_id}").json()
    assert hub["year_championships_count"] == 0

    # Pick another series for Mid-Season Entry with rounds both before and after 2010-06-01
    cal_june = client.get(
        f"/api/career/profiles/{career_id}/calendar?year=2010&month=7&availability=all&license_class=ALL"
    ).json()
    ms_candidates = [
        e for e in cal_june["events"]
        if e["kind"] == "ghost_race" and e["series_id"] != sid and e.get("required_car")
    ]
    assert len(ms_candidates) > 0
    ms_target = ms_candidates[0]
    ms_car_id = int(ms_target["required_car"]["car_id"])
    with db_session() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO career_garage (
                career_id, car_id, acquisition_type, is_evaluated,
                eval_test_count, eval_rating, raced_count, acquired_year, created_at
            ) VALUES (?, ?, 'bought', 1, 1, 70.0, 0, 2010, '2010-03-01T00:00:00Z')
            """,
            (career_id, ms_car_id),
        )

    ms_ok = client.post(
        f"/api/career/profiles/{career_id}/join-midseason",
        json={"series_id": ms_target["series_id"], "car_id": ms_car_id},
    )
    assert ms_ok.status_code == 200, ms_ok.json()
    ms_data = ms_ok.json()
    assert ms_data["rounds_remaining"] >= 1
    assert ms_data["first_round_id"] is not None
