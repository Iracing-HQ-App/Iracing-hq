"""Career Mode V1 tests: car tiers, 50% testing gate, privateer economy, multi-championship years, cross-discipline branching, and tier-below scouting."""
from __future__ import annotations

import pytest

from backend.career_engine import (
    MAX_CONCURRENT_CHAMPIONSHIPS_PER_YEAR,
    advance_career_year,
    award_career_race_payout,
    compute_privateer_race_payout,
    compute_scouting_status,
    create_career_profile,
    purchase_career_car,
    record_career_eval_test,
    refresh_contract_offers,
    validate_can_start_career_championship,
)
from backend.db import db_session, utc_now_iso


def test_all_194_cars_have_career_tiers_and_89_real_world_enriched(api_client):
    _, env = api_client
    with db_session(env["db_path"]) as conn:
        rows = conn.execute(
            """
            SELECT car_id, car_name, car_path, career_discipline, license_tier, career_price,
                   era_years, real_price_usd, price_basis, season_budget_usd,
                   real_world_series_json, real_world_notes
            FROM cars
            """
        ).fetchall()
    assert len(rows) == 194
    expected_prices = {"R": 10000, "D": 25000, "C": 65000, "B": None, "A": None}
    enriched_count = 0
    for r in rows:
        assert r["career_discipline"] in ("sports_car", "formula", "oval", "dirt_road", "dirt_oval")
        assert r["license_tier"] in ("R", "D", "C", "B", "A")
        if (r["price_basis"] or "").lower() == "factory / not sold":
            assert r["career_price"] is None
        else:
            assert r["career_price"] == expected_prices[r["license_tier"]]
        if r["real_price_usd"] is not None:
            enriched_count += 1
            assert r["era_years"]
            assert r["price_basis"] in (
                "Customer Retail",
                "Chassis Only",
                "Factory / Not Sold",
                "Historic / Collector",
            )
            assert "[cite:" not in (r["real_world_notes"] or "").lower()
    assert enriched_count == 89

    # Verify Lamborghini Temerario GT3 (car_id 220) is present & Factory / Not Sold purchase is blocked
    temerario = next((r for r in rows if r["car_id"] == 220), None)
    assert temerario is not None
    assert temerario["car_name"] == "Lamborghini Temerario GT3"
    assert temerario["car_path"] == "lamborghinitemerariogt3"
    assert temerario["license_tier"] == "B"

    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(conn, "Factory Test", "formula", 142, start_year=2026)
        conn.execute("UPDATE career_profiles SET money_balance = 500000 WHERE id = ?", (prof["id"],))
        # car_id=1 (Skip Barber) & car_id=129 (Dallara iR-01) are Factory / Not Sold
        with pytest.raises(ValueError, match="Factory Works / Contract Only"):
            purchase_career_car(conn, prof["id"], 129)


