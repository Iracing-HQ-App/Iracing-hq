"""Tests for organically staggered junior/club calendars and Crown Jewel Guest Drive Invitationals."""
from __future__ import annotations

import json
from pathlib import Path

from backend.crown_jewels import CROWN_JEWEL_BY_KEY, CROWN_JEWEL_EVENTS
from backend.db import db_session


def test_junior_club_calendars_are_organically_staggered():
    sc = json.loads(Path("backend/data/series_catalog.json").read_text(encoding="utf-8"))
    by_id = {s["series_id"]: s for s in sc}
    club_ids = [
        "caterham_academy_uk",
        "caterham_420r_cup",
        "british_formula_ford",
        "scca_formula_vee",
        "skip_barber_national",
        "imsa_mx5_cup",
        "toyota_gr_cup_na",
        "renault_clio_cup_europe",
        "fia_formula_4",
    ]
    first_dates = {
        (by_id[sid]["rounds"][0]["month"], by_id[sid]["rounds"][0]["day"])
        for sid in club_ids
    }
    # Must no longer all start on the exact same placeholder date (3, 10)
    assert len(first_dates) >= 5
    assert (3, 10) not in first_dates


def test_crown_jewel_catalog_includes_goodwood_and_indy_oval():
    keys = {e["key"] for e in CROWN_JEWEL_EVENTS}
    assert {
        "le_mans_24h",
        "indy_500",
        "daytona_24h",
        "spa_24h",
        "bathurst_1000",
        "nurburgring_24h",
        "goodwood_revival",
    }.issubset(keys)
    assert CROWN_JEWEL_BY_KEY["indy_500"]["track_id"] == 453
    assert CROWN_JEWEL_BY_KEY["goodwood_revival"]["track_id"] == 532
    assert CROWN_JEWEL_BY_KEY["goodwood_revival"]["month"] == 9


def test_crown_jewel_invite_accept_and_clean_lifecycle(api_client):
    client, _ = api_client
    dealer = client.get("/api/career/dealership?starter_only=true&ownership=all").json()
    starter_car_id = int(dealer["cars"][0]["car_id"])

    res = client.post(
        "/api/career/profiles",
        json={
            "driver_name": "Pro Driver",
            "discipline": "formula",
            "starter_car_id": starter_car_id,
            "start_year": 2024,
            "driver_world_mode": "fictional",
        },
    )
    assert res.status_code == 200, res.json()
    career_id = int(res.json()["profile"]["id"])

    # Promote driver to Class A with strong AI pace, set current_date to early March, and mark catalog cars owned in iRacing
    with db_session() as conn:
        conn.execute(
            'UPDATE career_profiles SET career_tier = \'A\', "current_date" = \'2024-03-01\', money_balance = 50000 WHERE id = ?',
            (career_id,),
        )
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 1, eval_rating = 82.0, raced_count = 5 WHERE career_id = ? AND car_id = ?",
            (career_id, starter_car_id),
        )
        conn.execute("UPDATE cars SET owned_override = 1 WHERE is_ai_enabled = 1 AND hidden = 0")

    # Loading hub should automatically generate Crown Jewel Guest Drive invites
    hub = client.get(f"/api/career/profiles/{career_id}").json()
    cj_offers = [o for o in hub["offers"] if o["offer_type"] == "crown_jewel" and o["status"] == "pending"]
    assert len(cj_offers) >= 1
    cj = cj_offers[0]
    loaned_car_id = int(cj["car_id"])
    balance_before = float(hub["profile"]["money_balance"])
    garage_before = {int(g["car_id"]) for g in hub["garage"]}

    # Accept the Crown Jewel Guest Drive
    acc = client.post(
        f"/api/career/profiles/{career_id}/offers/{cj['id']}/accept",
        json={},
    )
    assert acc.status_code == 200, acc.json()
    acc_data = acc.json()
    assert acc_data["championship_id"] is not None
    assert acc_data["round_id"] is not None
    assert acc_data["test_invite_id"] is not None
    assert acc_data["test_date"] < acc_data["event_date"]

    # Verify $0 entry fee, loaned car NOT added to personal garage, and full-season slot NOT consumed
    hub_after = client.get(f"/api/career/profiles/{career_id}").json()
    assert float(hub_after["profile"]["money_balance"]) == balance_before
    garage_after = {int(g["car_id"]) for g in hub_after["garage"]}
    if loaned_car_id not in garage_before:
        assert loaned_car_id not in garage_after
    assert hub_after["year_championships_count"] == 0

    # Verify the Marquee Race Weekend appears on the Monthly Career Calendar as a crown_jewel_race pill
    ev_y, ev_m, _ = [int(x) for x in acc_data["event_date"].split("-")]
    cal = client.get(
        f"/api/career/profiles/{career_id}/calendar?year={ev_y}&month={ev_m}&availability=my_schedule"
    ).json()
    cj_pills = [e for e in cal["events"] if e["kind"] == "crown_jewel_race"]
    assert len(cj_pills) == 1
    assert cj_pills[0]["round_id"] == acc_data["round_id"]
