"""V1.1 Commit 1 tests: Track/Car ID audit, dynamic max_drivers, and Builder roster dropdown."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from backend.master_data import CALENDAR_TEMPLATES, MASTER_CARS, MASTER_TRACKS


def test_authoritative_track_and_car_ids_no_duplicates():
    track_ids = [t["track_id"] for t in MASTER_TRACKS]
    car_ids = [c["car_id"] for c in MASTER_CARS]
    assert len(track_ids) == len(set(track_ids)), "Duplicate track_id in MASTER_TRACKS"
    assert len(car_ids) == len(set(car_ids)), "Duplicate car_id in MASTER_CARS"

    by_display = {t["display_name"]: t["track_id"] for t in MASTER_TRACKS}
    assert by_display["Oulton Park International"] == 180
    assert by_display["Long Beach Street Circuit"] == 179
    assert by_display["Hungaroring"] == 413
    assert by_display["Adelaide Street Circuit"] == 580
    assert by_display["Brands Hatch GP"] == 145
    assert by_display["Brands Hatch Indy"] == 146
    assert by_display["Silverstone GP"] == 341
    assert by_display["Donington Park GP"] == 233
    assert by_display["Spa-Francorchamps"] == 523
    assert by_display["Monza"] == 239
    assert by_display["Watkins Glen Boot"] == 434
    assert by_display["Road Atlanta"] == 127
    assert by_display["Laguna Seca"] == 586
    assert by_display["Suzuka GP"] == 168
    assert by_display["Imola"] == 266
    assert by_display["Barcelona GP"] == 345
    assert by_display["Interlagos"] == 212

    # Every template track_id must exist in MASTER_TRACKS
    valid_tids = set(track_ids)
    for tpl in CALENDAR_TEMPLATES:
        for r in tpl["rounds"]:
            assert r["track_id"] in valid_tids, f"Invalid track_id {r['track_id']} in {tpl['key']}"

    # Key car IDs
    car_by_path = {c["car_path"]: c["car_id"] for c in MASTER_CARS}
    assert car_by_path["lotus79"] == 25
    assert car_by_path["lotus49"] == 42
    assert car_by_path["porsche991rsr"] == 102
    assert car_by_path["dallaraf3"] == 106
    assert car_by_path["ferrari296gt3"] == 173
    assert car_by_path["latemodel2023"] == 164


def test_dynamic_max_drivers_equals_ai_plus_player(api_client):
    client, env = api_client

    # 1. Standalone Testing with 10 same-year real-world AI drivers -> max_drivers MUST be 11
    t_res = client.post("/api/testing/start", json={"car_id": 105, "track_id": 180})
    assert t_res.status_code == 200
    t_json = json.loads(Path(t_res.json()["season_file"]).read_text(encoding="utf-8"))
    assert t_json["events"][0]["trackId"] == 180  # Oulton Park International
    assert t_json["max_drivers"] == 11

    # 2. Championship with real 58-driver Lotus 79 sample roster -> max_drivers MUST be 59
    sample_roster = Path("samples/Lotus 79 Expanded F1 - 111369")
    shutil.copytree(sample_roster, env["docs_dir"] / "airosters" / sample_roster.name)

    c_res = client.post(
        "/api/championships",
        json={
            "name": "Lotus 58 Grid Test",
            "discipline": "Road",
            "car_id": 25,
            "roster_source_folder": sample_roster.name,
            "points_system_key": "modern_f1",
            "season_year": 1978,
            "allow_untested": True,
            "fetch_online_weather": False,
            "rounds": [
                {
                    "track_id": 180,
                    "month": 6,
                    "day": 7,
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
    assert c_res.status_code == 200
    assert c_res.json()["roster_info"]["driver_count"] == 58
    assert c_res.json()["roster_info"]["tradingpaints_txt_omitted"] is True

    champ_id = c_res.json()["championship_id"]
    round_id = client.get(f"/api/championships/{champ_id}").json()["rounds"][0]["id"]

    # Launch 1 (Practice) -> max_drivers == 59
    lp = client.post(
        f"/api/weekend/{round_id}/launch-practice",
        json={"launch_iracing_ui": False, "start_watcher": False},
    ).json()
    p_json = json.loads(Path(lp["season_file"]).read_text(encoding="utf-8"))
    assert p_json["max_drivers"] == 59

    # Launch 2 (Qualifying + Race) -> max_drivers == 59
    client.post(f"/api/weekend/{round_id}/skip-practice")
    lr = client.post(
        f"/api/weekend/{round_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    ).json()
    r_json = json.loads(Path(lr["season_file"]).read_text(encoding="utf-8"))
    assert r_json["max_drivers"] == 59


def test_builder_available_rosters_combines_vault_and_airosters_and_list_format(api_client):
    client, env = api_client
    airosters = env["docs_dir"] / "airosters"

    # Copy dict-formatted Lotus 79 roster
    sample_roster = Path("samples/Lotus 79 Expanded F1 - 111369")
    shutil.copytree(sample_roster, airosters / sample_roster.name)

    # Create a list-formatted roster for Dallara F3
    list_folder = airosters / "F3 List Format Roster"
    list_folder.mkdir(parents=True)
    (list_folder / "roster.json").write_text(
        json.dumps(
            [
                {"driverName": "Driver A", "carPath": "DallaraF3", "carId": 106, "carNumber": "1", "carClassId": 0},
                {"driverName": "Driver B", "carPath": "dallaraf3", "carId": 106, "carNumber": "2", "carClassId": 0},
            ]
        ),
        encoding="utf-8",
    )

    # Query matching Lotus 79 -> returns Lotus 79 from airosters
    res_l79 = client.get("/api/paint-vault/available-rosters?car_path=lotus79&car_id=25").json()
    assert len(res_l79["rosters"]) == 1
    assert res_l79["rosters"][0]["source"] == "airosters"
    assert res_l79["rosters"][0]["folder_name"] == sample_roster.name

    # Query matching Dallara F3 (case-insensitive carPath + list format)
    res_f3 = client.get("/api/paint-vault/available-rosters?car_path=dallaraf3&car_id=106").json()
    assert len(res_f3["rosters"]) == 1
    assert res_f3["rosters"][0]["folder_name"] == "F3 List Format Roster"

    # Query show_all=true -> returns BOTH
    res_all = client.get("/api/paint-vault/available-rosters?car_path=lotus79&car_id=25&show_all=true").json()
    assert len(res_all["rosters"]) == 2


def test_existing_pre_v1_1_rounds_auto_heal_stale_track_ids(isolated_env):
    from backend.db import db_session, init_db, utc_now_iso

    db_path = isolated_env["db_path"]
    now = utc_now_iso()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path,
                status, created_at, updated_at
            ) VALUES ('Legacy Pre-V1.1 Cup', 'Road', 49, 'Lotus 49', 'lotus49', 'active', ?, ?)
            """,
            (now, now),
        )
        cid = cur.lastrowid
        conn.execute(
            """
            INSERT INTO rounds (
                championship_id, round_number, track_id, track_name, config_name,
                skill_data_track_key, track_length_miles, round_date
            ) VALUES (?, 1, 179, 'Oulton Park International', 'International', 'oulton\\international', 2.69, '2026-03-15')
            """,
            (cid,),
        )

    # Re-running init_db() must auto-heal rounds.track_id (179 -> 180) and championships.car_id (49 -> 42)
    init_db(db_path)
    with db_session(db_path) as conn:
        rnd = conn.execute("SELECT track_id FROM rounds WHERE championship_id = ?", (cid,)).fetchone()
        ch = conn.execute("SELECT car_id FROM championships WHERE id = ?", (cid,)).fetchone()
        assert rnd["track_id"] == 180
        assert ch["car_id"] == 42
