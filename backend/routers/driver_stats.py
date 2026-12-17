"""Driver Stats, Global/Per-Track AI Ratings (skilldata.ini read-only), and AI Skill vs. Lap Time Curve."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from backend.db import db_session, get_settings
from backend.owned_content import is_effective_owned
from backend.paint_vault import read_managed_roster_drivers
from backend.skilldata import calculate_ai_spread, lookup_rating, read_skilldata_file

router = APIRouter(prefix="/api/driver-stats", tags=["driver-stats"])


def build_skill_lap_curve(
    conn: sqlite3.Connection,
    *,
    car_id: int,
    track_id: int,
    round_id: int | None = None,
) -> dict[str, Any]:
    """Build AI Skill % vs. Best Lap Time data points for a car+track (or a specific round)."""
    cfg = get_settings(conn)
    airosters_dir = Path(cfg["iracing_docs_dir"]) / "airosters"

    params: list[Any] = []
    if round_id is not None:
        where_clause = "r.id = ?"
        params.append(int(round_id))
    else:
        where_clause = "c.car_id = ? AND r.track_id = ?"
        params.extend([int(car_id), int(track_id)])

    rows = conn.execute(
        f"""
        SELECT sr.driver_name, sr.is_player, sr.position, sr.best_lap_ms,
               c.id AS championship_id, c.managed_roster_name, c.career_id,
               r.ai_min_skill, r.ai_max_skill, r.ai_override_min, r.ai_override_max,
               r.round_number, r.round_date, r.track_name, c.car_name
        FROM session_results sr
        JOIN sessions s ON s.id = sr.session_id
        JOIN rounds r ON r.id = sr.round_id
        JOIN championships c ON c.id = sr.championship_id
        WHERE {where_clause}
          AND s.session_type = 6
          AND sr.best_lap_ms IS NOT NULL
          AND sr.best_lap_ms > 0
        ORDER BY r.id DESC, sr.best_lap_ms ASC
        """,
        params,
    ).fetchall()

    if not rows:
        return {
            "car_id": car_id,
            "track_id": track_id,
            "points": [],
            "player_best_ms": None,
            "player_est_skill": None,
            "trend": None,
        }

    # Cache roster skill lookups & world_drivers lookups per championship
    roster_skill_cache: dict[str, dict[str, float]] = {}
    world_skill_cache: dict[int, dict[str, float]] = {}

    def _get_roster_skills(rname: str | None) -> dict[str, float]:
        key = rname or ""
        if key not in roster_skill_cache:
            m: dict[str, float] = {}
            if key:
                for d in read_managed_roster_drivers(airosters_dir, key):
                    dn = str(d.get("driverName") or "").strip().lower()
                    sk = d.get("driverSkill")
                    if dn and sk is not None:
                        try:
                            m[dn] = float(sk)
                        except (TypeError, ValueError):
                            pass
            roster_skill_cache[key] = m
        return roster_skill_cache[key]

    def _get_world_skills(cid: int | None) -> dict[str, float]:
        if cid is None:
            return {}
        cid_i = int(cid)
        if cid_i not in world_skill_cache:
            wrows = conn.execute(
                "SELECT full_name, skill FROM world_drivers WHERE career_id = ?", (cid_i,)
            ).fetchall()
            world_skill_cache[cid_i] = {
                str(w["full_name"]).strip().lower(): float(w["skill"]) for w in wrows
            }
        return world_skill_cache[cid_i]

    points: list[dict[str, Any]] = []
    player_best_ms: float | None = None
    player_label: str | None = None

    total_rows = len(rows)
    for idx, r in enumerate(rows):
        lap_ms = float(r["best_lap_ms"])
        if r["is_player"]:
            if player_best_ms is None or lap_ms < player_best_ms:
                player_best_ms = lap_ms
                player_label = str(r["driver_name"])
            continue

        dkey = str(r["driver_name"]).strip().lower()
        rmap = _get_roster_skills(r["managed_roster_name"])
        wmap = _get_world_skills(r["career_id"])
        skill = rmap.get(dkey) or wmap.get(dkey)
        if skill is None:
            lo = float(r["ai_override_min"] or r["ai_min_skill"] or 45.0)
            hi = float(r["ai_override_max"] or r["ai_max_skill"] or 75.0)
            frac = 1.0 - (idx / max(1, total_rows - 1))
            skill = round(lo + (hi - lo) * frac, 1)

        points.append(
            {
                "driver_name": str(r["driver_name"]),
                "ai_skill": round(float(skill), 1),
                "best_lap_ms": round(lap_ms, 1),
                "position": int(r["position"]),
                "round_number": int(r["round_number"]),
            }
        )

    # Fit linear trendline: lap_ms = a + b * ai_skill (negative slope = higher skill -> faster lap)
    trend = None
    player_est_skill = None
    if len(points) >= 3:
        xs = [p["ai_skill"] for p in points]
        ys = [p["best_lap_ms"] for p in points]
        x_mean = sum(xs) / len(xs)
        y_mean = sum(ys) / len(ys)
        denom = sum((x - x_mean) ** 2 for x in xs)
        if denom > 1e-6:
            slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denom
            intercept = y_mean - slope * x_mean
            x_min, x_max = min(xs), max(xs)
            trend = {
                "x1": round(x_min, 1),
                "y1_ms": round(intercept + slope * x_min, 1),
                "x2": round(x_max, 1),
                "y2_ms": round(intercept + slope * x_max, 1),
            }
            if player_best_ms is not None and abs(slope) > 1.0:
                est = (player_best_ms - intercept) / slope
                player_est_skill = round(max(1.0, min(125.0, est)), 1)

    return {
        "car_id": car_id,
        "track_id": track_id,
        "car_name": str(rows[0]["car_name"]),
        "track_name": str(rows[0]["track_name"]),
        "points": points,
        "player_best_ms": round(player_best_ms, 1) if player_best_ms is not None else None,
        "player_name": player_label,
        "player_est_skill": player_est_skill,
        "trend": trend,
    }


@router.get("")
def get_driver_stats() -> dict[str, Any]:
    """Return global & per-track AI ratings from read-only skilldata.ini, track records, and pace curve combos."""
    with db_session() as conn:
        cfg = get_settings(conn)
        skill_path = Path(cfg["iracing_docs_dir"]) / "skilldata.ini"
        parsed_skill = read_skilldata_file(skill_path)

        low_off = int(cfg.get("ai_low_offset", -7))
        high_off = int(cfg.get("ai_high_offset", 8))

        tracks_by_key = {
            str(t["skill_data_track_key"]).strip().lower(): dict(t)
            for t in conn.execute("SELECT track_id, display_name, skill_data_track_key FROM tracks").fetchall()
        }

        # Aggregate race counts per car from confirmed session_results
        race_stats_rows = conn.execute(
            """
            SELECT c.car_id,
                   COUNT(*) AS races,
                   SUM(CASE WHEN sr.position = 1 THEN 1 ELSE 0 END) AS wins,
                   SUM(CASE WHEN sr.position <= 3 THEN 1 ELSE 0 END) AS podiums
            FROM session_results sr
            JOIN sessions s ON s.id = sr.session_id
            JOIN championships c ON c.id = sr.championship_id
            WHERE sr.is_player = 1 AND s.session_type = 6
            GROUP BY c.car_id
            """
        ).fetchall()
        race_stats = {int(r["car_id"]): dict(r) for r in race_stats_rows}

        # Latest sqlite baselines by car_path
        sqlite_baselines: dict[str, dict[str, Any]] = {}
        for b in conn.execute(
            "SELECT car_path, track_key, rating, source, recorded_at FROM skill_baselines ORDER BY id DESC"
        ).fetchall():
            cp = str(b["car_path"]).strip().lower()
            if cp not in sqlite_baselines:
                sqlite_baselines[cp] = dict(b)

        car_rows = conn.execute("SELECT * FROM cars ORDER BY car_name ASC").fetchall()
        driven_cars: list[dict[str, Any]] = []
        total_track_entries = 0

        for car in car_rows:
            cp = str(car["car_path"]).strip().lower()
            sec = parsed_skill.get(cp, {})
            sb = sqlite_baselines.get(cp)
            rstat = race_stats.get(int(car["car_id"]))
            if not sec and not sb and not rstat:
                continue

            global_rating, src_key = lookup_rating(parsed_skill, cp)
            if global_rating is None and sb:
                global_rating = float(sb["rating"])
                src_key = f"sqlite:{sb['track_key']}"

            spread = (
                calculate_ai_spread(global_rating, low_off, high_off, src_key or "__all").__dict__
                if global_rating is not None
                else None
            )

            track_ratings = []
            for k, val in sorted(sec.items()):
                if k.startswith("_"):
                    continue
                tmeta = tracks_by_key.get(k)
                track_ratings.append(
                    {
                        "track_key": k,
                        "track_id": tmeta["track_id"] if tmeta else None,
                        "track_name": tmeta["display_name"] if tmeta else k,
                        "rating": round(float(val), 3),
                    }
                )
            total_track_entries += len(track_ratings)

            driven_cars.append(
                {
                    "car_id": int(car["car_id"]),
                    "car_name": str(car["car_name"]),
                    "car_path": str(car["car_path"]),
                    "car_type": str(car["car_type"] or "Sports Car / GT"),
                    "discipline": str(car["discipline"] or "Road"),
                    "license_tier": str(car["license_tier"] or "D"),
                    "effective_owned": is_effective_owned(car["installed"], car["owned_override"]),
                    "global_rating": round(float(global_rating), 2) if global_rating is not None else None,
                    "all_rating": round(float(sec["__all"]), 2) if "__all" in sec else None,
                    "road_rating": round(float(sec["_road_course"]), 2) if "_road_course" in sec else None,
                    "rating_source": src_key,
                    "spread": spread,
                    "track_ratings": track_ratings,
                    "races": int(rstat["races"]) if rstat else 0,
                    "wins": int(rstat["wins"]) if rstat else 0,
                    "podiums": int(rstat["podiums"]) if rstat else 0,
                }
            )

        driven_cars.sort(
            key=lambda x: (
                -(x["global_rating"] or 0.0),
                -x["races"],
                x["car_name"],
            )
        )

        # All Personal Track Records across Car + Track combinations
        rec_rows = conn.execute(
            """
            SELECT c.car_id, c.car_name, r.track_id, r.track_name,
                   MIN(sr.best_lap_ms) AS best_lap_ms,
                   s.session_type, c.season_year, c.name AS championship_name
            FROM session_results sr
            JOIN sessions s ON s.id = sr.session_id
            JOIN rounds r ON r.id = sr.round_id
            JOIN championships c ON c.id = sr.championship_id
            WHERE sr.is_player = 1
              AND sr.best_lap_ms IS NOT NULL
              AND sr.best_lap_ms > 0
            GROUP BY c.car_id, r.track_id
            ORDER BY c.car_name ASC, r.track_name ASC
            """
        ).fetchall()
        track_records = [
            {
                "car_id": int(x["car_id"]),
                "car_name": str(x["car_name"]),
                "track_id": int(x["track_id"]),
                "track_name": str(x["track_name"]),
                "best_lap_ms": float(x["best_lap_ms"]),
                "session_label": "Quali" if int(x["session_type"]) == 5 else "Race",
                "season_year": int(x["season_year"] or 2026),
                "championship_name": str(x["championship_name"]),
            }
            for x in rec_rows
        ]

        # Car+Track combinations that have AI Race pace data for the Skill % vs Laptime curve
        combo_rows = conn.execute(
            """
            SELECT c.car_id, c.car_name, r.track_id, r.track_name, COUNT(*) AS samples
            FROM session_results sr
            JOIN sessions s ON s.id = sr.session_id
            JOIN rounds r ON r.id = sr.round_id
            JOIN championships c ON c.id = sr.championship_id
            WHERE s.session_type = 6
              AND sr.best_lap_ms IS NOT NULL
              AND sr.best_lap_ms > 0
            GROUP BY c.car_id, r.track_id
            HAVING samples >= 3
            ORDER BY samples DESC, c.car_name ASC
            """
        ).fetchall()
        curve_combos = [dict(x) for x in combo_rows]

        rated_vals = [c["global_rating"] for c in driven_cars if c["global_rating"] is not None]
        avg_global = round(sum(rated_vals) / len(rated_vals), 1) if rated_vals else None

        return {
            "skilldata_exists": skill_path.exists(),
            "ai_offsets": {"low": low_off, "high": high_off},
            "summary": {
                "cars_driven": len(driven_cars),
                "avg_global_rating": avg_global,
                "track_entries": total_track_entries,
                "track_records": len(track_records),
            },
            "cars": driven_cars,
            "track_records": track_records,
            "curve_combos": curve_combos,
        }


@router.get("/curve")
def get_skill_lap_curve(
    car_id: int = Query(...),
    track_id: int = Query(...),
) -> dict[str, Any]:
    """Return AI Skill % vs. Best Lap Time scatter + trendline for a given Car + Track."""
    with db_session() as conn:
        return build_skill_lap_curve(conn, car_id=car_id, track_id=track_id)
