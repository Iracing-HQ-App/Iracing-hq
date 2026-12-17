"""Step 3 tests: Standalone Testing flow (120-min Practice-only JSON + skilldata.ini baseline sync + cleanup)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.db import db_session, utc_now_iso


def test_standalone_testing_start_and_sync(api_client):
    client, env = api_client

    # Seed an untested live championship for formularenault35 to verify baseline attachment
    with db_session(env["db_path"]) as conn:
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path,
                untested_car, status, created_at, updated_at
            ) VALUES (?, 'Road', 105, 'Formula Renault 3.5', 'formularenault35', 1, 'active', ?, ?)
            """,
            ("Untested FR35 Cup", now, now),
        )

    skill_before = (env["docs_dir"] / "skilldata.ini").read_bytes()

    # 1. Start standalone testing for Formula Renault 3.5 (105) @ Brands Hatch GP (145)
    res = client.post("/api/testing/start", json={"car_id": 105, "track_id": 145})
    assert res.status_code == 200
    data = res.json()
    test_id = data["session"]["id"]
    season_file = Path(data["season_file"])
    assert season_file.exists()

    season_json = json.loads(season_file.read_text(encoding="utf-8"))
    assert "name" in season_json
    assert "seasonName" not in season_json
    assert season_json["practice_length"] == 120
    assert season_json["adaptiveAIEnabled"] is True
    assert season_json["adaptiveAIDifficulty"] == 2
    assert season_json["aiCarClassIds"] == []
    assert season_json["userCarClassId"] == 0
    assert season_json["subsessions"] == [3]
    assert season_json["events"][0]["subsessions"] == [3]
    assert season_json["weather"]["simulated_time_offsets"] == []
    assert season_json["events"][0]["weather"]["simulated_time_offsets"] == []
    assert (
        season_json["weather"]["keyframes"]
        == season_json["weather"]["weather_timeline"]["keyframes"]
    )

    # 2. Sync baseline from skilldata.ini
    sync_res = client.post(f"/api/testing/{test_id}/sync")
    assert sync_res.status_code == 200
    sync_data = sync_res.json()
    assert sync_data["baseline_all"] == pytest.approx(56.740)
    assert sync_data["baseline_road"] == pytest.approx(56.740)
    assert sync_data["attached_championships"] == 1
    assert sync_data["temp_file_deleted"] is True
    assert not season_file.exists()

    # Verify skilldata.ini is byte-for-byte untouched
    assert (env["docs_dir"] / "skilldata.ini").read_bytes() == skill_before

    # Verify SQLite baseline history and championship untested_car == 0
    with db_session(env["db_path"]) as conn:
        baselines = conn.execute(
            "SELECT track_key, rating FROM skill_baselines WHERE car_path = 'formularenault35'"
        ).fetchall()
        keys = {b["track_key"]: b["rating"] for b in baselines}
        assert keys["__all"] == pytest.approx(56.740)
        assert keys["_road_course"] == pytest.approx(56.740)

        champ = conn.execute(
            "SELECT untested_car FROM championships WHERE name = 'Untested FR35 Cup'"
        ).fetchone()
        assert champ["untested_car"] == 0
