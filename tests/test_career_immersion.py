"""Unit tests for Phase B: Test Drive Invitations (Practice-only, 10-15 same-car AI test day),
Cross-Discipline Bridges, Teams' Championship & Teammate H2H, Annual Calendar, and Silly Season Digest.
"""
from __future__ import annotations

import json
from pathlib import Path

from backend.career_engine import create_career_profile
from backend.career_immersion import (
    build_career_annual_calendar,
    build_silly_season_digest,
    build_year_paddock_feed,
    compute_teams_and_h2h,
    launch_test_invite,
    refresh_test_invites,
    sync_test_invite,
)
from backend.db import db_session, get_settings, utc_now_iso


def test_test_drive_invitation_practice_only_12_cars_and_unlocks_contract(api_client):
    client, env = api_client
    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(conn, "Test Driver", "formula", 148, start_year=2024)
        cid = prof["id"]
        # Put driver in Class B with high rating -> triggers primary + cross-discipline test invite
        conn.execute("UPDATE career_profiles SET career_tier = 'B' WHERE id = ?", (cid,))
        conn.execute(
            "UPDATE career_garage SET is_evaluated = 1, eval_rating = 76.0, raced_count = 3 WHERE career_id = ? AND car_id = 148",
            (cid,),
        )
        invites = refresh_test_invites(conn, cid, {})
        assert len(invites) >= 1
        assert any(i["is_cross_discipline"] == 1 and i["discipline"] == "sports_car" for i in invites)

        inv_id = invites[0]["id"]
        cfg = get_settings(conn)
        launched = launch_test_invite(conn, inv_id, cfg, num_ai_cars=12)
        assert 10 <= launched["ai_car_count"] <= 15
        assert launched["max_drivers"] == launched["ai_car_count"] + 1
        assert launched["mode"] == "practice_only"

        # Verify generated season JSON guardrails
        season_path = Path(launched["season_file"])
        assert season_path.exists()
        sjson = json.loads(season_path.read_text(encoding="utf-8"))
        assert sjson["subsessions"] == [3]
        assert sjson["weather"]["simulated_time_offsets"] == []
        assert sjson["events"][0]["weather"]["simulated_time_offsets"] == []
        assert sjson["adaptiveAIEnabled"] is True
        assert sjson["adaptiveAIDifficulty"] == 2
        assert sjson["max_drivers"] == 13

        # Verify roster JSON: 12 same-car AI drivers, skill spread, no tradingpaints.txt
        roster_dir = Path(cfg["iracing_docs_dir"]) / "airosters" / launched["roster_name"]
        assert not (roster_dir / "tradingpaints.txt").exists()
        rjson = json.loads((roster_dir / "roster.json").read_text(encoding="utf-8"))
        assert len(rjson["drivers"]) == 12
        skills = [d["driverSkill"] for d in rjson["drivers"]]
        assert min(skills) >= 45 and max(skills) <= 95 and max(skills) > min(skills)

        # Sync passing test result -> deletes temp season JSON & creates Contract Offer
        synced = sync_test_invite(conn, inv_id, cfg, rating_override=80.0)
        assert synced["passed"] is True
        assert synced["temp_file_deleted"] is True
        assert not season_path.exists()
        assert synced["unlocked_offer_id"] is not None


def test_teams_championship_h2h_and_paddock_digest(api_client):
    client, env = api_client
    with db_session(env["db_path"]) as conn:
        prof = create_career_profile(conn, "Works Driver", "formula", 148, start_year=2024)
        cid = prof["id"]
        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path, season_year,
                career_tier, career_id, is_contract, career_season_year,
                teammate_name, contract_team_name, status, created_at, updated_at
            ) VALUES ('F2 Works', 'Road', 171, 'SF23', 'superformulasf23\\toyota', 2024, 'A', ?, 1, 2024, 'Oliver Bearman', 'Prema Racing', 'active', ?, ?)
            """,
            (cid, now, now),
        )
        ch_id = int(cur.lastrowid)
        standings = [
            {"driver_name": "Works Driver", "is_player": True, "points": 43.0, "wins": 1, "podiums": 2},
            {"driver_name": "Oliver Bearman", "is_player": False, "points": 30.0, "wins": 0, "podiums": 1},
            {"driver_name": "Alex Dunne", "is_player": False, "points": 36.0, "wins": 1, "podiums": 1},
        ]
        res = compute_teams_and_h2h(conn, ch_id, standings)
        assert res["team_standings"][0]["team_name"] == "Prema Racing"
        assert res["team_standings"][0]["points"] == 73.0
        assert res["teammate_h2h"]["player_points"] == 43.0
        assert res["teammate_h2h"]["teammate_points"] == 30.0

        cal = build_career_annual_calendar(conn, cid, 2024)
        assert isinstance(cal, list)
        feed = build_year_paddock_feed(conn, cid, 2024)
        assert isinstance(feed, list)
        digest = build_silly_season_digest(conn, cid, 2024, 2025)
        assert digest["finished_year"] == 2024 and digest["next_year"] == 2025