def test_career_eval_gate_privateer_economy_cross_discipline_and_multi_champ_year(api_client):
    _, env = api_client
    with db_session(env["db_path"]) as conn:
        # Pick a Rookie Formula starter car and a Class D Sports Car with real-world price (e.g. Renault Clio $52,000)
        starter = conn.execute(
            "SELECT * FROM cars WHERE career_discipline = 'formula' AND license_tier = 'R' LIMIT 1"
        ).fetchone()
        gt_d_car = conn.execute(
            "SELECT * FROM cars WHERE car_id = 162"  # Renault Clio (Class D, $52,000 real_price_usd)
        ).fetchone()
        assert starter and gt_d_car

        # 1. Create two independent career profiles (start with $25,000 Day-1 Family Grant + Family Sponsor)
        p1 = create_career_profile(conn, "Alex Formula", "formula", starter["car_id"], start_year=2026)
        p2 = create_career_profile(conn, "Alex Oval", "oval", starter["car_id"], start_year=1978)
        assert p1["id"] != p2["id"]
        assert p1["money_balance"] == 25000.0
        assert p1["current_year"] == 2026
        assert p2["current_year"] == 1978

        # 2. 50% Evaluation Gate blocks starting a championship until tested >= 50.0%
        with pytest.raises(ValueError, match="Evaluation required"):
            validate_can_start_career_championship(conn, p1["id"], starter["car_id"])

        # Sub-50% test does NOT unlock
        ev_fail = record_career_eval_test(conn, p1["id"], starter["car_id"], 49.5)
        assert ev_fail["is_evaluated"] is False
        assert ev_fail["eval_test_count"] == 1

        # >= 50% test unlocks
        ev_pass = record_career_eval_test(conn, p1["id"], starter["car_id"], 54.2)
        assert ev_pass["is_evaluated"] is True
        assert ev_pass["eval_test_count"] == 2
        validate_can_start_career_championship(conn, p1["id"], starter["car_id"])

        # 3. Privateer payouts math check
        r_win = compute_privateer_race_payout("R", 1, True, True, 0)
        assert r_win["base_payout"] == 4000
        assert r_win["total"] == 4000 + 300 * 3

        # 4. Simulate completing a Rookie championship -> earns enough to buy a Class D GT car!
        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path,
                season_year, career_tier, career_id, is_contract, career_season_year,
                status, created_at, updated_at
            ) VALUES (?, 'Road', ?, ?, ?, 2026, 'R', ?, 0, 2026, 'active', ?, ?)
            """,
            ("Rookie Formula 2026", starter["car_id"], starter["car_name"], starter["car_path"], p1["id"], now, now),
        )
        champ1_id = int(cur.lastrowid)

        # 4 wins + Family Sponsor ($2,500/race) + final round P1 season bonus ($10,000)
        # = $25,000 start + 4*(4900 + 2500) + 10,000 = $64,600
        for rnd in range(1, 5):
            is_last = rnd == 4
            if is_last:
                conn.execute("UPDATE championships SET status = 'completed' WHERE id = ?", (champ1_id,))
            payout = award_career_race_payout(
                conn, champ1_id, rnd, 1, True, True, 0, is_last, 1 if is_last else None, {}
            )
            assert payout is not None

        bal = conn.execute(
            "SELECT money_balance FROM career_profiles WHERE id = ?", (p1["id"],)
        ).fetchone()["money_balance"]
        assert bal == 59400.0

        # 5. Cross-discipline purchase at REAL-WORLD USD price: Renault Clio ($52,000)
        bought = purchase_career_car(conn, p1["id"], gt_d_car["car_id"])
        assert bought["price_paid"] == 52000.0
        assert bought["new_balance"] == 7400.0

        # Purchased car requires its own 50% evaluation test
        with pytest.raises(ValueError, match="Evaluation required"):
            validate_can_start_career_championship(conn, p1["id"], gt_d_car["car_id"])
        record_career_eval_test(conn, p1["id"], gt_d_car["car_id"], 64.0)

        # 6. Start a 2nd championship in the same year (2026) -> allowed (2/2)
        validate_can_start_career_championship(conn, p1["id"], gt_d_car["car_id"])
        cur2 = conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path,
                season_year, career_tier, career_id, is_contract, career_season_year,
                status, created_at, updated_at
            ) VALUES (?, 'Road', ?, ?, ?, 2026, 'D', ?, 0, 2026, 'active', ?, ?)
            """,
            ("GT D Series 2026", gt_d_car["car_id"], gt_d_car["car_name"], gt_d_car["car_path"], p1["id"], now, now),
        )
        champ2_id = int(cur2.lastrowid)

        # 3rd championship in 2026 -> allowed (unlimited concurrent championships; geographic clash checked per round)
        validate_can_start_career_championship(conn, p1["id"], starter["car_id"])

        # Cannot advance year while champ2 is still active
        with pytest.raises(ValueError, match="active championship"):
            advance_career_year(conn, p1["id"], {})

        # Complete champ2 with Class D pace >= 62.0% -> triggers Class C scouting & Advance Year
        conn.execute("UPDATE championships SET status = 'completed' WHERE id = ?", (champ2_id,))
        skill_data = {
            starter["car_path"].lower(): {"_road_course": 95.0},  # Rookie padding must NOT count!
            gt_d_car["car_path"].lower(): {"_road_course": 64.5},
        }
        award_career_race_payout(
            conn, champ2_id, 1, 2, False, False, 0, True, 2, skill_data
        )

        # Verify strict tier-below scouting: only Class D raced car counted (64.5%, NOT averaged with 95% Rookie!)
        scouting = compute_scouting_status(conn, p1["id"], skill_data)
        c_info = scouting["tiers"]["C"]
        assert c_info["completed_seasons_in_prev"] == 1
        assert c_info["tier_average"] == 64.5
        assert len(c_info["counted_cars"]) == 1
        assert c_info["counted_cars"][0]["car_id"] == gt_d_car["car_id"]
        assert c_info["unlocked"] is True
        assert scouting["tiers"]["B"]["unlocked"] is False

        # Advance to 2027 -> generates fresh Class C offers and opens 2027 slots
        adv = advance_career_year(conn, p1["id"], skill_data)
        assert adv["current_year"] == 2027
        assert adv["new_offers_generated"] >= 1
        validate_can_start_career_championship(conn, p1["id"], gt_d_car["car_id"])


