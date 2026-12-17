"""API endpoints for Local Paint Vault (Trading Paints Level 1 + 2)."""
from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Any

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend import config as cfg_mod
from backend.db import db_session, get_settings
from backend.file_safety import FileSafetyError, ensure_within_dir, safe_read_json
from backend.livery_colors import (
    extract_driver_livery_colors,
    extract_tp_paint_id,
    fetch_tp_showroom_preview,
    render_tga_thumbnail,
)
from backend.paint_vault import (
    _extract_drivers_list,
    check_missing_tgas,
    get_vault_roster_preview,
    import_roster_to_vault,
    list_available_rosters,
    list_vault_rosters,
    scan_airosters_folder,
)

router = APIRouter(prefix="/api/paint-vault", tags=["paint-vault"])


class ImportRosterRequest(BaseModel):
    folder_name: str
    vault_name: str | None = None
    source_path: str | None = None


@router.get("/scan")
def scan_rosters() -> dict[str, Any]:
    """Scan Documents\\iRacing\\airosters\\ for existing rosters and .tga files."""
    with db_session() as conn:
        cfg = get_settings(conn)
        airosters_dir = Path(cfg["iracing_docs_dir"]) / "airosters"
        found = scan_airosters_folder(airosters_dir)
        return {
            "airosters_dir": str(airosters_dir),
            "exists": airosters_dir.exists(),
            "rosters": found,
        }


@router.post("/import")
def import_roster(body: ImportRosterRequest) -> dict[str, Any]:
    """Import a roster folder (roster.json + .tga files) into the permanent local Paint Vault."""
    with db_session() as conn:
        cfg = get_settings(conn)
        if body.source_path:
            src = Path(body.source_path)
        else:
            src = Path(cfg["iracing_docs_dir"]) / "airosters" / body.folder_name
        if not src.exists() or not src.is_dir():
            raise HTTPException(status_code=404, detail=f"Roster folder not found: {src}")
        try:
            return import_roster_to_vault(conn, src, vault_name=body.vault_name)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/vault")
def get_vault(car_path: str | None = Query(default=None)) -> dict[str, Any]:
    with db_session() as conn:
        return {"rosters": list_vault_rosters(conn, car_path=car_path)}


@router.get("/vault/{vault_id}")
def get_vault_detail(vault_id: int, limit: int = Query(default=25)) -> dict[str, Any]:
    with db_session() as conn:
        try:
            return get_vault_roster_preview(conn, vault_id, limit=limit)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/browse-trading-paints")
def browse_trading_paints() -> dict[str, Any]:
    url = "https://www.tradingpaints.com/collections"
    try:
        webbrowser.open(url)
    except Exception:
        pass
    return {"url": url, "opened": True}


@router.get("/available-rosters")
def get_available_rosters(
    car_path: str | None = Query(default=None),
    car_id: int | None = Query(default=None),
    show_all: bool = Query(default=False),
) -> dict[str, Any]:
    """Return matching rosters from BOTH Local Paint Vault and Documents\\iRacing\\airosters\\."""
    with db_session() as conn:
        cfg = get_settings(conn)
        airosters_dir = Path(cfg["iracing_docs_dir"]) / "airosters"
        rosters = list_available_rosters(
            conn,
            airosters_dir,
            car_path=car_path,
            car_id=car_id,
            show_all=show_all,
        )
        return {"rosters": rosters}


def _resolve_roster_folder(
    conn, source: str, vault_id: int | None, folder_name: str | None
) -> tuple[Path, str]:
    if source == "vault":
        root = cfg_mod.PAINT_VAULT_DIR
        if vault_id is not None:
            row = conn.execute(
                "SELECT folder_name, name FROM paint_vault_rosters WHERE id = ?",
                (vault_id,),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Vault roster not found")
            target = root / row["folder_name"]
            try:
                return ensure_within_dir(target, root), row["folder_name"]
            except FileSafetyError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if folder_name:
            if folder_name in (".", "..") or "/" in folder_name or "\\" in folder_name:
                raise HTTPException(status_code=400, detail="Invalid folder name")
            target = root / folder_name
            try:
                return ensure_within_dir(target, root), folder_name
            except FileSafetyError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail="vault_id or folder_name required")
    if source == "airosters":
        if not folder_name or folder_name in (".", "..") or "/" in folder_name or "\\" in folder_name:
            raise HTTPException(status_code=400, detail="Invalid folder_name")
        cfg = get_settings(conn)
        root = Path(cfg["iracing_docs_dir"]) / "airosters"
        try:
            return ensure_within_dir(root / folder_name, root), folder_name
        except FileSafetyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    raise HTTPException(status_code=400, detail=f"Invalid roster source: {source}")


