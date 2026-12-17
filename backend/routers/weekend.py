"""Race Weekend Two-Launch Flow: Practice (Launch 1) -> Sync/Skip -> AI Override -> Quali+Race (Launch 2)."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.career_engine import award_career_race_payout
from backend.db import db_session, get_settings, utc_now_iso
from backend.file_safety import atomic_write_json, safe_delete_file, safe_read_json
from backend.livery_colors import build_roster_livery_map
from backend.master_data import MASTER_SERIES
from backend.paint_vault import count_roster_drivers, read_managed_roster_drivers
from backend.points import get_points_table, score_position
from backend.race_report import generate_race_report
from backend.results_parser import parse_season_results_file
from backend.routers.championships import compute_standings
from backend.season_builder import build_season_json, sanitize_iracing_season_name
from backend.skilldata import calculate_ai_spread, lookup_rating, read_skilldata_file
from backend.telemetry_listener import (
    is_iracing_sim_running,
    launch_iracing_ui,
    telemetry_recorder,
)

router = APIRouter(prefix="/api/weekend", tags=["weekend"])


class LaunchOptions(BaseModel):
    launch_iracing_ui: bool = False
    start_watcher: bool = False
    grid_mode: str = "quali"  # "quali" | "prev_results" | "reverse_top8" | "reverse_top10"
    session_key: str | None = None
    skip_all: bool = False


def _apply_grid_order(rows: list[dict[str, Any]], grid_mode: str) -> list[dict[str, Any]]:
    """Reorder race results list according to grid_mode."""
    ordered = list(rows)
    if grid_mode == "reverse_top8":
        n = min(8, len(ordered))
        return list(reversed(ordered[:n])) + ordered[n:]
    if grid_mode == "reverse_top10":
        n = min(10, len(ordered))
        return list(reversed(ordered[:n])) + ordered[n:]
    return ordered


def _get_prev_race_grid_source(
    conn: Any, champ_id: int, round_number: int, track_id: int, series_id: str | None = None
) -> dict[str, Any] | None:
    """Return the most recent completed race in this championship for building a Race 2/3 grid."""
    prev_rnd = conn.execute(
        """
        SELECT id, round_number, track_id, track_name
        FROM rounds
        WHERE championship_id = ? AND round_number < ? AND status = 'completed'
        ORDER BY round_number DESC
        LIMIT 1
        """,
        (champ_id, round_number),
    ).fetchone()
    if not prev_rnd:
        return None
    sess = conn.execute(
        "SELECT id FROM sessions WHERE round_id = ? AND session_type = 6 ORDER BY id DESC LIMIT 1",
        (prev_rnd["id"],),
    ).fetchone()
    if not sess:
        return None
    rows = conn.execute(
        """
        SELECT driver_name, car_number, is_player, position
        FROM session_results
        WHERE session_id = ?
        ORDER BY position ASC
        """,
        (sess["id"],),
    ).fetchall()
    if not rows:
        return None
    row_dicts = [dict(r) for r in rows]

    def _player_pos_for(mode: str) -> int:
        seq = _apply_grid_order(row_dicts, mode)
        for idx, entry in enumerate(seq, start=1):
            if int(entry.get("is_player") or 0) == 1:
                return idx
        return len(seq) + 1

    same_track = int(prev_rnd["track_id"]) == int(track_id)
    default_grid_mode = "quali"
    if same_track and series_id:
        series_meta = next((s for s in MASTER_SERIES if s.get("series_id") == series_id), None)
        if series_meta and series_meta.get("default_race2_grid_mode") in {
            "quali",
            "prev_results",
            "reverse_top8",
            "reverse_top10",
        }:
            default_grid_mode = str(series_meta["default_race2_grid_mode"])

    return {
        "prev_round_id": int(prev_rnd["id"]),
        "prev_round_number": int(prev_rnd["round_number"]),
        "prev_track_name": str(prev_rnd["track_name"]),
        "same_track": same_track,
        "default_grid_mode": default_grid_mode,
        "results": row_dicts,
        "player_grid_positions": {
            "prev_results": _player_pos_for("prev_results"),
            "reverse_top8": _player_pos_for("reverse_top8"),
            "reverse_top10": _player_pos_for("reverse_top10"),
        },
    }


def _reorder_managed_roster_for_grid(
    airosters_dir: Path, roster_name: str, ordered_grid: list[dict[str, Any]]
) -> None:
    """Reorder drivers[] in managed roster.json to match the non-player Race 2/3 starting grid."""
    roster_file = airosters_dir / roster_name / "roster.json"
    if not roster_file.exists():
        return
    try:
        data = safe_read_json(roster_file)
    except Exception:
        return
    drivers = data.get("drivers") or []
    if not drivers:
        return

    by_name: dict[str, dict[str, Any]] = {}
    for d in drivers:
        key = str(d.get("driverName") or "").strip().lower()
        if key and key not in by_name:
            by_name[key] = d

    reordered: list[dict[str, Any]] = []
    used_keys: set[str] = set()
    for entry in ordered_grid:
        if int(entry.get("is_player") or 0) == 1:
            continue
        key = str(entry.get("driver_name") or "").strip().lower()
        if key in by_name and key not in used_keys:
            reordered.append(by_name[key])
            used_keys.add(key)

    # Append any remaining drivers not matched by name so no AI car is ever dropped
    for d in drivers:
        key = str(d.get("driverName") or "").strip().lower()
        if key not in used_keys:
            reordered.append(d)
            used_keys.add(key)

    data["drivers"] = reordered
    atomic_write_json(roster_file, data, backup=False)


class AiOverrideRequest(BaseModel):
    min_skill: int = Field(ge=1, le=125)
    max_skill: int = Field(ge=1, le=125)


def _sanitize_season_filename(season_name: str) -> str:
    """Match iRacing's filename for a season's display name."""
    return sanitize_iracing_season_name(season_name)


def _candidate_season_files(
    primary_path: Path | None, aiseasons_dir: Path, season_name: str
) -> list[Path]:
    """Return candidate paths where iRacing may have written results.

    iRacing saves updated AI season results under `<season name>.json` rather than
    preserving CareerHQ's original `CareerHQ_C#_R#_Practice.json` filename, and may
    strip or normalize non-ASCII punctuation (like em-dashes) in track names.
    """
    candidates: list[Path] = []
    safe_named = aiseasons_dir / f"{_sanitize_season_filename(season_name)}.json"
    candidates.append(safe_named)
    # Also match any file starting with the round/phase prefix (e.g. "CareerHQ R2 Practice - ")
    prefix = season_name.split(" - ")[0].strip() if " - " in season_name else ""
    if prefix and aiseasons_dir.exists():
        for match in sorted(
            aiseasons_dir.glob(f"{prefix}*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        ):
            if match not in candidates:
                candidates.append(match)
    if primary_path is not None and primary_path not in candidates:
        candidates.append(primary_path)
    return candidates


def _pick_season_file_with_results(candidates: list[Path]) -> Path | None:
    """Prefer whichever existing candidate JSON actually contains session_results."""
    first_existing: Path | None = None
    for p in candidates:
        if not p.exists():
            continue
        if first_existing is None:
            first_existing = p
        try:
            data = safe_read_json(p)
            events = data.get("events") or []
            if events and ((events[0].get("results") or {}).get("session_results") or []):
                return p
        except Exception:
            continue
    return first_existing


def _extract_quali_results(season_path: Path) -> list[dict[str, Any]]:
    """Read Qualifying (simsession_type=5) results from updated iRacing season JSON if present."""
    if not season_path.exists():
        return []
    try:
        data = safe_read_json(season_path)
    except Exception:
        return []
    events = data.get("events") or []
    if not events:
        return []
    results_block = events[0].get("results") or {}
    sessions = results_block.get("session_results") or []
    for s in sessions:
        if int(s.get("simsession_type") or s.get("type") or 0) == 5:
            out = []
            for row in s.get("results") or []:
                pos0 = int(row.get("position", 0))
                best_ms = row.get("best_lap_time")
                out.append(
                    {
                        "id": int(row.get("id", 0)),
                        "cust_id": int(row.get("cust_id", 0)),
                        "position": pos0 + 1,
                        "finish_position_in_class": pos0 + 1,
                        "starting_position": pos0 + 1,
                        "driver_name": str(row.get("display_name") or "Driver"),
                        "car_number": str(row.get("carNumber") or ""),
                        "car_id": int(row.get("car_id") or 0),
                        "car_class_id": int(row.get("car_class_id") or 0),
                        "is_player": int(row.get("id", 0)) == 1,
                        "best_lap_ms": float(best_ms)
                        if best_ms is not None and float(best_ms) > 0
                        else None,
                        "laps_complete": int(row.get("laps_complete") or 0),
                        "incidents": int(row.get("incidents") or 0),
                        "laps_lead": 0,
                        "reason_out": str(row.get("reason_out") or "Running"),
                    }
                )
            out.sort(key=lambda x: x["position"])
            return out
    return []


def _ensure_weekend_sessions(rnd: dict[str, Any]) -> list[dict[str, Any]]:
    """Load weekend_sessions_json or synthesize a legacy [Practice, Qualifying, Race] list."""
    raw = rnd.get("weekend_sessions_json")
    if raw:
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(parsed, list) and len(parsed) > 0:
                return parsed
        except Exception:
            pass

    w_obj = json.loads(rnd["weather_json"]) if rnd.get("weather_json") else None
    w_sum = str(rnd.get("weather_summary") or "")
    r_status = str(rnd.get("status") or "upcoming")
    prac_res = (
        json.loads(rnd["practice_results_json"])
        if rnd.get("practice_results_json")
        else []
    )
    sessions: list[dict[str, Any]] = []
    if int(rnd.get("practice_min") or 0) > 0:
        p_status = (
            "completed"
            if r_status in {"practice_synced", "quali_launched", "quali_synced", "race_launched", "pending_confirm", "completed"}
            else "skipped"
            if r_status == "practice_skipped"
            else "launched"
            if r_status == "practice_launched"
            else "upcoming"
        )
        sessions.append(
            {
                "key": "fp1",
                "label": "Practice",
                "kind": "practice",
                "day_offset": -1,
                "date": rnd.get("round_date"),
                "tod": rnd.get("tod") or "Afternoon — 14:00",
                "length_min": int(rnd.get("practice_min") or 45),
                "skippable": True,
                "status": p_status,
                "weather": w_obj,
                "weather_summary": w_sum,
                "results": prac_res,
                "temp_file": rnd.get("temp_practice_file"),
            }
        )

    q_res = json.loads(rnd["quali_results_json"]) if rnd.get("quali_results_json") else []
    q_status = (
        "completed"
        if r_status in {"quali_synced", "completed"} or bool(q_res)
        else "launched"
        if r_status == "quali_launched"
        else "upcoming"
    )
    sessions.append(
        {
            "key": "quali",
            "label": "Qualifying",
            "kind": "qualifying",
            "day_offset": -1,
            "date": rnd.get("round_date"),
            "tod": rnd.get("tod") or "Afternoon — 14:00",
            "length_min": int(rnd.get("quali_min") or 15),
            "skippable": False,
            "status": q_status,
            "weather": w_obj,
            "weather_summary": w_sum,
            "results": q_res,
            "temp_file": None,
        }
    )
    race_status = (
        "completed"
        if r_status == "completed"
        else "pending_confirm"
        if r_status == "pending_confirm"
        else "launched"
        if r_status == "race_launched"
        else "upcoming"
    )
    sessions.append(
        {
            "key": "race",
            "label": "Race",
            "kind": "race",
            "day_offset": 0,
            "date": rnd.get("round_date"),
            "tod": rnd.get("tod") or "Afternoon — 14:00",
            "skippable": False,
            "status": race_status,
            "weather": w_obj,
            "weather_summary": w_sum,
            "results": [],
            "temp_file": rnd.get("temp_race_file"),
        }
    )
    return sessions


def _build_knockout_roster(
    airosters_dir: Path,
    base_roster_name: str,
    temp_roster_name: str,
    advancing_ai_names: list[str],
) -> int:
    """Create a temporary filtered AI roster containing only the drivers who advanced to Q2/Q3/Hyperpole."""
    base_dir = airosters_dir / base_roster_name
    base_file = base_dir / "roster.json"
    if not base_file.exists():
        return 0
    data = safe_read_json(base_file)
    drivers = data.get("drivers") or []
    wanted = {n.strip().lower() for n in advancing_ai_names}
    filtered = [
        d for d in drivers if str(d.get("driverName") or "").strip().lower() in wanted
    ]
    if not filtered:
        filtered = drivers[: max(1, len(advancing_ai_names))]

    dest_dir = airosters_dir / temp_roster_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    for d in filtered:
        for key in ("carTgaName", "helmetTgaName", "suitTgaName"):
            tga = str(d.get(key) or "").strip()
            if tga and (base_dir / tga).exists():
                shutil.copy2(str(base_dir / tga), str(dest_dir / tga))
    atomic_write_json(dest_dir / "roster.json", {"drivers": filtered}, backup=False)
    return len(filtered)


def _cleanup_knockout_roster(airosters_dir: Path, temp_roster_name: str) -> None:
    dest_dir = airosters_dir / temp_roster_name
    if dest_dir.exists() and dest_dir.is_dir():
        shutil.rmtree(dest_dir, ignore_errors=True)


def _merge_knockout_quali_grid(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge multi-stage qualifying results (Q1 -> Q2 -> Q3 / Hyperpole) into a final P1..Pn grid."""
    quali_stages = [s for s in sessions if s.get("kind") == "qualifying" and s.get("results")]
    if not quali_stages:
        return []
    # Latest stage sets the front of the grid; earlier stages append everyone eliminated below them
    final_grid: list[dict[str, Any]] = []
    seen: set[str] = set()
    for stage in reversed(quali_stages):
        for row in stage.get("results") or []:
            key = str(row.get("driver_name") or "").strip().lower()
            if key and key not in seen:
                entry = dict(row)
                entry["stage_label"] = stage.get("label") or stage.get("key")
                final_grid.append(entry)
                seen.add(key)
    for idx, entry in enumerate(final_grid, start=1):
        entry["position"] = idx
        entry["finish_position_in_class"] = idx
        entry["starting_position"] = idx
    return final_grid


