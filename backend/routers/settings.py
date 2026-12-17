"""Settings, paths, AI spread presets, and Owned/Hidden content management."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.db import backup_database_file, db_session, get_settings, set_setting
from backend.owned_content import is_effective_owned, scan_installed_content
from backend.skilldata import AI_PRESETS, calculate_ai_spread, read_skilldata_file

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    iracing_docs_dir: str | None = None
    iracing_install_dir: str | None = None
    ai_preset: str | None = None
    ai_low_offset: int | None = None
    ai_high_offset: int | None = None
    autosync_enabled: bool | None = None
    player_name: str | None = None
    player_cust_id: int | None = None
    dev_mode: bool | None = None
    enable_contract_targets: bool | None = None


class ContentToggle(BaseModel):
    owned_override: bool | None = None
    hidden: bool | None = None
    clear_owned_override: bool = False


@router.get("")
def read_settings() -> dict[str, Any]:
    with db_session() as conn:
        cfg = get_settings(conn)
        docs_dir = Path(cfg["iracing_docs_dir"])
        install_dir = Path(cfg["iracing_install_dir"])
        skill_path = docs_dir / "skilldata.ini"
        return {
            "settings": cfg,
            "presets": AI_PRESETS,
            "diagnostics": {
                "docs_dir_exists": docs_dir.exists(),
                "aiseasons_exists": (docs_dir / "aiseasons").exists(),
                "airosters_exists": (docs_dir / "airosters").exists(),
                "skilldata_exists": skill_path.exists(),
                "install_dir_exists": install_dir.exists(),
            },
        }


@router.put("")
def update_settings(body: SettingsUpdate) -> dict[str, Any]:
    with db_session() as conn:
        data = body.model_dump(exclude_none=True)
        if "ai_preset" in data and data["ai_preset"] in AI_PRESETS:
            preset = AI_PRESETS[data["ai_preset"]]
            if "ai_low_offset" not in data:
                data["ai_low_offset"] = preset["low_offset"]
            if "ai_high_offset" not in data:
                data["ai_high_offset"] = preset["high_offset"]
        for k, v in data.items():
            set_setting(conn, k, v)
        cfg = get_settings(conn)
    return {"settings": cfg}


@router.post("/scan-content")
def scan_content() -> dict[str, Any]:
    with db_session() as conn:
        cfg = get_settings(conn)
        result = scan_installed_content(conn, cfg["iracing_install_dir"])
    return result


@router.post("/export-db-backup")
def export_db_backup() -> dict[str, Any]:
    dst = backup_database_file(label="manual")
    if not dst:
        raise HTTPException(status_code=404, detail="Database file not found to back up.")
    return {"backed_up": True, "filename": dst.name, "path": str(dst)}


@router.patch("/cars/{car_id}")
def toggle_car(car_id: int, body: ContentToggle) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM cars WHERE car_id = ?", (car_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Car {car_id} not found")
        if body.clear_owned_override:
            conn.execute("UPDATE cars SET owned_override = NULL WHERE car_id = ?", (car_id,))
        elif body.owned_override is not None:
            conn.execute(
                "UPDATE cars SET owned_override = ? WHERE car_id = ?",
                (1 if body.owned_override else 0, car_id),
            )
        if body.hidden is not None:
            conn.execute(
                "UPDATE cars SET hidden = ? WHERE car_id = ?",
                (1 if body.hidden else 0, car_id),
            )
        updated = conn.execute("SELECT * FROM cars WHERE car_id = ?", (car_id,)).fetchone()
        d = dict(updated)
        d["effective_owned"] = is_effective_owned(d["installed"], d["owned_override"])
        return d


@router.patch("/tracks/{track_id}")
def toggle_track(track_id: int, body: ContentToggle) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Track {track_id} not found")
        if body.clear_owned_override:
            conn.execute("UPDATE tracks SET owned_override = NULL WHERE track_id = ?", (track_id,))
        elif body.owned_override is not None:
            conn.execute(
                "UPDATE tracks SET owned_override = ? WHERE track_id = ?",
                (1 if body.owned_override else 0, track_id),
            )
        if body.hidden is not None:
            conn.execute(
                "UPDATE tracks SET hidden = ? WHERE track_id = ?",
                (1 if body.hidden else 0, track_id),
            )
        updated = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
        d = dict(updated)
        d["effective_owned"] = is_effective_owned(d["installed"], d["owned_override"])
        return d


@router.get("/skilldata")
def inspect_skilldata() -> dict[str, Any]:
    """Read-only inspection of Documents\\iRacing\\skilldata.ini."""
    with db_session() as conn:
        cfg = get_settings(conn)
        skill_path = Path(cfg["iracing_docs_dir"]) / "skilldata.ini"
        parsed = read_skilldata_file(skill_path)
        low_off = int(cfg["ai_low_offset"])
        high_off = int(cfg["ai_high_offset"])
        preview = {}
        for car_path, entries in parsed.items():
            rating = entries.get("_road_course") or entries.get("__all")
            spread = (
                calculate_ai_spread(rating, low_off, high_off, "_road_course" if "_road_course" in entries else "__all")
                if rating is not None
                else None
            )
            preview[car_path] = {
                "entries": entries,
                "spread": spread.__dict__ if spread else None,
            }
        return {
            "path": str(skill_path),
            "exists": skill_path.exists(),
            "cars": preview,
        }
