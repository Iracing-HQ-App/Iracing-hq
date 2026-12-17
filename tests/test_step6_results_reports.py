"""Step 6 tests: Commit-on-complete results ingestion, discard & re-run, charts/telemetry, standings, and template race reports."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from backend.results_parser import parse_season_results_file


def _build_post_race_fixture() -> dict:
    """Build a realistic 28-car qualifying + race post-race JSON fixture."""
    quali_results = []
    race_results = []
    for pos in range(28):
        is_player = pos == 27
        drv = {
            "id": 1 if is_player else 9000 + pos,
            "cust_id": 99999 if is_player else 90000 + pos,
            "display_name": "Alex Morgan" if is_player else f"AI Driver {pos + 1}",
            "carNumber": str(pos + 1),
            "car_id": 25,
            "car_class_id": 0,
            "position": pos,
            "starting_position": 27 if is_player else pos,
            "laps_complete": 15,
            "best_lap_time": (77.0 + pos * 0.2) * 1000.0,
            "lastLapTime": 78.0 + pos * 0.2,
            "time": 1160.0 + pos * 2.0,
            "interval": -1 if pos == 0 else pos * 2000.0,
            "incidents": 0 if is_player else (pos % 3),
            "laps_lead": 15 if pos == 0 else 0,
            "reason_out": "Running",
        }
        race_results.append(drv)
        quali_results.append(
            {
                **drv,
                "laps_complete": 3,
                "best_lap_time": (76.5 + pos * 0.2) * 1000.0,
            }
        )
    return {
        "carId": 25,
        "events": [
            {
                "eventId": "evt-fixture-1",
                "results": {
                    "session_results": [
                        {
                            "simsession_type": 5,
                            "simsession_name": "QUALIFY",
                            "ran": True,
                            "official": True,
                            "results": quali_results,
                        },
                        {
                            "simsession_type": 6,
                            "simsession_name": "RACE",
                            "ran": True,
                            "official": True,
                            "numCautionFlags": 0,
                            "numCautionLaps": 0,
                            "numLeadChanges": 0,
                            "results": race_results,
                        },
                    ]
                },
            }
        ],
    }


def test_parse_real_post_race_sample_json(tmp_path):
    sample = tmp_path / "post_race_fixture.json"
    sample.write_text(json.dumps(_build_post_race_fixture()), encoding="utf-8")
    parsed = parse_season_results_file(sample)
    assert parsed["completed"] is True
    assert parsed["qualifying"] is not None
    assert parsed["race"] is not None

    race_rows = parsed["race"]["results"]
    assert len(race_rows) == 28
    # 0-indexed -> 1-indexed
    assert race_rows[0]["position"] == 1
    assert race_rows[-1]["position"] == 28

    # Player identified by id == 1 (cust_id 99999, Alex Morgan)
    player = next(r for r in race_rows if r["is_player"])
    assert player["id"] == 1
    assert player["cust_id"] == 99999
    assert player["driver_name"] == "Alex Morgan"
    assert player["starting_position"] == 28  # 0-indexed 27 -> P28


def test_incomplete_session_ignored_and_confirm_discard_workflow(api_client):
    client, env = api_client

    # Create championship
    c_res = client.post(
        "/api/championships",
        json={
            "name": "Adelaide Classic Cup",
            "discipline": "Road",
            "car_id": 25,
            "points_system_key": "modern_f1",
            "fastest_lap_bonus": True,
            "pole_bonus": True,
            "season_year": 1978,
            "fetch_online_weather": False,
            "rounds": [
                {
                    "track_id": 580,
                    "month": 11,
                    "day": 8,
                    "practice_min": 30,
                    "quali_min": 15,
                    "quali_laps": 3,
                    "race_type": "distance",
                    "race_value": 50,
                    "tod": "Afternoon — 14:00",
                }
            ],
        },
    )
    champ_id = c_res.json()["championship_id"]
    round_id = client.get(f"/api/championships/{champ_id}").json()["rounds"][0]["id"]

    # Skip practice & launch race
    client.post(f"/api/weekend/{round_id}/skip-practice")
    lr = client.post(
        f"/api/weekend/{round_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    )
    race_file = Path(lr.json()["season_file"])
    assert race_file.exists()

    # 1. Incomplete/abandoned session (no results yet) MUST be ignored & temp file kept
    inc_sync = client.post(f"/api/weekend/{round_id}/sync-race")
    assert inc_sync.status_code == 200
    assert inc_sync.json()["completed"] is False
    assert race_file.exists()

    # 2. Simulate crashed session with ran=True, official=False -> still ignored!
    sample_data = _build_post_race_fixture()
    crashed_data = json.loads(json.dumps(sample_data))
    for s in crashed_data["events"][0]["results"]["session_results"]:
        if s.get("simsession_type") == 6:
            s["official"] = False
    race_file.write_text(json.dumps(crashed_data), encoding="utf-8")

    crash_sync = client.post(f"/api/weekend/{round_id}/sync-race")
    assert crash_sync.json()["completed"] is False
    assert race_file.exists()

    # 3. Write official completed post-race fixture & sync into pending_confirm
    race_file.write_text(json.dumps(sample_data), encoding="utf-8")
    mock_telemetry = [
        {"lap_number": 1, "car_idx": 1, "driver_name": "Alex Morgan", "cust_id": 99999, "is_player": True, "lap_time_sec": 78.4, "running_position": 26, "player_incidents_cumulative": 0},
        {"lap_number": 2, "car_idx": 1, "driver_name": "Alex Morgan", "cust_id": 99999, "is_player": True, "lap_time_sec": 77.9, "running_position": 25, "player_incidents_cumulative": 2},
        {"lap_number": 3, "car_idx": 1, "driver_name": "Alex Morgan", "cust_id": 99999, "is_player": True, "lap_time_sec": 77.5, "running_position": 28, "player_incidents_cumulative": 4},
    ]
    sync_ok = client.post(
        f"/api/weekend/{round_id}/sync-race",
        json={"lap_telemetry": mock_telemetry},
    )
    assert sync_ok.status_code == 200
    assert sync_ok.json()["completed"] is True
    assert sync_ok.json()["status"] == "pending_confirm"
    # Temp race file MUST still exist until Confirmed!
    assert race_file.exists()

    # 4. Test Discard & Re-Run Round
    disc = client.post(f"/api/weekend/{round_id}/discard-results")
    assert disc.status_code == 200
    assert disc.json()["discarded"] is True
    assert not race_file.exists()
    # Standings still empty after discard
    assert client.get(f"/api/championships/{champ_id}").json()["standings"] == []

    # 5. Re-run Launch 2 -> Sync -> Confirm Results
    lr2 = client.post(
        f"/api/weekend/{round_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    )
    race_file2 = Path(lr2.json()["season_file"])
    shutil.copy2("samples/Muse Test (2) - High Post-Race.json", race_file2)
    client.post(
        f"/api/weekend/{round_id}/sync-race",
        json={"lap_telemetry": mock_telemetry},
    )
    conf = client.post(f"/api/weekend/{round_id}/confirm-results")
    assert conf.status_code == 200
    conf_data = conf.json()
    assert conf_data["confirmed"] is True
    assert conf_data["temp_race_deleted"] is True
    assert not race_file2.exists()
    assert conf_data["race_report"]["headline"]
    assert "Adelaide" in conf_data["race_report"]["body"]

    # Verify standings, reports, and weekend telemetry persisted in SQLite
    hub = client.get(f"/api/championships/{champ_id}").json()
    assert len(hub["standings"]) == 28
    assert hub["standings"][0]["points"] >= 25
    assert len(hub["reports"]) == 1

    wk = client.get(f"/api/weekend/{round_id}").json()
    assert wk["round"]["status"] == "completed"
    assert len(wk["quali_results"]) == 28
    assert len(wk["race_results"]) == 28
    assert len(wk["lap_telemetry"]) == 3