def _extract_practice_results(season_path: Path) -> list[dict[str, Any]]:
    """Read Practice (simsession_type=3) results from updated practice season JSON if present."""
    if not season_path.exists():
        return []
    try:
        data = safe_read_json(season_path)
    except Exception:
        return []
    events = data.get("events") or []
    if not events:
        return []
    results_block = events[0].get("results") or {}
    sessions = results_block.get("session_results") or []
    for s in sessions:
        if int(s.get("simsession_type") or s.get("type") or 0) == 3:
            out = []
            for row in s.get("results") or []:
                pos0 = int(row.get("position", 0))
                best_ms = row.get("best_lap_time")
                out.append(
                    {
                        "position": pos0 + 1,  # 0-indexed -> 1-indexed
                        "driver_name": str(row.get("display_name") or "Driver"),
                        "car_number": str(row.get("carNumber") or ""),
                        "is_player": int(row.get("id", 0)) == 1,
                        "best_lap_ms": float(best_ms)
                        if best_ms is not None and float(best_ms) > 0
                        else None,
                        "laps_complete": int(row.get("laps_complete") or 0),
                        "incidents": int(row.get("incidents") or 0),
                    }
                )
            out.sort(key=lambda x: x["position"])
            return out
    return []


def _resolve_rating_for_round(conn, docs_dir: Path, car_path: str, track_key: str) -> tuple[float, str]:
    skill_path = docs_dir / "skilldata.ini"
    parsed = read_skilldata_file(skill_path)
    rating, src = lookup_rating(parsed, car_path, track_key)
    if rating is not None and src is not None:
        return float(rating), f"skilldata.ini:{src}"

    # Fallback to SQLite baseline history
    b = conn.execute(
        "SELECT rating, track_key FROM skill_baselines "
        "WHERE LOWER(car_path) = LOWER(?) ORDER BY recorded_at DESC LIMIT 1",
        (car_path,),
    ).fetchone()
    if b:
        return float(b["rating"]), f"sqlite:{b['track_key']}"

    return 50.0, "default:50.0"


def _build_multiclass_season_params(
    champ: Any, airosters_dir: Path
) -> tuple[list[int], int, list[dict[str, Any]] | None]:
    """Return (ai_car_class_ids, user_car_class_id, car_settings) for single-class or multiclass."""
    if not champ["is_multiclass"]:
        return [], 0, None
    user_cls = int(champ["user_car_class_id"] or 0)
    roster_drivers = read_managed_roster_drivers(airosters_dir, champ["managed_roster_name"])
    car_ids_ordered: list[int] = [int(champ["car_id"])]
    class_ids_ordered: list[int] = [user_cls] if user_cls else []

    if champ["multiclass_config_json"]:
        try:
            for item in json.loads(champ["multiclass_config_json"]):
                cid = int(item["car_id"])
                clsid = int(item["class_id"])
                if cid not in car_ids_ordered:
                    car_ids_ordered.append(cid)
                if clsid not in class_ids_ordered:
                    class_ids_ordered.append(clsid)
        except Exception:
            pass

    for d in roster_drivers:
        cid = int(d.get("carId") or 0)
        clsid = int(d.get("carClassId") or 0)
        if cid and cid not in car_ids_ordered:
            car_ids_ordered.append(cid)
        if clsid not in class_ids_ordered:
            class_ids_ordered.append(clsid)

    car_settings = [
        {
            "car_id": cid,
            "max_pct_fuel_fill": 100,
            "max_dry_tire_sets": 0,
        }
        for cid in car_ids_ordered
    ]
    return class_ids_ordered, user_cls, car_settings


def _resolve_authoritative_track_id(conn, rnd: Any) -> int:
    """Resolve current authoritative track_id from tracks table via skill_data_track_key."""
    row = conn.execute(
        "SELECT track_id FROM tracks WHERE LOWER(skill_data_track_key) = LOWER(?) LIMIT 1",
        (rnd["skill_data_track_key"],),
    ).fetchone()
    if row:
        return int(row["track_id"])
    return int(rnd["track_id"])


def _get_round_and_champ(conn, round_id: int):
    rnd = conn.execute(
        """
        SELECT r.*, t.country, t.svg_path
        FROM rounds r
        LEFT JOIN tracks t ON t.track_id = r.track_id
        WHERE r.id = ?
        """,
        (round_id,),
    ).fetchone()
    if not rnd:
        raise HTTPException(status_code=404, detail=f"Round {round_id} not found")
    champ = conn.execute(
        "SELECT * FROM championships WHERE id = ?", (rnd["championship_id"],)
    ).fetchone()
    if not champ:
        raise HTTPException(status_code=404, detail="Championship not found")
    return rnd, champ


