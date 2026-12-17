"""Tests for Mid-Week Track Days, Private Test Days & Paid Arrive & Drive Rental Tests."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from backend.career_engine import create_career_profile
from backend.career_immersion import launch_test_invite, sync_test_invite
from backend.db import db_session, get_settings
from backend.track_days import (
    ARRIVE_AND_DRIVE_RENTAL_FEES,
    TRACK_DAY_CLUB_CAR_IDS,
    calculate_booking_cost,
    generate_monthly_track_days,
    is_track_day_car,
)


def test_monthly_track_day_generation_and_realistic_pricing():
    # 3-5 curated Tue-Thu slots per month per region, including winter months (Jan, Nov, Dec)
    for month in (1, 2, 6, 11, 12):
        for reg in ("uk_europe", "north_america", "asia_pacific"):
            slots = generate_monthly_track_days(2010, month, region=reg)
            assert 3 <= len(slots) <= 5
            for s in slots:
                d = dt.date.fromisoformat(s["date"])
                assert d.weekday() in (1, 2, 3), f"Expected Tue-Thu, got {d.strftime('%A')}"
                assert s["region"] == reg
                assert s["slot_kind"] in ("track_day", "private_test")
                if s["slot_kind"] == "track_day":
                    assert 125.0 <= s["track_fee_usd"] <= 200.0
                else:
                    assert 500.0 <= s["track_fee_usd"] <= 650.0
            kinds = {s["slot_kind"] for s in slots}
            assert "track_day" in kinds and "private_test" in kinds

    # Verify realistic Arrive & Drive rental tier pricing
    assert ARRIVE_AND_DRIVE_RENTAL_FEES == {
        "R": 2000.0,
        "D": 6500.0,
        "C": 18000.0,
        "B": 45000.0,
        "A": 120000.0,
    }
    own_club = calculate_booking_cost(527, "R", is_rental=False)  # Cadwell Park
    assert own_club["track_fee_usd"] == 125.0
    assert own_club["rental_fee_usd"] == 0.0
    assert own_club["total_fee_usd"] == 125.0

    rental_gp_c = calculate_booking_cost(341, "C", is_rental=True)  # Silverstone GP + Class C rental
    assert rental_gp_c["track_fee_usd"] == 600.0
    assert rental_gp_c["rental_fee_usd"] == 18000.0
    assert rental_gp_c["total_fee_usd"] == 18600.0


def test_track_day_booking_launch_sync_and_rental_scouting(api_client):
    client, env = api_client

    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(conn, "Track Day Driver", "sports_car", 217, start_year=2010)
        cid = prof["id"]
        # Give enough balance to test both Own-Car Track Day and Arrive & Drive Class C Private Test
        conn.execute(
            'UPDATE career_profiles SET money_balance = 50000.0, "current_date" = \'2010-01-05\' WHERE id = ?',
            (cid,),
        )
        # Ensure a purpose-built Class C race car (not in TRACK_DAY_CLUB_CAR_IDS) is owned in iRacing for Arrive & Drive
        club_placeholders = ",".join(str(x) for x in sorted(TRACK_DAY_CLUB_CAR_IDS))
        c_car = conn.execute(
            f"""
            SELECT car_id, car_name FROM cars
            WHERE license_tier = 'C' AND is_ai_enabled = 1 AND hidden = 0
              AND car_name NOT LIKE '[Legacy]%'
              AND car_id NOT IN ({club_placeholders})
            LIMIT 1
            """
        ).fetchone()
        assert c_car is not None
        rental_car_id = int(c_car["car_id"])
        assert not is_track_day_car(rental_car_id)
        conn.execute("UPDATE cars SET owned_override = 1 WHERE car_id = ?", (rental_car_id,))

    # 1. Default calendar has show_track_days=False (0 track_day_slot pills)
    cal_off = client.get(f"/api/career/profiles/{cid}/calendar?year=2010&month=1&region=uk_europe").json()
    assert not any(e["kind"] == "track_day_slot" for e in cal_off["events"])

    # 2. Enabling show_track_days=True returns curated winter slots filtered by region + garage/rental cars
    cal_on = client.get(
        f"/api/career/profiles/{cid}/calendar?year=2010&month=1&region=uk_europe&show_track_days=true"
    ).json()
    slots = [e for e in cal_on["events"] if e["kind"] == "track_day_slot"]
    assert 3 <= len(slots) <= 5
    assert all(s["region"] == "uk_europe" for s in slots)
    assert cal_on["track_day_cars"] is not None
    assert any(g["car_id"] == 217 for g in cal_on["track_day_cars"]["garage"])
    assert any(r["car_id"] == rental_car_id for r in cal_on["track_day_cars"]["rentals"])

    # 3. Verify strict separation: club car blocked from Private Test, race car blocked from Track Day
    club_slot = next(s for s in slots if s["slot_kind"] == "track_day")
    gp_slot = next(s for s in slots if s["slot_kind"] == "private_test")

    bad_club_in_private = client.post(
        f"/api/career/profiles/{cid}/book-track-day",
        json={
            "track_id": gp_slot["track_id"],
            "scheduled_date": gp_slot["date"],
            "car_id": 217,
            "slot_kind": "private_test",
        },
    )
    assert bad_club_in_private.status_code == 400

    bad_race_in_trackday = client.post(
        f"/api/career/profiles/{cid}/book-track-day",
        json={
            "track_id": club_slot["track_id"],
            "scheduled_date": club_slot["date"],
            "car_id": rental_car_id,
            "slot_kind": "track_day",
        },
    )
    assert bad_race_in_trackday.status_code == 400

    # Book Own-Car Track Day (mixed club grid, track fee only)
    bk1 = client.post(
        f"/api/career/profiles/{cid}/book-track-day",
        json={
            "track_id": club_slot["track_id"],
            "scheduled_date": club_slot["date"],
            "car_id": 217,
            "session_tod": "Morning — 09:00",
            "slot_kind": "track_day",
        },
    )
    assert bk1.status_code == 200, bk1.json()
    b1 = bk1.json()
    assert b1["invite_kind"] == "track_day"
    assert b1["grid_mode"] == "mixed_club"
    assert b1["is_rental"] is False
    assert b1["rental_fee_usd"] == 0.0
    assert 125.0 <= b1["total_fee_usd"] <= 200.0

    # 4. Book Arrive & Drive Class C Private Test (same-class grid, track fee + $18,000 rental)
    bk2 = client.post(
        f"/api/career/profiles/{cid}/book-track-day",
        json={
            "track_id": gp_slot["track_id"],
            "scheduled_date": gp_slot["date"],
            "car_id": rental_car_id,
            "session_tod": "Afternoon — 14:00",
            "slot_kind": "private_test",
        },
    )
    assert bk2.status_code == 200, bk2.json()
    b2 = bk2.json()
    assert b2["invite_kind"] == "private_test"
    assert b2["grid_mode"] == "same_class"
    assert b2["is_rental"] is True
    assert b2["rental_fee_usd"] == 18000.0
    assert b2["total_fee_usd"] == b2["track_fee_usd"] + 18000.0

    # 5. Verify both booked sessions show in Overview upcoming_events and Advance pauses on the earliest
    hub = client.get(f"/api/career/profiles/{cid}").json()
    up_kinds = {e["kind"] for e in hub["upcoming_events"]}
    assert "track_day" in up_kinds
    assert "private_test" in up_kinds

    adv = client.post(f"/api/career/profiles/{cid}/advance-date")
    assert adv.status_code == 200
    assert adv.json()["paused_for"]["kind"] in ("track_day", "private_test")

    # 6. Launch both sessions and verify 120-min Adaptive AI High + mixed vs same-class grids
    with db_session(env["db_path"]) as conn:
        cfg = get_settings(conn)
        l1 = launch_test_invite(conn, b1["invite_id"], cfg)
        assert l1["invite_kind"] == "track_day"
        assert l1["grid_mode"] == "mixed_club"
        s1_json = json.loads(Path(l1["season_file"]).read_text(encoding="utf-8"))
        assert s1_json["events"][0]["subsessions"] == [3]
        assert s1_json["practice_length"] == 120
        assert s1_json["adaptiveAIEnabled"] is True
        assert s1_json["adaptiveAIDifficulty"] == 2
        assert len(l1["opponent_car_ids"]) >= 1  # Mixed club grid!
        assert all(cid_op in TRACK_DAY_CLUB_CAR_IDS for cid_op in l1["opponent_car_ids"])
        # Verify strict iRacing multiclass JSON guardrails on mixed-club Track Day
        assert all(
            "car_id" in cs and "max_pct_fuel_fill" in cs and "max_dry_tire_sets" in cs
            for cs in s1_json["carSettings"]
        )
        assert len(s1_json["aiCarClassIds"]) == len(s1_json["carSettings"])
        assert s1_json["userCarClassId"] == 1
        assert s1_json["name"].isascii()

        l2 = launch_test_invite(conn, b2["invite_id"], cfg)
        assert l2["invite_kind"] == "private_test"
        assert l2["grid_mode"] == "same_class"
        assert l2["opponent_car_ids"] == []  # Same-class grid!

        # 7. Sync Arrive & Drive rental with strong pace: NEVER adds car to garage, boosts scouting (no instant auto-grant)
        s2 = sync_test_invite(conn, b2["invite_id"], cfg, rating_override=82.5)
        assert s2["status"] == "completed"
        assert s2["is_rental"] is True
        assert s2["scouting_boosted"] is True
        assert s2["unlocked_offer_id"] is None  # Not 100% auto-granted inside sync!
        in_garage = conn.execute(
            "SELECT 1 FROM career_garage WHERE career_id = ? AND car_id = ?",
            (cid, rental_car_id),
        ).fetchone()
        assert in_garage is None
