"""Catalog endpoints for Cars, Tracks, SVG maps, and Calendar Templates."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from backend.db import db_session, get_settings
from backend.iracing_assets import (
    get_cached_car_image,
    get_cached_car_logo,
    get_cached_track_logo,
    get_cached_track_map_layers,
    get_car_asset_meta,
    get_track_asset_meta,
)
from backend.master_data import (
    CALENDAR_TEMPLATES,
    CAR_TYPES,
    MASTER_SERIES,
    resolve_series_rounds_for_year,
)
from backend.series_eras import resolve_series_for_year
from backend.owned_content import is_effective_owned, scan_installed_content
from backend.skilldata import lookup_rating, read_skilldata_file

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("/cars")
def list_cars(
    discipline: str | None = Query(default=None),
    car_type: str | None = Query(default=None),
    owned_only: bool = Query(default=False),
    ownership: str | None = Query(default=None),  # all | owned | not_owned
    include_hidden: bool = Query(default=False),
    rescan: bool = Query(default=False),
) -> dict[str, Any]:
    with db_session() as conn:
        cfg = get_settings(conn)
        if rescan:
            scan_installed_content(conn, cfg["iracing_install_dir"])
        skill_path = Path(cfg["iracing_docs_dir"]) / "skilldata.ini"
        parsed_skill = read_skilldata_file(skill_path)

        sql = "SELECT * FROM cars WHERE 1=1"
        params: list[Any] = []
        if discipline:
            sql += " AND discipline = ?"
            params.append(discipline)
        if car_type:
            sql += " AND car_type = ?"
            params.append(car_type)
        if not include_hidden:
            sql += " AND hidden = 0"
        sql += " ORDER BY car_name ASC"

        rows = conn.execute(sql, params).fetchall()
        out = []
        eff_filter = (ownership or ("owned" if owned_only else "all")).lower()
        for r in rows:
            d = dict(r)
            eff_owned = is_effective_owned(d["installed"], d["owned_override"])
            d["effective_owned"] = eff_owned
            if eff_filter == "owned" and not eff_owned:
                continue
            if eff_filter == "not_owned" and eff_owned:
                continue
            rating, source = lookup_rating(parsed_skill, d["car_path"])
            if rating is None:
                b = conn.execute(
                    "SELECT rating, track_key FROM skill_baselines "
                    "WHERE car_path = ? ORDER BY recorded_at DESC LIMIT 1",
                    (d["car_path"].lower(),),
                ).fetchone()
                if b:
                    rating = b["rating"]
                    source = f"sqlite:{b['track_key']}"
            d["baseline_rating"] = rating
            d["baseline_source"] = source
            d["has_baseline"] = rating is not None
            out.append(d)
        return {"cars": out, "car_types": CAR_TYPES}


@router.get("/tracks")
def list_tracks(
    discipline: str | None = Query(default=None),
    owned_only: bool = Query(default=False),
    ownership: str | None = Query(default=None),  # all | owned | not_owned
    include_hidden: bool = Query(default=False),
    rescan: bool = Query(default=False),
) -> dict[str, Any]:
    with db_session() as conn:
        cfg = get_settings(conn)
        if rescan:
            scan_installed_content(conn, cfg["iracing_install_dir"])
        sql = "SELECT * FROM tracks WHERE 1=1"
        params: list[Any] = []
        if discipline:
            sql += " AND discipline = ?"
            params.append(discipline)
        if not include_hidden:
            sql += " AND hidden = 0"
        sql += " ORDER BY display_name ASC"

        rows = conn.execute(sql, params).fetchall()
        out = []
        eff_filter = (ownership or ("owned" if owned_only else "all")).lower()
        for r in rows:
            d = dict(r)
            eff_owned = is_effective_owned(d["installed"], d["owned_override"])
            d["effective_owned"] = eff_owned
            if eff_filter == "owned" and not eff_owned:
                continue
            if eff_filter == "not_owned" and eff_owned:
                continue
            out.append(d)
        return {"tracks": out}


@router.get("/templates")
def list_templates() -> dict[str, Any]:
    return {"templates": CALENDAR_TEMPLATES}


@router.get("/series")
def list_real_world_series(
    car_id: int | None = Query(default=None),
    discipline: str | None = Query(default=None),
    year: int | None = Query(default=None),
) -> dict[str, Any]:
    """Return all real-world motorsport series with per-round track ownership and era resolution."""
    with db_session() as conn:
        t_rows = conn.execute(
            "SELECT track_id, installed, owned_override, display_name FROM tracks"
        ).fetchall()
        owned_by_tid = {
            int(r["track_id"]): is_effective_owned(r["installed"], r["owned_override"])
            for r in t_rows
        }
        c_rows = conn.execute(
            "SELECT car_id, car_name, car_path, is_ai_enabled, installed, owned_override, career_discipline, license_tier FROM cars"
        ).fetchall()
        cars_by_id = {
            int(r["car_id"]): {
                **dict(r),
                "is_owned": is_effective_owned(r["installed"], r["owned_override"]),
            }
            for r in c_rows
        }

    matched = []
    others = []
    for s in MASTER_SERIES:
        if discipline and discipline != "all" and s.get("discipline") != discipline:
            continue
        era_info = resolve_series_for_year(s, year, cars_by_id)
        item = {**dict(s), **era_info}
        raw_rounds, is_hist_cal = resolve_series_rounds_for_year(s, year)
        enriched_rounds = []
        owned_cnt = 0
        for r in raw_rounds:
            tid = int(r["track_id"])
            is_own = bool(owned_by_tid.get(tid, False))
            if is_own:
                owned_cnt += 1
            enriched_rounds.append({**r, "effective_owned": is_own})
        item["rounds"] = enriched_rounds
        item["has_historical_calendar"] = is_hist_cal
        item["owned_rounds_count"] = owned_cnt
        item["total_rounds_count"] = len(enriched_rounds)
        era_cars = era_info["era_car_ids"] if year is not None else (s.get("car_ids") or [])
        item["matches_car"] = bool(
            car_id is not None and (int(car_id) in era_cars or int(car_id) in (s.get("car_ids") or []))
        )
        if item["matches_car"]:
            matched.append(item)
        else:
            others.append(item)

    return {
        "matched_series": matched,
        "other_series": others,
        "all_series": matched + others,
    }


@router.get("/car-image/{car_id}")
def get_car_image(car_id: int, offline: bool = Query(default=False)):
    """Serve local iRacing car image or on-demand cached official iRacing CDN render."""
    with db_session() as conn:
        cfg = get_settings(conn)
        car = conn.execute("SELECT car_path FROM cars WHERE car_id = ?", (car_id,)).fetchone()
        if not car:
            raise HTTPException(status_code=404, detail="Car not found")
        install_dir = Path(cfg["iracing_install_dir"])
        car_folder = install_dir / "cars" / car["car_path"].replace("\\", "/").split("/")[0]
        if car_folder.exists() and car_folder.is_dir():
            for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
                matches = list(car_folder.glob(ext))
                if matches:
                    return FileResponse(str(matches[0]))

    cached = get_cached_car_image(car_id, allow_network=not offline)
    if cached and cached.exists():
        return FileResponse(str(cached))
    raise HTTPException(status_code=404, detail="No car image available")


@router.get("/car-logo/{car_id}")
def get_car_logo(car_id: int, offline: bool = Query(default=False)):
    """Serve on-demand cached official iRacing manufacturer/partner logo."""
    cached = get_cached_car_logo(car_id, allow_network=not offline)
    if cached and cached.exists():
        return FileResponse(str(cached))
    raise HTTPException(status_code=404, detail="No car logo available")


@router.get("/car-detail/{car_id}")
def get_car_detail(car_id: int) -> dict[str, Any]:
    """Return full official car specs and asset availability."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM cars WHERE car_id = ?", (car_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Car not found")
        d = dict(row)
        d["effective_owned"] = is_effective_owned(d["installed"], d["owned_override"])
        for jf, key in (
            ("real_world_series_json", "real_world_series"),
            ("same_class_competitors_json", "same_class_competitors"),
            ("multiclass_companions_json", "multiclass_companions"),
        ):
            try:
                d[key] = json.loads(d[jf]) if d.get(jf) else []
            except Exception:
                d[key] = []
        meta = get_car_asset_meta(car_id)
        return {
            "car": d,
            "hp": meta.get("hp"),
            "car_weight": meta.get("car_weight"),
            "has_headlights": meta.get("has_headlights", False),
            "ai_enabled": bool(d.get("is_ai_enabled", meta.get("ai_enabled", True))),
            "specs": meta.get("specs") or [],
            "has_image": bool(meta.get("image_url") or meta.get("thumb_url")),
            "has_logo": bool(meta.get("logo_url")),
            "image_endpoint": f"/api/catalog/car-image/{car_id}",
            "logo_endpoint": f"/api/catalog/car-logo/{car_id}",
        }


@router.get("/track-logo/{track_id}")
def get_track_logo(track_id: int, offline: bool = Query(default=False)):
    """Serve on-demand cached official iRacing track logo."""
    cached = get_cached_track_logo(track_id, allow_network=not offline)
    if cached and cached.exists():
        return FileResponse(str(cached))
    raise HTTPException(status_code=404, detail="No track logo available")


@router.get("/track-map/{track_id}")
def get_track_map(track_id: int, offline: bool = Query(default=False)) -> dict[str, Any]:
    """Return official iRacing multi-layer track map SVGs (fetched on-demand & cached locally)."""
    layers = get_cached_track_map_layers(track_id, allow_network=not offline)
    return {
        "track_id": track_id,
        "official": layers is not None,
        "layers": layers,
    }


@router.get("/track-detail/{track_id}")
def get_track_detail(track_id: int) -> dict[str, Any]:
    """Return official iRacing Track Info metadata (matching iRacing UI Track Info modal)."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Track not found")
        d = dict(row)
        d["effective_owned"] = is_effective_owned(d["installed"], d["owned_override"])
        meta = get_track_asset_meta(track_id)
        len_mi = meta.get("config_length_mi") or d["track_length_miles"]
        len_km = meta.get("config_length_km") or round(float(len_mi) * 1.60934, 2)
        return {
            "track": d,
            "location": meta.get("location") or d["country"] or "—",
            "config_length_mi": len_mi,
            "config_length_km": len_km,
            "track_type": meta.get("track_type") or d["discipline"],
            "pit_speed_mph": meta.get("pit_speed_mph"),
            "pit_speed_kph": meta.get("pit_speed_kph"),
            "night_lighting": bool(meta.get("night_lighting", False)),
            "ai_enabled": bool(meta.get("ai_enabled", True)),
            "corners_per_lap": meta.get("corners_per_lap"),
            "configs_available": meta.get("configs_available") or 1,
            "has_official_map": bool(meta.get("track_map_base") and meta.get("track_map_layers")),
            "has_logo": bool(meta.get("logo_url")),
            "logo_endpoint": f"/api/catalog/track-logo/{track_id}",
            "map_endpoint": f"/api/catalog/track-map/{track_id}",
        }


_HEADSHOTS_INDEX_PATH = Path(__file__).resolve().parent.parent / "data" / "driver_headshots.json"
_HEADSHOTS_CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "asset_cache" / "driver_headshots"
_FICTIONAL_HEADSHOTS_DIR = Path(__file__).resolve().parent.parent / "data" / "fictional_headshots"
_DRIVER_HEADSHOT_URLS: dict[str, str] = (
    json.loads(_HEADSHOTS_INDEX_PATH.read_text(encoding="utf-8"))
    if _HEADSHOTS_INDEX_PATH.exists()
    else {}
)
_FICTIONAL_HEADSHOTS_MALE: list[Path] = (
    sorted(_FICTIONAL_HEADSHOTS_DIR.glob("m_*.jpg"))
    if _FICTIONAL_HEADSHOTS_DIR.exists()
    else []
)
_FICTIONAL_HEADSHOTS_FEMALE: list[Path] = (
    sorted(_FICTIONAL_HEADSHOTS_DIR.glob("f_*.jpg"))
    if _FICTIONAL_HEADSHOTS_DIR.exists()
    else []
)

_FEMALE_FIRST_NAMES: frozenset[str] = frozenset({
    "abbi", "alice", "amna", "amy", "anna", "anneliese", "aria", "ashlyn",
    "ashton", "astrid", "aura", "aurora", "beitske", "bianca", "brittany", "camille",
    "charlotte", "chiara", "chloe", "christina", "claire", "danica", "danielle",
    "doriane", "elena", "elin", "elisa", "emily", "emma", "esmee", "eva",
    "fabienne", "freya", "giulia", "grace", "hailie", "hamda", "hana",
    "hannah", "ines", "isabella", "jessica", "julia", "katherine", "karolina",
    "katie", "kelly", "laura", "lea", "lena", "lilou", "lindsay", "lucia",
    "maja", "maria", "marta", "maya", "michelle", "miyu", "natalia", "nerea",
    "nina", "olivia", "paula", "pippa", "rahel", "rachel", "rebecca", "sabine",
    "sarah", "sheena", "simona", "sofia", "sophia", "susie", "tatiana",
    "tiffany", "toni", "valeria", "victoria", "vicky", "yuna", "zuzanna",
})


def _driver_headshot_slug(name: str) -> str:
    import re
    import unicodedata

    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower()
    return s or "driver"


def _pick_fictional_headshot(name: str, slug: str) -> Path | None:
    import hashlib
    import unicodedata

    norm = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii").strip().lower()
    first = norm.split()[0] if norm.split() else ""
    pool = (
        _FICTIONAL_HEADSHOTS_FEMALE
        if first in _FEMALE_FIRST_NAMES and _FICTIONAL_HEADSHOTS_FEMALE
        else _FICTIONAL_HEADSHOTS_MALE
    )
    if not pool:
        pool = _FICTIONAL_HEADSHOTS_MALE or _FICTIONAL_HEADSHOTS_FEMALE
    if not pool:
        return None
    digest = hashlib.sha256(slug.encode("utf-8")).digest()
    idx = int.from_bytes(digest[:8], "big") % len(pool)
    return pool[idx]


import threading

_HEADSHOT_FETCH_SEM = threading.Semaphore(2)


@router.get("/driver-headshot")
def get_driver_headshot(
    name: str = Query(..., min_length=1),
    offline: bool = Query(default=False),
    allow_fictional: bool = Query(default=True),
    is_player: bool = Query(default=False),
):
    """Serve locally cached driver portrait, Wikimedia portrait, or deterministic bundled portrait."""
    import httpx

    from backend.file_safety import ensure_within_dir

    if is_player:
        raise HTTPException(status_code=404, detail="Player uses initials badge")

    slug = _driver_headshot_slug(name)
    _HEADSHOTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        cand = ensure_within_dir(_HEADSHOTS_CACHE_DIR / f"{slug}{ext}", _HEADSHOTS_CACHE_DIR)
        if cand.exists() and cand.stat().st_size > 500:
            return FileResponse(str(cand))

    url = _DRIVER_HEADSHOT_URLS.get(slug)
    if url and not offline:
        with _HEADSHOT_FETCH_SEM:
            # Re-check cache after acquiring semaphore in case another request just saved it
            dst = _HEADSHOTS_CACHE_DIR / f"{slug}.jpg"
            if dst.exists() and dst.stat().st_size > 500:
                return FileResponse(str(dst))
            try:
                r = httpx.get(
                    url,
                    headers={
                        "User-Agent": "iRacingCareerHQ/1.0 (https://github.com/local/iracing-career-hq; desktop app)",
                    },
                    timeout=8.0,
                    follow_redirects=True,
                )
                if r.status_code == 200 and len(r.content) > 500:
                    dst.write_bytes(r.content)
                    return FileResponse(str(dst))
            except Exception:
                pass

    if allow_fictional:
        fictional = _pick_fictional_headshot(name, slug)
        if fictional and fictional.exists():
            return FileResponse(str(fictional))

    raise HTTPException(status_code=404, detail="Headshot download unavailable")