@router.get("/{round_id}")
def get_weekend_state(round_id: int) -> dict[str, Any]:
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        rd = dict(rnd)
        rd["weather"] = json.loads(rd["weather_json"]) if rd.get("weather_json") else None
        rd["practice_results"] = (
            json.loads(rd["practice_results_json"])
            if rd.get("practice_results_json")
            else []
        )
        rd["pending_results"] = (
            json.loads(rd["pending_results_json"])
            if rd.get("pending_results_json")
            else None
        )

        # Load official quali & race results if completed
        quali_results = []
        race_results = []
        lap_telemetry = []
        if rd["status"] == "completed":
            q_rows = conn.execute(
                """
                SELECT sr.* FROM session_results sr
                JOIN sessions s ON s.id = sr.session_id
                WHERE sr.round_id = ? AND s.session_type = 5
                ORDER BY sr.position ASC
                """,
                (round_id,),
            ).fetchall()
            r_rows = conn.execute(
                """
                SELECT sr.* FROM session_results sr
                JOIN sessions s ON s.id = sr.session_id
                WHERE sr.round_id = ? AND s.session_type = 6
                ORDER BY sr.position ASC
                """,
                (round_id,),
            ).fetchall()
            t_rows = conn.execute(
                "SELECT * FROM lap_telemetry WHERE round_id = ? ORDER BY lap_number ASC, running_position ASC",
                (round_id,),
            ).fetchall()
            quali_results = [dict(x) for x in q_rows]
            race_results = [dict(x) for x in r_rows]
            lap_telemetry = [dict(x) for x in t_rows]

        eff_min = rd["ai_override_min"] if rd["ai_override_min"] is not None else rd["ai_min_skill"]
        eff_max = rd["ai_override_max"] if rd["ai_override_max"] is not None else rd["ai_max_skill"]

        # Build Competing Grid (roster + player, sorted by car # before R1 or standings after R1)
        cfg = get_settings(conn)
        airosters_dir = Path(cfg["iracing_docs_dir"]) / "airosters"
        roster_drivers = read_managed_roster_drivers(airosters_dir, champ["managed_roster_name"])
        livery_map = build_roster_livery_map(
            roster_drivers, airosters_dir / champ["managed_roster_name"]
        )
        player_livery = ["#2276c3", "#ffffff", "#e8521a"]
        for qr in quali_results:
            qr["livery_colors"] = (
                player_livery
                if qr.get("is_player")
                else livery_map.get(str(qr["driver_name"]).lower(), ["#e8521a", "#ffffff", "#141921"])
            )
        for rr in race_results:
            rr["livery_colors"] = (
                player_livery
                if rr.get("is_player")
                else livery_map.get(str(rr["driver_name"]).lower(), ["#e8521a", "#ffffff", "#141921"])
            )
        completed_rounds_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rounds WHERE championship_id = ? AND status = 'completed'",
            (champ["id"],),
        ).fetchone()["cnt"]
        has_completed_rounds = completed_rounds_count > 0

        standings_info = compute_standings(conn, champ["id"]) if has_completed_rounds else {"standings": []}
        st_by_name = {s["driver_name"].lower(): s for s in standings_info["standings"]}
        player_st = next((s for s in standings_info["standings"] if s["is_player"]), None)
        player_display = (
            player_st["driver_name"]
            if player_st
            else (cfg.get("player_name") or "You")
        )

        # Build car_id -> car_name lookup for class labels
        car_name_map = {
            r["car_id"]: r["car_name"]
            for r in conn.execute("SELECT car_id, car_name FROM cars").fetchall()
        }

        grid: list[dict[str, Any]] = []
        # Player entry
        p_entry = {
            "driver_name": player_display,
            "car_number": "1",
            "is_player": True,
            "livery_colors": player_livery,
            "car_id": champ["car_id"],
            "car_class_id": int(champ["user_car_class_id"] or 0),
            "class_name": car_name_map.get(champ["car_id"], champ["car_name"]),
            "position": player_st["position"] if player_st else None,
            "points": player_st["points"] if player_st else 0.0,
            "wins": player_st["wins"] if player_st else 0,
            "podiums": player_st["podiums"] if player_st else 0,
            "poles": player_st["poles"] if player_st else 0,
            "fastest_laps": player_st["fastest_laps"] if player_st else 0,
        }
        grid.append(p_entry)

        rivalry_map: dict[str, dict[str, int]] = {}
        world_driver_id_map: dict[str, int] = {}
        teammate_lower = (champ["teammate_name"] or "").strip().lower() if "teammate_name" in champ.keys() else ""
        if champ["career_id"] is not None:
            from backend.world_engine import build_career_rivalry_map

            rivalry_map = build_career_rivalry_map(conn, int(champ["career_id"]))
            for wd in conn.execute(
                "SELECT id, full_name FROM world_drivers WHERE career_id = ?",
                (int(champ["career_id"]),),
            ).fetchall():
                world_driver_id_map[str(wd["full_name"]).strip().lower()] = int(wd["id"])

        for idx, drv in enumerate(roster_drivers):
            dname = str(drv.get("driverName") or f"Driver {idx + 1}")
            st_row = st_by_name.get(dname.lower())
            cid = int(drv.get("carId") or champ["car_id"])
            c_cls = int(drv.get("carClassId") or 0)
            grid.append(
                {
                    "driver_name": dname,
                    "car_number": str(drv.get("carNumber") or ""),
                    "is_player": False,
                    "is_teammate": bool(teammate_lower and dname.lower() == teammate_lower),
                    "world_driver_id": world_driver_id_map.get(dname.strip().lower()),
                    "roster_stats": {
                        "skill": drv.get("driverSkill"),
                        "aggression": drv.get("driverAggression"),
                        "optimism": drv.get("driverOptimism"),
                        "smoothness": drv.get("driverSmoothness"),
                        "age": drv.get("driverAge"),
                    },
                    "rivalry": rivalry_map.get(dname.lower()),
                    "livery_colors": livery_map.get(dname.lower(), ["#e8521a", "#ffffff", "#141921"]),
                    "car_id": cid,
                    "car_class_id": c_cls,
                    "class_name": car_name_map.get(cid, champ["car_name"]),
                    "position": st_row["position"] if st_row else None,
                    "points": st_row["points"] if st_row else 0.0,
                    "wins": st_row["wins"] if st_row else 0,
                    "podiums": st_row["podiums"] if st_row else 0,
                    "poles": st_row["poles"] if st_row else 0,
                    "fastest_laps": st_row["fastest_laps"] if st_row else 0,
                }
            )

        if has_completed_rounds:
            grid.sort(
                key=lambda x: (
                    x["position"] if x["position"] is not None else 9999,
                    -x["points"],
                    x["driver_name"],
                )
            )
        else:
            def _num_key(item: dict[str, Any]) -> tuple[int, str]:
                try:
                    return (int(item["car_number"]), item["driver_name"])
                except (TypeError, ValueError):
                    return (9999, item["driver_name"])

            grid.sort(key=_num_key)

        from backend.career_immersion import get_personal_track_record
        from backend.routers.driver_stats import build_skill_lap_curve

        track_record = get_personal_track_record(conn, int(champ["car_id"]), int(rd["track_id"]))
        skill_lap_curve = (
            build_skill_lap_curve(
                conn,
                car_id=int(champ["car_id"]),
                track_id=int(rd["track_id"]),
                round_id=round_id,
            )
            if rd["status"] == "completed"
            else None
        )

        prev_race_grid_source = _get_prev_race_grid_source(
            conn, int(champ["id"]), int(rd["round_number"]), int(rd["track_id"]), champ["series_id"]
        )
        weekend_sessions = _ensure_weekend_sessions(rd)
        # Keep race/quali results visible inside session objects once completed
        if rd["status"] == "completed":
            for ws in weekend_sessions:
                if ws.get("kind") == "race":
                    ws["status"] = "completed"
                elif ws.get("kind") == "qualifying" and not ws.get("results") and quali_results:
                    ws["status"] = "completed"
                    ws["results"] = quali_results
        locked_quali_grid = (
            json.loads(rd["quali_results_json"])
            if rd.get("quali_results_json")
            else []
        )

        return {
            "round": rd,
            "championship": dict(champ),
            "effective_ai": {
                "min_skill": eff_min,
                "max_skill": eff_max,
                "is_overridden": rd["ai_override_min"] is not None,
            },
            "personal_track_record": track_record,
            "skill_lap_curve": skill_lap_curve,
            "quali_results": quali_results,
            "race_results": race_results,
            "lap_telemetry": lap_telemetry,
            "competing_grid": grid,
            "has_completed_rounds": has_completed_rounds,
            "prev_race_grid_source": prev_race_grid_source,
            "weekend_sessions": weekend_sessions,
            "locked_quali_grid": locked_quali_grid,
            "dev_mode": bool(cfg.get("dev_mode", False)),
            "helper": {
                "sim_running": is_iracing_sim_running(),
                "recorder": telemetry_recorder.get_snapshot(),
            },
        }


def _on_iracing_sim_exit(round_id: int, phase: str) -> None:
    """Safe Autosync triggered when iRacingSim64DX11.exe exits.

    - Checks autosync_enabled in Settings.
    - Practice: only auto-syncs if Practice session results exist in temp_practice_file.
    - Race: calls sync_race_results(), which rejects interrupted/unofficial races and stages
      completed races into 'pending_confirm' for user review (never auto-commits).
    """
    import time

    # Wait up to 8s for iRacing UI to flush the updated <season name>.json after sim exit
    for _ in range(8):
        time.sleep(1.0)
        try:
            with db_session() as conn:
                cfg = get_settings(conn)
                if not cfg.get("autosync_enabled", True):
                    return
                rnd = conn.execute(
                    "SELECT status, round_number, track_name, temp_practice_file, temp_race_file FROM rounds WHERE id = ?",
                    (round_id,),
                ).fetchone()
                if not rnd:
                    return
                status = rnd["status"]
                t_prac = rnd["temp_practice_file"]
                t_race = rnd["temp_race_file"]
                aiseasons_dir = Path(cfg["iracing_docs_dir"]) / "aiseasons"
                prac_name = f"CareerHQ R{rnd['round_number']} Practice - {rnd['track_name']}"
                race_name = f"CareerHQ R{rnd['round_number']} Race - {rnd['track_name']}"

            if phase == "practice" and status == "practice_launched" and t_prac:
                prac_cands = _candidate_season_files(Path(t_prac), aiseasons_dir, prac_name)
                picked = _pick_season_file_with_results(prac_cands)
                if picked and _extract_practice_results(picked):
                    sync_practice(round_id)
                    return
            elif phase == "quali" and status == "quali_launched":
                sync_quali(round_id)
                return
            elif phase == "race" and status == "race_launched" and t_race:
                race_cands = _candidate_season_files(Path(t_race), aiseasons_dir, race_name)
                picked = _pick_season_file_with_results(race_cands)
                if picked:
                    sync_race_results(round_id)
                    return
            else:
                return
        except Exception:
            return


