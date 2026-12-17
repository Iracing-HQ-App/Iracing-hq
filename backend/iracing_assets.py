"""On-demand fetcher and local disk cache for official public iRacing car & track assets."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from backend import config as cfg_mod

_DATA_DIR = Path(__file__).resolve().parent / "data"

CAR_ASSETS: dict[str, dict[str, Any]] = json.loads(
    (_DATA_DIR / "car_assets.json").read_text(encoding="utf-8")
)

TRACK_ASSETS: dict[str, dict[str, Any]] = json.loads(
    (_DATA_DIR / "track_assets.json").read_text(encoding="utf-8")
)

_HEADERS = {"User-Agent": "iRacing-Career-HQ/1.1"}


def _cache_root() -> Path:
    root = cfg_mod.ASSET_CACHE_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def fetch_and_cache_bytes(
    url: str,
    cache_rel_path: str,
    *,
    allow_network: bool = True,
    timeout: float = 5.0,
) -> Path | None:
    """Return path to locally cached file, fetching from public iRacing CDN on first request."""
    if not url:
        return None
    dest = _cache_root() / cache_rel_path
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    if not allow_network:
        return None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, headers=_HEADERS)
            if resp.status_code == 200 and resp.content:
                dest.write_bytes(resp.content)
                return dest
    except Exception:
        return None
    return None


def get_car_asset_meta(car_id: int) -> dict[str, Any]:
    return CAR_ASSETS.get(str(car_id), {})


def get_track_asset_meta(track_id: int) -> dict[str, Any]:
    return TRACK_ASSETS.get(str(track_id), {})


def get_cached_car_image(
    car_id: int, *, allow_network: bool = True
) -> Path | None:
    meta = get_car_asset_meta(car_id)
    # Prefer small_image (iRacing's clean 3/4 car card thumbnail) with fallback to large_image
    url = meta.get("thumb_url") or meta.get("image_url") or ""
    if not url:
        return None
    ext = Path(url.split("?")[0]).suffix.lower() or ".jpg"
    return fetch_and_cache_bytes(
        url, f"cars/{car_id}_card{ext}", allow_network=allow_network
    )


def get_cached_car_logo(
    car_id: int, *, allow_network: bool = True
) -> Path | None:
    meta = get_car_asset_meta(car_id)
    url = meta.get("logo_url") or ""
    if not url:
        return None
    ext = Path(url.split("?")[0]).suffix.lower() or ".png"
    return fetch_and_cache_bytes(
        url, f"cars/{car_id}_logo{ext}", allow_network=allow_network
    )


def get_cached_track_logo(
    track_id: int, *, allow_network: bool = True
) -> Path | None:
    meta = get_track_asset_meta(track_id)
    url = meta.get("logo_url") or ""
    if not url:
        return None
    ext = Path(url.split("?")[0]).suffix.lower() or ".png"
    return fetch_and_cache_bytes(
        url, f"tracks/{track_id}_logo{ext}", allow_network=allow_network
    )


def get_cached_track_map_layers(
    track_id: int, *, allow_network: bool = True
) -> dict[str, str] | None:
    """Fetch and locally cache official iRacing multi-layer track map SVGs."""
    meta = get_track_asset_meta(track_id)
    base = (meta.get("track_map_base") or "").strip()
    layers_cfg = meta.get("track_map_layers") or {}
    if not base or not layers_cfg:
        return None

    if not base.endswith("/"):
        base += "/"

    # Order of visual layers matching iRacing UI
    wanted = [
        ("inactive", "inactive"),
        ("active", "active"),
        ("pitroad", "pitroad"),
        ("start_finish", "start-finish"),
        ("turns", "turns"),
    ]
    out: dict[str, str] = {}
    for out_key, cfg_key in wanted:
        fname = layers_cfg.get(cfg_key)
        if not fname:
            continue
        p = fetch_and_cache_bytes(
            base + fname,
            f"tracks/{track_id}_{out_key}.svg",
            allow_network=allow_network,
        )
        if p and p.exists():
            try:
                out[out_key] = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass

    return out if "active" in out else None
