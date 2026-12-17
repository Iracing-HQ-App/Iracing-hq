"""End-to-end simulation of a 2024 FIA WEC 24 Hours of Le Mans weekend.

Verifies:
- Authentic 2024 WEC historical calendar & Le Mans 7-session schedule (Wed FP1/Q1/FP2 Night -> Thu FP3/Hyperpole/FP4 Night -> Sat 24h Race)
- Multi-practice Adaptive AI launches (including Night 21:00 weather) + individual skip
- 2-stage Knockout Qualifying (Q1 full field -> Hyperpole filtered 7-AI / 8-car roster -> merged 21-car grid)
- Automatic Race-only launch using locked Hyperpole grid & Saturday weather
- Sync & Confirm merging Hyperpole pole bonus + official standings + cleanup
"""
from __future__ import annotations

import json
from pathlib import Path


def _write_fake_session_results(
    season_file: Path,
    simsession_type: int,
    drivers: list[dict],
    player_pos: int = 1,
) -> Path:
    data = json.loads(season_file.read_text(encoding="utf-8"))
    rows = []
    ai_iter = iter(drivers)
    total = len(drivers) + 1
    for pos in range(1, total + 1):
        if pos == player_pos:
            rows.append(
                {
                    "id": 1,
                    "cust_id": 99999,
                    "display_name": "Alex Morgan",
                    "carNumber": "64",
                    "car_id": data["carId"],
                    "car_class_id": 0,
                    "position": pos - 1,
                    "starting_position": pos - 1,
                    "laps_complete": 8 if simsession_type != 6 else 32,
                    "best_lap_time": (205.0 + pos * 0.15) * 1000.0,
                    "lastLapTime": 206.1,
                    "time": 7200.0,
                    "interval": 0 if pos == 1 else pos * 1200,
                    "incidents": 1 if simsession_type == 6 else 0,
                    "laps_lead": 20 if (simsession_type == 6 and pos == 1) else 0,
                    "reason_out": "Running",
                }
            )
        else:
            d = next(ai_iter)
            rows.append(
                {
                    "id": int(d.get("id") or (9000 + pos)),
                    "cust_id": int(d.get("id") or (9000 + pos)),
                    "display_name": d["driverName"],
                    "carNumber": str(d.get("carNumber") or pos),
                    "car_id": data["carId"],
                    "car_class_id": 0,
                    "position": pos - 1,
                    "starting_position": pos - 1,
                    "laps_complete": 8 if simsession_type != 6 else 32,
                    "best_lap_time": (205.0 + pos * 0.15) * 1000.0,
                    "lastLapTime": 206.4,
                    "time": 7200.0 + pos * 1.2,
                    "interval": pos * 1200,
                    "incidents": 0,
                    "laps_lead": 0,
                    "reason_out": "Running",
                }
            )
    data["events"][0]["results"] = {
        "session_results": [
            {
                "simsession_type": simsession_type,
                "simsession_type_name": {3: "Practice", 5: "Qualifying", 6: "Race"}[simsession_type],
                "ran": True,
                "official": True,
                "results": rows,
            }
        ]
    }
    # Simulate iRacing saving under <season name>.json
    iracing_saved = season_file.parent / f"{data['name']}.json"
    iracing_saved.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return iracing_saved


