"""Official iRacing AI Season JSON results parser (verified against real samples/).

CRITICAL SCHEMA GUARDRAILS:
- Reads events[0].results.session_results[] (simsession_type: 3=Practice, 5=Qualifying, 6=Race).
- Commit-on-complete: Race session MUST have ran=True AND official=True.
- Positions are 0-INDEXED (position: 0 = P1, starting_position: 0 = Pole) -> add +1.
- Mixed units: lastLapTime and time are in SECONDS; best_lap_time and interval are in MILLISECONDS
  (-1000 = no lap set, -1 = lapped/no interval).
- Player car is identified by id == 1.
- Official total incidents per driver (including AI) come from results[].incidents.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.file_safety import safe_read_json


def _clean_ms(val: Any) -> float | None:
    if val is None:
        return None
    f = float(val)
    if f <= 0 or f == -1000 or f == -1:
        return None
    return f


def _clean_sec(val: Any) -> float | None:
    if val is None:
        return None
    f = float(val)
    if f <= 0:
        return None
    return f


def _parse_session_block(session_obj: dict[str, Any]) -> dict[str, Any]:
    stype = int(session_obj.get("simsession_type") or session_obj.get("type") or 0)
    rows_out: list[dict[str, Any]] = []
    for r in session_obj.get("results") or []:
        pos_0 = int(r.get("position", 0))
        class_pos_0 = r.get("finish_position_in_class")
        class_pos_1 = (
            int(class_pos_0) + 1
            if class_pos_0 is not None and int(class_pos_0) >= 0
            else None
        )
        start_0 = r.get("starting_position")
        start_1 = (int(start_0) + 1) if start_0 is not None and int(start_0) >= 0 else None
        rows_out.append(
            {
                "id": int(r.get("id", 0)),
                "is_player": int(r.get("id", 0)) == 1,
                "cust_id": int(r.get("cust_id", 0)),
                "driver_name": str(r.get("display_name") or "Driver"),
                "car_number": str(r.get("carNumber") or ""),
                "car_id": int(r.get("car_id") or 0),
                "car_class_id": int(r.get("car_class_id") or 0),
                "position": pos_0 + 1,  # 0-indexed -> 1-indexed
                "finish_position_in_class": class_pos_1,
                "starting_position": start_1,
                "laps_complete": int(r.get("laps_complete") or 0),
                "best_lap_ms": _clean_ms(r.get("best_lap_time")),
                "last_lap_sec": _clean_sec(r.get("lastLapTime")),
                "race_time_sec": _clean_sec(r.get("time")),
                "interval_ms": _clean_ms(r.get("interval")),
                "incidents": int(r.get("incidents") or 0),
                "laps_lead": int(r.get("laps_lead") or 0),
                "reason_out": str(r.get("reason_out") or "Running"),
            }
        )
    rows_out.sort(key=lambda x: x["position"])
    # Ensure finish_position_in_class is always populated (1-indexed per car_class_id)
    class_rank_counter: dict[int, int] = {}
    for row in rows_out:
        cid = int(row.get("car_class_id") or 0)
        class_rank_counter[cid] = class_rank_counter.get(cid, 0) + 1
        if row["finish_position_in_class"] is None:
            row["finish_position_in_class"] = class_rank_counter[cid]
    return {
        "session_type": stype,
        "session_name": str(session_obj.get("simsession_type_name") or session_obj.get("name") or ""),
        "ran": bool(session_obj.get("ran", False)),
        "official": bool(session_obj.get("official", False)),
        "num_cautions": int(session_obj.get("numCautionFlags") or 0),
        "num_caution_laps": int(session_obj.get("numCautionLaps") or 0),
        "num_lead_changes": int(session_obj.get("numLeadChanges") or 0),
        "results": rows_out,
    }


def parse_season_results_file(season_path: Path) -> dict[str, Any]:
    """Parse an updated iRacing season JSON and enforce commit-on-complete (ran=True, official=True)."""
    data = safe_read_json(season_path)
    events = data.get("events") or []
    if not events:
        return {"completed": False, "reason": "No events block found in season JSON."}

    results_block = events[0].get("results") or {}
    session_results = results_block.get("session_results") or []
    if not session_results:
        return {
            "completed": False,
            "reason": "No session_results found yet — finish the race in iRacing and exit before syncing.",
        }

    parsed_sessions: dict[int, dict[str, Any]] = {}
    for s in session_results:
        parsed = _parse_session_block(s)
        parsed_sessions[parsed["session_type"]] = parsed

    race = parsed_sessions.get(6)
    if not race:
        return {
            "completed": False,
            "reason": "Race session (simsession_type 6) not found in season JSON.",
        }
    if not (race["ran"] and race["official"]):
        return {
            "completed": False,
            "reason": f"Race session not official/completed (ran={race['ran']}, official={race['official']}). Partial or abandoned sessions are ignored.",
        }

    race_summary = results_block.get("race_summary") or {}
    if race_summary:
        race["num_cautions"] = int(race_summary.get("num_cautions", race["num_cautions"]))
        race["num_caution_laps"] = int(
            race_summary.get("num_caution_laps", race["num_caution_laps"])
        )
        race["num_lead_changes"] = int(
            race_summary.get("num_lead_changes", race["num_lead_changes"])
        )

    quali = parsed_sessions.get(5)

    # Identify fastest lap in Race (lowest valid best_lap_ms)
    valid_laps = [r for r in race["results"] if r["best_lap_ms"] is not None]
    fastest_driver = (
        min(valid_laps, key=lambda x: x["best_lap_ms"])["driver_name"]
        if valid_laps
        else None
    )

    # Identify Pole sitter (Quali P1 or Race starting_position == 1)
    pole_driver = None
    if quali and quali["results"]:
        pole_driver = quali["results"][0]["driver_name"]
    else:
        p1_grid = next(
            (r for r in race["results"] if r["starting_position"] == 1), None
        )
        if p1_grid:
            pole_driver = p1_grid["driver_name"]

    return {
        "completed": True,
        "qualifying": quali,
        "race": race,
        "fastest_lap_driver": fastest_driver,
        "pole_driver": pole_driver,
    }
