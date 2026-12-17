"""Extract 3-color livery palettes ([primary, secondary, accent]) from roster carDesign or .tga paint files."""
from __future__ import annotations

import hashlib
import io
import re
import struct
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from backend import config as cfg_mod

try:
    from PIL import Image  # type: ignore
except Exception:  # pragma: no cover
    Image = None

_HEX6_RE = re.compile(r"^[0-9a-fA-F]{6}$")
_TP_TGA_RE = re.compile(r"^car_(?:num_)?(\d+)\.tga$", re.IGNORECASE)
_TP_SHOWROOM_CDN = "https://showroom-assets.tradingpaints.gg/pics"
_TP_MISS_CACHE: set[str] = set()
_TP_FETCH_SEMAPHORE = threading.Semaphore(4)

_FALLBACK_PALETTES: list[list[str]] = [
    ["#e8521a", "#ffffff", "#141921"],
    ["#c8102e", "#ffffff", "#1a1f29"],
    ["#1c4f9c", "#f5a623", "#ffffff"],
    ["#169c53", "#ffffff", "#141921"],
    ["#f5a623", "#141921", "#ffffff"],
    ["#7c3aed", "#e2e8f0", "#141921"],
    ["#0284c7", "#ffffff", "#0f172a"],
    ["#dc2626", "#facc15", "#141921"],
]


def _clean_hex(token: str | None) -> str | None:
    if not token:
        return None
    t = token.strip().lstrip("#")
    if _HEX6_RE.match(t):
        return f"#{t.lower()}"
    return None