@router.post("/{round_id}/launch-practice")
def launch_practice(round_id: int, body: LaunchOptions | None = None) -> dict[str, Any]:
    """Launch Practice session (FP1 / FP2 / FP3 / FP4): writes practice-only season JSON (subsessions:[3], Adaptive AI High)."""
    opts = body or LaunchOptions()
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        cfg = get_settings(conn)
        car = conn.execute(
            "SELECT * FROM cars WHERE car_id = ?", (champ["car_id"],)
        ).fetchone()
        docs_dir = Path(cfg["iracing_docs_dir"])
        aiseasons_dir = docs_dir / "aiseasons"

        sessions = _ensure_weekend_sessions(dict(rnd))
        prac_sessions = [s for s in sessions if s.get("kind") == "practice"]
        target_sess = None
        if opts.session_key:
            target_sess = next((s for s in prac_sessions if s.get("key") == opts.session_key), None)
        if not target_sess:
            target_sess = next(
                (s for s in prac_sessions if s.get("status") not in {"completed", "skipped"}),
                prac_sessions[0] if prac_sessions else None,
            )

        sess_label = str(target_sess["label"]) if target_sess else "Practice"
        sess_key = str(target_sess["key"]) if target_sess else "fp1"
        sess_len = max(5, int((target_sess or {}).get("length_min") or rnd["practice_min"] or 45))
        weather = (
            target_sess["weather"]
            if target_sess and target_sess.get("weather")
            else (json.loads(rnd["weather_json"]) if rnd["weather_json"] else None)
        )
        ai_count = count_roster_drivers(docs_dir / "airosters", champ["managed_roster_name"])
        mc_class_ids, mc_user_cls, mc_car_settings = _build_multiclass_season_params(
            champ, docs_dir / "airosters"
        )
        season_name = f"CareerHQ R{rnd['round_number']} {sess_label} - {rnd['track_name']}"
        payload = build_season_json(
            name=season_name,
            car_id=champ["car_id"],
            category_id=car["category_id"] if car else 6,
            roster_name=champ["managed_roster_name"],
            track_id=_resolve_authoritative_track_id(conn, rnd),
            mode="practice",
            practice_length=sess_len,
            qualify_length=int(rnd["quali_min"] or 15),
            qualify_laps=int(rnd["quali_laps"] or 3),
            race_length_type=3 if rnd["race_type"] == "distance" else 2,
            race_laps=int(rnd["race_laps_calc"] or 15),
            race_length=int(rnd["race_value"] or 30),
            ai_driver_count=ai_count if ai_count > 0 else 20,
            weather=weather,
            ai_car_class_ids=mc_class_ids,
            user_car_class_id=mc_user_cls,
            car_settings=mc_car_settings,
        )

        season_file = (
            aiseasons_dir / f"CareerHQ_C{champ['id']}_R{rnd['round_number']}_Practice.json"
            if sess_key == "fp1"
            else aiseasons_dir / f"CareerHQ_C{champ['id']}_R{rnd['round_number']}_{sess_key}_Practice.json"
        )
        atomic_write_json(season_file, payload, backup=True)

        if target_sess:
            target_sess["status"] = "launched"
            target_sess["temp_file"] = str(season_file)
            target_sess["season_name"] = payload["name"]

        conn.execute(
            "UPDATE rounds SET status = 'practice_launched', temp_practice_file = ?, weekend_sessions_json = ? WHERE id = ?",
            (str(season_file), json.dumps(sessions), round_id),
        )

        ui_launched = False
        if opts.launch_iracing_ui:
            ui_launched = launch_iracing_ui(cfg["iracing_install_dir"])
        if opts.start_watcher:
            telemetry_recorder.start(round_id, "practice", on_sim_exit=_on_iracing_sim_exit)

        return {
            "round_id": round_id,
            "session_key": sess_key,
            "session_label": sess_label,
            "season_file": str(season_file),
            "season_name": payload["name"],
            "ui_launched": ui_launched,
            "mode": "practice",
        }


@router.post("/{round_id}/sync-practice")
def sync_practice(round_id: int, body: LaunchOptions | None = None) -> dict[str, Any]:
    """Read updated per-track skilldata.ini rating, derive fixed AI spread, save FP classification, and clean up temp JSON."""
    opts = body or LaunchOptions()
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        cfg = get_settings(conn)
        docs_dir = Path(cfg["iracing_docs_dir"])

        rating, source = _resolve_rating_for_round(
            conn, docs_dir, champ["car_path"], rnd["skill_data_track_key"]
        )
        spread = calculate_ai_spread(
            rating=rating,
            low_offset=int(champ["ai_low_offset"]),
            high_offset=int(champ["ai_high_offset"]),
            source_key=source,
        )

        sessions = _ensure_weekend_sessions(dict(rnd))
        prac_sessions = [s for s in sessions if s.get("kind") == "practice"]
        target_sess = None
        if opts.session_key:
            target_sess = next((s for s in prac_sessions if s.get("key") == opts.session_key), None)
        if not target_sess:
            target_sess = next((s for s in prac_sessions if s.get("status") == "launched"), None)
        if not target_sess and prac_sessions:
            target_sess = next(
                (s for s in prac_sessions if s.get("status") not in {"completed", "skipped"}),
                prac_sessions[0],
            )

        practice_results = []
        temp_deleted = False
        aiseasons_dir = docs_dir / "aiseasons"
        sess_label = str(target_sess["label"]) if target_sess else "Practice"
        prac_season_name = (
            str(target_sess.get("season_name"))
            if target_sess and target_sess.get("season_name")
            else f"CareerHQ R{rnd['round_number']} {sess_label} - {rnd['track_name']}"
        )
        prac_primary_str = (target_sess or {}).get("temp_file") or rnd["temp_practice_file"]
        prac_primary = Path(prac_primary_str) if prac_primary_str else None
        prac_candidates = _candidate_season_files(prac_primary, aiseasons_dir, prac_season_name)
        picked_prac = _pick_season_file_with_results(prac_candidates)
        if picked_prac:
            practice_results = _extract_practice_results(picked_prac)
        for cand in prac_candidates:
            if safe_delete_file(cand):
                temp_deleted = True

        if target_sess:
            target_sess["status"] = "completed"
            target_sess["results"] = practice_results
            target_sess["temp_file"] = None
            target_sess["rating"] = rating
            target_sess["rating_source"] = source

        all_prac_done = all(
            s.get("status") in {"completed", "skipped"} for s in prac_sessions
        )
        next_status = "practice_synced" if all_prac_done else "upcoming"

        now = utc_now_iso()
        conn.execute(
            "INSERT INTO skill_baselines (car_path, track_key, rating, source, recorded_at) VALUES (?, ?, ?, ?, ?)",
            (champ["car_path"].lower(), rnd["skill_data_track_key"].lower(), rating, source, now),
        )
        conn.execute(
            """
            UPDATE rounds
            SET status = ?,
                practice_rating = ?,
                practice_rating_source = ?,
                practice_results_json = ?,
                ai_min_skill = ?,
                ai_max_skill = ?,
                temp_practice_file = NULL,
                weekend_sessions_json = ?
            WHERE id = ?
            """,
            (
                next_status,
                rating,
                source,
                json.dumps(practice_results),
                spread.min_skill,
                spread.max_skill,
                json.dumps(sessions),
                round_id,
            ),
        )

        return {
            "round_id": round_id,
            "session_key": target_sess["key"] if target_sess else "fp1",
            "rating": rating,
            "source": source,
            "spread": spread.__dict__,
            "practice_results": practice_results,
            "all_practices_done": all_prac_done,
            "temp_practice_deleted": temp_deleted,
        }


@router.post("/{round_id}/skip-practice")
def skip_practice(round_id: int, body: LaunchOptions | None = None) -> dict[str, Any]:
    """Skip one Practice session (or all remaining) and derive fixed AI spread from skilldata.ini."""
    opts = body or LaunchOptions()
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        cfg = get_settings(conn)
        docs_dir = Path(cfg["iracing_docs_dir"])

        rating, source = _resolve_rating_for_round(
            conn, docs_dir, champ["car_path"], rnd["skill_data_track_key"]
        )
        spread = calculate_ai_spread(
            rating=rating,
            low_offset=int(champ["ai_low_offset"]),
            high_offset=int(champ["ai_high_offset"]),
            source_key=source,
        )

        if rnd["temp_practice_file"]:
            safe_delete_file(Path(rnd["temp_practice_file"]))

        sessions = _ensure_weekend_sessions(dict(rnd))
        prac_sessions = [s for s in sessions if s.get("kind") == "practice"]
        if opts.skip_all or not opts.session_key:
            for s in prac_sessions:
                if s.get("status") not in {"completed", "skipped"}:
                    if s.get("temp_file"):
                        safe_delete_file(Path(s["temp_file"]))
                        s["temp_file"] = None
                    s["status"] = "skipped"
        else:
            for s in prac_sessions:
                if s.get("key") == opts.session_key and s.get("status") != "completed":
                    if s.get("temp_file"):
                        safe_delete_file(Path(s["temp_file"]))
                        s["temp_file"] = None
                    s["status"] = "skipped"

        all_prac_done = all(s.get("status") in {"completed", "skipped"} for s in prac_sessions)
        any_completed = any(s.get("status") == "completed" for s in prac_sessions)
        next_status = (
            ("practice_synced" if any_completed else "practice_skipped")
            if all_prac_done
            else "upcoming"
        )

        conn.execute(
            """
            UPDATE rounds
            SET status = ?,
                practice_rating = ?,
                practice_rating_source = ?,
                ai_min_skill = ?,
                ai_max_skill = ?,
                temp_practice_file = NULL,
                weekend_sessions_json = ?
            WHERE id = ?
            """,
            (
                next_status,
                rating,
                source,
                spread.min_skill,
                spread.max_skill,
                json.dumps(sessions),
                round_id,
            ),
        )
        return {
            "round_id": round_id,
            "rating": rating,
            "source": source,
            "spread": spread.__dict__,
            "all_practices_done": all_prac_done,
        }


