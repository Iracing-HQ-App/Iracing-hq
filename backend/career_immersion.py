"""Phase B Career Immersion:
- Test Drive Invitations (Practice-only, 10-15 same-car/class AI test day, skilldata.ini read-only evaluation)
- Cross-Discipline Contract Bridges (Formula <-> Sports Car at Class B/A)
- Teams' Championship & Teammate Head-to-Head
- Career Annual Calendar & 'Other Series This Year' Paddock Feed
- End-of-Year 'Silly Season' Digest
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from backend.db import utc_now_iso
from backend.file_safety import atomic_write_json, safe_delete_file
from backend.master_data import MASTER_SERIES
from backend.season_builder import build_season_json
from backend.series_eras import resolve_series_name_for_year
from backend.skilldata import lookup_rating, read_skilldata_file
from backend.weather_engine import fetch_historical_weather
from backend.world_engine import REAL_DRIVERS_CATALOG

TEST_DAY_TRACKS: dict[str, tuple[int, str, str]] = {
    "formula": (345, "Circuit de Barcelona-Catalunya — Grand Prix", "barcelona\\gp"),
    "sports_car": (95, "Sebring International Raceway", "sebring\\international"),
    "oval": (192, "Daytona International Speedway — Road Course", "daytona\\road"),
    "dirt_road": (95, "Sebring International Raceway", "sebring\\international"),
    "dirt_oval": (192, "Daytona International Speedway — Road Course", "daytona\\road"),
}

FACTORY_TEST_TEAMS: dict[str, list[str]] = {
    "formula": [
        "Prema Racing Factory Test",
        "ART Grand Prix Scouting",
        "Team Mugen HRC Test",
        "Andretti Global Works",
        "Mercedes-AMG F1 Development",
    ],
    "sports_car": [
        "AF Corse Ferrari Works",
        "Porsche Penske Motorsport",
        "BMW M Team WRT",
        "Heart of Racing Aston Martin",
        "Cadillac Racing Action Express",
    ],
}

TIER_TARGET_RATING = {"C": 62.0, "B": 70.0, "A": 75.0}


def refresh_test_invites(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]],
) -> list[dict[str, Any]]:
    """Generate Practice-only Test Drive Invitations (including Cross-Discipline Bridges at Class B/A)."""
    from backend.career_engine import compute_scouting_status

    prof = conn.execute("SELECT * FROM career_profiles WHERE id = ?", (career_id,)).fetchone()
    if not prof:
        return []
    season_year = int(prof["current_year"])
    primary_disc = str(prof["discipline"] or "sports_car")
    current_tier = str(prof["career_tier"] or "R")
    scouting = compute_scouting_status(conn, career_id, skill_data)

    existing = conn.execute(
        """
        SELECT id, car_id, target_tier, is_cross_discipline FROM career_test_invites
        WHERE career_id = ? AND season_year = ? AND status IN ('pending', 'launched')
        """,
        (career_id, season_year),
    ).fetchall()
    existing_car_ids = {int(r["car_id"]) for r in existing}
    if len(existing) >= 2:
        return []

    created: list[dict[str, Any]] = []
    now = utc_now_iso()

    # 1. Primary discipline next-tier test invite (when within 4% of target or already unlocked)
    tier_rank = {"R": 0, "D": 1, "C": 2, "B": 3, "A": 4}
    my_rank = tier_rank.get(current_tier, 0)
    invite_specs: list[tuple[str, str, bool]] = []  # (target_tier, disc, is_cross)

    for t in ("C", "B", "A"):
        info = scouting["tiers"][t]
        best_r = float(info.get("best_rating") or 0.0)
        req_r = float(info.get("required_rating") or TIER_TARGET_RATING[t])
        if info["unlocked"] or (best_r >= req_r - 4.0 and info.get("evaluated_count", 0) > 0):
            invite_specs.append((t, primary_disc, False))
            break

    # 2. Cross-Discipline Contract Bridge (Class B/A Formula <-> Sports Car)
    if my_rank >= 2 or any(scouting["tiers"][t]["unlocked"] for t in ("B", "A")):
        alt_disc = "sports_car" if primary_disc == "formula" else "formula"
        bridge_tier = "A" if my_rank >= 3 else "B"
        invite_specs.append((bridge_tier, alt_disc, True))

    for target_tier, disc, is_cross in invite_specs:
        if len(existing) + len(created) >= 2:
            break
        # Prefer owned AI-enabled car in that tier & discipline, else any AI-enabled car in that tier & discipline
        car = conn.execute(
            """
            SELECT * FROM cars
            WHERE license_tier = ? AND career_discipline = ? AND is_ai_enabled = 1 AND hidden = 0
            ORDER BY COALESCE(owned_override, installed) DESC,
                     CASE WHEN car_name LIKE '[Legacy]%' THEN 1 ELSE 0 END,
                     car_id ASC
            LIMIT 1
            """,
            (target_tier, disc),
        ).fetchone()
        if not car or int(car["car_id"]) in existing_car_ids:
            continue

        tid, tname, tkey = TEST_DAY_TRACKS.get(disc, TEST_DAY_TRACKS["sports_car"])
        # Confirm track exists in DB, else pick first owned Road track
        trow = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (tid,)).fetchone()
        if trow:
            tname = trow["display_name"]
            tkey = trow["skill_data_track_key"]
        else:
            trow = conn.execute(
                "SELECT * FROM tracks WHERE discipline = 'Road' ORDER BY COALESCE(owned_override, installed) DESC LIMIT 1"
            ).fetchone()
            if trow:
                tid = int(trow["track_id"])
                tname = trow["display_name"]
                tkey = trow["skill_data_track_key"]

        teams = FACTORY_TEST_TEAMS.get(disc, FACTORY_TEST_TEAMS["sports_car"])
        seed = int(hashlib.sha256(f"test:{career_id}:{season_year}:{car['car_id']}".encode()).hexdigest()[:8], 16)
        team_name = teams[seed % len(teams)]
        target_rating = TIER_TARGET_RATING.get(target_tier, 65.0)

        cur = conn.execute(
            """
            INSERT INTO career_test_invites (
                career_id, season_year, team_name, discipline, target_tier,
                car_id, car_name, car_path, track_id, track_name, skill_data_track_key,
                target_rating, is_cross_discipline, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                career_id,
                season_year,
                team_name,
                disc,
                target_tier,
                int(car["car_id"]),
                car["car_name"],
                car["car_path"],
                tid,
                tname,
                tkey,
                target_rating,
                1 if is_cross else 0,
                now,
                now,
            ),
        )
        existing_car_ids.add(int(car["car_id"]))
        created.append(
            dict(conn.execute("SELECT * FROM career_test_invites WHERE id = ?", (cur.lastrowid,)).fetchone())
        )

    return created