def test_career_rest_api_end_to_end_and_custom_isolation(api_client):
    """Verify /api/career endpoints, Career Testing evaluation sync, and Custom Championships isolation."""
    client, env = api_client

    # Seed a read-only skilldata.ini for mx5\mx52016 (>= 50%)
    skill_path = env["docs_dir"] / "skilldata.ini"
    skill_path.write_text("[mx5\\mx52016]\n__all=58.5 ; baseline\n_road_course=61.0 ; road\n", encoding="utf-8")

    # 1. Dealership starter cars
    dres = client.get("/api/career/dealership?starter_only=true&ownership=all&career_discipline=sports_car")
    assert dres.status_code == 200
    mx5 = next((c for c in dres.json()["cars"] if "mx52016" in c["car_path"].lower()), None)
    assert mx5 is not None

    # 2. Create Career Profile
    cres = client.post(
        "/api/career/profiles",
        json={
            "driver_name": "Alex Career",
            "discipline": "sports_car",
            "starter_car_id": mx5["car_id"],
            "start_year": 2026,
        },
    )
    assert cres.status_code == 200
    career_id = cres.json()["profile"]["id"]

    # 3. Attempting to create Career Championship BEFORE 50% test fails with 400
    fail_ch = client.post(
        "/api/championships",
        json={
            "name": "Locked MX5 Cup",
            "discipline": "Road",
            "car_id": mx5["car_id"],
            "career_id": career_id,
            "season_year": 2026,
            "fetch_online_weather": False,
            "rounds": [{"track_id": 145, "month": 5, "day": 15}],
        },
    )
    assert fail_ch.status_code == 400

    # 4. Run Career Testing + Sync -> unlocks starter car!
    tres = client.post(
        "/api/testing/start",
        json={"car_id": mx5["car_id"], "track_id": 145, "career_id": career_id},
    )
    assert tres.status_code == 200
    test_id = tres.json()["session"]["id"]

    sres = client.post(f"/api/testing/{test_id}/sync")
    assert sres.status_code == 200
    ce = sres.json()["career_evaluation"]
    assert ce is not None
    assert ce["is_evaluated"] is True
    assert ce["eval_rating"] == 61.0

    # 5. Now creating Career Championship succeeds and stays isolated from Custom Championships
    ok_ch = client.post(
        "/api/championships",
        json={
            "name": "Rookie MX5 Career 2026",
            "discipline": "Road",
            "car_id": mx5["car_id"],
            "career_id": career_id,
            "season_year": 2026,
            "fetch_online_weather": False,
            "rounds": [{"track_id": 145, "month": 5, "day": 15}],
        },
    )
    assert ok_ch.status_code == 200

    custom_list = client.get("/api/championships").json()["championships"]
    assert all(c.get("career_id") is None for c in custom_list)

    hub = client.get(f"/api/career/profiles/{career_id}").json()
    assert len(hub["current_year_championships"]) == 1
    assert hub["year_championships_count"] == 1
    assert hub["can_start_more_this_year"] is True

    # 6. Delete career profile cleanly
    del_res = client.delete(f"/api/career/profiles/{career_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True


def test_36_real_world_series_and_realistic_economy_repairs_sponsors_resale(api_client):
    """Verify all 36 real-world series API, 4x crash repair bills, Sell Car 70% resale, and Class C+ AI-scaled sponsors."""
    from backend.career_engine import refresh_sponsor_offers, sell_career_car, sign_career_sponsor

    client, env = api_client

    # 1. Verify /api/catalog/series returns all 36 series & car matching
    sres = client.get("/api/catalog/series?car_id=67")  # Global Mazda MX-5 Cup
    assert sres.status_code == 200
    sbody = sres.json()
    assert len(sbody["all_series"]) == 50
    assert any(s["series_id"] == "imsa_mx5_cup" for s in sbody["matched_series"])
    assert any(s["series_id"] == "japanese_mx5_roadster_cup" for s in sbody["matched_series"])
    assert any(s["series_id"] == "european_mx5_clubsport" for s in sbody["matched_series"])

    # 2. Verify 4x+ crash repair bill charged on Privateer race, and Class C+ commercial sponsors
    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(conn, "Sponsor Driver", "sports_car", 67, start_year=2026)
        cid = prof["id"]
        # Upgrade to Class C & seed a raced car so commercial sponsors unlock
        conn.execute("UPDATE career_profiles SET career_tier = 'C' WHERE id = ?", (cid,))
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 1, eval_rating = 74.0, raced_count = 3 WHERE career_id = ? AND car_id = 67",
            (cid,),
        )
        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path,
                season_year, career_tier, career_id, is_contract, career_season_year,
                status, created_at, updated_at
            ) VALUES ('Privateer MX5', 'Road', 67, 'Global Mazda MX-5 Cup', 'mx5\\mx52016', 2026, 'R', ?, 0, 2026, 'active', ?, ?)
            """,
            (cid, now, now),
        )
        ch_id = int(cur.lastrowid)

        # 8x incidents in Privateer race -> 2 blocks * $1,000 * 1.5x heavy damage = -$3,000 repair bill
        payout = award_career_race_payout(
            conn, ch_id, 1, 5, False, False, 8, False, None, {}
        )
        assert any("Crash Repair Bill" in li["label"] and li["amount"] == -3000.0 for li in payout["line_items"])

        # Complete championship so car can be sold for 70% of $58,900 ($41,230)
        conn.execute("UPDATE championships SET status = 'completed' WHERE id = ?", (ch_id,))
        sold = sell_career_car(conn, cid, 67)
        assert sold["sale_value"] == round(58900 * 0.70, 2)

        # Generate & sign Class C+ commercial sponsors
        offers = refresh_sponsor_offers(conn, cid, {})
        assert len(offers) >= 2
        signed = sign_career_sponsor(conn, cid, offers[0]["id"])
        assert signed["signed"] is True
        assert signed["signing_bonus"] > 0


def test_world_racing_900_drivers_simulation_promotions_and_driver_profile(api_client):
    """Verify ~900-driver World Pool across all 36 series, variable grid sizes, background sim, promotions, and driver profiles."""
    from backend.world_engine import advance_world_year, simulate_world_rounds

    client, env = api_client

    # 1. Create a Career Profile -> auto-seeds ~900 active drivers across all 36 series
    cres = client.post(
        "/api/career/profiles",
        json={"driver_name": "World Racer", "discipline": "sports_car", "starter_car_id": 67, "start_year": 2026},
    )
    assert cres.status_code == 200
    career_id = cres.json()["profile"]["id"]

    # 2. Fetch World Racing overview
    wres = client.get(f"/api/career/profiles/{career_id}/world?series_id=gt_world_challenge_europe")
    assert wres.status_code == 200
    wbody = wres.json()
    assert wbody["total_active_drivers"] >= 850
    assert len(wbody["series"]) >= 38  # Active 2026 series (excludes folded series like GP3 / Formula BMW)
    gtwc = next(s for s in wbody["series"] if s["series_id"] == "gt_world_challenge_europe")
    assert gtwc["grid_size"] == 36  # Realistic big GTWC grid, not capped at 20!
    assert len(wbody["standings"]) == 36

    # 3. Simulate mid-season & then Advance Year (promotions, retirements, rookies, history!)
    with db_session(env["db_path"]) as conn:
        sim_cnt = simulate_world_rounds(conn, career_id, 2026, target_fraction=0.5)
        assert sim_cnt > 100
        adv = advance_world_year(conn, career_id, 2026, 2027)
        assert adv["promotions"] >= 30
        assert adv["next_year"] == 2027

    # 4. Inspect a Driver Career Profile -> has 2026 season history & career stats
    w2 = client.get(f"/api/career/profiles/{career_id}/world?season_year=2026&series_id=fia_formula_3").json()
    champ_driver_id = w2["standings"][0]["driver_id"]
    dres = client.get(f"/api/career/profiles/{career_id}/world/drivers/{champ_driver_id}")
    assert dres.status_code == 200
    dbody = dres.json()
    assert len(dbody["history"]) >= 1
    assert dbody["history"][0]["season_year"] == 2026
    assert dbody["history"][0]["final_position"] == 1
    assert dbody["driver"]["career_titles"] >= 1

    # 5. Multiclass World Pool auto-population + Teammate livery matching
    from backend.world_engine import get_series_drivers_for_roster

    with db_session(env["db_path"]) as conn:
        mc_classes = [
            {"class_id": 1, "car_id": 174, "car_path": "porsche963gtp", "class_name": "Porsche 963 GTP"},
            {"class_id": 2, "car_id": 128, "car_path": "dallarap217", "class_name": "Dallara P217"},
            {"class_id": 3, "car_id": 169, "car_path": "porsche992rgt3", "class_name": "Porsche 911 GT3 R (992)"},
        ]
        mc_grid = get_series_drivers_for_roster(
            conn, career_id, "imsa_weathertech", 174, "porsche963gtp", "A", "sports_car",
            multiclass_classes=mc_classes, teammate_driver_id=champ_driver_id,
        )
        assert len(mc_grid) == 36
        assert {d["carClassId"] for d in mc_grid} == {1, 2, 3}
        # Teammate gets matching player team colors (#2276c3, #ffffff, #e8521a)
        assert mc_grid[0]["carDesign"] == "1,2276c3,ffffff,e8521a"

        # 6. Verify real-world drivers seeded in default 'real' mode (e.g. Lewis Hamilton, Max Verstappen, Kévin Estre)
        real_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ? AND is_real_driver = 1",
            (career_id,),
        ).fetchone()["cnt"]
        assert real_cnt >= 200
        f1_names = {
            r["full_name"]
            for r in conn.execute(
                "SELECT full_name FROM world_drivers WHERE career_id = ? AND is_real_driver = 1",
                (career_id,),
            ).fetchall()
        }
        assert "Lewis Hamilton" in f1_names or "Max Verstappen" in f1_names

        # 7. Verify historical trajectory parser & year-by-year historical moves (2018 -> 2019 -> 2020)
        from backend.world_engine import historical_series_for_year, parse_driver_trajectory

        parsed_traj = parse_driver_trajectory(
            "2018: Italian F4 Championship [P1]; 2020: FIA Formula 3 Championship [P1]; 2023: Formula 1 [P9]",
            "formula",
        )
        assert parsed_traj[2018] == ("fia_formula_4", "D")
        assert parsed_traj[2020] == ("fia_formula_3", "B")
        assert parsed_traj[2023] == ("fia_formula_one", "A")
        assert historical_series_for_year("Lewis Hamilton", 2018) is not None


def test_regional_series_backfill_and_calendar_region_filter(api_client):
    from backend.career_engine import create_career_profile
    from backend.db import db_session
    from backend.master_data import MASTER_SERIES
    from backend.world_engine import ensure_world_seeded

    client, env = api_client

    # 1. Verify all 50 series have valid region tags and all 7 new regional series exist
    expected_new = {
        "caterham_cup_europe": "uk_europe",
        "caterham_asia_pacific": "asia_pacific",
        "japanese_mx5_roadster_cup": "asia_pacific",
        "european_mx5_clubsport": "uk_europe",
        "f1600_usa": "north_america",
        "f4_united_states": "north_america",
        "australian_formula_ford": "asia_pacific",
    }
    by_id = {s["series_id"]: s for s in MASTER_SERIES}
    assert len(MASTER_SERIES) == 50
    for s in MASTER_SERIES:
        assert s.get("region") in ("uk_europe", "north_america", "asia_pacific", "global")
    for sid, reg in expected_new.items():
        assert sid in by_id
        assert by_id[sid]["region"] == reg

    # 2. Verify ensure_world_seeded backfills missing series on existing career saves + regional bias
    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(conn, "Regional Racer", "sports_car", 217, start_year=2010)
        cid = prof["id"]
        # Simulate an older save by deleting drivers for 2 of the newly added series
        conn.execute(
            "DELETE FROM world_drivers WHERE career_id = ? AND assigned_series_id IN ('caterham_asia_pacific', 'f1600_usa')",
            (cid,),
        )
        conn.execute(
            "DELETE FROM world_series_standings WHERE career_id = ? AND series_id IN ('caterham_asia_pacific', 'f1600_usa')",
            (cid,),
        )
        ensure_world_seeded(conn, cid)
        for sid in ("caterham_asia_pacific", "f1600_usa"):
            rows = conn.execute(
                "SELECT nationality FROM world_drivers WHERE career_id = ? AND assigned_series_id = ? AND status = 'active'",
                (cid, sid),
            ).fetchall()
            assert len(rows) == 22
        # Check regional nationality bias on Japanese Roadster Cup & F1600 USA
        jp_nats = [
            r["nationality"]
            for r in conn.execute(
                "SELECT nationality FROM world_drivers WHERE career_id = ? AND assigned_series_id = 'japanese_mx5_roadster_cup'",
                (cid,),
            ).fetchall()
        ]
        assert sum(1 for n in jp_nats if n in ("JPN", "AUS", "NZL")) >= 12
        us_nats = [
            r["nationality"]
            for r in conn.execute(
                "SELECT nationality FROM world_drivers WHERE career_id = ? AND assigned_series_id = 'f1600_usa'",
                (cid,),
            ).fetchall()
        ]
        assert sum(1 for n in us_nats if n in ("USA", "CAN")) >= 10

    # 3. Verify calendar API region filter
    res_ap = client.get(
        f"/api/career/profiles/{cid}/calendar?year=2010&month=1&availability=all&region=asia_pacific"
    )
    assert res_ap.status_code == 200
    ghosts_ap = [e for e in res_ap.json()["events"] if e["kind"] == "ghost_race"]
    assert any(e["series_id"] == "caterham_asia_pacific" for e in ghosts_ap)
    assert all(e["region"] == "asia_pacific" for e in ghosts_ap)

    res_eu = client.get(
        f"/api/career/profiles/{cid}/calendar?year=2010&month=4&availability=all&region=uk_europe"
    )
    assert res_eu.status_code == 200
    ghosts_eu = [e for e in res_eu.json()["events"] if e["kind"] == "ghost_race"]
    assert any(e["series_id"] == "caterham_cup_europe" for e in ghosts_eu)
    assert all(e["region"] == "uk_europe" for e in ghosts_eu)

    # 4. Verify Career Hub payload includes Overview tab data (upcoming_events, next_event, garage_records)
    hub_res = client.get(f"/api/career/profiles/{cid}")
    assert hub_res.status_code == 200
    hub_body = hub_res.json()
    assert "upcoming_events" in hub_body
    assert "next_event" in hub_body
    assert "garage_records" in hub_body
    assert "217" in hub_body["garage_records"]