@router.post("/{round_id}/launch-quali")
def launch_quali_only(round_id: int, body: LaunchOptions | None = None) -> dict[str, Any]:
    """Launch standalone Qualifying stage (Q, Q1, Q2, Q3, Hyperpole, Top 10 Shootout) with fixed AI spread."""
    opts = body or LaunchOptions()
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        cfg = get_settings(conn)
        car = conn.execute(
            "SELECT * FROM cars WHERE car_id = ?", (champ["car_id"],)
        ).fetchone()
        docs_dir = Path(cfg["iracing_docs_dir"])
        aiseasons_dir = docs_dir / "aiseasons"
        airosters_dir = docs_dir / "airosters"

        eff_min = rnd["ai_override_min"] if rnd["ai_override_min"] is not None else rnd["ai_min_skill"]
        eff_max = rnd["ai_override_max"] if rnd["ai_override_max"] is not None else rnd["ai_max_skill"]
        if eff_min is None or eff_max is None:
            rating, source = _resolve_rating_for_round(
                conn, docs_dir, champ["car_path"], rnd["skill_data_track_key"]
            )
            sp = calculate_ai_spread(
                rating, int(champ["ai_low_offset"]), int(champ["ai_high_offset"]), source
            )
            eff_min, eff_max = sp.min_skill, sp.max_skill

        sessions = _ensure_weekend_sessions(dict(rnd))
        quali_sessions = [s for s in sessions if s.get("kind") == "qualifying"]
        target_sess = None
        if opts.session_key:
            target_sess = next((s for s in quali_sessions if s.get("key") == opts.session_key), None)
        if not target_sess:
            target_sess = next(
                (s for s in quali_sessions if s.get("status") not in {"completed", "skipped"}),
                quali_sessions[0] if quali_sessions else None,
            )
        if not target_sess:
            raise HTTPException(status_code=400, detail="No qualifying session configured for this round.")

        # Determine if this is a knockout stage (previous qualifying stage had a cutoff)
        stage_idx = quali_sessions.index(target_sess)
        roster_to_use = champ["managed_roster_name"]
        ai_count = count_roster_drivers(airosters_dir, roster_to_use)
        if stage_idx > 0:
            prev_q = quali_sessions[stage_idx - 1]
            prev_cutoff = int(prev_q.get("cutoff") or 0)
            prev_results = prev_q.get("results") or []
            if prev_cutoff > 0 and prev_results:
                advancing = prev_results[:prev_cutoff]
                adv_ai_names = [
                    r["driver_name"] for r in advancing if not r.get("is_player")
                ]
                temp_roster = f"CareerHQ_C{champ['id']}_R{rnd['round_number']}_Knockout"
                filtered_cnt = _build_knockout_roster(
                    airosters_dir, champ["managed_roster_name"], temp_roster, adv_ai_names
                )
                if filtered_cnt > 0:
                    roster_to_use = temp_roster
                    ai_count = filtered_cnt

        weather = (
            target_sess["weather"]
            if target_sess.get("weather")
            else (json.loads(rnd["weather_json"]) if rnd["weather_json"] else None)
        )
        mc_class_ids, mc_user_cls, mc_car_settings = _build_multiclass_season_params(
            champ, airosters_dir
        )
        sess_label = str(target_sess.get("label") or "Qualifying")
        sess_key = str(target_sess.get("key") or "quali")
        quali_len = max(5, int(target_sess.get("length_min") or rnd["quali_min"] or 15))
        season_name = f"CareerHQ R{rnd['round_number']} {sess_label} - {rnd['track_name']}"
        payload = build_season_json(
            name=season_name,
            car_id=champ["car_id"],
            category_id=car["category_id"] if car else 6,
            roster_name=roster_to_use,
            track_id=_resolve_authoritative_track_id(conn, rnd),
            mode="quali_only",
            qualify_length=quali_len,
            qualify_laps=int(rnd["quali_laps"] or 3),
            race_length_type=3 if rnd["race_type"] == "distance" else 2,
            race_laps=int(rnd["race_laps_calc"] or 15),
            race_length=int(rnd["race_value"] or 30),
            min_skill=int(eff_min),
            max_skill=int(eff_max),
            ai_driver_count=ai_count if ai_count > 0 else 20,
            weather=weather,
            ai_car_class_ids=mc_class_ids,
            user_car_class_id=mc_user_cls,
            car_settings=mc_car_settings,
        )

        season_file = aiseasons_dir / f"CareerHQ_C{champ['id']}_R{rnd['round_number']}_{sess_key}_Quali.json"
        atomic_write_json(season_file, payload, backup=True)

        target_sess["status"] = "launched"
        target_sess["temp_file"] = str(season_file)
        target_sess["season_name"] = payload["name"]

        conn.execute(
            """
            UPDATE rounds
            SET status = 'quali_launched',
                ai_min_skill = COALESCE(ai_min_skill, ?),
                ai_max_skill = COALESCE(ai_max_skill, ?),
                weekend_sessions_json = ?
            WHERE id = ?
            """,
            (int(eff_min), int(eff_max), json.dumps(sessions), round_id),
        )

        ui_launched = False
        if opts.launch_iracing_ui:
            ui_launched = launch_iracing_ui(cfg["iracing_install_dir"])
        if opts.start_watcher:
            telemetry_recorder.start(round_id, "quali", on_sim_exit=_on_iracing_sim_exit)

        return {
            "round_id": round_id,
            "session_key": sess_key,
            "session_label": sess_label,
            "season_file": str(season_file),
            "season_name": payload["name"],
            "min_skill": int(eff_min),
            "max_skill": int(eff_max),
            "roster_used": roster_to_use,
            "ai_driver_count": ai_count,
            "ui_launched": ui_launched,
            "mode": "quali_only",
        }


@router.post("/{round_id}/sync-quali")
def sync_quali(round_id: int, body: LaunchOptions | None = None) -> dict[str, Any]:
    """Sync standalone Qualifying stage results, handle knockout cutoffs, and lock the starting grid."""
    opts = body or LaunchOptions()
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        cfg = get_settings(conn)
        docs_dir = Path(cfg["iracing_docs_dir"])
        aiseasons_dir = docs_dir / "aiseasons"
        airosters_dir = docs_dir / "airosters"

        sessions = _ensure_weekend_sessions(dict(rnd))
        quali_sessions = [s for s in sessions if s.get("kind") == "qualifying"]
        target_sess = None
        if opts.session_key:
            target_sess = next((s for s in quali_sessions if s.get("key") == opts.session_key), None)
        if not target_sess:
            target_sess = next((s for s in quali_sessions if s.get("status") == "launched"), None)
        if not target_sess:
            raise HTTPException(status_code=400, detail="No active Qualifying session to sync.")

        sess_label = str(target_sess.get("label") or "Qualifying")
        q_season_name = str(
            target_sess.get("season_name")
            or f"CareerHQ R{rnd['round_number']} {sess_label} - {rnd['track_name']}"
        )
        q_primary = Path(target_sess["temp_file"]) if target_sess.get("temp_file") else None
        q_candidates = _candidate_season_files(q_primary, aiseasons_dir, q_season_name)
        picked_q = _pick_season_file_with_results(q_candidates)
        q_results = _extract_quali_results(picked_q) if picked_q else []
        if not q_results:
            return {
                "completed": False,
                "reason": "Qualifying results not found yet — finish Qualifying in iRacing and exit before syncing.",
            }

        for cand in q_candidates:
            safe_delete_file(cand)

        target_sess["status"] = "completed"
        target_sess["results"] = q_results
        target_sess["temp_file"] = None

        # Check knockout cutoff: if player was eliminated, auto-skip remaining knockout stages
        cutoff = int(target_sess.get("cutoff") or 0)
        player_row = next((r for r in q_results if r.get("is_player")), None)
        player_pos = int(player_row["position"]) if player_row else 999
        player_eliminated = bool(cutoff > 0 and player_pos > cutoff)
        stage_idx = quali_sessions.index(target_sess)
        if player_eliminated:
            for rem in quali_sessions[stage_idx + 1 :]:
                rem["status"] = "skipped"

        all_quali_done = all(s.get("status") in {"completed", "skipped"} for s in quali_sessions)
        merged_grid: list[dict[str, Any]] = []
        if all_quali_done:
            merged_grid = _merge_knockout_quali_grid(sessions)
            _cleanup_knockout_roster(
                airosters_dir, f"CareerHQ_C{champ['id']}_R{rnd['round_number']}_Knockout"
            )

        next_status = "quali_synced" if all_quali_done else "practice_synced"
        conn.execute(
            """
            UPDATE rounds
            SET status = ?,
                weekend_sessions_json = ?,
                quali_results_json = ?
            WHERE id = ?
            """,
            (
                next_status,
                json.dumps(sessions),
                json.dumps(merged_grid) if merged_grid else rnd["quali_results_json"],
                round_id,
            ),
        )

        return {
            "completed": True,
            "round_id": round_id,
            "session_key": target_sess["key"],
            "session_label": sess_label,
            "results": q_results,
            "player_position": player_pos if player_row else None,
            "cutoff": cutoff or None,
            "player_eliminated": player_eliminated,
            "all_quali_done": all_quali_done,
            "locked_quali_grid": merged_grid,
        }


