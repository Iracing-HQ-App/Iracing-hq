"""Step 7 End-to-End Verification: full lifecycle acceptance criteria & schema guardrails."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_full_v1_end_to_end_lifecycle_and_safety_guardrails(api_client):
    client, env = api_client
    skill_path = env["docs_dir"] / "skilldata.ini"
    skill_hash_before = _sha256(skill_path)

    # 1. Scan installed content
    scan = client.post("/api/settings/scan-content").json()
    assert scan["installed_cars_count"] >= 2
    assert scan["installed_tracks_count"] >= 2

    # 2. Import real Lotus 79 sample roster into Local Paint Vault
    sample_roster = Path("samples/Lotus 79 Expanded F1 - 111369")
    shutil.copytree(sample_roster, env["docs_dir"] / "airosters" / sample_roster.name)
    imp = client.post(
        "/api/paint-vault/import", json={"folder_name": sample_roster.name}
    ).json()
    vault_id = imp["vault_entry"]["id"]

    # 3. Standalone Testing for Formula Renault 3.5 -> sync baseline -> temp file deleted
    t_start = client.post("/api/testing/start", json={"car_id": 105, "track_id": 145}).json()
    t_file = Path(t_start["season_file"])
    assert t_file.exists()
    t_sync = client.post(f"/api/testing/{t_start['session']['id']}/sync").json()
    assert t_sync["temp_file_deleted"] is True
    assert not t_file.exists()

    # 4. Create Championship (Lotus 79, Historical 1978, Vault roster)
    c_res = client.post(
        "/api/championships",
        json={
            "name": "1978 Lotus World Tour",
            "discipline": "Road",
            "car_id": 25,
            "roster_vault_id": vault_id,
            "points_system_key": "classic_f1_1961",
            "fastest_lap_bonus": True,
            "pole_bonus": True,
            "season_year": 1978,
            "allow_untested": True,
            "fetch_online_weather": False,
            "rounds": [
                {
                    "track_id": 580,
                    "month": 5,
                    "day": 15,
                    "practice_min": 45,
                    "quali_min": 15,
                    "quali_laps": 3,
                    "race_type": "distance",
                    "race_value": 60,
                    "tod": "Afternoon — 14:00",
                }
            ],
        },
    ).json()
    champ_id = c_res["championship_id"]
    managed_roster_dir = Path(c_res["roster_info"]["dest_dir"])
    assert (managed_roster_dir / "roster.json").exists()
    assert not (managed_roster_dir / "tradingpaints.txt").exists()

    round_id = client.get(f"/api/championships/{champ_id}").json()["rounds"][0]["id"]

    # 5. Launch 1 (Practice) twice -> verify backup-before-overwrite!
    lp1 = client.post(
        f"/api/weekend/{round_id}/launch-practice",
        json={"launch_iracing_ui": False, "start_watcher": False},
    ).json()
    p_file = Path(lp1["season_file"])
    assert p_file.exists()

    client.post(
        f"/api/weekend/{round_id}/launch-practice",
        json={"launch_iracing_ui": False, "start_watcher": False},
    )
    backups = list(env["backup_dir"].glob("*Practice.json"))
    assert len(backups) >= 1

    # Sync Practice -> deletes temporary Practice JSON
    sp = client.post(f"/api/weekend/{round_id}/sync-practice").json()
    assert sp["temp_practice_deleted"] is True
    assert not p_file.exists()

    # 6. Launch 2 (Qualifying + Race)
    lr = client.post(
        f"/api/weekend/{round_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    ).json()
    r_file = Path(lr["season_file"])
    r_json = json.loads(r_file.read_text(encoding="utf-8"))
    assert r_json["adaptiveAIEnabled"] is False
    assert r_json["subsessions"] == [5, 6]
    assert r_json["minSkill"] >= 1
    assert r_json["weather"]["simulated_start_time"] == "1978-05-15T14:00:00"
    assert all(kf["event_type"] in {0, 1, 2, 3} for kf in r_json["weather"]["keyframes"])

    # Simulate iRacing writing official results -> Sync -> Confirm -> Temp race JSON cleaned up
    shutil.copy2("samples/Muse Test (2) - High Post-Race.json", r_file)
    sync_r = client.post(f"/api/weekend/{round_id}/sync-race", json={"lap_telemetry": []}).json()
    assert sync_r["completed"] is True
    assert r_file.exists()  # Still present before confirm!

    conf = client.post(f"/api/weekend/{round_id}/confirm-results").json()
    assert conf["confirmed"] is True
    assert conf["temp_race_deleted"] is True
    assert not r_file.exists()

    # 7. CRITICAL: skilldata.ini MUST be byte-for-byte unchanged
    assert _sha256(skill_path) == skill_hash_before
