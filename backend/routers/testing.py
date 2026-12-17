"""Standalone Testing flow: 120-min Adaptive AI High Practice-only session + skilldata.ini baseline sync."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.career_engine import get_car_skill_rating, record_career_eval_test
from backend.db import db_session, get_settings, utc_now_iso
from backend.file_safety import atomic_write_json, safe_delete_file
from backend.paint_vault import auto_bind_paints_for_managed_roster, write_managed_roster_folder
from backend.season_builder import build_default_dry_weather, build_season_json
from backend.skilldata import calculate_ai_spread, read_skilldata_file
from backend.world_engine import select_real_drivers_for_test_day

router = APIRouter(prefix="/api/testing", tags=["testing"])

TESTING_TOD_MAP: dict[str, str] = {
    "morning": "09:00:00",
    "noon": "12:00:00",
    "afternoon": "14:30:00",
    "late_afternoon": "17:00:00",
}

ALLOWED_TESTING_EVENT_TYPES = {0, 1, 2, 3, 6, 7, 9}


class StartTestRequest(BaseModel):
    car_id: int
    track_id: int
    roster_vault_id: int | None = None
    weather_event_type: int = 1  # 0=Clear, 1=Partly Cloudy, 2=Mostly Cloudy, 3=Overcast, 6=Light Rain, 7=Rain
    time_of_day: str = "afternoon"  # morning | noon | afternoon | late_afternoon
    career_id: int | None = None


@router.get("/sessions")
def list_test_sessions() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM test_sessions ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
        baselines = conn.execute(
            "SELECT car_path, track_key, rating, source, recorded_at "
            "FROM skill_baselines ORDER BY recorded_at DESC LIMIT 50"
        ).fetchall()
        return {
            "sessions": [dict(r) for r in rows],
            "baselines": [dict(b) for b in baselines],
        }


@router.post("/start")
def start_test_session(body: StartTestRequest) -> dict[str, Any]:
    """Write a temporary 120-min Practice-only test season JSON into Documents\\iRacing\\aiseasons\\."""
    with db_session() as conn:
        cfg = get_settings(conn)
        car = conn.execute("SELECT * FROM cars WHERE car_id = ?", (body.car_id,)).fetchone()
        if not car:
            raise HTTPException(status_code=404, detail=f"Car {body.car_id} not found")
        track = conn.execute(
            "SELECT * FROM tracks WHERE track_id = ?", (body.track_id,)
        ).fetchone()
        if not track:
            raise HTTPException(status_code=404, detail=f"Track {body.track_id} not found")

        docs_dir = Path(cfg["iracing_docs_dir"])
        airosters_dir = docs_dir / "airosters"
        aiseasons_dir = docs_dir / "aiseasons"

        test_drivers: list[dict[str, Any]] | None = None
        target_year = 2026
        if body.roster_vault_id is None:
            test_drivers, target_year = select_real_drivers_for_test_day(
                conn,
                car_id=int(car["car_id"]),
                car_path=str(car["car_path"]),
                career_discipline=str(car["career_discipline"] or "sports_car"),
                era_years=car["era_years"],
                career_id=body.career_id,
                count=10,
            )

        managed_roster_name = f"CareerHQ_Test_{car['car_path'].replace(' ', '_').replace(chr(92), '_')}"
        roster_info = write_managed_roster_folder(
            conn=conn,
            airosters_dir=airosters_dir,
            managed_folder_name=managed_roster_name,
            vault_roster_id=body.roster_vault_id,
            car_id=car["car_id"],
            car_path=car["car_path"],
            custom_drivers=test_drivers,
        )
        if body.roster_vault_id is None:
            try:
                auto_bind_paints_for_managed_roster(airosters_dir, managed_roster_name)
            except Exception:
                pass

        # Build Testing weather using verified Appendix A event_type codes & selected Time of Day
        event_type = int(body.weather_event_type)
        if event_type not in ALLOWED_TESTING_EVENT_TYPES:
            event_type = 1
        # Enforce dry weather for non-rain-enabled cars
        if not bool(car["is_rain_enabled"]) and event_type in {6, 7, 9}:
            event_type = 3

        tod_time = TESTING_TOD_MAP.get(body.time_of_day.lower(), "14:30:00")
        sim_year = max(2008, min(2026, target_year))
        sim_start = f"{sim_year}-05-15T{tod_time}"
        skies_map = {0: 0, 1: 1, 2: 2, 3: 3, 6: 3, 7: 3, 9: 2}
        keyframes = [
            {"event_type": event_type, "index": 0, "time_offset": -120},
            {"event_type": event_type, "index": 1, "time_offset": 0},
            {"event_type": event_type, "index": 2, "time_offset": 60},
            {"event_type": event_type, "index": 3, "time_offset": 120},
        ]
        test_weather = build_default_dry_weather(
            simulated_start_time=sim_start,
            simulated_time_offsets=[],
            temp_c=19 if event_type in {6, 7, 9} else 22,
            rel_humidity=78 if event_type in {6, 7, 9} else 48,
            skies=skies_map.get(event_type, 1),
            keyframes=keyframes,
        )

        season_name = f"CareerHQ Test - {car['car_name']} @ {track['display_name']}"
        season_payload = build_season_json(
            name=season_name,
            car_id=car["car_id"],
            category_id=car["category_id"],
            roster_name=managed_roster_name,
            track_id=track["track_id"],
            mode="testing",
            practice_length=120,
            ai_driver_count=roster_info["driver_count"],
            weather=test_weather,
            simulated_start_time=sim_start,
        )

        safe_slug = f"CareerHQ_Test_{car['car_id']}_{track['track_id']}.json"
        season_file = aiseasons_dir / safe_slug
        atomic_write_json(season_file, season_payload, backup=True)

        now = utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO test_sessions (
                car_id, car_name, car_path, track_id, track_name,
                temp_season_file, status, career_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                car["car_id"],
                car["car_name"],
                car["car_path"],
                track["track_id"],
                track["display_name"],
                str(season_file),
                body.career_id,
                now,
            ),
        )
        test_id = cur.lastrowid
        row = conn.execute("SELECT * FROM test_sessions WHERE id = ?", (test_id,)).fetchone()
        return {
            "session": dict(row),
            "season_file": str(season_file),
            "season_name": season_name,
            "roster_name": managed_roster_name,
            "target_year": target_year,
            "test_drivers": [
                {
                    "driverName": d["driverName"],
                    "carNumber": d["carNumber"],
                    "driverSkill": d["driverSkill"],
                }
                for d in (test_drivers or [])
            ],
        }


@router.post("/{test_id}/sync")
def sync_test_session(test_id: int) -> dict[str, Any]:
    """Read __all and _road_course from skilldata.ini, save baseline, attach to untested championships, and clean up temp season file."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM test_sessions WHERE id = ?", (test_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Test session {test_id} not found")

        cfg = get_settings(conn)
        skill_path = Path(cfg["iracing_docs_dir"]) / "skilldata.ini"
        parsed = read_skilldata_file(skill_path)
        car_key = row["car_path"].strip().lower()
        car_entries = parsed.get(car_key, {})

        baseline_all = car_entries.get("__all")
        baseline_road = car_entries.get("_road_course")

        if baseline_all is None and baseline_road is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"No skilldata.ini baseline found for [{car_key}] yet. "
                    "Complete a few laps in Practice with Adaptive AI High, exit iRacing, then Sync again."
                ),
            )

        now = utc_now_iso()
        if baseline_all is not None:
            conn.execute(
                "INSERT INTO skill_baselines (car_path, track_key, rating, source, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (car_key, "__all", float(baseline_all), "testing_sync", now),
            )
        if baseline_road is not None:
            conn.execute(
                "INSERT INTO skill_baselines (car_path, track_key, rating, source, recorded_at) VALUES (?, ?, ?, ?, ?)",
                (car_key, "_road_course", float(baseline_road), "testing_sync", now),
            )

        # Attach baseline to any untested live championship for this car
        attached = conn.execute(
            "UPDATE championships SET untested_car = 0, updated_at = ? "
            "WHERE LOWER(car_path) = ? AND untested_car = 1 AND status = 'active'",
            (now, car_key),
        ).rowcount

        # Safe cleanup of temporary test season JSON ONLY after baseline confirmed in SQLite
        temp_file = Path(row["temp_season_file"])
        deleted = safe_delete_file(temp_file)

        conn.execute(
            """
            UPDATE test_sessions
            SET status = 'synced', baseline_all = ?, baseline_road = ?, synced_at = ?
            WHERE id = ?
            """,
            (baseline_all, baseline_road, now, test_id),
        )
        updated = conn.execute("SELECT * FROM test_sessions WHERE id = ?", (test_id,)).fetchone()
        primary_rating = baseline_road if baseline_road is not None else baseline_all
        spread = calculate_ai_spread(
            float(primary_rating),
            int(cfg["ai_low_offset"]),
            int(cfg["ai_high_offset"]),
            "_road_course" if baseline_road is not None else "__all",
        )

        career_eval = None
        if row["career_id"] is not None:
            car_row = conn.execute(
                "SELECT career_discipline FROM cars WHERE car_id = ?", (row["car_id"],)
            ).fetchone()
            c_disc = car_row["career_discipline"] if car_row else "sports_car"
            eval_rating = get_car_skill_rating(parsed, row["car_path"], c_disc)
            career_eval = record_career_eval_test(
                conn,
                int(row["career_id"]),
                int(row["car_id"]),
                eval_rating if eval_rating is not None else float(primary_rating),
            )

        return {
            "session": dict(updated),
            "baseline_all": baseline_all,
            "baseline_road": baseline_road,
            "derived_spread": spread.__dict__,
            "attached_championships": attached,
            "temp_file_deleted": deleted,
            "career_evaluation": career_eval,
        }