@router.post("/{round_id}/ai-override")
def set_ai_override(round_id: int, body: AiOverrideRequest) -> dict[str, Any]:
    """Record per-round manual AI spread override before Qualifying + Race."""
    lo = max(1, min(125, int(body.min_skill)))
    hi = max(lo, min(125, int(body.max_skill)))
    with db_session() as conn:
        _get_round_and_champ(conn, round_id)
        conn.execute(
            "UPDATE rounds SET ai_override_min = ?, ai_override_max = ? WHERE id = ?",
            (lo, hi, round_id),
        )
        return {"round_id": round_id, "min_skill": lo, "max_skill": hi, "overridden": True}


@router.post("/{round_id}/launch-race")
def launch_quali_and_race(round_id: int, body: LaunchOptions | None = None) -> dict[str, Any]:
    """Launch 2 (Qualifying + Race): Practice OMITTED, subsessions:[5,6], adaptiveAIEnabled:false, fixed spread."""
    opts = body or LaunchOptions()
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        cfg = get_settings(conn)
        car = conn.execute(
            "SELECT * FROM cars WHERE car_id = ?", (champ["car_id"],)
        ).fetchone()
        docs_dir = Path(cfg["iracing_docs_dir"])
        aiseasons_dir = docs_dir / "aiseasons"

        # Determine fixed [minSkill, maxSkill]: override wins, else derived spread, else compute now
        eff_min = rnd["ai_override_min"] if rnd["ai_override_min"] is not None else rnd["ai_min_skill"]
        eff_max = rnd["ai_override_max"] if rnd["ai_override_max"] is not None else rnd["ai_max_skill"]
        if eff_min is None or eff_max is None:
            rating, source = _resolve_rating_for_round(
                conn, docs_dir, champ["car_path"], rnd["skill_data_track_key"]
            )
            sp = calculate_ai_spread(
                rating, int(champ["ai_low_offset"]), int(champ["ai_high_offset"]), source
            )
            eff_min, eff_max = sp.min_skill, sp.max_skill

        sessions = _ensure_weekend_sessions(dict(rnd))
        race_ws = next((s for s in sessions if s.get("kind") == "race"), None)
        weather = (
            race_ws["weather"]
            if race_ws and race_ws.get("weather")
            else (json.loads(rnd["weather_json"]) if rnd["weather_json"] else None)
        )
        ai_count = count_roster_drivers(docs_dir / "airosters", champ["managed_roster_name"])
        mc_class_ids, mc_user_cls, mc_car_settings = _build_multiclass_season_params(
            champ, docs_dir / "airosters"
        )
        race_length_type = 3 if rnd["race_type"] == "distance" else 2
        quali_len = max(1, int(rnd["quali_min"] or 15))
        grid_mode = (opts.grid_mode or "quali").strip().lower()
        if grid_mode not in {"quali", "prev_results", "reverse_top8", "reverse_top10"}:
            grid_mode = "quali"

        launch_mode = "quali_race"
        player_grid_pos = 1
        locked_quali = (
            json.loads(rnd["quali_results_json"])
            if rnd["quali_results_json"]
            else []
        )
        if locked_quali and grid_mode == "quali":
            # Qualifying was already completed in Split or Knockout mode -> launch Race Only with locked grid!
            p_entry = next((r for r in locked_quali if r.get("is_player")), None)
            player_grid_pos = int(p_entry["position"]) if p_entry else len(locked_quali) + 1
            _reorder_managed_roster_for_grid(
                docs_dir / "airosters", champ["managed_roster_name"], locked_quali
            )
            launch_mode = "race_only"
            grid_mode = "locked_quali"
        elif grid_mode != "quali":
            prev_src = _get_prev_race_grid_source(
                conn, int(champ["id"]), int(rnd["round_number"]), int(rnd["track_id"])
            )
            if not prev_src:
                raise HTTPException(
                    status_code=400,
                    detail="No completed previous race found to build the starting grid.",
                )
            ordered_grid = _apply_grid_order(prev_src["results"], grid_mode)
            player_grid_pos = int(prev_src["player_grid_positions"].get(grid_mode, 1))
            _reorder_managed_roster_for_grid(
                docs_dir / "airosters", champ["managed_roster_name"], ordered_grid
            )
            launch_mode = "race_only"

        season_name = f"CareerHQ R{rnd['round_number']} Race - {rnd['track_name']}"
        payload = build_season_json(
            name=season_name,
            car_id=champ["car_id"],
            category_id=car["category_id"] if car else 6,
            roster_name=champ["managed_roster_name"],
            track_id=_resolve_authoritative_track_id(conn, rnd),
            mode=launch_mode,
            qualify_length=quali_len,
            qualify_laps=int(rnd["quali_laps"] or 3),
            race_length_type=race_length_type,
            race_laps=int(rnd["race_laps_calc"] or 15),
            race_length=int(rnd["race_value"] or 30),
            min_skill=int(eff_min),
            max_skill=int(eff_max),
            grid_position=player_grid_pos,
            ai_driver_count=ai_count if ai_count > 0 else 20,
            weather=weather,
            ai_car_class_ids=mc_class_ids,
            user_car_class_id=mc_user_cls,
            car_settings=mc_car_settings,
        )

        season_file = aiseasons_dir / f"CareerHQ_C{champ['id']}_R{rnd['round_number']}_Race.json"
        atomic_write_json(season_file, payload, backup=True)

        conn.execute(
            """
            UPDATE rounds
            SET status = 'race_launched',
                ai_min_skill = COALESCE(ai_min_skill, ?),
                ai_max_skill = COALESCE(ai_max_skill, ?),
                temp_race_file = ?
            WHERE id = ?
            """,
            (int(eff_min), int(eff_max), str(season_file), round_id),
        )

        ui_launched = False
        if opts.launch_iracing_ui:
            ui_launched = launch_iracing_ui(cfg["iracing_install_dir"])
        if opts.start_watcher:
            telemetry_recorder.start(round_id, "race", on_sim_exit=_on_iracing_sim_exit)

        return {
            "round_id": round_id,
            "season_file": str(season_file),
            "season_name": season_name,
            "min_skill": int(eff_min),
            "max_skill": int(eff_max),
            "race_length_type": race_length_type,
            "simulated_time_offsets": [quali_len + 10] if launch_mode == "quali_race" else [],
            "ui_launched": ui_launched,
            "mode": launch_mode,
            "grid_mode": grid_mode,
            "player_grid_position": player_grid_pos,
        }


class SyncRaceRequest(BaseModel):
    override_season_file: str | None = None
    lap_telemetry: list[dict[str, Any]] | None = None


@router.post("/{round_id}/sync-race")
def sync_race_results(round_id: int, body: SyncRaceRequest | None = None) -> dict[str, Any]:
    """Parse completed Qualifying + Race JSON into pending review state (Confirm vs Discard & Re-Run)."""
    opts = body or SyncRaceRequest()
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        cfg = get_settings(conn)
        aiseasons_dir = Path(cfg["iracing_docs_dir"]) / "aiseasons"
        race_season_name = f"CareerHQ R{rnd['round_number']} Race - {rnd['track_name']}"
        if opts.override_season_file:
            season_path = Path(opts.override_season_file)
        else:
            primary = Path(rnd["temp_race_file"]) if rnd["temp_race_file"] else None
            candidates = _candidate_season_files(primary, aiseasons_dir, race_season_name)
            picked = _pick_season_file_with_results(candidates)
            if not picked:
                if not rnd["temp_race_file"]:
                    raise HTTPException(
                        status_code=400, detail="No active Qualifying + Race season file found for this round."
                    )
                raise HTTPException(
                    status_code=404, detail=f"Race season file not found: {rnd['temp_race_file']}"
                )
            season_path = picked
        if not season_path.exists():
            raise HTTPException(
                status_code=404, detail=f"Race season file not found: {season_path}"
            )

        parsed = parse_season_results_file(season_path)
        if not parsed.get("completed"):
            return {
                "completed": False,
                "reason": parsed.get("reason", "Session incomplete"),
                "temp_file_kept": True,
            }

        # If Qualifying was run separately (Split or Knockout mode), merge locked Qualifying results into parsed
        if not parsed.get("qualifying") and rnd["quali_results_json"]:
            try:
                locked_q = json.loads(rnd["quali_results_json"])
                if locked_q:
                    parsed["qualifying"] = {
                        "session_type": 5,
                        "session_name": "Qualifying",
                        "ran": True,
                        "official": True,
                        "num_cautions": 0,
                        "num_caution_laps": 0,
                        "num_lead_changes": 0,
                        "results": locked_q,
                    }
                    parsed["pole_driver"] = locked_q[0]["driver_name"]
                    q_pos_map = {
                        str(q["driver_name"]).strip().lower(): int(q["position"])
                        for q in locked_q
                    }
                    for row in parsed["race"]["results"]:
                        k = str(row["driver_name"]).strip().lower()
                        if k in q_pos_map and not row.get("starting_position"):
                            row["starting_position"] = q_pos_map[k]
            except Exception:
                pass

        # Combine with 1-2 Hz pyirsdk lap-by-lap telemetry (or test-injected telemetry)
        captured = (
            list(opts.lap_telemetry)
            if opts.lap_telemetry is not None
            else telemetry_recorder.stop()
        )

        # Preview points calculation (not committed to standings until Confirmed)
        custom_pts = (
            json.loads(champ["custom_points_json"])
            if champ["custom_points_json"]
            else None
        )
        table = get_points_table(champ["points_system_key"], custom_pts)
        is_multi = bool(champ["is_multiclass"])
        race_rows = parsed["race"]["results"]

        if is_multi:
            # Per-class fastest lap & pole drivers
            fl_by_class: dict[int, str] = {}
            pole_by_class: dict[int, str] = {}
            for cls_id in {int(r.get("car_class_id") or 0) for r in race_rows}:
                cls_rows = [r for r in race_rows if int(r.get("car_class_id") or 0) == cls_id]
                valid_cls_laps = [r for r in cls_rows if r.get("best_lap_ms")]
                if valid_cls_laps:
                    fl_by_class[cls_id] = min(
                        valid_cls_laps, key=lambda x: x["best_lap_ms"]
                    )["driver_name"]
                if parsed.get("qualifying") and parsed["qualifying"]["results"]:
                    q_cls = [
                        q
                        for q in parsed["qualifying"]["results"]
                        if int(q.get("car_class_id") or 0) == cls_id
                    ]
                    if q_cls:
                        pole_by_class[cls_id] = q_cls[0]["driver_name"]

            for row in race_rows:
                cls_id = int(row.get("car_class_id") or 0)
                is_fl = bool(fl_by_class.get(cls_id) == row["driver_name"])
                is_pole = bool(pole_by_class.get(cls_id) == row["driver_name"])
                row["fastest_lap_flag"] = is_fl
                row["pole_flag"] = is_pole
                pos_for_pts = int(row.get("finish_position_in_class") or row["position"])
                row["points_awarded"] = score_position(
                    pos_for_pts,
                    table,
                    is_fastest_lap=is_fl,
                    is_pole=is_pole,
                    fastest_lap_bonus=bool(champ["fastest_lap_bonus"]),
                    pole_bonus=bool(champ["pole_bonus"]),
                )
        else:
            fl_driver = parsed.get("fastest_lap_driver")
            pole_driver = parsed.get("pole_driver")
            for row in race_rows:
                is_fl = bool(fl_driver and row["driver_name"] == fl_driver)
                is_pole = bool(pole_driver and row["driver_name"] == pole_driver)
                row["fastest_lap_flag"] = is_fl
                row["pole_flag"] = is_pole
                row["points_awarded"] = score_position(
                    row["position"],
                    table,
                    is_fastest_lap=is_fl,
                    is_pole=is_pole,
                    fastest_lap_bonus=bool(champ["fastest_lap_bonus"]),
                    pole_bonus=bool(champ["pole_bonus"]),
                )

        conn.execute(
            """
            UPDATE rounds
            SET status = 'pending_confirm',
                pending_results_json = ?,
                pending_telemetry_json = ?
            WHERE id = ?
            """,
            (json.dumps(parsed), json.dumps(captured), round_id),
        )

        return {
            "completed": True,
            "status": "pending_confirm",
            "pending_results": parsed,
            "lap_telemetry_count": len(captured),
            "temp_file_kept": True,
        }


