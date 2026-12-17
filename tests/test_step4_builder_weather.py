"""Step 4 tests: Championship Builder, Points Systems, Floor Laps, and Historical Weather Engine."""
from __future__ import annotations

import json
from pathlib import Path

from backend.points import calculate_race_laps, get_points_table, score_position
from backend.weather_engine import fetch_historical_weather, wmo_to_event_type


def test_points_systems_and_bonuses():
    f1 = get_points_table("modern_f1")
    assert f1[:5] == [25, 18, 15, 12, 10]
    assert score_position(1, f1, is_fastest_lap=True, is_pole=True, fastest_lap_bonus=True, pole_bonus=True) == 27.0
    assert score_position(11, f1) == 0.0

    assert get_points_table("classic_f1_2003") == [10, 8, 6, 5, 4, 3, 2, 1]
    assert get_points_table("classic_f1_1991") == [10, 6, 4, 3, 2, 1]
    assert get_points_table("classic_f1_1961") == [9, 6, 4, 3, 2, 1]
    assert get_points_table("indycar")[0] == 50
    assert len(get_points_table("top20_club")) == 20
    assert get_points_table("custom", [30, 20, 10]) == [30.0, 20.0, 10.0]


def test_lap_calculation_rounds_down_never_exceeding_target():
    # Brands Hatch GP = 2.43 mi: 80 / 2.43 = 32.92 -> MUST round DOWN to 32
    assert calculate_race_laps(80, 2.43) == 32
    assert 32 * 2.43 <= 80.0
    # Never less than 1 lap
    assert calculate_race_laps(1.0, 4.35) == 1


def test_weather_engine_guardrails_dry_cars_and_no_heavy_rain():
    # Heavy thunderstorm WMO 95 with 15mm rain -> capped at 7 (NEVER 8!) for rain-enabled car
    assert wmo_to_event_type(95, 15.0, 100.0, is_rain_enabled=True) == 7
    # Same heavy rain forced dry (0..3) for non-rain-enabled car
    assert wmo_to_event_type(95, 15.0, 100.0, is_rain_enabled=False) in {0, 1, 2, 3}

    # Historical date 1978-05-15 offline seeded check
    w_dry, summary_dry = fetch_historical_weather(
        latitude=51.3569,
        longitude=0.2630,
        round_date="1978-05-15",
        tod_label="Afternoon — 14:00",
        is_rain_enabled=False,
        allow_network=False,
    )
    assert w_dry["type"] == 3
    assert w_dry["simulated_start_time"] == "1978-05-15T14:00:00"
    assert w_dry["keyframes"] == w_dry["weather_timeline"]["keyframes"]
    assert all(kf["event_type"] in {0, 1, 2, 3} for kf in w_dry["keyframes"])
    assert "Dry" in summary_dry

    # Rain-enabled car must also never receive event_type 8
    w_wet, _ = fetch_historical_weather(
        latitude=50.4372,
        longitude=5.9714,
        round_date="2006-05-15",
        tod_label="Afternoon — 14:00",
        is_rain_enabled=True,
        allow_network=False,
    )
    assert all(kf["event_type"] != 8 for kf in w_wet["keyframes"])


def test_create_championship_with_historical_year_and_cached_weather(api_client):
    client, env = api_client
    payload = {
        "name": "Historic 1978 Tour",
        "discipline": "Road",
        "car_id": 25,  # Lotus 79 (non-rain-enabled, untested in sample skilldata.ini)
        "points_system_key": "classic_f1_1961",
        "fastest_lap_bonus": True,
        "pole_bonus": False,
        "season_year": 1978,
        "allow_untested": True,
        "fetch_online_weather": False,
        "rounds": [
            {
                "track_id": 145,  # Brands Hatch GP (2.43 mi)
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
                "track_id": 580,  # Adelaide Street Circuit
                "month": 11,
                "day": 8,
                "practice_min": 30,
                "quali_min": 15,
                "quali_laps": 3,
                "race_type": "time",
                "race_value": 30,
                "tod": "Afternoon — 14:00",
            },
        ],
    }
    res = client.post("/api/championships", json=payload)
    assert res.status_code == 200
    body = res.json()
    champ_id = body["championship_id"]
    assert body["untested_car"] is True
    assert body["roster_info"]["tradingpaints_txt_omitted"] is True

    # Verify detail & cached weather
    det = client.get(f"/api/championships/{champ_id}").json()
    assert det["championship"]["season_year"] == 1978
    assert len(det["rounds"]) == 2
    r1 = det["rounds"][0]
    assert r1["race_laps_calc"] == 32  # floor(80 / 2.43)
    assert r1["weather"]["simulated_start_time"] == "1978-05-15T14:00:00"
    assert all(kf["event_type"] in {0, 1, 2, 3} for kf in r1["weather"]["keyframes"])

    # Verify front-page summary
    listing = client.get("/api/championships").json()["championships"]
    assert len(listing) == 1
    assert listing[0]["name"] == "Historic 1978 Tour"
    assert listing[0]["next_round_track"] == "Brands Hatch GP"
