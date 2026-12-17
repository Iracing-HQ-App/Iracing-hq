"""V1.1 Commit 4 tests: Multiclass championship builder, season/roster JSONs, and class-based standings."""
from __future__ import annotations

import json
from pathlib import Path


def test_multiclass_championship_creation_season_json_and_class_standings(api_client):
    client, env = api_client

    # Create a 3-class endurance championship (GTP + LMP2 + GT3)
    c_res = client.post(
        "/api/championships",
        json={
            "name": "IMSA Multiclass Test",
            "discipline": "Road",
            "car_id": 174,  # Porsche 963 GTP (user class)
            "is_multiclass": True,
            "opponent_car_ids": [128, 173],  # Dallara P217 LMP2, Ferrari 296 GT3
            "points_system_key": "modern_f1",
            "season_year": 2025,
            "allow_untested": True,
            "fetch_online_weather": False,
            "rounds": [
                {
                    "track_id": 192,  # Daytona Road
                    "month": 1,
                    "day": 25,
                    "practice_min": 30,
                    "quali_min": 15,
                    "quali_laps": 3,
                    "race_type": "time",
                    "race_value": 45,
                    "tod": "Afternoon — 14:00",
                }
            ],
        },
    )
    assert c_res.status_code == 200
    body = c_res.json()
    champ_id = body["championship_id"]
    roster_dir = Path(body["roster_info"]["dest_dir"])
    assert not (roster_dir / "tradingpaints.txt").exists()

    # Verify managed roster has all 3 classes
    roster_data = json.loads((roster_dir / "roster.json").read_text(encoding="utf-8"))
    drivers = roster_data["drivers"]
    assert len(drivers) == 24  # 8 AI per class * 3 classes
    assert {d["carId"] for d in drivers} == {174, 128, 173}
    assert {d["carClassId"] for d in drivers} == {1, 2, 3}

    round_id = client.get(f"/api/championships/{champ_id}").json()["rounds"][0]["id"]
    client.post(f"/api/weekend/{round_id}/skip-practice")
    lr = client.post(
        f"/api/weekend/{round_id}/launch-race",
        json={"launch_iracing_ui": False, "start_watcher": False},
    ).json()
    race_file = Path(lr["season_file"])
    r_json = json.loads(race_file.read_text(encoding="utf-8"))

    assert r_json["aiCarClassIds"] == [1, 2, 3]
    assert r_json["userCarClassId"] == 1
    assert [cs["car_id"] for cs in r_json["carSettings"]] == [174, 128, 173]
    assert r_json["max_drivers"] == 25  # 24 AI + 1 player

    # Simulate multiclass official results:
    # P1 overall (Class 1 P1), P2 overall (Class 1 P2 - Player), P3 overall (Class 2 P1), P4 overall (Class 3 P1)
    mc_results_json = {
        "name": r_json["name"],
        "events": [
            {
                "trackId": 192,
                "results": {
                    "session_results": [
                        {
                            "simsession_type": 6,
                            "simsession_type_name": "Race",
                            "ran": True,
                            "official": True,
                            "numCautionFlags": 0,
                            "numCautionLaps": 0,
                            "numLeadChanges": 2,
                            "results": [
                                {
                                    "id": 2, "cust_id": 9701, "display_name": "GTP Rival",
                                    "carNumber": "102", "car_id": 174, "car_class_id": 1,
                                    "position": 0, "finish_position_in_class": 0, "starting_position": 0,
                                    "laps_complete": 20, "best_lap_time": 95100.0, "lastLapTime": 95.5,
                                    "time": 1910.0, "interval": -1, "incidents": 1, "laps_lead": 18,
                                    "reason_out": "Running",
                                },
                                {
                                    "id": 1, "cust_id": 99999, "display_name": "Alex Morgan",
                                    "carNumber": "1", "car_id": 174, "car_class_id": 1,
                                    "position": 1, "finish_position_in_class": 1, "starting_position": 1,
                                    "laps_complete": 20, "best_lap_time": 95400.0, "lastLapTime": 95.8,
                                    "time": 1914.0, "interval": 4000.0, "incidents": 0, "laps_lead": 2,
                                    "reason_out": "Running",
                                },
                                {
                                    "id": 3, "cust_id": 9702, "display_name": "LMP2 Winner",
                                    "carNumber": "202", "car_id": 128, "car_class_id": 2,
                                    "position": 2, "finish_position_in_class": 0, "starting_position": 2,
                                    "laps_complete": 19, "best_lap_time": 100200.0, "lastLapTime": 100.5,
                                    "time": 1920.0, "interval": -1, "incidents": 2, "laps_lead": 0,
                                    "reason_out": "Running",
                                },
                                {
                                    "id": 4, "cust_id": 9703, "display_name": "GT3 Winner",
                                    "carNumber": "302", "car_id": 173, "car_class_id": 3,
                                    "position": 3, "finish_position_in_class": 0, "starting_position": 3,
                                    "laps_complete": 18, "best_lap_time": 106500.0, "lastLapTime": 107.0,
                                    "time": 1930.0, "interval": -1, "incidents": 0, "laps_lead": 0,
                                    "reason_out": "Running",
                                },
                            ],
                        }
                    ]
                },
            }
        ],
    }
    race_file.write_text(json.dumps(mc_results_json), encoding="utf-8")

    sync = client.post(f"/api/weekend/{round_id}/sync-race", json={"lap_telemetry": []}).json()
    assert sync["completed"] is True
    conf = client.post(f"/api/weekend/{round_id}/confirm-results").json()
    assert conf["confirmed"] is True

    # Verify class-based points: GTP Winner=25, Player (GTP P2)=18, LMP2 Winner=25, GT3 Winner=25!
    hub = client.get(f"/api/championships/{champ_id}").json()
    by_name = {s["driver_name"]: s for s in hub["standings"]}
    assert by_name["GTP Rival"]["points"] == 25.0
    assert by_name["Alex Morgan"]["points"] == 18.0
    assert by_name["LMP2 Winner"]["points"] == 25.0
    assert by_name["GT3 Winner"]["points"] == 25.0

    # Verify class_standings groups
    assert len(hub["class_standings"]) == 3
    my_cls = next(g for g in hub["class_standings"] if g["is_user_class"])
    assert my_cls["car_class_id"] == 1
    assert len(my_cls["standings"]) == 2
    assert my_cls["standings"][1]["driver_name"] == "Alex Morgan"
    assert my_cls["standings"][1]["class_position"] == 2