@router.post("/{round_id}/confirm-results")
def confirm_race_results(round_id: int) -> dict[str, Any]:
    """Commit pending Qualifying + Race results + lap telemetry to SQLite, generate race report, and clean up temp season JSON."""
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        if not rnd["pending_results_json"]:
            raise HTTPException(
                status_code=400, detail="No pending race results to confirm for this round."
            )

        parsed = json.loads(rnd["pending_results_json"])
        lap_records = (
            json.loads(rnd["pending_telemetry_json"])
            if rnd["pending_telemetry_json"]
            else []
        )

        now = utc_now_iso()
        # Clear any prior ingested rows for this round (idempotent safety)
        conn.execute("DELETE FROM sessions WHERE round_id = ?", (round_id,))
        conn.execute("DELETE FROM lap_telemetry WHERE round_id = ?", (round_id,))

        def _insert_session(sess_block: dict[str, Any]) -> None:
            cur = conn.execute(
                """
                INSERT INTO sessions (
                    round_id, session_type, session_name, ran, official,
                    num_cautions, num_caution_laps, num_lead_changes,
                    telemetry_file_path, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    round_id,
                    sess_block["session_type"],
                    sess_block["session_name"],
                    1 if sess_block["ran"] else 0,
                    1 if sess_block["official"] else 0,
                    sess_block["num_cautions"],
                    sess_block["num_caution_laps"],
                    sess_block["num_lead_changes"],
                    now,
                ),
            )
            sess_id = cur.lastrowid
            for row in sess_block["results"]:
                conn.execute(
                    """
                    INSERT INTO session_results (
                        session_id, round_id, championship_id, driver_name, cust_id,
                        car_number, car_id, car_class_id, is_player, position,
                        finish_position_in_class, starting_position, laps_complete,
                        best_lap_ms, last_lap_sec, race_time_sec, interval_ms,
                        incidents, laps_lead, reason_out, points_awarded,
                        fastest_lap_flag, pole_flag
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sess_id,
                        round_id,
                        champ["id"],
                        row["driver_name"],
                        row["cust_id"],
                        row.get("car_number", ""),
                        row.get("car_id"),
                        int(row.get("car_class_id") or 0),
                        1 if row["is_player"] else 0,
                        row["position"],
                        row.get("finish_position_in_class") or row["position"],
                        row.get("starting_position"),
                        row["laps_complete"],
                        row.get("best_lap_ms"),
                        row.get("last_lap_sec"),
                        row.get("race_time_sec"),
                        row.get("interval_ms"),
                        row["incidents"],
                        row["laps_lead"],
                        row.get("reason_out", "Running"),
                        float(row.get("points_awarded", 0.0)),
                        1 if row.get("fastest_lap_flag") else 0,
                        1 if row.get("pole_flag") else 0,
                    ),
                )

        if parsed.get("qualifying"):
            _insert_session(parsed["qualifying"])
        _insert_session(parsed["race"])

        for rec in lap_records:
            conn.execute(
                """
                INSERT INTO lap_telemetry (
                    round_id, lap_number, driver_name, car_idx, cust_id,
                    is_player, lap_time_sec, running_position, player_incidents_cumulative
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    round_id,
                    int(rec.get("lap_number", 0)),
                    str(rec.get("driver_name", "Driver")),
                    int(rec.get("car_idx", 0)),
                    int(rec.get("cust_id", 0)),
                    1 if rec.get("is_player") else 0,
                    rec.get("lap_time_sec"),
                    rec.get("running_position"),
                    rec.get("player_incidents_cumulative"),
                ),
            )

        # Recompute championship standings & generate offline template race report
        standings_info = compute_standings(conn, champ["id"])
        headline, body_text = generate_race_report(
            championship_id=champ["id"],
            championship_name=champ["name"],
            round_number=rnd["round_number"],
            track_name=rnd["track_name"],
            race_results=parsed["race"]["results"],
            num_cautions=parsed["race"]["num_cautions"],
            num_lead_changes=parsed["race"]["num_lead_changes"],
            fastest_lap_driver=parsed.get("fastest_lap_driver"),
            standings_after=standings_info["standings"],
        )

        temp_race_file = rnd["temp_race_file"]
        conn.execute(
            """
            UPDATE rounds
            SET status = 'completed',
                pending_results_json = NULL,
                pending_telemetry_json = NULL,
                temp_race_file = NULL,
                race_report_headline = ?,
                race_report_body = ?,
                completed_at = ?
            WHERE id = ?
            """,
            (headline, body_text, now, round_id),
        )
        remaining = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rounds WHERE championship_id = ? AND status != 'completed'",
            (champ["id"],),
        ).fetchone()["cnt"]
        is_final_round = remaining == 0
        if is_final_round and champ["career_id"] is not None:
            conn.execute(
                "UPDATE championships SET status = 'completed', updated_at = ? WHERE id = ?",
                (now, champ["id"]),
            )
        else:
            conn.execute(
                "UPDATE championships SET updated_at = ? WHERE id = ?",
                (now, champ["id"]),
            )

        career_payout = None
        if champ["career_id"] is not None:
            player_race = next(
                (r for r in parsed["race"]["results"] if r.get("is_player")), None
            )
            player_st = next(
                (s for s in standings_info["standings"] if s.get("is_player")), None
            )
            if player_race:
                cfg_s = get_settings(conn)
                skill_data = read_skilldata_file(Path(cfg_s["iracing_docs_dir"]) / "skilldata.ini")
                career_payout = award_career_race_payout(
                    conn=conn,
                    championship_id=int(champ["id"]),
                    round_number=int(rnd["round_number"]),
                    user_position=int(player_race["position"]),
                    pole_flag=bool(player_race.get("pole_flag")),
                    fastest_lap_flag=bool(player_race.get("fastest_lap_flag")),
                    incidents=int(player_race.get("incidents", 0)),
                    is_final_round=is_final_round,
                    final_standings_pos=int(player_st["position"]) if player_st else None,
                    skill_data=skill_data,
                )

    # Safe cleanup: delete temporary race season JSON ONLY AFTER SQLite transaction committed!
    deleted = False
    with db_session() as conn:
        cfg_del = get_settings(conn)
    race_cands = _candidate_season_files(
        Path(temp_race_file) if temp_race_file else None,
        Path(cfg_del["iracing_docs_dir"]) / "aiseasons",
        f"CareerHQ R{rnd['round_number']} Race - {rnd['track_name']}",
    )
    for cand in race_cands:
        if safe_delete_file(cand):
            deleted = True

    return {
        "confirmed": True,
        "round_id": round_id,
        "temp_race_deleted": deleted,
        "race_report": {"headline": headline, "body": body_text},
        "standings": standings_info["standings"],
        "career_payout": career_payout,
    }


@router.post("/{round_id}/discard-results")
def discard_race_results(round_id: int) -> dict[str, Any]:
    """Discard pending race results and reset round so user can cleanly re-run Qualifying + Race."""
    with db_session() as conn:
        rnd, _champ = _get_round_and_champ(conn, round_id)
        temp_race_file = rnd["temp_race_file"]
        conn.execute(
            """
            UPDATE rounds
            SET status = 'practice_synced',
                pending_results_json = NULL,
                pending_telemetry_json = NULL,
                temp_race_file = NULL
            WHERE id = ?
            """,
            (round_id,),
        )

    deleted = False
    with db_session() as conn:
        cfg_del = get_settings(conn)
    race_cands = _candidate_season_files(
        Path(temp_race_file) if temp_race_file else None,
        Path(cfg_del["iracing_docs_dir"]) / "aiseasons",
        f"CareerHQ R{rnd['round_number']} Race - {rnd['track_name']}",
    )
    for cand in race_cands:
        if safe_delete_file(cand):
            deleted = True
    return {
        "discarded": True,
        "round_id": round_id,
        "temp_race_deleted": deleted,
        "status": "practice_synced",
    }


class SwapTrackRequest(BaseModel):
    track_id: int


class DevSimulateRequest(BaseModel):
    finish_position: int = Field(default=3, ge=1, le=25)
    incidents: int = Field(default=0, ge=0, le=20)
    pole_position: bool = False
    fastest_lap: bool = False


@router.post("/{round_id}/swap-track")
def swap_round_track(round_id: int, body: SwapTrackRequest) -> dict[str, Any]:
    """Mid-season flexibility: swap an upcoming round's venue without rebuilding the championship."""
    import math
    from backend.weather_engine import fetch_historical_weather

    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        if rnd["status"] == "completed":
            raise HTTPException(status_code=400, detail="Cannot swap track on an already completed round.")
        trow = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (body.track_id,)).fetchone()
        if not trow:
            raise HTTPException(status_code=404, detail=f"Track {body.track_id} not found")
        car_row = conn.execute("SELECT is_rain_enabled FROM cars WHERE car_id = ?", (champ["car_id"],)).fetchone()
        is_rain = bool(car_row["is_rain_enabled"]) if car_row else False

        tlen = max(0.25, float(trow["track_length_miles"] or 2.0))
        laps_calc = (
            max(1, math.floor(float(rnd["race_value"]) / tlen))
            if rnd["race_type"] == "distance"
            else max(1, int(rnd["race_laps_calc"] or 15))
        )
        weather, wsum = fetch_historical_weather(
            latitude=float(trow["latitude"] or 52.0),
            longitude=float(trow["longitude"] or 0.0),
            round_date=str(rnd["round_date"] or "2026-06-15"),
            tod_label=str(rnd["tod"] or "Afternoon — 14:00"),
            is_rain_enabled=is_rain,
            allow_network=False,
        )
        conn.execute(
            """
            UPDATE rounds
            SET track_id = ?, track_name = ?, skill_data_track_key = ?,
                track_length_miles = ?, race_laps_calc = ?,
                weather_json = ?, weather_summary = ?
            WHERE id = ?
            """,
            (
                int(trow["track_id"]),
                trow["display_name"],
                trow["skill_data_track_key"],
                tlen,
                laps_calc,
                json.dumps(weather),
                wsum,
                round_id,
            ),
        )
    return {"swapped": True, "round_id": round_id, "track_name": trow["display_name"], "laps": laps_calc}