def _sample_tga_colors(tga_path: Path) -> list[str] | None:
    """Sample dominant livery colors from any TGA file (RLE or uncompressed via Pillow)."""
    if Image is not None:
        try:
            with Image.open(tga_path) as im:
                rgb = im.convert("RGB").resize((32, 32))
                get_px = getattr(rgb, "get_flattened_data", rgb.getdata)
            pixels = list(get_px())
            buckets: dict[tuple[int, int, int], int] = {}
            for r, g, b in pixels:
                key = ((r // 32) * 32 + 16, (g // 32) * 32 + 16, (b // 32) * 32 + 16)
                sat = max(r, g, b) - min(r, g, b)
                # Prefer actual paint colors over pure white/black template borders
                weight = 4 if sat > 40 else (1 if 25 < r < 235 else 0)
                if weight > 0:
                    buckets[key] = buckets.get(key, 0) + weight
            if buckets:
                top = sorted(buckets.items(), key=lambda kv: -kv[1])[:3]
                colors = [
                    f"#{min(255, r):02x}{min(255, g):02x}{min(255, b):02x}"
                    for (r, g, b), _ in top
                ]
                while len(colors) < 3:
                    colors.append("#141921" if len(colors) == 2 else "#ffffff")
                return colors
        except Exception:
            pass
    # Fallback pure-Python sampler for uncompressed TGA
    try:
        data = tga_path.read_bytes()
        if len(data) < 18:
            return None
        id_len, cmap_type, img_type = data[0], data[1], data[2]
        if cmap_type != 0 or img_type != 2:
            return None
        width, height, bpp = struct.unpack_from("<HHB", data, 12)
        if bpp not in (24, 32) or width == 0 or height == 0:
            return None
        step_bytes = bpp // 8
        offset = 18 + id_len
        total_pixels = width * height
        stride = max(1, total_pixels // 600)
        buckets = {}
        for idx in range(0, total_pixels, stride):
            pos = offset + idx * step_bytes
            if pos + 3 > len(data):
                break
            b, g, r = data[pos], data[pos + 1], data[pos + 2]
            key = ((r // 32) * 32 + 16, (g // 32) * 32 + 16, (b // 32) * 32 + 16)
            sat = max(r, g, b) - min(r, g, b)
            weight = 3 if sat > 45 else 1
            buckets[key] = buckets.get(key, 0) + weight
        if not buckets:
            return None
        top = sorted(buckets.items(), key=lambda kv: -kv[1])[:3]
        colors = [
            f"#{min(255, r):02x}{min(255, g):02x}{min(255, b):02x}"
            for (r, g, b), _ in top
        ]
        while len(colors) < 3:
            colors.append("#141921" if len(colors) == 2 else "#ffffff")
        return colors
    except Exception:
        return None


def render_tga_thumbnail(tga_path: Path, size: int = 160) -> Path | None:
    """Convert a .tga paint texture to a cached PNG thumbnail in asset_cache/tga_thumbs/."""
    if Image is None or not tga_path.exists():
        return None
    stat = tga_path.stat()
    key = hashlib.sha256(f"{tga_path}|{stat.st_size}|{stat.st_mtime_ns}|{size}".encode("utf-8")).hexdigest()[:20]
    cache_dir = cfg_mod.ASSET_CACHE_DIR / "tga_thumbs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_png = cache_dir / f"{key}.png"
    if out_png.exists() and out_png.stat().st_size > 0:
        return out_png
    try:
        with Image.open(tga_path) as im:
            thumb = im.convert("RGB")
            thumb.thumbnail((size, size))
            thumb.save(out_png, format="PNG", optimize=True)
        return out_png
    except Exception:
        return None


def extract_tp_paint_id(tga_name: str | None) -> str | None:
    """Extract numeric Trading Paints showroom ID from filenames like car_143974.tga."""
    if not tga_name:
        return None
    m = _TP_TGA_RE.match(Path(tga_name).name.strip())
    return m.group(1) if m else None


def fetch_tp_showroom_preview(paint_id: str, max_width: int = 360) -> Path | None:
    """Fetch & cache the real 3D car preview image from Trading Paints Showroom CDN."""
    if not paint_id or not paint_id.isdigit():
        return None
    cache_dir = cfg_mod.ASSET_CACHE_DIR / "tp_thumbs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_jpg = cache_dir / f"{paint_id}.jpg"
    if out_jpg.exists() and out_jpg.stat().st_size > 0:
        return out_jpg
    if paint_id in _TP_MISS_CACHE:
        return None

    raw_bytes: bytes | None = None
    all_404 = True
    with _TP_FETCH_SEMAPHORE:
        if out_jpg.exists() and out_jpg.stat().st_size > 0:
            return out_jpg
        candidates = [
            f"{_TP_SHOWROOM_CDN}/{paint_id}_1.jpg",
            f"{_TP_SHOWROOM_CDN}/{paint_id}_1.png",
            f"{_TP_SHOWROOM_CDN}/{paint_id}_1.jpeg",
            f"{_TP_SHOWROOM_CDN}/{paint_id}_2.jpg",
        ]
        for url in candidates:
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "iRacingCareerHQ/1.1"},
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    if resp.status == 200:
                        raw_bytes = resp.read()
                        break
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    all_404 = False
            except Exception:
                all_404 = False

    if not raw_bytes:
        # Only cache permanent 404s so transient rate-limits/timeouts can retry on refresh
        if all_404:
            _TP_MISS_CACHE.add(paint_id)
        return None

    try:
        if Image is not None:
            with Image.open(io.BytesIO(raw_bytes)) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((max_width, max_width))
                rgb.save(out_jpg, format="JPEG", quality=88, optimize=True)
        else:
            out_jpg.write_bytes(raw_bytes)
        return out_jpg
    except Exception:
        return None


def extract_driver_livery_colors(
    driver: dict[str, Any],
    roster_dir: Path | None = None,
) -> list[str]:
    """Return [primary, secondary, accent] hex colors for a roster driver."""
    # 1. Try carDesign ("pattern,color1,color2,color3")
    design = str(driver.get("carDesign") or "")
    parts = [p.strip() for p in design.split(",")]
    c1 = _clean_hex(parts[1]) if len(parts) > 1 else None
    c2 = _clean_hex(parts[2]) if len(parts) > 2 else None
    c3 = _clean_hex(parts[3]) if len(parts) > 3 else None

    is_blank_white = c1 == "#ffffff" and c2 == "#ffffff" and c3 == "#ffffff"
    if c1 and not is_blank_white:
        return [c1, c2 or "#ffffff", c3 or "#141921"]

    # 2. If custom Trading Paints .tga file exists, sample its dominant livery colors
    tga_name = str(driver.get("carTgaName") or "").strip()
    if tga_name and roster_dir is not None:
        tga_file = roster_dir / tga_name
        if tga_file.exists():
            sampled = _sample_tga_colors(tga_file)
            if sampled:
                return sampled

    # 3. Try numberDesign hex colors if present (e.g. "45,0,#9c2217,#ffd000,#ffd000")
    num_design = str(driver.get("numberDesign") or "")
    num_hexes = [h for h in (_clean_hex(p) for p in num_design.split(",")) if h]
    if len(num_hexes) >= 2:
        return [num_hexes[0], num_hexes[1], num_hexes[2] if len(num_hexes) > 2 else "#141921"]

    # 4. Deterministic fallback palette by driver name
    name = str(driver.get("driverName") or "Driver")
    idx = int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:6], 16) % len(_FALLBACK_PALETTES)
    return list(_FALLBACK_PALETTES[idx])


def build_roster_livery_map(
    roster_drivers: list[dict[str, Any]],
    roster_dir: Path | None = None,
) -> dict[str, list[str]]:
    """Map lowercase driver_name -> [primary, secondary, accent] hex colors."""
    out: dict[str, list[str]] = {}
    for d in roster_drivers:
        if not isinstance(d, dict):
            continue
        name = str(d.get("driverName") or "").strip().lower()
        if name:
            out[name] = extract_driver_livery_colors(d, roster_dir)
    return out
