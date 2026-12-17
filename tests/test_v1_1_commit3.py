"""V1.1 Commit 3 tests: Car image endpoint fallback and Race Weekend Competing Grid sorting/stats."""
from __future__ import annotations

import shutil
from pathlib import Path


def test_car_image_endpoint_safe_404_when_no_local_png(api_client):
    client, _env = api_client
    res = client.get("/api/catalog/car-image/25")
    assert res.status_code == 404


def test_competing_grid_pre_round1_and_post_round1_stats(api_client):
    client, env = api_client

    c_res = client.post(
        "/api/championships",
        json={
            "name": "Competing Grid Cup",
            "discipline": "Road",
            "car_id": 25,
            "points_system_key": "modern_f1",
            "season_year": 1978,
            "allow_untested": True,
            "fetch_online_weather": False,
            "rounds": [
                {
                    "track_id": 580,
                    "month": 5,
                    "day": 15,
                    "practice_min": 30,
                    "quali_min": 15,
                    "quali_laps": 3,
                    "race_type": "distance",
                    "race_value": 40,
                    "tod": "Afternoon — 14:00",
                },
                {
                    "track_id": 180,
                    "month": 6,
                    "day": 15,
                    "practice_min": 30,
                    "quali_min": 15,
                    "quali_laps": 3,
                    "race_type": "distance",
                    "race_value": 40,
                    "tod": "Afternoon — 14:00",
                },
            ],
        },
    )
    champ_id = c_res.json()["championship_id"]
    rounds = client.get(f"/api/championships/{champ_id}").json()["rounds"]
    r1_id, r2_id = rounds[0]["id"], rounds[1]["id"]

    # Before Round 1: sorted by car number, includes player + 20 AI = 21 entries
    wk_pre = client.get(f"/api/weekend/{r1_id}").json()
    assert wk_pre["has_completed_rounds"] is False
    grid_pre = wk_pre["competing_grid"]
    assert len(grid_pre) == 21
    assert any(g["is_player"] for g in grid_pre)
    nums = [int(g["car_number"]) for g in grid_pre if g["car_number"].isdigit()]
    assert nums == sorted(nums)

    # Complete Round 1 with real post-race sample
    client.post(f"/api/weekend/{r1_id}/skip-practice")
    lr = client.post(
        f"/api/weekend/{r1_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    ).json()
    shutil.copy2("samples/Muse Test (2) - High Post-Race.json", Path(lr["season_file"]))
    client.post(f"/api/weekend/{r1_id}/sync-race", json={"lap_telemetry": []})
    client.post(f"/api/weekend/{r1_id}/confirm-results")

    # On Round 2: has_completed_rounds is True and standings stats are populated
    wk_post = client.get(f"/api/weekend/{r2_id}").json()
    assert wk_post["has_completed_rounds"] is True
    grid_post = wk_post["competing_grid"]
    player_entry = next(g for g in grid_post if g["is_player"])
    assert player_entry["position"] is not None
    assert "wins" in player_entry and "podiums" in player_entry and "poles" in player_entry


def test_driver_livery_colors_extracted_for_competing_grid_and_tga(api_client):
    from pathlib import Path
    from backend.livery_colors import extract_driver_livery_colors

    # carDesign hex extraction
    c_des = extract_driver_livery_colors({"driverName": "Voss", "carDesign": "0,c8102e,ffffff,14181d"})
    assert c_des == ["#c8102e", "#ffffff", "#14181d"]

    # Custom .tga sampling against real Lotus 79 sample .tga
    sample_dir = Path("samples/Lotus 79 Expanded F1 - 111369")
    c_tga = extract_driver_livery_colors(
        {"driverName": "Stanton Bilicki", "carDesign": "0,ffffff,ffffff,ffffff", "carTgaName": "car_550120.tga"},
        roster_dir=sample_dir,
    )
    assert len(c_tga) == 3 and all(x.startswith("#") and len(x) == 7 for x in c_tga)
