"""Championship CRUD, standings calculation, points systems, and historical weather generation."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.career_engine import (
    charge_career_entry_fee,
    validate_can_start_career_championship,
)
from backend.db import db_session, get_settings, utc_now_iso
from backend.livery_colors import build_roster_livery_map
from backend.master_data import HISTORICAL_CALENDARS, MASTER_SERIES
from backend.paint_vault import (
    import_roster_to_vault,
    read_managed_roster_drivers,
    write_managed_roster_folder,
)
from backend.points import POINTS_SYSTEMS, calculate_race_laps
from backend.skilldata import lookup_rating, read_skilldata_file
from backend.weather_engine import fetch_historical_weather, fetch_weekend_historical_weather

router = APIRouter(prefix="/api/championships", tags=["championships"])


class RoundCreateInput(BaseModel):
    track_id: int
    month: int = Field(ge=1, le=12, default=5)
    day: int = Field(ge=1, le=31, default=15)
    practice_min: int = Field(ge=0, le=240, default=45)
    quali_min: int = Field(ge=1, le=120, default=15)
    quali_laps: int = Field(ge=1, le=20, default=3)
    race_type: str = "distance"  # "distance" | "time"
    race_value: float = 60.0
    tod: str = "Afternoon — 14:00"


class ChampionshipCreateInput(BaseModel):
    name: str
    discipline: str
    car_id: int
    roster_vault_id: int | None = None
    roster_source_folder: str | None = None
    paint_set_vault_id: int | None = None
    points_system_key: str = "modern_f1"
    custom_points: list[float] | None = None
    fastest_lap_bonus: bool = False
    pole_bonus: bool = False
    default_practice_min: int = 45
    default_quali_min: int = 15
    default_quali_laps: int = 3
    default_race_type: str = "distance"
    default_race_value: float = 60.0
    default_tod: str = "Afternoon — 14:00"
    season_year: int = Field(ge=1940, le=2100, default_factory=lambda: dt.date.today().year)
    ai_low_offset: int | None = None
    ai_high_offset: int | None = None
    is_multiclass: bool = False
    opponent_car_ids: list[int] = []
    allow_untested: bool = True
    career_id: int | None = None
    is_contract: bool = False
    contract_offer_id: int | None = None
    entry_fee: float | None = None
    series_id: str | None = None
    champion_prize_usd: float | None = None
    teammate_driver_id: int | None = None
    teammate_name: str | None = None
    rounds: list[RoundCreateInput]
    fetch_online_weather: bool = True


def _safe_iso_date(year: int, month: int, day: int) -> str:
    m = max(1, min(12, int(month)))
    d = max(1, min(31, int(day)))
    while d >= 28:
        try:
            return dt.date(int(year), m, d).isoformat()
        except ValueError:
            d -= 1
    return dt.date(int(year), m, d).isoformat()


def _snap_to_nearest_sunday(iso_date: str) -> str:
    """Snap a calendar date to the nearest Sunday (weekday == 6) for realistic race days."""
    d = dt.date.fromisoformat(iso_date)
    # Python weekday(): Mon=0..Sat=5, Sun=6
    wd = d.weekday()
    if wd == 6:
        return d.isoformat()
    # Mon(0)->-1, Tue(1)->-2, Wed(2)->-3, Thu(3)->+3, Fri(4)->+2, Sat(5)->+1
    delta = -(wd + 1) if wd <= 2 else (6 - wd)
    return (d + dt.timedelta(days=delta)).isoformat()


def compute_standings(conn, championship_id: int) -> dict[str, Any]:
    """Compute overall and per-class driver standings, wins, gaps, and per-round points progression."""
    champ = conn.execute(
        "SELECT is_multiclass, multiclass_config_json, user_car_class_id, car_name, managed_roster_name, career_id, teammate_name FROM championships WHERE id = ?",
        (championship_id,),
    ).fetchone()
    rivalry_map: dict[str, dict[str, int]] = {}
    teammate_lower = (champ["teammate_name"] or "").strip().lower() if champ else ""
    if champ and champ["career_id"] is not None:
        from backend.world_engine import build_career_rivalry_map

        rivalry_map = build_career_rivalry_map(conn, int(champ["career_id"]))
    cfg = get_settings(conn)
    livery_map: dict[str, list[str]] = {}
    if champ and champ["managed_roster_name"]:
        rdir = Path(cfg["iracing_docs_dir"]) / "airosters" / champ["managed_roster_name"]
        rdrvs = read_managed_roster_drivers(
            Path(cfg["iracing_docs_dir"]) / "airosters", champ["managed_roster_name"]
        )
        livery_map = build_roster_livery_map(rdrvs, rdir)
    is_multi = bool(champ and champ["is_multiclass"])
    user_class_id = int(champ["user_car_class_id"]) if champ else 0
    class_name_by_id: dict[int, str] = {}
    if champ and champ["multiclass_config_json"]:
        try:
            for item in json.loads(champ["multiclass_config_json"]):
                class_name_by_id[int(item["class_id"])] = str(item["class_name"])
        except Exception:
            pass
    car_name_by_id = {
        r["car_id"]: r["car_name"]
        for r in conn.execute("SELECT car_id, car_name FROM cars").fetchall()
    }

    rows = conn.execute(
        """
        SELECT sr.driver_name, sr.cust_id, sr.is_player, sr.position,
               sr.finish_position_in_class, sr.car_id, sr.car_class_id,
               sr.points_awarded, sr.fastest_lap_flag, sr.pole_flag,
               r.round_number
        FROM session_results sr
        JOIN sessions s ON s.id = sr.session_id
        JOIN rounds r ON r.id = sr.round_id
        WHERE sr.championship_id = ? AND s.session_type = 6
        ORDER BY r.round_number ASC, sr.position ASC
        """,
        (championship_id,),
    ).fetchall()

    totals: dict[str, dict[str, Any]] = {}
    round_nums_set: set[int] = set()
    per_round_pts: dict[str, dict[int, float]] = {}

    for r in rows:
        name = r["driver_name"]
        rn = int(r["round_number"])
        round_nums_set.add(rn)
        cid = int(r["car_class_id"] or 0)
        car_id_val = r["car_id"]
        cls_label = (
            class_name_by_id.get(cid)
            or (car_name_by_id.get(car_id_val) if car_id_val else None)
            or (champ["car_name"] if champ else f"Class {cid}")
        )
        if name not in totals:
            is_p = bool(r["is_player"])
            livery = (
                ["#2276c3", "#ffffff", "#e8521a"]
                if is_p
                else livery_map.get(name.lower(), ["#e8521a", "#ffffff", "#141921"])
            )
            totals[name] = {
                "driver_name": name,
                "cust_id": r["cust_id"],
                "is_player": is_p,
                "is_teammate": bool(not is_p and teammate_lower and name.lower() == teammate_lower),
                "rivalry": None if is_p else rivalry_map.get(name.lower()),
                "livery_colors": livery,
                "car_class_id": cid,
                "class_name": cls_label,
                "points": 0.0,
                "wins": 0,
                "podiums": 0,
                "poles": 0,
                "fastest_laps": 0,
                "best_finish": 999,
                "starts": 0,
            }
            per_round_pts[name] = {}
        entry = totals[name]
        pts = float(r["points_awarded"] or 0.0)
        entry["points"] += pts
        entry["starts"] += 1
        eff_pos = (
            int(r["finish_position_in_class"])
            if (is_multi and r["finish_position_in_class"] is not None)
            else int(r["position"])
        )
        if eff_pos == 1:
            entry["wins"] += 1
        if eff_pos <= 3:
            entry["podiums"] += 1
        if eff_pos < entry["best_finish"]:
            entry["best_finish"] = eff_pos
        if r["fastest_lap_flag"]:
            entry["fastest_laps"] += 1
        if r["pole_flag"]:
            entry["poles"] += 1
        per_round_pts[name][rn] = per_round_pts[name].get(rn, 0.0) + pts

    ordered = sorted(
        totals.values(),
        key=lambda x: (-x["points"], -x["wins"], x["best_finish"], x["driver_name"]),
    )
    leader_pts = ordered[0]["points"] if ordered else 0.0
    for idx, entry in enumerate(ordered, start=1):
        entry["position"] = idx
        diff = leader_pts - entry["points"]
        entry["gap"] = "—" if idx == 1 else f"-{diff:g}"
        if entry["best_finish"] == 999:
            entry["best_finish"] = None

    # Build per-class standings groups
    by_class: dict[int, list[dict[str, Any]]] = {}
    for entry in ordered:
        by_class.setdefault(int(entry["car_class_id"]), []).append(dict(entry))

    class_standings = []
    for cid, entries in sorted(by_class.items()):
        entries.sort(
            key=lambda x: (
                -x["points"],
                -x["wins"],
                x["best_finish"] if x["best_finish"] is not None else 999,
                x["driver_name"],
            )
        )
        c_lead = entries[0]["points"] if entries else 0.0
        for idx, e in enumerate(entries, start=1):
            e["class_position"] = idx
            diff = c_lead - e["points"]
            e["class_gap"] = "—" if idx == 1 else f"-{diff:g}"
        class_standings.append(
            {
                "car_class_id": cid,
                "class_name": entries[0]["class_name"] if entries else f"Class {cid}",
                "is_user_class": any(e["is_player"] for e in entries) or (cid == user_class_id),
                "standings": entries,
            }
        )

    # Build cumulative progression series for top 5 + player
    round_nums = sorted(round_nums_set)
    series_drivers: list[str] = [e["driver_name"] for e in ordered[:5]]
    for e in ordered:
        if e["is_player"] and e["driver_name"] not in series_drivers:
            series_drivers.append(e["driver_name"])

    progression = []
    for dname in series_drivers:
        running = 0.0
        vals = []
        for rn in round_nums:
            running += per_round_pts.get(dname, {}).get(rn, 0.0)
            vals.append(running)
        progression.append(
            {
                "driver_name": dname,
                "is_player": totals[dname]["is_player"],
                "values": vals,
            }
        )

    from backend.career_immersion import compute_teams_and_h2h

    teams_info = compute_teams_and_h2h(conn, championship_id, ordered)

    return {
        "standings": ordered,
        "class_standings": class_standings,
        "team_standings": teams_info["team_standings"],
        "teammate_h2h": teams_info["teammate_h2h"],
        "user_class_id": user_class_id,
        "rounds_scored": round_nums,
        "progression": progression,
    }


@router.get("/points-systems")
def list_points_systems() -> dict[str, Any]:
    return {"points_systems": POINTS_SYSTEMS}


@router.get("/command-center")
def get_command_center(career_id: int | None = None) -> dict[str, Any]:
    """Return live Driver Command Center payload for HomeView: Next Up, Last 5 Races, Active Programs & Lifetime Stats."""
    from pathlib import Path
    from backend.db import get_settings
    from backend.skilldata import read_skilldata_file

    with db_session() as conn:
        # 1. Active Career profile
        if career_id is not None:
            prof_row = conn.execute("SELECT * FROM career_profiles WHERE id = ?", (int(career_id),)).fetchone()
        else:
            prof_row = conn.execute("SELECT * FROM career_profiles ORDER BY id DESC LIMIT 1").fetchone()
        prof = dict(prof_row) if prof_row else None

        # 2. Active Programs across Career, Custom Championships, and Standalone Marquee Events
        active_programs: list[dict[str, Any]] = []
        champ_rows = conn.execute(
            """
            SELECT * FROM championships
            WHERE status = 'active'
            ORDER BY
                CASE WHEN career_id IS NOT NULL THEN 0
                     WHEN COALESCE(is_crown_jewel, 0) = 1 THEN 1
                     ELSE 2 END,
                updated_at DESC, id DESC
            """
        ).fetchall()

        next_up: dict[str, Any] | None = None
        for row in champ_rows:
            c = dict(row)
            # Filter career programs to the active career's current year
            if c["career_id"] is not None:
                if not prof or int(c["career_id"]) != int(prof["id"]):
                    continue
                cy = int(c.get("career_season_year") or c.get("season_year") or prof["current_year"])
                if cy != int(prof["current_year"]):
                    continue

            rounds = conn.execute(
                """
                SELECT id, round_number, track_id, track_name, status, round_date, weather_summary
                FROM rounds
                WHERE championship_id = ?
                ORDER BY round_number ASC
                """,
                (c["id"],),
            ).fetchall()
            completed = [r for r in rounds if r["status"] == "completed"]
            upcoming = [r for r in rounds if r["status"] != "completed"]
            next_r = upcoming[0] if upcoming else None

            st = compute_standings(conn, c["id"])
            player_row = next((s for s in st["standings"] if s["is_player"]), None)
            user_pos = f"P{player_row['position']}" if player_row else "—"
            player_pts = float(player_row["points"]) if player_row else 0.0
            pts_gap = (
                "Leader"
                if (player_row and player_row["position"] == 1)
                else f"{player_row['gap']} pts off P1"
                if player_row
                else "Season ready"
            )

            source = (
                "career"
                if c["career_id"] is not None
                else ("marquee" if c.get("is_crown_jewel") else "custom")
            )
            prog_item = {
                "source": source,
                "championship_id": int(c["id"]),
                "career_id": int(c["career_id"]) if c["career_id"] is not None else None,
                "name": c["name"],
                "car_id": int(c["car_id"]),
                "car_name": c["car_name"],
                "discipline": c["discipline"],
                "season_year": int(c["season_year"]),
                "completed_rounds": len(completed),
                "total_rounds": len(rounds),
                "user_position": user_pos,
                "player_points": player_pts,
                "points_gap": pts_gap,
                "next_round_id": int(next_r["id"]) if next_r else None,
                "next_round_number": int(next_r["round_number"]) if next_r else None,
                "next_round_track": next_r["track_name"] if next_r else None,
                "next_round_date": str(next_r["round_date"])[:10] if (next_r and next_r["round_date"]) else None,
                "is_crown_jewel": bool(c.get("is_crown_jewel")),
                "is_wildcard": bool(c.get("is_wildcard")),
            }
            active_programs.append(prog_item)

            if next_up is None and next_r is not None:
                next_up = {
                    **prog_item,
                    "track_id": int(next_r["track_id"]),
                    "track_name": next_r["track_name"],
                    "weather_summary": next_r["weather_summary"],
                    "driver_name": prof["driver_name"] if (prof and source == "career") else None,
                    "career_tier": prof["career_tier"] if (prof and source == "career") else None,
                    "money_balance": float(prof["money_balance"]) if (prof and source == "career") else None,
                }

        # 3. Last 5 Completed Races across Career, Custom Championships, and Marquee Events
        recent_rows = conn.execute(
            """
            SELECT sr.championship_id, sr.round_id, sr.position, sr.incidents, sr.best_lap_ms,
                   r.round_number, r.round_date, r.track_name,
                   c.name AS championship_name, c.car_name, c.career_id,
                   COALESCE(c.is_crown_jewel, 0) AS is_crown_jewel
            FROM session_results sr
            JOIN sessions s ON s.id = sr.session_id
            JOIN rounds r ON r.id = sr.round_id
            JOIN championships c ON c.id = sr.championship_id
            WHERE sr.is_player = 1 AND s.session_type = 6
            ORDER BY COALESCE(r.round_date, '') DESC, sr.id DESC
            LIMIT 5
            """
        ).fetchall()
        recent_results = [
            {
                "championship_id": int(r["championship_id"]),
                "round_id": int(r["round_id"]),
                "championship_name": r["championship_name"],
                "source": (
                    "career"
                    if r["career_id"] is not None
                    else ("marquee" if r["is_crown_jewel"] else "custom")
                ),
                "round_number": int(r["round_number"]),
                "round_date": str(r["round_date"] or "")[:10],
                "track_name": r["track_name"],
                "car_name": r["car_name"],
                "position": int(r["position"]) if r["position"] is not None else None,
                "incidents": int(r["incidents"] or 0),
                "best_lap_ms": int(r["best_lap_ms"]) if r["best_lap_ms"] else None,
            }
            for r in recent_rows
        ]

        # 4. Lifetime Stats across all modes + Best AI Pace Rating
        agg = conn.execute(
            """
            SELECT COUNT(*) AS starts,
                   SUM(CASE WHEN sr.position = 1 THEN 1 ELSE 0 END) AS wins,
                   SUM(CASE WHEN sr.position <= 3 THEN 1 ELSE 0 END) AS podiums
            FROM session_results sr
            JOIN sessions s ON s.id = sr.session_id
            WHERE sr.is_player = 1 AND s.session_type = 6
            """
        ).fetchone()
        best_ai_pace: float | None = None
        try:
            cfg = get_settings(conn)
            parsed_sk = read_skilldata_file(Path(cfg["iracing_docs_dir"]) / "skilldata.ini")
            vals = [
                float(v)
                for sec in parsed_sk.values()
                for v in sec.values()
                if isinstance(v, (int, float))
            ]
            if vals:
                best_ai_pace = round(max(vals), 1)
        except Exception:
            best_ai_pace = None

        return {
            "active_career": (
                {
                    "id": int(prof["id"]),
                    "driver_name": prof["driver_name"],
                    "career_tier": prof["career_tier"],
                    "current_year": int(prof["current_year"]),
                    "current_date": prof.get("current_date"),
                    "money_balance": float(prof["money_balance"] or 0.0),
                }
                if prof
                else None
            ),
            "next_up": next_up,
            "recent_results": recent_results,
            "active_programs": active_programs,
            "lifetime_stats": {
                "starts": int(agg["starts"] or 0) if agg else 0,
                "wins": int(agg["wins"] or 0) if agg else 0,
                "podiums": int(agg["podiums"] or 0) if agg else 0,
                "best_ai_pace": best_ai_pace,
            },
        }


@router.get("")
def list_championships() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM championships WHERE status = 'active' AND career_id IS NULL AND COALESCE(is_crown_jewel, 0) = 0 ORDER BY updated_at DESC"
        ).fetchall()
        out = []
        for row in rows:
            c = dict(row)
            rounds = conn.execute(
                "SELECT id, round_number, track_name, status, round_date FROM rounds "
                "WHERE championship_id = ? ORDER BY round_number ASC",
                (c["id"],),
            ).fetchall()
            completed = [r for r in rounds if r["status"] == "completed"]
            upcoming = [r for r in rounds if r["status"] != "completed"]
            next_r = upcoming[0] if upcoming else None

            st = compute_standings(conn, c["id"])
            player_row = next((s for s in st["standings"] if s["is_player"]), None)
            if player_row:
                user_pos = f"P{player_row['position']}"
                pts_gap = (
                    "Leader"
                    if player_row["position"] == 1
                    else f"{player_row['gap']} pts off P1"
                )
            else:
                user_pos = "—"
                pts_gap = "Season not started"

            c["total_rounds"] = len(rounds)
            c["completed_rounds"] = len(completed)
            c["next_round_id"] = next_r["id"] if next_r else None
            c["next_round_number"] = next_r["round_number"] if next_r else None
            c["next_round_track"] = next_r["track_name"] if next_r else None
            c["user_position"] = user_pos
            c["points_gap"] = pts_gap
            out.append(c)
        return {"championships": out}


@router.post("")
def create_championship(body: ChampionshipCreateInput) -> dict[str, Any]:
    if not body.rounds:
        raise HTTPException(status_code=400, detail="Add at least one round to the calendar.")

    with db_session() as conn:
        cfg = get_settings(conn)
        car = conn.execute("SELECT * FROM cars WHERE car_id = ?", (body.car_id,)).fetchone()
        if not car:
            raise HTTPException(status_code=404, detail=f"Car {body.car_id} not found")

        career_season_year: int | None = None
        charged_entry_fee: float | None = None
        if body.career_id is not None:
            try:
                c_prof = validate_can_start_career_championship(
                    conn, int(body.career_id), int(car["car_id"]), is_contract=bool(body.is_contract)
                )
                career_season_year = int(c_prof["current_year"])
                charged_entry_fee = charge_career_entry_fee(
                    conn,
                    int(body.career_id),
                    car["license_tier"] or "R",
                    body.name.strip(),
                    entry_fee=body.entry_fee,
                    is_contract=bool(body.is_contract),
                )
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Check if car has skilldata.ini or SQLite baseline
        skill_path = Path(cfg["iracing_docs_dir"]) / "skilldata.ini"
        parsed_skill = read_skilldata_file(skill_path)
        rating, _ = lookup_rating(parsed_skill, car["car_path"])
        if rating is None:
            b = conn.execute(
                "SELECT rating FROM skill_baselines WHERE car_path = ? ORDER BY recorded_at DESC LIMIT 1",
                (car["car_path"].lower(),),
            ).fetchone()
            if b:
                rating = b["rating"]
        untested_car = 0 if rating is not None else 1

        if untested_car and not body.allow_untested:
            raise HTTPException(
                status_code=409,
                detail="Car has no skilldata.ini baseline. Run Testing or skip as untested.",
            )

        now = utc_now_iso()
        ai_low = body.ai_low_offset if body.ai_low_offset is not None else int(cfg["ai_low_offset"])
        ai_high = body.ai_high_offset if body.ai_high_offset is not None else int(cfg["ai_high_offset"])

        managed_roster_name = f"CareerHQ_{body.name.replace(' ', '_')}_{body.season_year}"
        airosters_dir = Path(cfg["iracing_docs_dir"]) / "airosters"

        resolved_vault_id = body.roster_vault_id
        use_world_pool = body.roster_source_folder == "__career_world__"
        custom_world_drivers = None
        if not use_world_pool and resolved_vault_id is None and body.roster_source_folder:
            src_folder = airosters_dir / body.roster_source_folder
            if src_folder.exists() and src_folder.is_dir():
                imported = import_roster_to_vault(conn, src_folder)
                resolved_vault_id = imported["vault_entry"]["id"]

        # Build Multiclass configuration if enabled
        multiclass_classes: list[dict[str, Any]] | None = None
        user_car_class_id = 0
        is_multiclass = bool(body.is_multiclass)
        if is_multiclass:
            user_car_class_id = 1
            multiclass_classes = [
                {
                    "class_id": 1,
                    "car_id": car["car_id"],
                    "car_path": car["car_path"],
                    "class_name": car["car_name"],
                }
            ]
            seen_cids = {int(car["car_id"])}
            next_cid = 2
            for opp_id in (body.opponent_car_ids or [])[:3]:
                if int(opp_id) in seen_cids:
                    continue
                opp = conn.execute(
                    "SELECT * FROM cars WHERE car_id = ?", (int(opp_id),)
                ).fetchone()
                if opp:
                    seen_cids.add(int(opp["car_id"]))
                    multiclass_classes.append(
                        {
                            "class_id": next_cid,
                            "car_id": opp["car_id"],
                            "car_path": opp["car_path"],
                            "class_name": opp["car_name"],
                        }
                    )
                    next_cid += 1

        if use_world_pool and body.career_id is not None:
            from backend.world_engine import get_series_drivers_for_roster

            custom_world_drivers = get_series_drivers_for_roster(
                conn=conn,
                career_id=int(body.career_id),
                series_id=body.series_id,
                car_id=int(car["car_id"]),
                car_path=car["car_path"],
                car_tier=car["license_tier"] or "R",
                career_discipline=car["career_discipline"] or "sports_car",
                multiclass_classes=multiclass_classes,
                teammate_driver_id=body.teammate_driver_id,
            )
            resolved_vault_id = None

        roster_info = write_managed_roster_folder(
            conn=conn,
            airosters_dir=airosters_dir,
            managed_folder_name=managed_roster_name,
            vault_roster_id=resolved_vault_id,
            car_id=car["car_id"],
            car_path=car["car_path"],
            paint_set_vault_id=body.paint_set_vault_id,
            multiclass_classes=multiclass_classes,
            custom_drivers=custom_world_drivers,
        )

        # If a multi-car roster was imported, sync multiclass_classes from written roster.json
        if is_multiclass:
            from backend.paint_vault import read_managed_roster_drivers

            written_drivers = read_managed_roster_drivers(
                airosters_dir, roster_info["managed_roster_name"]
            )
            car_name_lookup = {
                r["car_id"]: r["car_name"]
                for r in conn.execute("SELECT car_id, car_name FROM cars").fetchall()
            }
            discovered: dict[int, dict[str, Any]] = {}
            for d in written_drivers:
                cls_id = int(d.get("carClassId") or 0)
                c_id = int(d.get("carId") or car["car_id"])
                c_path = str(d.get("carPath") or car["car_path"])
                if cls_id not in discovered:
                    discovered[cls_id] = {
                        "class_id": cls_id,
                        "car_id": c_id,
                        "car_path": c_path,
                        "class_name": car_name_lookup.get(c_id, c_path),
                    }
                if c_id == int(car["car_id"]):
                    user_car_class_id = cls_id
            if len(discovered) > 1:
                multiclass_classes = sorted(
                    discovered.values(), key=lambda x: x["class_id"]
                )

        cur = conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path,
                roster_vault_id, managed_roster_name, paint_set_vault_id,
                points_system_key, custom_points_json, fastest_lap_bonus, pole_bonus,
                default_practice_min, default_quali_min, default_quali_laps,
                default_race_type, default_race_value, default_tod,
                season_year, career_tier, career_id, is_contract,
                contract_offer_id, career_season_year, entry_fee,
                series_id, champion_prize_usd, teammate_driver_id, teammate_name,
                ai_low_offset, ai_high_offset,
                is_multiclass, multiclass_config_json, user_car_class_id,
                untested_car, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                body.name.strip(),
                body.discipline,
                car["car_id"],
                car["car_name"],
                car["car_path"],
                resolved_vault_id,
                roster_info["managed_roster_name"],
                body.paint_set_vault_id,
                body.points_system_key,
                json.dumps(body.custom_points) if body.custom_points else None,
                1 if body.fastest_lap_bonus else 0,
                1 if body.pole_bonus else 0,
                body.default_practice_min,
                body.default_quali_min,
                body.default_quali_laps,
                body.default_race_type,
                body.default_race_value,
                body.default_tod,
                body.season_year,
                car["license_tier"] if body.career_id is not None else None,
                body.career_id,
                1 if body.is_contract else 0,
                body.contract_offer_id,
                career_season_year,
                charged_entry_fee,
                body.series_id,
                body.champion_prize_usd,
                body.teammate_driver_id,
                body.teammate_name,
                ai_low,
                ai_high,
                1 if is_multiclass else 0,
                json.dumps(multiclass_classes) if multiclass_classes else None,
                user_car_class_id,
                untested_car,
                now,
                now,
            ),
        )
        champ_id = cur.lastrowid

        is_rain_enabled = bool(car["is_rain_enabled"])
        series_meta = (
            next((s for s in MASTER_SERIES if s.get("series_id") == body.series_id), None)
            if body.series_id
            else None
        )

        def _resolve_round_schedule(track_id: int, r_in_item: RoundCreateInput) -> list[dict[str, Any]]:
            tpl = None
            if series_meta:
                for sr in series_meta.get("rounds") or []:
                    if int(sr.get("track_id", -1)) == int(track_id) and sr.get("weekend_schedule"):
                        tpl = sr["weekend_schedule"]
                        break
                if tpl is None:
                    tpl = series_meta.get("weekend_schedule")
            if not tpl:
                tpl = []
                if r_in_item.practice_min > 0:
                    tpl.append(
                        {
                            "key": "fp1",
                            "label": "Practice",
                            "kind": "practice",
                            "day_offset": -1,
                            "tod": "Morning — 09:00",
                            "length_min": int(r_in_item.practice_min),
                            "skippable": True,
                        }
                    )
                tpl.append(
                    {
                        "key": "quali",
                        "label": "Qualifying",
                        "kind": "qualifying",
                        "day_offset": -1,
                        "tod": "Late morning — 11:00",
                        "length_min": int(r_in_item.quali_min),
                    }
                )
                tpl.append(
                    {
                        "key": "race",
                        "label": "Race",
                        "kind": "race",
                        "day_offset": 0,
                        "tod": r_in_item.tod,
                    }
                )
            out_sess: list[dict[str, Any]] = []
            for entry in tpl:
                # Race 2/3 of doubleheader/tripleheader have practice_min == 0 -> omit practice sessions
                if r_in_item.practice_min == 0 and entry.get("kind") == "practice":
                    continue
                item = dict(entry)
                item["status"] = "upcoming"
                item["results"] = []
                item["temp_file"] = None
                out_sess.append(item)
            return out_sess

        for idx, r_in in enumerate(body.rounds, start=1):
            trk = conn.execute(
                "SELECT * FROM tracks WHERE track_id = ?", (r_in.track_id,)
            ).fetchone()
            if not trk:
                raise HTTPException(
                    status_code=404, detail=f"Track {r_in.track_id} not found"
                )
            round_date = _safe_iso_date(body.season_year, r_in.month, r_in.day)
            has_exact_hist_cal = bool(
                body.series_id
                and (HISTORICAL_CALENDARS.get(body.series_id) or {}).get(str(body.season_year))
            )
            if body.series_id and not has_exact_hist_cal:
                sun_date = _snap_to_nearest_sunday(round_date)
                # If the next round is at the same track (doubleheader Race 1), put Race 1 on Saturday
                has_next_same_track = (
                    idx < len(body.rounds)
                    and int(body.rounds[idx].track_id) == int(r_in.track_id)
                )
                if has_next_same_track:
                    round_date = (dt.date.fromisoformat(sun_date) - dt.timedelta(days=1)).isoformat()
                else:
                    round_date = sun_date
            laps_calc = (
                calculate_race_laps(r_in.race_value, trk["track_length_miles"])
                if r_in.race_type == "distance"
                else max(1, int(round(r_in.race_value / 2.0)))
            )
            raw_sessions = _resolve_round_schedule(int(r_in.track_id), r_in)
            enriched_sessions = fetch_weekend_historical_weather(
                latitude=trk["latitude"],
                longitude=trk["longitude"],
                race_date=round_date,
                sessions=raw_sessions,
                is_rain_enabled=is_rain_enabled,
                allow_network=body.fetch_online_weather,
            )
            race_sess = next((s for s in enriched_sessions if s.get("kind") == "race"), None)
            if race_sess and race_sess.get("weather"):
                weather_obj = race_sess["weather"]
                weather_summary = race_sess["weather_summary"]
            else:
                weather_obj, weather_summary = fetch_historical_weather(
                    latitude=trk["latitude"],
                    longitude=trk["longitude"],
                    round_date=round_date,
                    tod_label=r_in.tod,
                    is_rain_enabled=is_rain_enabled,
                    allow_network=body.fetch_online_weather,
                )

            conn.execute(
                """
                INSERT INTO rounds (
                    championship_id, round_number, track_id, track_name, config_name,
                    skill_data_track_key, track_length_miles, round_date, tod,
                    practice_min, quali_min, quali_laps, race_type, race_value,
                    race_laps_calc, weather_json, weather_summary, weekend_sessions_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'upcoming')
                """,
                (
                    champ_id,
                    idx,
                    trk["track_id"],
                    trk["display_name"],
                    trk["config_name"],
                    trk["skill_data_track_key"],
                    trk["track_length_miles"],
                    round_date,
                    r_in.tod,
                    r_in.practice_min,
                    r_in.quali_min,
                    r_in.quali_laps,
                    r_in.race_type,
                    r_in.race_value,
                    laps_calc,
                    json.dumps(weather_obj),
                    weather_summary,
                    json.dumps(enriched_sessions),
                ),
            )

        return {
            "championship_id": champ_id,
            "untested_car": bool(untested_car),
            "roster_info": roster_info,
        }


@router.get("/{championship_id}")
def get_championship_detail(championship_id: int) -> dict[str, Any]:
    with db_session() as conn:
        champ = conn.execute(
            "SELECT * FROM championships WHERE id = ?", (championship_id,)
        ).fetchone()
        if not champ:
            raise HTTPException(status_code=404, detail="Championship not found")

        rounds_rows = conn.execute(
            """
            SELECT r.*, t.country, t.svg_path
            FROM rounds r
            LEFT JOIN tracks t ON t.track_id = r.track_id
            WHERE r.championship_id = ?
            ORDER BY r.round_number ASC
            """,
            (championship_id,),
        ).fetchall()

        rounds_out = []
        reports = []
        for r in rounds_rows:
            rd = dict(r)
            rd["weather"] = json.loads(rd["weather_json"]) if rd.get("weather_json") else None
            # Attach player finish for completed rounds
            if rd["status"] == "completed":
                p_res = conn.execute(
                    """
                    SELECT sr.position, sr.points_awarded
                    FROM session_results sr
                    JOIN sessions s ON s.id = sr.session_id
                    WHERE sr.round_id = ? AND s.session_type = 6 AND sr.is_player = 1
                    LIMIT 1
                    """,
                    (rd["id"],),
                ).fetchone()
                rd["player_finish"] = f"P{p_res['position']}" if p_res else "—"
                if rd.get("race_report_headline"):
                    reports.append(
                        {
                            "round_id": rd["id"],
                            "round_number": rd["round_number"],
                            "track_name": rd["track_name"],
                            "headline": rd["race_report_headline"],
                            "body": rd["race_report_body"],
                        }
                    )
            else:
                rd["player_finish"] = None
            rounds_out.append(rd)

        st = compute_standings(conn, championship_id)
        return {
            "championship": dict(champ),
            "rounds": rounds_out,
            "standings": st["standings"],
            "class_standings": st["class_standings"],
            "team_standings": st["team_standings"],
            "teammate_h2h": st["teammate_h2h"],
            "user_class_id": st["user_class_id"],
            "rounds_scored": st["rounds_scored"],
            "progression": st["progression"],
            "reports": list(reversed(reports)),
        }


@router.post("/{championship_id}/relink-paints")
def relink_championship_paints(championship_id: int) -> dict[str, Any]:
    """Run 3-Step Auto-Binding (Exact -> Same-Car Pool -> Hex Fallback) on a championship's managed roster."""
    from backend.paint_vault import auto_bind_paints_for_managed_roster

    with db_session() as conn:
        champ = conn.execute(
            "SELECT managed_roster_name FROM championships WHERE id = ?",
            (championship_id,),
        ).fetchone()
        if not champ or not champ["managed_roster_name"]:
            raise HTTPException(status_code=404, detail="Championship or managed roster not found")
        cfg = get_settings(conn)
        airosters_dir = Path(cfg["iracing_docs_dir"]) / "airosters"
        try:
            return auto_bind_paints_for_managed_roster(airosters_dir, champ["managed_roster_name"])
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/{championship_id}")
def delete_championship(championship_id: int) -> dict[str, Any]:
    with db_session() as conn:
        cur = conn.execute("DELETE FROM championships WHERE id = ?", (championship_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Championship not found")
        return {"deleted": True, "championship_id": championship_id}
