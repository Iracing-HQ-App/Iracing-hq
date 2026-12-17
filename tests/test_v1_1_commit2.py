"""V1.1 Commit 2 tests: Testing screen weather presets, rain guardrails, and time of day."""
from __future__ import annotations

import json
from pathlib import Path


def test_testing_weather_presets_and_dry_car_guardrail(api_client):
    client, _env = api_client

    # 1. Rain-enabled car (Ferrari 296 GT3, car_id=173) requesting Light Rain [6] + Morning
    res_wet = client.post(
        "/api/testing/start",
        json={
            "car_id": 173,
            "track_id": 145,
            "weather_event_type": 6,
            "time_of_day": "morning",
        },
    )
    assert res_wet.status_code == 200
    w_json = json.loads(Path(res_wet.json()["season_file"]).read_text(encoding="utf-8"))
    assert w_json["weather"]["simulated_start_time"].endswith("T09:00:00")
    assert w_json["events"][0]["weather"]["simulated_start_time"].endswith("T09:00:00")
    assert all(kf["event_type"] == 6 for kf in w_json["weather"]["keyframes"])
    assert (
        w_json["weather"]["keyframes"]
        == w_json["weather"]["weather_timeline"]["keyframes"]
        == w_json["events"][0]["weather"]["keyframes"]
        == w_json["events"][0]["weather"]["weather_timeline"]["keyframes"]
    )

    # 2. Dry-only car (Lotus 79, car_id=25) requesting Rain [7] -> MUST be forced dry (3 Overcast)
    res_dry = client.post(
        "/api/testing/start",
        json={
            "car_id": 25,
            "track_id": 180,
            "weather_event_type": 7,
            "time_of_day": "late_afternoon",
        },
    )
    assert res_dry.status_code == 200
    d_json = json.loads(Path(res_dry.json()["season_file"]).read_text(encoding="utf-8"))
    assert d_json["weather"]["simulated_start_time"].endswith("T17:00:00")
    assert all(kf["event_type"] == 3 for kf in d_json["weather"]["keyframes"])