def launch_test_invite(
    conn: sqlite3.Connection,
    invite_id: int,
    cfg: dict[str, Any],
    *,
    num_ai_cars: int = 12,
) -> dict[str, Any]:
    """Write a Practice-only (subsessions: [3], Adaptive AI High) test day with 10-15 same-car AI drivers."""
    inv = conn.execute("SELECT * FROM career_test_invites WHERE id = ?", (invite_id,)).fetchone()
    if not inv:
        raise ValueError(f"Test drive invitation {invite_id} not found")
    if inv["status"] not in ("pending", "launched"):
        raise ValueError(f"Invitation is already {inv['status']}")

    # Clamp test-day grid to 10-15 same-car/class AI cars (not a full championship grid!)
    ai_count = max(10, min(15, int(num_ai_cars)))
    docs_dir = Path(cfg["iracing_docs_dir"])
    aiseasons_dir = docs_dir / "aiseasons"
    airosters_dir = docs_dir / "airosters"
    aiseasons_dir.mkdir(parents=True, exist_ok=True)
    airosters_dir.mkdir(parents=True, exist_ok=True)

    roster_folder_name = f"CareerHQ_TestInvite_{invite_id}"
    roster_dir = airosters_dir / roster_folder_name
    roster_dir.mkdir(parents=True, exist_ok=True)

    # Pull 10-15 living world drivers for names, spread evenly across AI skill 45..92
    wrows = conn.execute(
        """
        SELECT full_name, car_number, livery_hex, aggression FROM world_drivers
        WHERE career_id = ? AND status = 'active'
        ORDER BY CASE WHEN discipline = ? THEN 0 ELSE 1 END, skill DESC
        LIMIT ?
        """,
        (inv["career_id"], inv["discipline"], ai_count),
    ).fetchall()

    inv_kind = str(inv["invite_kind"] or "factory_test")
    is_paid_track_day = inv_kind in ("track_day", "private_test")
    grid_mode = str(inv["grid_mode"] or "same_class")

    # For Track Days (mixed_club), pull AI opponents from the 10 road-derived club cars
    # (no need to restrict AI opponents to owned cars — iRacing handles downloading/loading AI opponents)
    club_car_pool: list[tuple[int, str]] = [(int(inv["car_id"]), str(inv["car_path"]))]
    opponent_car_ids: list[int] = []
    if is_paid_track_day and grid_mode == "mixed_club":
        from backend.track_days import TRACK_DAY_CLUB_CAR_IDS

        other_club_ids = sorted(cid for cid in TRACK_DAY_CLUB_CAR_IDS if cid != int(inv["car_id"]))
        placeholders = ",".join("?" for _ in other_club_ids)
        club_rows = conn.execute(
            f"""
            SELECT car_id, car_path FROM cars
            WHERE car_id IN ({placeholders})
              AND hidden = 0 AND is_ai_enabled = 1
            ORDER BY car_id ASC
            LIMIT 5
            """,
            other_club_ids,
        ).fetchall()
        for cr in club_rows:
            club_car_pool.append((int(cr["car_id"]), str(cr["car_path"])))
            opponent_car_ids.append(int(cr["car_id"]))

    # Assign sequential class IDs (1..N) when running a multi-car mixed-club Track Day
    class_id_by_car: dict[int, int] = {}
    ai_car_class_ids: list[int] = []
    user_car_class_id = 0
    if opponent_car_ids:
        for cls_idx, (cid_p, _cpath_p) in enumerate(club_car_pool, start=1):
            class_id_by_car[cid_p] = cls_idx
            ai_car_class_ids.append(cls_idx)
        user_car_class_id = class_id_by_car.get(int(inv["car_id"]), 1)

    ai_drivers: list[dict[str, Any]] = []
    used_nums: set[str] = {"1"}
    for idx in range(ai_count):
        # Even skill ramp from 48 to 92 so Adaptive AI High has realistic test benchmarks
        skill_val = int(round(48 + (44 * idx / max(1, ai_count - 1))))
        if idx < len(wrows):
            dname = str(wrows[idx]["full_name"])
            cnum = str(wrows[idx]["car_number"] or (idx + 10))
            raw_hex = str(wrows[idx]["livery_hex"] or "e8521a,ffffff,141921")
            aggr = int(wrows[idx]["aggression"] or 55)
        else:
            dname = f"Test Driver {idx + 1}"
            cnum = str(idx + 10)
            raw_hex = "2276c3,ffffff,141921"
            aggr = 55
        while cnum in used_nums:
            cnum = str((int(cnum) % 97) + 2) if cnum.isdigit() else str(idx + 20)
        used_nums.add(cnum)
        hexes = [h.strip().lstrip("#") for h in raw_hex.split(",")]
        while len(hexes) < 3:
            hexes.append("141921")
        ai_cid, ai_cpath = club_car_pool[idx % len(club_car_pool)]
        ai_drivers.append(
            {
                "driverName": dname,
                "carNumber": cnum,
                "carDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                "suitDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                "helmetDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                "numberDesign": "0,0,ffffff,141921,ffffff",
                "driverSkill": max(1, min(125, skill_val)),
                "driverAggression": max(1, min(100, aggr)),
                "driverOptimism": 55,
                "driverSmoothness": 65,
                "pitCrewSkill": 60,
                "strategyRiskiness": 50,
                "carId": ai_cid,
                "carPath": ai_cpath,
                "carClassId": class_id_by_car.get(ai_cid, 0),
                "rowIndex": idx,
                "id": 9701 + idx,
            }
        )

    # Write managed test-day roster (omit tradingpaints.txt!)
    atomic_write_json(roster_dir / "roster.json", {"drivers": ai_drivers})

    # Weather: real historical Open-Meteo weather for paid Track Days / Private Test Days (including wet winter days!)
    car_row = conn.execute("SELECT is_rain_enabled, category_id FROM cars WHERE car_id = ?", (inv["car_id"],)).fetchone()
    t_row = conn.execute("SELECT latitude, longitude FROM tracks WHERE track_id = ?", (inv["track_id"],)).fetchone()
    if is_paid_track_day:
        test_date = str(inv["scheduled_date"] or f"{int(inv['season_year'])}-03-15")[:10]
        test_tod = str(inv["session_tod"] or "Afternoon — 14:00")
        weather, wsum = fetch_historical_weather(
            latitude=float(t_row["latitude"]) if t_row else 41.57,
            longitude=float(t_row["longitude"]) if t_row else 2.26,
            round_date=test_date,
            tod_label=test_tod,
            is_rain_enabled=bool(car_row["is_rain_enabled"]) if car_row else False,
            allow_network=True,
        )
    else:
        weather, wsum = fetch_historical_weather(
            latitude=float(t_row["latitude"]) if t_row else 41.57,
            longitude=float(t_row["longitude"]) if t_row else 2.26,
            round_date=f"{int(inv['season_year'])}-03-15",
            tod_label="Afternoon — 14:00",
            is_rain_enabled=False,  # Official factory test days run in dry benchmark conditions
            allow_network=False,
        )

    season_filename = f"CareerHQ_TestInvite_{invite_id}.json"
    season_path = aiseasons_dir / season_filename
    if is_paid_track_day:
        season_title = f"CareerHQ {inv['team_name']} - {inv['car_name']}"
    else:
        season_title = f"[Test Invite] {inv['team_name']} - {inv['car_name']}"
    extra_car_settings = (
        [
            {
                "car_id": int(cid_p),
                "max_pct_fuel_fill": 100,
                "max_dry_tire_sets": 0,
            }
            for cid_p, _ in club_car_pool
        ]
        if opponent_car_ids
        else None
    )
    season_json = build_season_json(
        name=season_title,
        roster_name=roster_folder_name,
        car_id=int(inv["car_id"]),
        track_id=int(inv["track_id"]),
        category_id=int(car_row["category_id"]) if car_row and car_row["category_id"] else 6,
        weather=weather,
        mode="testing",  # Practice-only! subsessions: [3], adaptiveAIEnabled: true, adaptiveAIDifficulty: 2, 120 min
        practice_length=120,
        min_skill=45,
        max_skill=95,
        max_drivers=len(ai_drivers) + 1,  # Strict guardrail: AI opponents + 1 player
        ai_car_class_ids=ai_car_class_ids or None,
        user_car_class_id=user_car_class_id,
        car_settings=extra_car_settings,
    )
    atomic_write_json(season_path, season_json)

    conn.execute(
        """
        UPDATE career_test_invites
        SET status = 'launched', temp_season_file = ?, temp_roster_name = ?, updated_at = ?
        WHERE id = ?
        """,
        (str(season_path), roster_folder_name, utc_now_iso(), invite_id),
    )

    return {
        "invite_id": invite_id,
        "invite_kind": inv_kind,
        "grid_mode": grid_mode,
        "season_file": str(season_path),
        "roster_name": roster_folder_name,
        "ai_car_count": len(ai_drivers),
        "max_drivers": len(ai_drivers) + 1,
        "opponent_car_ids": opponent_car_ids,
        "weather_summary": wsum,
        "mode": "practice_only",
    }