@router.post("/{round_id}/skip-dns")
def skip_round_dns(round_id: int) -> dict[str, Any]:
    """Mid-season flexibility: mark an upcoming round as Skip Round (DNS — 0 pts) without breaking standings."""
    with db_session() as conn:
        rnd, champ = _get_round_and_champ(conn, round_id)
        if rnd["status"] == "completed":
            raise HTTPException(status_code=400, detail="Round is already completed.")
        now = utc_now_iso()
        conn.execute(
            "UPDATE rounds SET status = 'completed', completed_at = ?, pending_results_json = NULL WHERE id = ?",
            (now, round_id),
        )
        remaining = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rounds WHERE championship_id = ? AND status != 'completed'",
            (champ["id"],),
        ).fetchone()["cnt"]
        if remaining == 0 and champ["career_id"] is not None:
            conn.execute(
                "UPDATE championships SET status = 'completed', updated_at = ? WHERE id = ?",
                (now, champ["id"]),
            )
    return {"skipped_dns": True, "round_id": round_id}


@router.post("/{round_id}/dev-simulate")
def dev_simulate_round(round_id: int, body: DevSimulateRequest) -> dict[str, Any]:
    """Settings-gated Dev Mode: feed synthetic race results through the exact official confirm & payout pipeline."""
    with db_session() as conn:
        cfg = get_settings(conn)
        if not cfg.get("dev_mode", False):
            raise HTTPException(status_code=403, detail="Dev Mode is disabled in Settings.")
        rnd, champ = _get_round_and_champ(conn, round_id)
        if rnd["status"] == "completed":
            raise HTTPException(status_code=400, detail="Round is already completed.")

        airosters_dir = Path(cfg["iracing_docs_dir"]) / "airosters"
        roster_drivers = read_managed_roster_drivers(airosters_dir, champ["managed_roster_name"])
        player_name = str(cfg.get("player_name") or "You")
        if champ["career_id"] is not None:
            prow = conn.execute(
                "SELECT driver_name FROM career_profiles WHERE id = ?", (champ["career_id"],)
            ).fetchone()
            if prow:
                player_name = str(prow["driver_name"])

        n_ai = max(1, len(roster_drivers))
        n_total = n_ai + 1
        p_pos = max(1, min(n_total, int(body.finish_position)))
        q_pos = 1 if body.pole_position else max(1, min(n_total, p_pos))
        user_cls = int(champ["user_car_class_id"] or 0)
        laps_done = max(5, int(rnd["race_laps_calc"] or 15))
        base_lap_ms = 92000.0

        # Build ordered driver list with player placed at p_pos (1-indexed)
        ai_entries = [
            {
                "driver_name": str(d.get("driverName") or f"AI Driver {i+1}"),
                "cust_id": int(d.get("id") or (9701 + i)),
                "is_player": False,
                "car_id": int(d.get("carId") or champ["car_id"]),
                "car_class_id": int(d.get("carClassId") or user_cls),
            }
            for i, d in enumerate(roster_drivers)
        ]
        player_entry = {
            "driver_name": player_name,
            "cust_id": 1,
            "is_player": True,
            "car_id": int(champ["car_id"]),
            "car_class_id": user_cls,
        }
        race_order = ai_entries[: p_pos - 1] + [player_entry] + ai_entries[p_pos - 1 :]
        quali_order = ai_entries[: q_pos - 1] + [player_entry] + ai_entries[q_pos - 1 :]

        quali_rows = []
        for idx, drv in enumerate(quali_order, start=1):
            quali_rows.append(
                {
                    "position": idx,
                    "finish_position_in_class": idx,
                    "starting_position": idx,
                    "driver_name": drv["driver_name"],
                    "cust_id": drv["cust_id"],
                    "is_player": drv["is_player"],
                    "car_id": drv["car_id"],
                    "car_class_id": drv["car_class_id"],
                    "laps_complete": 3,
                    "best_lap_ms": base_lap_ms + idx * 140.0,
                    "last_lap_sec": (base_lap_ms + idx * 140.0) / 1000.0,
                    "race_time_sec": 0.0,
                    "interval_ms": (idx - 1) * 140.0,
                    "incidents": 0,
                    "laps_lead": 0,
                    "reason_out": "Running",
                }
            )

        custom_pts = json.loads(champ["custom_points_json"]) if champ["custom_points_json"] else None
        pts_table = get_points_table(champ["points_system_key"], custom_pts)
        pole_bonus = float(champ["pole_bonus"] or 0.0)
        fl_bonus = float(champ["fastest_lap_bonus"] or 0.0)
        pole_driver_name = quali_rows[0]["driver_name"] if quali_rows else ""

        race_rows = []
        fl_winner_idx = p_pos if body.fastest_lap else 1
        for idx, drv in enumerate(race_order, start=1):
            is_fl = idx == fl_winner_idx
            is_pole = drv["driver_name"] == pole_driver_name
            lap_ms = (base_lap_ms - 450.0) if is_fl else (base_lap_ms + idx * 180.0)
            pts_val = score_position(idx, pts_table)
            if is_pole and pole_bonus:
                pts_val += pole_bonus
            if is_fl and fl_bonus:
                pts_val += fl_bonus
            race_rows.append(
                {
                    "position": idx,
                    "finish_position_in_class": idx,
                    "starting_position": q_pos if drv["is_player"] else idx,
                    "driver_name": drv["driver_name"],
                    "cust_id": drv["cust_id"],
                    "is_player": drv["is_player"],
                    "car_id": drv["car_id"],
                    "car_class_id": drv["car_class_id"],
                    "laps_complete": laps_done,
                    "best_lap_ms": lap_ms,
                    "last_lap_sec": lap_ms / 1000.0,
                    "race_time_sec": laps_done * (lap_ms / 1000.0),
                    "interval_ms": (idx - 1) * 1250.0,
                    "incidents": int(body.incidents) if drv["is_player"] else (idx % 3),
                    "laps_lead": laps_done if idx == 1 else 0,
                    "reason_out": "Running",
                    "points_awarded": pts_val,
                    "fastest_lap_flag": is_fl,
                    "pole_flag": is_pole,
                }
            )

        parsed = {
            "ran": True,
            "official": True,
            "qualifying": {
                "session_type": 5,
                "session_name": "QUALIFY",
                "ran": True,
                "official": True,
                "num_cautions": 0,
                "num_caution_laps": 0,
                "num_lead_changes": 0,
                "results": quali_rows,
            },
            "race": {
                "session_type": 6,
                "session_name": "RACE",
                "ran": True,
                "official": True,
                "num_cautions": 0,
                "num_caution_laps": 0,
                "num_lead_changes": 2,
                "results": race_rows,
            },
            "pole_driver": quali_rows[0]["driver_name"],
            "fastest_lap_driver": race_rows[fl_winner_idx - 1]["driver_name"],
        }
        conn.execute(
            "UPDATE rounds SET status = 'pending_confirm', pending_results_json = ? WHERE id = ?",
            (json.dumps(parsed), round_id),
        )

    # Run through the exact official confirmation, standings, report & career payout pipeline!
    return confirm_race_results(round_id)