@router.get("/roster-preview")
def get_any_roster_preview(
    source: str = Query(...),  # "vault" | "airosters"
    vault_id: int | None = Query(default=None),
    folder_name: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return ALL drivers in a Vault or airosters roster with livery colors and .tga thumbnail URLs."""
    with db_session() as conn:
        folder, resolved_name = _resolve_roster_folder(conn, source, vault_id, folder_name)
        roster_file = folder / "roster.json"
        if not roster_file.exists():
            raise HTTPException(status_code=404, detail=f"roster.json not found in {folder}")
        data = safe_read_json(roster_file)
        drivers = _extract_drivers_list(data)
        missing = check_missing_tgas(data, folder)

        enriched = []
        for drv in drivers:
            if not isinstance(drv, dict):
                continue
            tga_name = str(drv.get("carTgaName") or "").strip()
            tga_exists = bool(tga_name and (folder / Path(tga_name).name).exists())
            tp_paint_id = extract_tp_paint_id(tga_name)
            tp_preview_url = (
                f"/api/paint-vault/tp-preview/{tp_paint_id}" if tp_paint_id else None
            )
            tga_preview_url = (
                f"/api/paint-vault/tga-preview?source={quote(source)}"
                f"&folder_name={quote(resolved_name)}"
                f"&tga_name={quote(Path(tga_name).name)}"
                if tga_exists
                else None
            )
            enriched.append(
                {
                    "carNumber": str(drv.get("carNumber") or ""),
                    "driverName": str(drv.get("driverName") or "Driver"),
                    "driverSkill": drv.get("driverSkill"),
                    "driverAggression": drv.get("driverAggression"),
                    "carPath": str(drv.get("carPath") or ""),
                    "carId": drv.get("carId"),
                    "carTgaName": tga_name,
                    "tga_exists": tga_exists,
                    "tp_paint_id": tp_paint_id,
                    "paint_preview_url": tp_preview_url,
                    "tga_preview_url": tga_preview_url,
                    "livery_colors": extract_driver_livery_colors(drv, folder),
                }
            )

        return {
            "source": source,
            "folder_name": resolved_name,
            "total_drivers": len(enriched),
            "drivers": enriched,
            "missing_tgas": missing,
        }


@router.get("/tga-preview")
def get_tga_preview(
    source: str = Query(...),
    folder_name: str = Query(...),
    tga_name: str = Query(...),
):
    """Serve a cached PNG thumbnail of a driver's real .tga paint texture."""
    with db_session() as conn:
        folder, _ = _resolve_roster_folder(conn, source, None, folder_name)
        if not tga_name or tga_name in (".", "..") or "/" in tga_name or "\\" in tga_name:
            raise HTTPException(status_code=400, detail="Invalid TGA filename")
        try:
            tga_path = ensure_within_dir(folder / tga_name, folder)
        except FileSafetyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not tga_path.exists() or tga_path.suffix.lower() != ".tga":
            raise HTTPException(status_code=404, detail="TGA paint file not found")
        thumb = render_tga_thumbnail(tga_path, size=160)
        if not thumb or not thumb.exists():
            raise HTTPException(status_code=500, detail="Could not render TGA thumbnail")
        return FileResponse(str(thumb), media_type="image/png")


@router.get("/tp-preview/{paint_id}")
def get_tp_showroom_preview(paint_id: str):
    """Serve a cached 3D car preview thumbnail from Trading Paints Showroom."""
    if not paint_id.isdigit():
        raise HTTPException(status_code=400, detail="Invalid paint ID")
    thumb = fetch_tp_showroom_preview(paint_id)
    if not thumb or not thumb.exists():
        raise HTTPException(status_code=404, detail="Trading Paints preview not available")
    return FileResponse(str(thumb), media_type="image/jpeg")
