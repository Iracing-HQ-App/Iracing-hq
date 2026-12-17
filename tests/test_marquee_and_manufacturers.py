"""Tests for Manufacturer-Accurate Real-World AI Car Matching and Standalone Marquee Events API."""
from __future__ import annotations

import json
from pathlib import Path

from backend.manufacturer_matching import extract_driver_manufacturer, match_manufacturer_car_id


def test_manufacturer_accurate_real_world_car_matching():
    # Gianmaria Bruni: Ferrari in 2012-2014, Porsche 963 in 2024
    assert extract_driver_manufacturer("Gianmaria Bruni", 2024) == "porsche"
    cid_2024, m_2024 = match_manufacturer_car_id("Gianmaria Bruni", 2024, "hypercar", fallback_car_id=174)
    assert m_2024 == "porsche"
    assert cid_2024 == 174  # Porsche 963 GTP

    assert extract_driver_manufacturer("Gianmaria Bruni", 2013) == "ferrari"
    cid_gt3, m_gt3 = match_manufacturer_car_id("Gianmaria Bruni", 2013, "gt3", fallback_car_id=169)
    assert m_gt3 == "ferrari"
    assert cid_gt3 == 173  # Ferrari 296 GT3

    # Tom Kristensen: Audi R18 in 2013
    assert extract_driver_manufacturer("Tom Kristensen", 2013) == "audi"
    cid_audi, _ = match_manufacturer_car_id("Tom Kristensen", 2013, "lmp1", fallback_car_id=100)
    assert cid_audi == 98  # Audi R18

    # Unknown driver cleanly falls back to class-appropriate car
    cid_fb, m_fb = match_manufacturer_car_id("Unknown Club Driver", 2024, "gt3", fallback_car_id=169)
    assert m_fb is None
    assert cid_fb == 169


def test_marquee_events_list_preview_start_and_isolation(api_client):
    client, env = api_client

    # 1. List all 7 Marquee Events
    res = client.get("/api/marquee/events")
    assert res.status_code == 200
    body = res.json()
    keys = {e["key"] for e in body["events"]}
    assert keys == {
        "le_mans_24h",
        "indy_500",
        "daytona_24h",
        "spa_24h",
        "bathurst_1000",
        "nurburgring_24h",
        "goodwood_revival",
    }
    # Verify Indy 500 has 100/250/500 mi options and Le Mans has 1h/2h/3h/6h/24h options
    by_key = {e["key"]: e for e in body["events"]}
    assert [o["value"] for o in by_key["indy_500"]["race_length_options"]] == [100.0, 250.0, 500.0]
    assert 1440.0 in [o["value"] for o in by_key["le_mans_24h"]["race_length_options"]]

    # 2. Preview Le Mans 2024
    prev = client.get("/api/marquee/events/le_mans_24h/preview?year=2024&class_key=hypercar")
    assert prev.status_code == 200
    pbody = prev.json()
    assert pbody["year"] == 2024
    assert len(pbody["classes"]) == 3  # Hypercar, LMP2, LMGT3
    assert len(pbody["schedule_preview"]) >= 4
    assert len(pbody["grid_preview"]) > 0
    assert pbody["distinct_cars"] >= 2

    # 3. Start standalone Le Mans 2024 (2 hours)
    start_res = client.post(
        "/api/marquee/events/le_mans_24h/start",
        json={"year": 2024, "class_key": "hypercar", "car_id": 174, "race_value": 120.0},
    )
    assert start_res.status_code == 200, start_res.json()
    sb = start_res.json()
    assert sb["championship_id"] is not None
    assert sb["round_id"] is not None
    assert sb["is_multiclass"] is True
    assert 2 <= sb["distinct_cars"] <= 7

    # Verify roster.json written with valid carClassIds
    roster_path = Path(env["docs_dir"]) / "airosters" / sb["roster_name"] / "roster.json"
    assert roster_path.exists()
    drivers = json.loads(roster_path.read_text(encoding="utf-8"))["drivers"]
    assert len(drivers) == sb["grid_count"]
    assert all(int(d["carClassId"]) >= 1 for d in drivers)

    # 4. Verify standalone Marquee Event is NOT mixed into Custom Championships list
    custom_list = client.get("/api/championships").json()["championships"]
    assert not any(c["id"] == sb["championship_id"] for c in custom_list)

    # 5. Verify it DOES appear in Marquee Events active_events for resuming across sittings
    marquee_after = client.get("/api/marquee/events").json()
    assert any(e["championship_id"] == sb["championship_id"] for e in marquee_after["active_events"])

    # 6. Verify Goodwood Revival returns a 100% real-world All-Star Invitational grid (0 placeholders!)
    from backend.world_engine import REAL_DRIVERS_CATALOG

    real_names = {str(d["full_name"]) for d in REAL_DRIVERS_CATALOG}
    gw_prev = client.get("/api/marquee/events/goodwood_revival/preview?year=2024&class_key=historic_f1_60s")
    assert gw_prev.status_code == 200
    gw_entries = gw_prev.json()["grid_preview"]
    assert len(gw_entries) >= 16
    assert all(e["driver_name"] in real_names for e in gw_entries)
    assert not any("Pro #" in e["driver_name"] for e in gw_entries)

    gw_start = client.post(
        "/api/marquee/events/goodwood_revival/start",
        json={"year": 1967, "class_key": "historic_f1_60s", "car_id": 42, "race_value": 30.0},
    )
    assert gw_start.status_code == 200, gw_start.json()
    gw_sb = gw_start.json()
    gw_roster_path = Path(env["docs_dir"]) / "airosters" / gw_sb["roster_name"] / "roster.json"
    gw_drivers = json.loads(gw_roster_path.read_text(encoding="utf-8"))["drivers"]
    assert len(gw_drivers) == 22
    assert all(d["driverName"] in real_names for d in gw_drivers)

    # 7. Verify live Driver Command Center endpoint returns next_up, active_programs, recent_results & lifetime_stats
    cc = client.get("/api/championships/command-center")
    assert cc.status_code == 200
    ccb = cc.json()
    assert ccb["next_up"] is not None
    assert len(ccb["active_programs"]) >= 2
    assert "recent_results" in ccb
    assert "lifetime_stats" in ccb