def sync_test_invite(
    conn: sqlite3.Connection,
    invite_id: int,
    cfg: dict[str, Any],
    *,
    rating_override: float | None = None,
) -> dict[str, Any]:
    """Read skilldata.ini (strictly read-only!), clean up temp test files, and unlock contract on pass."""
    from backend.career_engine import CONTRACT_RULES, DEFAULT_TEMPLATE_BY_DISCIPLINE

    inv = conn.execute("SELECT * FROM career_test_invites WHERE id = ?", (invite_id,)).fetchone()
    if not inv:
        raise ValueError(f"Test drive invitation {invite_id} not found")

    if rating_override is not None:
        achieved = float(rating_override)
        source = "override"
    else:
        skill_path = Path(cfg["iracing_docs_dir"]) / "skilldata.ini"
        parsed = read_skilldata_file(skill_path)
        rating, src = lookup_rating(parsed, inv["car_path"], inv["skill_data_track_key"])
        achieved = float(rating) if rating is not None else 0.0
        source = f"skilldata.ini:{src}" if src else "unrated"

    inv_kind = inv["invite_kind"] or "factory_test"
    is_paid_track_day = inv_kind in ("track_day", "private_test")
    is_rental = bool(inv["is_rental"]) if "is_rental" in inv.keys() else False
    passed = achieved >= float(inv["target_rating"])
    new_status = "completed" if is_paid_track_day else ("passed" if passed else "failed")
    now = utc_now_iso()

    # Safe cleanup of temporary test season file
    cleaned = False
    if inv["temp_season_file"]:
        cleaned = safe_delete_file(Path(inv["temp_season_file"]))

    conn.execute(
        """
        UPDATE career_test_invites
        SET status = ?, achieved_rating = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, achieved, now, invite_id),
    )

    unlocked_offer_id: int | None = None
    scouting_boosted = False
    if inv_kind == "eval_test":
        from backend.career_engine import record_career_eval_test

        record_career_eval_test(conn, int(inv["career_id"]), int(inv["car_id"]), achieved)
    elif inv_kind == "crown_jewel_test":
        # Pre-event test day simply calibrates skilldata.ini for the loaned car; no extra offer generated
        pass
    elif is_paid_track_day:
        if not is_rental:
            # Own career car: update career_garage calibration rating if owned
            in_g = conn.execute(
                "SELECT id FROM career_garage WHERE career_id = ? AND car_id = ?",
                (int(inv["career_id"]), int(inv["car_id"])),
            ).fetchone()
            if in_g:
                from backend.career_engine import record_career_eval_test

                record_career_eval_test(conn, int(inv["career_id"]), int(inv["car_id"]), achieved)
        elif passed:
            # Arrive & Drive rental: NEVER add car to garage; boost scouting likelihood on offer refresh
            scouting_boosted = True
            prof_row = conn.execute(
                "SELECT driver_name FROM career_profiles WHERE id = ?", (int(inv["career_id"]),)
            ).fetchone()
            dname = prof_row["driver_name"] if prof_row else "Driver"
            conn.execute(
                """
                INSERT INTO world_news (career_id, season_year, category, headline, created_at)
                VALUES (?, ?, 'scouting', ?, ?)
                """,
                (
                    int(inv["career_id"]),
                    int(inv["season_year"]),
                    f"{dname} impressed team scouts in an Arrive & Drive test ({inv['car_name']} @ {inv['track_name']}, {achieved:.1f}% pace).",
                    now,
                ),
            )
    elif passed:
        rule = CONTRACT_RULES.get(inv["target_tier"], CONTRACT_RULES["C"])
        tpl_key = DEFAULT_TEMPLATE_BY_DISCIPLINE.get(inv["discipline"], "uk_club")
        tm_row = conn.execute(
            """
            SELECT id, full_name FROM world_drivers
            WHERE career_id = ? AND status = 'active'
            ORDER BY CASE WHEN current_tier = ? AND discipline = ? THEN 0 ELSE 1 END, skill DESC
            LIMIT 1
            """,
            (inv["career_id"], inv["target_tier"], inv["discipline"]),
        ).fetchone()
        cur = conn.execute(
            """
            INSERT INTO career_offers (
                career_id, season_year, target_tier, discipline, car_id,
                team_name, template_key, retainer_per_race, podium_bonus,
                completion_bonus, season_target_pos, teammate_driver_id,
                teammate_name, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                inv["career_id"],
                inv["season_year"],
                inv["target_tier"],
                inv["discipline"],
                inv["car_id"],
                inv["team_name"].replace(" Factory Test", "").replace(" Scouting", ""),
                tpl_key,
                rule["retainer_per_race"],
                rule["podium_bonus"],
                rule["completion_bonus"],
                rule["season_target_pos"],
                int(tm_row["id"]) if tm_row else None,
                str(tm_row["full_name"]) if tm_row else None,
                now,
            ),
        )
        unlocked_offer_id = int(cur.lastrowid)

    return {
        "invite_id": invite_id,
        "invite_kind": inv_kind,
        "is_rental": is_rental,
        "status": new_status,
        "passed": passed,
        "scouting_boosted": scouting_boosted,
        "achieved_rating": achieved,
        "target_rating": float(inv["target_rating"]),
        "source": source,
        "temp_file_deleted": cleaned,
        "unlocked_offer_id": unlocked_offer_id,
    }


