"""Step 5 tests: Two-launch Race Weekend flow (Practice -> Sync/Skip -> AI Override -> Quali+Race)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_two_launch_weekend_flow_and_skip_practice(api_client):
    client, env = api_client

    # Create championship with Formula Renault 3.5 (105)
    create_res = client.post(
        "/api/championships",
        json={
            "name": "FR35 Euro Cup",
            "discipline": "Road",
            "car_id": 105,
            "points_system_key": "modern_f1",
            "season_year": 2025,
            "fetch_online_weather": False,
            "rounds": [
                {
                    "track_id": 145,  # Brands Hatch GP (in skilldata.ini: 52.947)
                    "month": 5,
                    "day": 15,
                    "practice_min": 45,
                    "quali_min": 15,
                    "quali_laps": 3,
                    "race_type": "distance",
                    "race_value": 80,
                    "tod": "Afternoon — 14:00",
                },
                {
                    "track_id": 580,  # Adelaide (timed race 30 min, falls back to _road_course 56.740)
                    "month": 6,
                    "day": 20,
                    "practice_min": 30,
                    "quali_min": 10,
                    "quali_laps": 2,
                    "race_type": "time",
                    "race_value": 30,
                    "tod": "Afternoon — 14:00",
                },
            ],
        },
    )
    assert create_res.status_code == 200
    champ_id = create_res.json()["championship_id"]
    detail = client.get(f"/api/championships/{champ_id}").json()
    r1_id = detail["rounds"][0]["id"]
    r2_id = detail["rounds"][1]["id"]

    # --- ROUND 1: Launch 1 (Practice) ---
    lp = client.post(
        f"/api/weekend/{r1_id}/launch-practice",
        json={"launch_iracing_ui": False, "start_watcher": False},
    )
    assert lp.status_code == 200
    p_file = Path(lp.json()["season_file"])
    assert p_file.exists()
    p_json = json.loads(p_file.read_text(encoding="utf-8"))
    assert p_json["subsessions"] == [3]
    assert p_json["events"][0]["subsessions"] == [3]
    assert p_json["weather"]["simulated_time_offsets"] == []
    assert p_json["events"][0]["weather"]["simulated_time_offsets"] == []
    assert p_json["adaptiveAIEnabled"] is True
    assert p_json["adaptiveAIDifficulty"] == 2
    assert "name" in p_json and "seasonName" not in p_json

    # --- ROUND 1: Sync Practice ---
    sp = client.post(f"/api/weekend/{r1_id}/sync-practice")
    assert sp.status_code == 200
    sp_data = sp.json()
    assert sp_data["rating"] == pytest.approx(52.947)
    assert sp_data["spread"]["min_skill"] == 46
    assert sp_data["spread"]["max_skill"] == 61
    assert sp_data["temp_practice_deleted"] is True
    assert not p_file.exists()

    # --- ROUND 1: Per-round AI Override ---
    ov = client.post(
        f"/api/weekend/{r1_id}/ai-override", json={"min_skill": 50, "max_skill": 68}
    )
    assert ov.status_code == 200
    assert ov.json()["min_skill"] == 50
    assert ov.json()["max_skill"] == 68

    # --- ROUND 1: Launch 2 (Qualifying + Race, Laps mode) ---
    lr1 = client.post(
        f"/api/weekend/{r1_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    )
    assert lr1.status_code == 200
    r1_file = Path(lr1.json()["season_file"])
    assert r1_file.exists()
    r1_json = json.loads(r1_file.read_text(encoding="utf-8"))
    assert r1_json["subsessions"] == [5, 6]
    assert r1_json["events"][0]["subsessions"] == [5, 6]
    assert r1_json["weather"]["simulated_time_offsets"] == [25]  # quali_min(15) + 10
    assert r1_json["events"][0]["weather"]["simulated_time_offsets"] == [25]
    assert r1_json["adaptiveAIEnabled"] is False
    assert r1_json["minSkill"] == 50
    assert r1_json["maxSkill"] == 68
    assert r1_json["race_length_type"] == 3
    assert r1_json["race_laps"] == 32
    assert r1_json["events"][0]["race_laps"] == 32

    # --- ROUND 2: Skip Practice + Launch 2 (Timed Race mode) ---
    sk = client.post(f"/api/weekend/{r2_id}/skip-practice")
    assert sk.status_code == 200
    assert sk.json()["rating"] == pytest.approx(56.740)  # _road_course fallback
    assert sk.json()["spread"]["min_skill"] == 50
    assert sk.json()["spread"]["max_skill"] == 65

    lr2 = client.post(
        f"/api/weekend/{r2_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    )
    assert lr2.status_code == 200
    r2_json = json.loads(Path(lr2.json()["season_file"]).read_text(encoding="utf-8"))
    assert r2_json["subsessions"] == [5, 6]
    assert r2_json["weather"]["simulated_time_offsets"] == [20]  # quali_min(10) + 10
    assert r2_json["adaptiveAIEnabled"] is False
    assert r2_json["race_length_type"] == 2
    assert r2_json["race_length"] == 30
    assert r2_json["events"][0]["race_length"] == 30
