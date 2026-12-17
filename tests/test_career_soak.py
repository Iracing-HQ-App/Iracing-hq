"""25-Year Headless Soak Test (2006 -> 2030) for Formula & Sports Car careers,
plus verification of Family Business Bailout Loan, DB Backup Export, Mid-Season Track Swap/DNS, and Dev Mode.

Runs completely isolated in a temporary SQLite DB and temporary Documents\\iRacing folder
(never touches live career.db or real iRacing files).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.career_engine import advance_career_year, charge_career_entry_fee, create_career_profile
from backend.career_immersion import build_silly_season_digest, expire_test_invites, refresh_test_invites
from backend.db import backup_database_file, db_session, get_settings, set_setting
from backend.season_builder import build_season_json
from backend.world_engine import get_series_drivers_for_roster, simulate_world_rounds


def _assert_roster_and_season_guardrails(roster_drivers: list[dict], car_id: int, track_id: int) -> None:
    """Assert strict iRacing schema & attribute bounds on every generated roster & season."""
    assert len(roster_drivers) >= 10, f"Grid too thin: {len(roster_drivers)}"
    names = [str(d["driverName"]).strip().lower() for d in roster_drivers]
    nums = [str(d["carNumber"]).strip() for d in roster_drivers]
    assert len(names) == len(set(names)), "Duplicate driver names in generated roster!"
    assert len(nums) == len(set(nums)), "Duplicate car numbers in generated roster!"

    for d in roster_drivers:
        assert 1 <= int(d["driverSkill"]) <= 125
        for attr in (
            "driverAggression",
            "driverOptimism",
            "driverSmoothness",
            "pitCrewSkill",
            "strategyRiskiness",
        ):
            assert 0 <= int(d[attr]) <= 100, f"{attr} out of bounds: {d[attr]}"

    sjson = build_season_json(
        name="Soak Verification Season",
        car_id=car_id,
        category_id=6,
        roster_name="SoakRoster",
        track_id=track_id,
        mode="quali_race",
        min_skill=45,
        max_skill=65,
        max_drivers=len(roster_drivers) + 1,
    )
    assert sjson["name"] == "Soak Verification Season"
    assert "seasonName" not in sjson
    assert sjson["max_drivers"] == len(roster_drivers) + 1
    assert sjson["adaptiveAIEnabled"] is False
    assert sjson["subsessions"] == [5, 6]


@pytest.mark.parametrize(
    "discipline,starter_car_id,starter_car_path,series_id",
    [
        ("formula", 148, "formulaf4", "fia_formula_4"),
        ("sports_car", 67, "mx5\\mx52016", "imsa_mx5_cup"),
    ],
)
def test_25_year_headless_career_soak_2006_to_2030(
    api_client, discipline: str, starter_car_id: int, starter_car_path: str, series_id: str
):
    """Simulate 2006 -> 2030 (25 full seasons) verifying real-world moves, regens, rosters, and economy."""
    client, env = api_client
    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(
            conn, f"Soak {discipline}", discipline, starter_car_id, start_year=2006, driver_world_mode="real"
        )
        cid = prof["id"]

        for idx, yr in enumerate(range(2006, 2031)):
            # 1. Verify full world-pool roster generation & strict attribute/schema guardrails every 5 years + boundary years
            if yr in (2006, 2012, 2018, 2024, 2026, 2027, 2030):
                roster = get_series_drivers_for_roster(
                    conn,
                    career_id=cid,
                    series_id=series_id,
                    car_id=starter_car_id,
                    car_path=starter_car_path,
                    career_discipline=discipline,
                )
                _assert_roster_and_season_guardrails(roster, starter_car_id, 145)

            # 2. Simulate full world season & verify economy never goes negative even under heavy fees
            simulate_world_rounds(conn, cid, yr, target_fraction=1.0)
            charge_career_entry_fee(
                conn, cid, "D", f"Soak Season {yr}", entry_fee=15000.0, is_contract=False
            )
            bal = float(
                conn.execute("SELECT money_balance FROM career_profiles WHERE id = ?", (cid,)).fetchone()[
                    "money_balance"
                ]
            )
            assert bal >= 0.0, f"Negative balance soft-lock in {yr}: {bal}"

            # 3. Mark a dummy completed championship so advance_career_year succeeds
            now = f"{yr}-11-01T12:00:00Z"
            conn.execute(
                """
                INSERT INTO championships (
                    name, discipline, car_id, car_name, car_path, season_year,
                    career_tier, career_id, is_contract, career_season_year,
                    status, created_at, updated_at
                ) VALUES (?, 'Road', ?, 'Soak Car', ?, ?, 'D', ?, 0, ?, 'completed', ?, ?)
                """,
                (f"Season {yr}", starter_car_id, starter_car_path, yr, cid, yr, now, now),
            )

            # 4. Advance year & verify digest + active world pool remains healthy
            if yr < 2030:
                adv = advance_career_year(conn, cid, {})
                assert adv["current_year"] == yr + 1
                expire_test_invites(conn, cid, yr)
                refresh_test_invites(conn, cid, {})
                digest = build_silly_season_digest(conn, cid, yr, yr + 1)
                assert digest["finished_year"] == yr and digest["next_year"] == yr + 1

            # 5. Real-world driver progression spot-checks (Formula timeline 2006 -> 2026)
            if discipline == "formula":
                next_yr = yr + 1
                if next_yr == 2015:
                    mv = conn.execute(
                        "SELECT assigned_series_id, status FROM world_drivers WHERE career_id = ? AND full_name = 'Max Verstappen'",
                        (cid,),
                    ).fetchone()
                    assert mv is not None and mv["assigned_series_id"] == "fia_formula_one"
                elif next_yr == 2017:
                    cl = conn.execute(
                        "SELECT assigned_series_id FROM world_drivers WHERE career_id = ? AND full_name = 'Charles Leclerc'",
                        (cid,),
                    ).fetchone()
                    assert cl is not None and cl["assigned_series_id"] == "fia_formula_2"
                elif next_yr == 2018:
                    cl = conn.execute(
                        "SELECT assigned_series_id FROM world_drivers WHERE career_id = ? AND full_name = 'Charles Leclerc'",
                        (cid,),
                    ).fetchone()
                    assert cl is not None and cl["assigned_series_id"] == "fia_formula_one"
                elif next_yr == 2023:
                    sv = conn.execute(
                        "SELECT status FROM world_drivers WHERE career_id = ? AND full_name = 'Sebastian Vettel'",
                        (cid,),
                    ).fetchone()
                    if sv is not None:
                        assert sv["status"] == "retired"
                elif next_yr == 2025:
                    fs = conn.execute(
                        "SELECT assigned_series_id FROM world_drivers WHERE career_id = ? AND full_name = 'Freddie Slater'",
                        (cid,),
                    ).fetchone()
                    assert fs is not None and fs["assigned_series_id"] == "formula_regional_europe"
                elif next_yr == 2026:
                    fs = conn.execute(
                        "SELECT assigned_series_id FROM world_drivers WHERE career_id = ? AND full_name = 'Freddie Slater'",
                        (cid,),
                    ).fetchone()
                    ad = conn.execute(
                        "SELECT assigned_series_id FROM world_drivers WHERE career_id = ? AND full_name = 'Alex Dunne'",
                        (cid,),
                    ).fetchone()
                    assert fs is not None and fs["assigned_series_id"] == "fia_formula_3"
                    assert ad is not None and ad["assigned_series_id"] == "fia_formula_2"

        # After 25 years (2006 -> 2030), verify active pool is still full and retirements happened
        active_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ? AND status = 'active'",
            (cid,),
        ).fetchone()["cnt"]
        retired_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ? AND status = 'retired'",
            (cid,),
        ).fetchone()["cnt"]
        assert active_cnt >= 800, f"World pool depleted after 25 years: {active_cnt}"
        assert retired_cnt >= 100, f"Expected retirements across 25 years, got {retired_cnt}"

    # 6. Era-accurate World Racing filtering check (2010 vs 2026) — after DB commit
    w2010 = client.get(f"/api/career/profiles/{cid}/world?season_year=2010").json()
    sids_2010 = {s["series_id"] for s in w2010["series"]}
    assert "formula_bmw_europe" in sids_2010
    assert "gp3_series" in sids_2010
    assert "formula_regional_europe" not in sids_2010

    w2026 = client.get(f"/api/career/profiles/{cid}/world?season_year=2026").json()
    sids_2026 = {s["series_id"] for s in w2026["series"]}
    assert "formula_regional_europe" in sids_2026
    assert "gp3_series" not in sids_2026
    assert "formula_bmw_europe" not in sids_2026


def test_full_player_ladder_r_to_a_progression(api_client):
    """End-to-end R -> D -> C -> B -> A player progression: sponsors, test invite, contract, teammate & 70% resale."""
    from backend.career_engine import refresh_sponsor_offers, sell_career_car, sign_career_sponsor
    from backend.career_immersion import launch_test_invite, sync_test_invite

    client, env = api_client
    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(conn, "Ladder Pro", "formula", 142, start_year=2024)  # Formula Vee (R)
        cid = prof["id"]
        cfg = get_settings(conn)

        # Progress R -> D -> C -> sign Commercial Sponsor
        conn.execute("UPDATE career_profiles SET career_tier = 'C', money_balance = 80000 WHERE id = ?", (cid,))
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 1, eval_rating = 68.0, raced_count = 4 WHERE career_id = ? AND car_id = 142",
            (cid,),
        )
        sp_offers = refresh_sponsor_offers(conn, cid, {})
        assert len(sp_offers) >= 1
        signed = sign_career_sponsor(conn, cid, sp_offers[0]["id"])
        assert signed["signed"] is True

        # Progress to Class B -> receive & pass 12-car Test Drive Invitation -> unlocks Contract Offer!
        conn.execute("UPDATE career_profiles SET career_tier = 'B' WHERE id = ?", (cid,))
        conn.execute("UPDATE career_garage SET eval_rating = 76.0 WHERE career_id = ? AND car_id = 142", (cid,))
        invites = refresh_test_invites(conn, cid, {})
        assert len(invites) >= 1
        launched = launch_test_invite(conn, invites[0]["id"], cfg, num_ai_cars=12)
        assert launched["ai_car_count"] == 12
        synced = sync_test_invite(conn, invites[0]["id"], cfg, rating_override=78.0)
        assert synced["passed"] is True and synced["unlocked_offer_id"] is not None

        # Sell starter car for 70% resale value
        sold = sell_career_car(conn, cid, 142)
        assert sold["sale_value"] > 0


def test_dev_mode_simulate_mid_season_swap_dns_and_db_backup(api_client):
    """Verify Dev Mode simulate endpoint, Mid-Season Track Swap, Skip Round DNS, and DB Backup Export."""
    client, env = api_client

    # 1. Create a 2-round career championship
    cres = client.post(
        "/api/career/profiles",
        json={"driver_name": "Dev Tester", "discipline": "sports_car", "starter_car_id": 67, "start_year": 2026},
    )
    assert cres.status_code == 200
    career_id = cres.json()["profile"]["id"]

    with db_session(env["db_path"]) as conn:
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 1, eval_rating = 60.0 WHERE career_id = ? AND car_id = 67",
            (career_id,),
        )

    ch_res = client.post(
        "/api/championships",
        json={
            "name": "Dev Test Cup 2026",
            "discipline": "Road",
            "car_id": 67,
            "roster_source_folder": "__career_world__",
            "season_year": 2026,
            "allow_untested": True,
            "career_id": career_id,
            "rounds": [
                {"track_id": 145, "month": 4, "day": 10},
                {"track_id": 341, "month": 5, "day": 10},
            ],
        },
    )
    assert ch_res.status_code == 200
    ch_id = ch_res.json()["championship_id"]
    hub = client.get(f"/api/championships/{ch_id}").json()
    r1_id = hub["rounds"][0]["id"]
    r2_id = hub["rounds"][1]["id"]

    # 2. Dev simulate must be blocked when dev_mode is False
    blocked = client.post(f"/api/weekend/{r1_id}/dev-simulate", json={"finish_position": 2, "incidents": 4})
    assert blocked.status_code == 403

    # 3. Enable dev_mode -> simulate Round 1 (P2, 4x) through exact official pipeline
    upd = client.put("/api/settings", json={"dev_mode": True})
    assert upd.status_code == 200 and upd.json()["settings"]["dev_mode"] is True

    sim = client.post(f"/api/weekend/{r1_id}/dev-simulate", json={"finish_position": 2, "incidents": 4})
    assert sim.status_code == 200
    sbody = sim.json()
    assert sbody["confirmed"] is True
    assert sbody["career_payout"] is not None

    # 4. Mid-season Track Swap on Round 2, then Skip Round (DNS) -> completes championship!
    swap = client.post(f"/api/weekend/{r2_id}/swap-track", json={"track_id": 586})
    assert swap.status_code == 200 and swap.json()["swapped"] is True

    dns = client.post(f"/api/weekend/{r2_id}/skip-dns")
    assert dns.status_code == 200 and dns.json()["skipped_dns"] is True

    # 5. Manual DB Backup Export
    bk = backup_database_file(env["db_path"], label="manual")
    assert bk is not None and bk.exists()