def expire_test_invites(conn: sqlite3.Connection, career_id: int, finished_year: int) -> int:
    """Expire uncompleted test drive invitations when advancing to the next season year."""
    cur = conn.execute(
        """
        UPDATE career_test_invites
        SET status = 'expired', updated_at = ?
        WHERE career_id = ? AND season_year <= ? AND status IN ('pending', 'launched')
        """,
        (utc_now_iso(), career_id, finished_year),
    )
    return cur.rowcount


def build_career_annual_calendar(
    conn: sqlite3.Connection, career_id: int, season_year: int
) -> list[dict[str, Any]]:
    """Chronological calendar of all rounds across every active championship in season_year."""
    rows = conn.execute(
        """
        SELECT r.id AS round_id, r.championship_id, r.round_number, r.track_name,
               r.round_date, r.status, c.name AS championship_name, c.car_name,
               c.is_contract
        FROM rounds r
        JOIN championships c ON c.id = r.championship_id
        WHERE c.career_id = ? AND c.career_season_year = ?
        ORDER BY r.round_date ASC, r.championship_id ASC, r.round_number ASC
        """,
        (career_id, season_year),
    ).fetchall()
    out = []
    marked_next = False
    for r in rows:
        d = dict(r)
        is_next = (not marked_next) and d["status"] != "completed"
        if is_next:
            marked_next = True
        d["is_next"] = is_next
        out.append(d)
    return out


