"""Unit tests for Driver Stats & AI Ratings screen, AI Skill % vs Lap Time curve, and safe exit Autosync."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from backend.db import db_session, set_setting
from backend.routers.weekend import _on_iracing_sim_exit


def test_driver_stats_and_skill_lap_curve(api_client):
    client, env = api_client

    # Seed a read-only skilldata.ini with global + per-track ratings for FIA F4 (car_id=148, car_path=formulair04)
    skill_path = env["docs_dir"] / "skilldata.ini"
    raw_ini = (
        "[formulair04]\n"
        "__all=68.400 ; global\n"
        "_road_course=69.250 ; road\n"
        "brandshatch\\grandprix=71.500 ; bh\n"
        "oulton\\international=67.800 ; op\n"
    )
    skill_path.write_text(raw_ini, encoding="utf-8")

    # Enable dev_mode and create + simulate a 1-round FIA F4 championship so we have AI lap times
    client.put("/api/settings", json={"dev_mode": True})
    car_id = 148

    ch = client.post(
        "/api/championships",
        json={
            "name": "Driver Stats F4 Test",
            "discipline": "Road",
            "car_id": car_id,
            "season_year": 2026,
            "allow_untested": True,
            "fetch_online_weather": False,
            "rounds": [{"track_id": 145, "month": 6, "day": 15}],
        },
    ).json()
    ch_id = ch["championship_id"]
    hub = client.get(f"/api/championships/{ch_id}").json()
    round_id = hub["rounds"][0]["id"]

    sim = client.post(f"/api/weekend/{round_id}/dev-simulate", json={"finish_position": 2, "incidents": 0})
    assert sim.status_code == 200 and sim.json()["confirmed"] is True

    # 1. Verify /api/driver-stats returns F4 ratings, per-track keys, track records & curve combos
    ds = client.get("/api/driver-stats")
    assert ds.status_code == 200
    body = ds.json()
    assert body["skilldata_exists"] is True
    assert body["summary"]["cars_driven"] >= 1
    assert body["summary"]["track_records"] >= 1

    f4_row = next((c for c in body["cars"] if c["car_id"] == car_id), None)
    assert f4_row is not None
    assert f4_row["all_rating"] == 68.4
    assert f4_row["road_rating"] == 69.25
    assert len(f4_row["track_ratings"]) == 2
    assert f4_row["races"] == 1 and f4_row["podiums"] == 1

    # 2. Verify /api/driver-stats/curve returns AI scatter points, trendline & player est skill
    curve_res = client.get(f"/api/driver-stats/curve?car_id={car_id}&track_id=145")
    assert curve_res.status_code == 200
    cbody = curve_res.json()
    assert len(cbody["points"]) >= 10
    assert cbody["player_best_ms"] is not None
    assert cbody["trend"] is not None

    # 3. Verify Weekend endpoint also includes skill_lap_curve on completed rounds
    wk = client.get(f"/api/weekend/{round_id}").json()
    assert wk["skill_lap_curve"] is not None
    assert len(wk["skill_lap_curve"]["points"]) >= 10

    # 4. skilldata.ini must remain strictly byte-for-byte unchanged
    assert skill_path.read_text(encoding="utf-8") == raw_ini


def test_safe_autosync_on_exit_ignores_interrupted_race_and_stages_completed(api_client):
    client, env = api_client
    car_id = 148

    ch = client.post(
        "/api/championships",
        json={
            "name": "Autosync Safety Test",
            "discipline": "Road",
            "car_id": car_id,
            "season_year": 2026,
            "allow_untested": True,
            "fetch_online_weather": False,
            "rounds": [{"track_id": 145, "month": 6, "day": 15}],
        },
    ).json()
    hub = client.get(f"/api/championships/{ch['championship_id']}").json()
    round_id = hub["rounds"][0]["id"]

    # Skip practice -> Launch 2 (Quali+Race)
    client.post(f"/api/weekend/{round_id}/skip-practice")
    lr = client.post(
        f"/api/weekend/{round_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    ).json()
    race_file = Path(lr["season_file"])
    assert race_file.exists()

    # Case A: Interrupted/abandoned mid-race (no official results yet) -> MUST ignore & stay race_launched
    with patch("time.sleep", return_value=None):
        _on_iracing_sim_exit(round_id, "race")

    wk_after_abort = client.get(f"/api/weekend/{round_id}").json()
    assert wk_after_abort["round"]["status"] == "race_launched"
    assert race_file.exists()

    # Case B: Official completed race in JSON -> MUST stage to pending_confirm (NOT auto-commit!)
    data = json.loads(race_file.read_text(encoding="utf-8"))
    data["events"][0]["results"] = {
        "session_results": [
            {
                "simsession_type": 5,
                "session_name": "QUALIFY",
                "ran": True,
                "official": True,
                "results": [
                    {"id": 1, "display_name": "You", "position": 0, "best_lap_time": 80000, "incidents": 0}
                ],
            },
            {
                "simsession_type": 6,
                "session_name": "RACE",
                "ran": True,
                "official": True,
                "results": [
                    {
                        "id": 1,
                        "display_name": "You",
                        "position": 0,
                        "starting_position": 0,
                        "laps_complete": 10,
                        "best_lap_time": 79500,
                        "lastLapTime": 80.1,
                        "incidents": 0,
                    },
                    {
                        "id": 9701,
                        "display_name": "AI Rival",
                        "position": 1,
                        "starting_position": 1,
                        "laps_complete": 10,
                        "best_lap_time": 80200,
                        "lastLapTime": 80.9,
                        "incidents": 2,
                    },
                ],
            },
        ]
    }
    race_file.write_text(json.dumps(data), encoding="utf-8")

    with patch("time.sleep", return_value=None):
        _on_iracing_sim_exit(round_id, "race")

    wk_after_finish = client.get(f"/api/weekend/{round_id}").json()
    assert wk_after_finish["round"]["status"] == "pending_confirm"
    assert race_file.exists()  # Kept until user explicitly confirms or discards!


def test_testing_selects_10_real_drivers_from_same_year(api_client):
    client, env = api_client

    # 1. Standalone Testing: Williams-Toyota FW31 (era_years="2009", car_id=33)
    fw31_res = client.post(
        "/api/testing/start",
        json={"car_id": 33, "track_id": 145, "weather_event_type": 1, "time_of_day": "afternoon"},
    )
    assert fw31_res.status_code == 200
    fw31_body = fw31_res.json()
    assert fw31_body["target_year"] == 2009
    assert len(fw31_body["test_drivers"]) == 10
    fw31_nums = [d["carNumber"] for d in fw31_body["test_drivers"]]
    assert len(set(fw31_nums)) == 10
    assert "1" not in fw31_nums

    roster_dir = env["docs_dir"] / "airosters" / fw31_body["roster_name"]
    assert (roster_dir / "roster.json").exists()
    assert not (roster_dir / "tradingpaints.txt").exists()
    roster_json = json.loads((roster_dir / "roster.json").read_text(encoding="utf-8"))
    assert len(roster_json["drivers"]) == 10
    season_json = json.loads(Path(fw31_body["season_file"]).read_text(encoding="utf-8"))
    assert season_json["max_drivers"] == 11

    from backend.world_engine import REAL_DRIVERS_CATALOG, historical_series_for_year

    real_2009_names = {
        rd["full_name"]
        for rd in REAL_DRIVERS_CATALOG
        if (historical_series_for_year(rd["full_name"], 2009, exact_only=True) or ("", ""))[0] == "fia_formula_one"
    }
    picked_fw31_names = {d["driverName"] for d in roster_json["drivers"]}
    if real_2009_names:
        assert len(picked_fw31_names & real_2009_names) >= min(5, len(real_2009_names))

    # 2. Career Eval Testing: 2018 Career testing FIA F4 (car_id=148)
    career_res = client.post(
        "/api/career/profiles",
        json={
            "driver_name": "Eval Test Driver",
            "discipline": "formula",
            "starter_car_id": 148,
            "start_year": 2018,
            "ai_skill_pct": 65,
            "driver_world_mode": "real",
        },
    )
    assert career_res.status_code == 200
    career_id = career_res.json()["profile"]["id"]

    f4_res = client.post(
        "/api/testing/start",
        json={
            "car_id": 148,
            "track_id": 145,
            "weather_event_type": 1,
            "time_of_day": "afternoon",
            "career_id": career_id,
        },
    )
    assert f4_res.status_code == 200
    f4_body = f4_res.json()
    assert f4_body["target_year"] == 2018
    assert len(f4_body["test_drivers"]) == 10
    f4_roster_dir = env["docs_dir"] / "airosters" / f4_body["roster_name"]
    assert not (f4_roster_dir / "tradingpaints.txt").exists()
    f4_roster_json = json.loads((f4_roster_dir / "roster.json").read_text(encoding="utf-8"))
    assert len(f4_roster_json["drivers"]) == 10
    f4_season_json = json.loads(Path(f4_body["season_file"]).read_text(encoding="utf-8"))
    assert f4_season_json["max_drivers"] == 11

    real_2018_f4 = {
        rd["full_name"]
        for rd in REAL_DRIVERS_CATALOG
        if (historical_series_for_year(rd["full_name"], 2018, exact_only=True) or ("", ""))[0] == "fia_formula_4"
    }
    picked_f4_names = {d["driverName"] for d in f4_roster_json["drivers"]}
    if real_2018_f4:
        assert len(picked_f4_names & real_2018_f4) >= min(5, len(real_2018_f4))


def test_fictional_driver_headshot_fallback(api_client):
    client, _ = api_client
    from backend.routers.catalog import _FICTIONAL_HEADSHOTS_FEMALE, _FICTIONAL_HEADSHOTS_MALE

    assert len(_FICTIONAL_HEADSHOTS_MALE) == 25
    assert len(_FICTIONAL_HEADSHOTS_FEMALE) == 20

    # Male fictional driver deterministically maps to a bundled male JPEG
    r1 = client.get("/api/catalog/driver-headshot?name=Lorenzo+Romano&offline=true")
    r2 = client.get("/api/catalog/driver-headshot?name=Lorenzo+Romano&offline=true")
    assert r1.status_code == 200
    p1 = Path(r1.json()["path"])
    assert p1.exists() and p1.stat().st_size > 1000
    assert r1.json()["path"] == r2.json()["path"]
    assert p1 in _FICTIONAL_HEADSHOTS_MALE

    # Female name missing from Wikimedia index deterministically maps to a bundled female JPEG
    rf = client.get("/api/catalog/driver-headshot?name=Rahel+Frey&offline=true")
    assert rf.status_code == 200
    pf = Path(rf.json()["path"])
    assert pf.exists() and pf in _FICTIONAL_HEADSHOTS_FEMALE

    # Player keeps initials badge (404) and allow_fictional=false preserves strict check
    rp = client.get("/api/catalog/driver-headshot?name=Lorenzo+Romano&is_player=true")
    assert rp.status_code == 404
    ro = client.get("/api/catalog/driver-headshot?name=Lorenzo+Romano&offline=true&allow_fictional=false")
    assert ro.status_code == 404


def test_historic_revival_and_boss_gp_invitations(api_client):
    client, env = api_client
    with db_session(env["db_path"]) as conn:
        mx5 = conn.execute(
            "SELECT car_id FROM cars WHERE car_name LIKE '%MX-5%' AND is_ai_enabled = 1 LIMIT 1"
        ).fetchone()
    assert mx5 is not None

    cres = client.post(
        "/api/career/profiles",
        json={
            "driver_name": "Revival Guest Driver",
            "discipline": "formula",
            "starter_car_id": mx5["car_id"],
            "start_year": 2022,
            "driver_world_mode": "real",
        },
    )
    assert cres.status_code == 200
    career_id = cres.json()["profile"]["id"]

    # Class R rookie should NOT receive Historic Revival invitations yet
    hub_r = client.get(f"/api/career/profiles/{career_id}").json()
    hist_r = [o for o in hub_r["offers"] if o.get("offer_type") == "historic_invite"]
    assert hist_r == []

    # Advance to Class C -> receives Goodwood Revival (Lotus 49) & BOSS GP (Lotus 79) invitations
    with db_session(env["db_path"]) as conn:
        conn.execute("UPDATE career_profiles SET career_tier = 'C' WHERE id = ?", (career_id,))

    hub_c = client.get(f"/api/career/profiles/{career_id}").json()
    hist_c = [o for o in hub_c["offers"] if o.get("offer_type") == "historic_invite" and o["status"] == "pending"]
    assert len(hist_c) == 2
    sids = {o["series_id"] for o in hist_c}
    assert sids == {"historic_gp_1967", "historic_gp_1979"}

    goodwood = next(o for o in hist_c if o["series_id"] == "historic_gp_1967")
    assert goodwood["car_id"] == 42  # Lotus 49

    # Accept Goodwood Revival invitation: $0 entry fee, contemporary grid, classic 1967-70s calendar
    ares = client.post(
        f"/api/career/profiles/{career_id}/offers/{goodwood['id']}/accept",
        json={"points_system_key": "classic_f1_1961"},
    )
    assert ares.status_code == 200
    ch = ares.json()["championship"]
    assert ch["series_id"] == "historic_gp_1967"
    assert ch["entry_fee"] == 0.0

    # Verify Thruxton, Oulton no-chicanes, Monza no-chicanes, and Watkins Glen Classic are on calendar
    ch_hub = client.get(f"/api/championships/{ch['id']}").json()
    round_tids = {r["track_id"] for r in ch_hub["rounds"]}
    assert {532, 185, 242, 432}.issubset(round_tids)

    # Verify contemporary Career drivers (no 1960s ghosts like Jochen Rindt or Graham Hill)
    standings_names = {s["driver_name"] for s in ch_hub["standings"]}
    assert "Graham Hill" not in standings_names
    assert "Jochen Rindt" not in standings_names