def test_le_mans_2024_full_weekend_simulation(api_client):
    client, env = api_client
    docs_dir = env["docs_dir"]
    (docs_dir / "skilldata.ini").write_text(
        "[ferrari499p]\nlemans\\full=82.5\n", encoding="utf-8"
    )

    from backend.routers.catalog import list_real_world_series

    series_res = list_real_world_series(car_id=None, discipline=None, year=2024)
    wec = next(s for s in series_res["all_series"] if s["series_id"] == "fia_wec")
    assert wec["has_historical_calendar"] is True
    lm_meta = next(r for r in wec["rounds"] if r["track_id"] == 268)
    assert [x["key"] for x in lm_meta["weekend_schedule"]] == [
        "fp1", "q1", "fp2", "fp3", "hyperpole", "fp4", "race"
    ]

    # Create 2024 FIA WEC championship (Ferrari 499P, offline weather)
    c_res = client.post(
        "/api/championships",
        json={
            "name": "2024 FIA WEC",
            "discipline": "Road",
            "car_id": 196,
            "points_system_key": "modern_f1",
            "pole_bonus": True,
            "fastest_lap_bonus": True,
            "season_year": 2024,
            "series_id": "fia_wec",
            "allow_untested": True,
            "fetch_online_weather": False,
            "rounds": [
                {
                    "track_id": r["track_id"],
                    "month": r["month"],
                    "day": r["day"],
                    "practice_min": 90,
                    "quali_min": 30,
                    "quali_laps": 3,
                    "race_type": "time",
                    "race_value": 120,
                    "tod": "Afternoon — 14:00",
                }
                for r in wec["rounds"]
            ],
        },
    ).json()
    champ_id = c_res["championship_id"]
    roster_name = c_res["roster_info"]["managed_roster_name"]
    roster_drivers = json.loads(
        (docs_dir / "airosters" / roster_name / "roster.json").read_text(encoding="utf-8")
    )["drivers"]

    champ_detail = client.get(f"/api/championships/{champ_id}").json()
    lm_round = next(r for r in champ_detail["rounds"] if r["track_id"] == 268)
    rid = lm_round["id"]

    wk = client.get(f"/api/weekend/{rid}").json()
    assert len(wk["weekend_sessions"]) == 7

    # 1. FP1 (Wed Afternoon)
    lp1 = client.post(f"/api/weekend/{rid}/launch-practice", json={"session_key": "fp1"}).json()
    _write_fake_session_results(Path(lp1["season_file"]), 3, roster_drivers, player_pos=3)
    sp1 = client.post(f"/api/weekend/{rid}/sync-practice", json={"session_key": "fp1"}).json()
    assert len(sp1["practice_results"]) == 21
    assert sp1["all_practices_done"] is False

    # 2. Q1 (Wed Sunset, Top 8 advance to Hyperpole) -> Player qualifies P4!
    lq1 = client.post(f"/api/weekend/{rid}/launch-quali", json={"session_key": "q1"}).json()
    assert lq1["mode"] == "quali_only"
    assert lq1["ai_driver_count"] == 20
    _write_fake_session_results(Path(lq1["season_file"]), 5, roster_drivers, player_pos=4)
    sq1 = client.post(f"/api/weekend/{rid}/sync-quali", json={"session_key": "q1"}).json()
    assert sq1["completed"] is True
    assert sq1["player_position"] == 4
    assert sq1["cutoff"] == 8
    assert sq1["player_eliminated"] is False
    assert sq1["all_quali_done"] is False

    # 3. FP2 (Night 21:00)
    lp2 = client.post(f"/api/weekend/{rid}/launch-practice", json={"session_key": "fp2"}).json()
    fp2_json = json.loads(Path(lp2["season_file"]).read_text(encoding="utf-8"))
    assert "21:00:00" in fp2_json["weather"]["simulated_start_time"]
    _write_fake_session_results(Path(lp2["season_file"]), 3, roster_drivers, player_pos=2)
    sp2 = client.post(f"/api/weekend/{rid}/sync-practice", json={"session_key": "fp2"}).json()
    assert len(sp2["practice_results"]) == 21

    # 4. Skip FP3
    client.post(f"/api/weekend/{rid}/skip-practice", json={"session_key": "fp3"})

    # 5. Hyperpole (Thu Sunset) -> filtered 7-AI (8-car) knockout roster!
    lhp = client.post(f"/api/weekend/{rid}/launch-quali", json={"session_key": "hyperpole"}).json()
    assert lhp["ai_driver_count"] == 7
    hp_drivers = json.loads(
        (docs_dir / "airosters" / lhp["roster_used"] / "roster.json").read_text(encoding="utf-8")
    )["drivers"]
    assert len(hp_drivers) == 7
    # Player takes POLE (P1) in Hyperpole!
    _write_fake_session_results(Path(lhp["season_file"]), 5, hp_drivers, player_pos=1)
    shp = client.post(f"/api/weekend/{rid}/sync-quali", json={"session_key": "hyperpole"}).json()
    assert shp["completed"] is True
    assert shp["all_quali_done"] is True
    assert len(shp["locked_quali_grid"]) == 21
    assert shp["locked_quali_grid"][0]["is_player"] is True
    assert shp["locked_quali_grid"][0]["position"] == 1
    assert not (docs_dir / "airosters" / lhp["roster_used"]).exists()

    # 6. Skip FP4 (Night)
    client.post(f"/api/weekend/{rid}/skip-practice", json={"session_key": "fp4"})

    # 7. 24h Race (Sat Afternoon) -> auto-uses mode='race_only', subsessions=[6], gridPosition=1!
    lr = client.post(f"/api/weekend/{rid}/launch-race", json={"grid_mode": "quali"}).json()
    r_json = json.loads(Path(lr["season_file"]).read_text(encoding="utf-8"))
    assert lr["mode"] == "race_only"
    assert lr["grid_mode"] == "locked_quali"
    assert lr["player_grid_position"] == 1
    assert r_json["subsessions"] == [6]
    assert r_json["gridPosition"] == 1

    # 8. Finish Race P1 -> Sync & Confirm!
    reordered_drivers = json.loads(
        (docs_dir / "airosters" / roster_name / "roster.json").read_text(encoding="utf-8")
    )["drivers"]
    _write_fake_session_results(Path(lr["season_file"]), 6, reordered_drivers, player_pos=1)
    sr = client.post(f"/api/weekend/{rid}/sync-race", json={}).json()
    assert sr["completed"] is True
    assert sr["pending_results"]["pole_driver"] == "Alex Morgan"
    conf = client.post(f"/api/weekend/{rid}/confirm-results").json()
    assert conf["temp_race_deleted"] is True

    standings = client.get(f"/api/championships/{champ_id}").json()["standings"]
    p1 = standings[0]
    assert p1["driver_name"] == "Alex Morgan"
    assert p1["points"] == 27.0  # 25 win + 1 Hyperpole pole + 1 FL
    assert p1["wins"] == 1
    assert p1["poles"] == 1