def build_year_paddock_feed(
    conn: sqlite3.Connection, career_id: int, season_year: int
) -> list[dict[str, Any]]:
    """Compact 'Other Series This Year' leaders across tiers above and alongside the player."""
    prof = conn.execute("SELECT career_tier, discipline FROM career_profiles WHERE id = ?", (career_id,)).fetchone()
    if not prof:
        return []
    series_by_id = {s["series_id"]: s for s in MASTER_SERIES}
    tier_rank = {"R": 0, "D": 1, "C": 2, "B": 3, "A": 4}
    my_rank = tier_rank.get(str(prof["career_tier"]), 0)

    # Pick up to 6 key series (same tier & tiers above, preferring player's discipline + pinnacle A series)
    leaders = conn.execute(
        """
        SELECT ws.series_id, ws.points, ws.wins, ws.rounds_completed, wd.full_name, wd.nationality
        FROM world_series_standings ws
        JOIN world_drivers wd ON wd.id = ws.driver_id
        WHERE ws.career_id = ? AND ws.season_year = ? AND ws.position = 1
        """,
        (career_id, season_year),
    ).fetchall()

    items = []
    for r in leaders:
        s = series_by_id.get(r["series_id"])
        if not s or s.get("is_historic"):
            continue
        s_rank = tier_rank.get(str(s["license_tier"]), 0)
        if s_rank < my_rank and s["license_tier"] != "A":
            continue
        items.append(
            {
                "series_id": r["series_id"],
                "series_name": resolve_series_name_for_year(s, season_year),
                "license_tier": s["license_tier"],
                "discipline": s["discipline"],
                "leader_name": r["full_name"],
                "leader_nat": r["nationality"],
                "points": float(r["points"]),
                "wins": int(r["wins"]),
                "rounds_completed": int(r["rounds_completed"]),
                "priority": (0 if s["discipline"] == prof["discipline"] else 1, -s_rank),
            }
        )
    items.sort(key=lambda x: x["priority"])
    for it in items:
        it.pop("priority", None)
    return items[:6]


def build_silly_season_digest(
    conn: sqlite3.Connection, career_id: int, finished_year: int, next_year: int
) -> dict[str, Any]:
    """Build a crisp 1-page End-of-Year 'Silly Season' Digest after advancing year."""
    news_rows = conn.execute(
        """
        SELECT category, headline, season_year FROM world_news
        WHERE career_id = ? AND season_year IN (?, ?)
        ORDER BY id DESC LIMIT 40
        """,
        (career_id, finished_year, next_year),
    ).fetchall()

    champions = [r["headline"] for r in news_rows if r["category"] == "champion"][:8]
    retirements = [r["headline"] for r in news_rows if r["category"] == "retirement"][:6]
    moves = [r["headline"] for r in news_rows if r["category"] in ("promotion", "transfer")][:8]

    invites_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM career_test_invites WHERE career_id = ? AND season_year = ? AND status = 'pending'",
        (career_id, next_year),
    ).fetchone()["cnt"]
    offers_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM career_offers WHERE career_id = ? AND season_year = ? AND status = 'pending'",
        (career_id, next_year),
    ).fetchone()["cnt"]

    return {
        "finished_year": finished_year,
        "next_year": next_year,
        "champions": champions,
        "retirements": retirements,
        "moves": moves,
        "incoming_test_invites": int(invites_cnt),
        "incoming_contract_offers": int(offers_cnt),
    }


def _extract_real_team_for_year(driver_name: str, season_year: int) -> str | None:
    """Extract real-world team from REAL_DRIVERS_CATALOG career_trajectory for season_year."""
    key = driver_name.strip().lower()
    rd = _REAL_BY_NAME.get(key)
    if not rd:
        return None
    traj = str(rd.get("career_trajectory") or "")
    best_team: str | None = None
    best_dist = 999
    for part in traj.split(";"):
        m = re.match(r"\s*(\d{4})(?:\s*[–-]\s*(\d{4}))?\s*:\s*(.+)", part.strip())
        if not m:
            continue
        ys = int(m.group(1))
        ye = int(m.group(2)) if m.group(2) else ys
        tm = re.search(r"\(([^)]+)\)", m.group(3))
        if not tm:
            continue
        dist = 0 if ys <= season_year <= ye else min(abs(season_year - ys), abs(season_year - ye))
        if dist < best_dist:
            best_dist = dist
            best_team = tm.group(1).strip()
    return best_team


_REAL_BY_NAME: dict[str, dict[str, Any]] = {
    d["full_name"].strip().lower(): d for d in REAL_DRIVERS_CATALOG
}


def compute_teams_and_h2h(
    conn: sqlite3.Connection,
    championship_id: int,
    standings: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute Teams' Championship standings and Teammate Head-to-Head stats."""
    champ = conn.execute(
        "SELECT season_year, teammate_name, contract_team_name, is_contract FROM championships WHERE id = ?",
        (championship_id,),
    ).fetchone()
    season_year = int(champ["season_year"] or 2026) if champ else 2026
    teammate_name = (champ["teammate_name"] or "").strip() if champ else ""
    teammate_lower = teammate_name.lower()
    player_team = (
        (champ["contract_team_name"] or "").strip()
        if champ and champ["contract_team_name"]
        else ("Factory Works Team" if champ and champ["is_contract"] else "Privateer Entry")
    )

    fallback_teams = [
        "Apex Racing", "Veloce Motorsport", "Nordic GP", "Meridian Racing",
        "Stratos Engineering", "Kestrel Motorsport", "Silverline Racing", "Redwood GP",
        "Corsa Italia", "Pacific Motorsport", "Atlas Racing", "Summit Autosport",
    ]

    teams: dict[str, dict[str, Any]] = {}
    player_pts = 0.0
    teammate_pts = 0.0
    player_name = "You"

    for idx, s in enumerate(standings):
        dname = str(s["driver_name"])
        is_p = bool(s.get("is_player"))
        is_tm = bool(not is_p and teammate_lower and dname.lower() == teammate_lower)
        if is_p:
            tname = player_team
            player_pts = float(s.get("points") or 0.0)
            player_name = dname
        elif is_tm:
            tname = player_team
            teammate_pts = float(s.get("points") or 0.0)
        else:
            real_team = _extract_real_team_for_year(dname, season_year)
            tname = real_team or fallback_teams[(idx // 2) % len(fallback_teams)]

        if tname not in teams:
            teams[tname] = {
                "team_name": tname,
                "is_player_team": is_p or is_tm,
                "points": 0.0,
                "wins": 0,
                "podiums": 0,
                "drivers": [],
            }
        teams[tname]["points"] += float(s.get("points") or 0.0)
        teams[tname]["wins"] += int(s.get("wins") or 0)
        teams[tname]["podiums"] += int(s.get("podiums") or 0)
        teams[tname]["drivers"].append(dname)
        if is_p or is_tm:
            teams[tname]["is_player_team"] = True

    ordered_teams = sorted(
        teams.values(), key=lambda x: (-x["points"], -x["wins"], -x["podiums"], x["team_name"])
    )
    leader_pts = ordered_teams[0]["points"] if ordered_teams else 0.0
    for i, t in enumerate(ordered_teams, start=1):
        t["position"] = i
        t["points"] = round(t["points"], 1)
        t["gap"] = round(leader_pts - t["points"], 1)

    # Teammate Head-to-Head across completed Qualifying (5) and Race (6) sessions
    teammate_h2h = None
    if teammate_name:
        res_rows = conn.execute(
            """
            SELECT sr.round_id, s.session_type, sr.driver_name, sr.is_player, sr.position
            FROM session_results sr
            JOIN sessions s ON s.id = sr.session_id
            WHERE sr.championship_id = ? AND s.session_type IN (5, 6)
              AND (sr.is_player = 1 OR LOWER(sr.driver_name) = ?)
            """,
            (championship_id, teammate_lower),
        ).fetchall()
        by_round_sess: dict[tuple[int, int], dict[str, int]] = {}
        for r in res_rows:
            k = (int(r["round_id"]), int(r["session_type"]))
            by_round_sess.setdefault(k, {})
            if r["is_player"]:
                by_round_sess[k]["player"] = int(r["position"])
            else:
                by_round_sess[k]["teammate"] = int(r["position"])

        q_p = q_t = r_p = r_t = 0
        for (_rid, stype), pos_map in by_round_sess.items():
            if "player" in pos_map and "teammate" in pos_map:
                if stype == 5:
                    if pos_map["player"] < pos_map["teammate"]:
                        q_p += 1
                    elif pos_map["teammate"] < pos_map["player"]:
                        q_t += 1
                elif stype == 6:
                    if pos_map["player"] < pos_map["teammate"]:
                        r_p += 1
                    elif pos_map["teammate"] < pos_map["player"]:
                        r_t += 1

        teammate_h2h = {
            "team_name": player_team,
            "player_name": player_name,
            "teammate_name": teammate_name,
            "quali_player": q_p,
            "quali_teammate": q_t,
            "race_player": r_p,
            "race_teammate": r_t,
            "player_points": round(player_pts, 1),
            "teammate_points": round(teammate_pts, 1),
        }

    return {
        "team_standings": ordered_teams,
        "teammate_h2h": teammate_h2h,
    }


def get_personal_track_record(
    conn: sqlite3.Connection, car_id: int, track_id: int
) -> dict[str, Any] | None:
    """Return the player's all-time fastest confirmed lap (Quali or Race) for this car + track."""
    row = conn.execute(
        """
        SELECT sr.best_lap_ms, s.session_type, c.season_year, c.name AS championship_name, r.round_date
        FROM session_results sr
        JOIN sessions s ON s.id = sr.session_id
        JOIN rounds r ON r.id = sr.round_id
        JOIN championships c ON c.id = sr.championship_id
        WHERE sr.is_player = 1
          AND c.car_id = ?
          AND r.track_id = ?
          AND sr.best_lap_ms IS NOT NULL
          AND sr.best_lap_ms > 0
        ORDER BY sr.best_lap_ms ASC
        LIMIT 1
        """,
        (car_id, track_id),
    ).fetchone()
    if not row:
        return None
    return {
        "best_lap_ms": float(row["best_lap_ms"]),
        "session_label": "Quali" if int(row["session_type"]) == 5 else "Race",
        "season_year": int(row["season_year"] or 2026),
        "championship_name": str(row["championship_name"]),
        "round_date": str(row["round_date"] or ""),
    }


def build_career_biography_and_rivals(
    conn: sqlite3.Connection, career_id: int
) -> dict[str, Any]:
    """Return Top 5 Career Rivals (H2H) and chronological year-by-year Career Biography."""
    from backend.routers.championships import compute_standings
    from backend.world_engine import build_career_rivalry_map

    rmap = build_career_rivalry_map(conn, int(career_id))
    def _rivalry_score(x: dict[str, Any]) -> tuple[float, int]:
        n = max(1, int(x["races_together"]))
        closeness = 1.0 - abs(int(x["player_ahead"]) - int(x["rival_ahead"])) / n
        # Weight close wheel-to-wheel battles heavily over 49-0 backmarker sweeps
        score = n * (0.2 + 0.8 * closeness)
        return (score, n)

    top_rivals = sorted(
        [
            {
                "driver_name": v.get("driver_name") or k.title(),
                "races_together": int(v.get("races_together") or 0),
                "player_ahead": int(v.get("player_ahead") or 0),
                "rival_ahead": int(v.get("rival_ahead") or 0),
            }
            for k, v in rmap.items()
            if int(v.get("races_together") or 0) >= 1
        ],
        key=_rivalry_score,
        reverse=True,
    )[:5]

    ch_rows = conn.execute(
        """
        SELECT id, name, car_name, COALESCE(career_season_year, season_year) AS yr,
               career_tier, is_contract, contract_team_name, teammate_name, status
        FROM championships
        WHERE career_id = ?
        ORDER BY yr ASC, id ASC
        """,
        (career_id,),
    ).fetchall()

    bio: list[dict[str, Any]] = []
    for c in ch_rows:
        st = compute_standings(conn, int(c["id"]))
        me = next((s for s in st["standings"] if s["is_player"]), None)
        bio.append(
            {
                "championship_id": int(c["id"]),
                "season_year": int(c["yr"] or 2026),
                "championship_name": str(c["name"]),
                "car_name": str(c["car_name"]),
                "license_tier": str(c["career_tier"] or "R"),
                "drive_label": (
                    str(c["contract_team_name"])
                    if c["is_contract"] and c["contract_team_name"]
                    else ("Contract Drive" if c["is_contract"] else "Privateer")
                ),
                "teammate_name": c["teammate_name"],
                "status": str(c["status"]),
                "position": int(me["position"]) if me else None,
                "points": float(me["points"]) if me else 0.0,
                "wins": int(me["wins"]) if me else 0,
                "podiums": int(me["podiums"]) if me else 0,
            }
        )

    return {"top_rivals": top_rivals, "career_biography": bio}


HISTORIC_INVITE_TEAMS: dict[str, list[str]] = {
    "historic_gp_1967": [
        "Goodwood Paddock Heritage",
        "Classic Team Lotus Works",
        "St. Mary's Historic Collection",
    ],
    "historic_gp_1979": [
        "BOSS GP Historic F1 Collection",
        "Essex Heritage Grand Prix",
        "Masters Historic GP Trust",
    ],
    "historic_imsa_classics": [
        "Goodwood Endurance Heritage",
        "Electramotive Vintage Works",
        "Prodrive GT1 Collector Entry",
    ],
}

HISTORIC_INVITE_IDS = ("historic_gp_1967", "historic_gp_1979", "historic_imsa_classics")


def refresh_historic_invitations(
    conn: sqlite3.Connection,
    career_id: int,
) -> list[dict[str, Any]]:
    """Invite established drivers (Class C+ or Champion / 3+ wins) to Goodwood Revival / BOSS GP classic series."""
    from backend.career_engine import TIER_RANK, compute_career_stats_and_trophies

    prof = conn.execute("SELECT * FROM career_profiles WHERE id = ?", (career_id,)).fetchone()
    if not prof:
        return []

    season_year = int(prof["current_year"])
    primary_disc = str(prof["discipline"] or "sports_car")
    current_tier = str(prof["career_tier"] or "R")
    my_rank = TIER_RANK.get(current_tier, 0)

    if my_rank < TIER_RANK["C"]:
        stats = compute_career_stats_and_trophies(conn, career_id)
        if int(stats.get("titles_won") or 0) < 1 and int(stats.get("wins") or 0) < 3:
            return []

    # Skip if player already started or finished a historic invitation series this year
    already_raced = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM championships
        WHERE career_id = ? AND COALESCE(career_season_year, season_year) = ?
          AND series_id IN ('historic_gp_1967', 'historic_gp_1979', 'historic_imsa_classics')
        """,
        (career_id, season_year),
    ).fetchone()["cnt"]
    if int(already_raced) > 0:
        return []

    existing = conn.execute(
        """
        SELECT series_id, status FROM career_offers
        WHERE career_id = ? AND season_year = ? AND offer_type = 'historic_invite'
        """,
        (career_id, season_year),
    ).fetchall()
    seen_sids = {str(r["series_id"]) for r in existing if r["series_id"]}
    active_count = sum(1 for r in existing if r["status"] in ("pending", "accepted"))
    if active_count >= 2:
        return []

    if primary_disc == "formula":
        ordered_sids = ["historic_gp_1967", "historic_gp_1979"]
    elif my_rank >= TIER_RANK["B"]:
        ordered_sids = ["historic_gp_1967", "historic_imsa_classics", "historic_gp_1979"]
    else:
        ordered_sids = ["historic_gp_1967", "historic_imsa_classics"]

    series_by_id = {s["series_id"]: s for s in MASTER_SERIES}
    now = utc_now_iso()
    created: list[dict[str, Any]] = []

    for idx, sid in enumerate(ordered_sids):
        if active_count + len(created) >= 2:
            break
        if sid in seen_sids:
            continue
        ms = series_by_id.get(sid)
        if not ms or not (ms.get("car_ids") or []):
            continue

        cids = [int(c) for c in ms["car_ids"]]
        placeholders = ",".join("?" for _ in cids)
        car = conn.execute(
            f"""
            SELECT * FROM cars
            WHERE car_id IN ({placeholders}) AND is_ai_enabled = 1 AND hidden = 0
            ORDER BY COALESCE(owned_override, installed) DESC, car_id ASC
            LIMIT 1
            """,
            cids,
        ).fetchone()
        if not car:
            continue

        disc = str(ms.get("discipline") or car["career_discipline"] or "formula")
        teams = HISTORIC_INVITE_TEAMS.get(sid, ["Goodwood Paddock Heritage"])
        seed = int(hashlib.sha256(f"hist:{career_id}:{season_year}:{sid}".encode()).hexdigest()[:8], 16)
        team_name = teams[seed % len(teams)]

        tm_row = conn.execute(
            """
            SELECT id, full_name FROM world_drivers
            WHERE career_id = ? AND status = 'active'
            ORDER BY CASE WHEN discipline = ? AND current_tier IN ('C','B','A') THEN 0 ELSE 1 END,
                     skill DESC
            LIMIT 1 OFFSET ?
            """,
            (career_id, disc, idx),
        ).fetchone()
        tm_id = int(tm_row["id"]) if tm_row else None
        tm_name = str(tm_row["full_name"]) if tm_row else None

        cur = conn.execute(
            """
            INSERT INTO career_offers (
                career_id, season_year, target_tier, discipline, car_id, team_name,
                template_key, retainer_per_race, podium_bonus, completion_bonus,
                season_target_pos, teammate_driver_id, teammate_name,
                offer_type, series_id, status, created_at
            ) VALUES (?, ?, 'C', ?, ?, ?, 'uk_club', 1500, 2500, 12000, 5, ?, ?, 'historic_invite', ?, 'pending', ?)
            """,
            (
                career_id,
                season_year,
                disc,
                int(car["car_id"]),
                team_name,
                tm_id,
                tm_name,
                sid,
                now,
            ),
        )
        created.append(
            dict(conn.execute("SELECT * FROM career_offers WHERE id = ?", (cur.lastrowid,)).fetchone())
        )

    return created

