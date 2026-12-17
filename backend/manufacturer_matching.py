"""Manufacturer-Accurate Real-World AI Car Matching for Marquee Events, Career & Custom Grids.

Parses each real driver's year-matched team/manufacturer from `real_drivers_catalog.json`
and maps it to the exact AI-enabled iRacing chassis when available, with clean class fallbacks.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_REAL_DRIVERS_PATH = Path(__file__).resolve().parent / "data" / "real_drivers_catalog.json"
_REAL_DRIVERS: list[dict[str, Any]] = (
    json.loads(_REAL_DRIVERS_PATH.read_text(encoding="utf-8"))
    if _REAL_DRIVERS_PATH.exists()
    else []
)
_REAL_BY_NAME: dict[str, dict[str, Any]] = {
    str(d.get("full_name") or "").strip().lower(): d for d in _REAL_DRIVERS
}

# Ordered manufacturer keyword patterns (most specific first)
_MARQUE_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("porsche", ("porsche", "penske", "manthey", "proton", "jota", "963", "919", "911")),
    ("ferrari", ("ferrari", "af corse", "frikadelli", "499p", "296", "488", "458", "f430")),
    ("bmw", ("bmw", "wrt", "rowe", "rll", "m hybrid", "m4 gt3", "m8 gte", "m6")),
    ("cadillac", ("cadillac", "action express", "whelen", "v-series", "dpi-v.r")),
    ("acura", ("acura", "wayne taylor", "meyer shank", "arx-06", "arx-05", "nsx", "hpd")),
    ("audi", ("audi", "r18", "r10", "r8 lms", "abt", "phoenix", "land-motorsport")),
    ("aston_martin", ("aston martin", "heart of racing", "valkyrie", "vantage", "dbr9", "prodrive")),
    ("corvette", ("corvette", "pratt miller", "z06", "c8.r", "c7.r", "c6.r")),
    ("mercedes", ("mercedes", "amg", "getspeed", "gruppe m", "winward", "akkodis", "hrt")),
    ("ford", ("ford", "multimatic", "mustang", "tickford", "djr", "dick johnson", "grove", "walkinshaw")),
    ("mclaren", ("mclaren", "720s", "inception", "united autosports gt")),
    ("lamborghini", ("lamborghini", "iron lynx", "huracan", "huracán", "grasser", "sc63")),
    ("chevrolet", ("chevrolet", "camaro", "holden", "triple eight", "red bull ampol", "erebus", "brad jones")),
    ("lotus", ("lotus", "team lotus")),
    ("nissan", ("nissan", "electramotive", "gtp zx")),
]

# Manufacturer -> iRacing car_id per class bucket & era
# All car_ids verified AI-enabled in backend/data/cars_catalog.json
_HYPERCAR_MODERN: dict[str, int] = {
    "porsche": 174,       # Porsche 963 GTP
    "ferrari": 196,       # Ferrari 499P
    "bmw": 159,           # BMW M Hybrid V8
    "cadillac": 168,      # Cadillac V-Series.R GTP
    "acura": 170,         # Acura ARX-06 GTP
    "aston_martin": 212,  # Aston Martin Valkyrie AMR-LMH
    "audi": 98,           # Audi R18
}

_LMP1_HYBRID: dict[str, int] = {
    "porsche": 100,       # Porsche 919
    "audi": 98,           # Audi R18
    "acura": 39,          # HPD ARX-01c
    "ferrari": 196,       # Ferrari 499P fallback
    "bmw": 159,
    "cadillac": 168,
}

_GT3_MAP: dict[str, int] = {
    "porsche": 169,       # Porsche 911 GT3 R (992)
    "ferrari": 173,       # Ferrari 296 GT3
    "bmw": 132,           # BMW M4 GT3 EVO
    "audi": 176,          # Audi R8 LMS EVO II GT3
    "aston_martin": 206,  # Aston Martin Vantage GT3 EVO
    "corvette": 184,      # Chevrolet Corvette Z06 GT3.R
    "chevrolet": 184,     # Chevrolet Corvette Z06 GT3.R
    "mercedes": 156,      # Mercedes-AMG GT3 2020
    "ford": 185,          # Ford Mustang GT3
    "mclaren": 188,       # McLaren 720S GT3 EVO
    "lamborghini": 133,   # Lamborghini Huracán GT3 EVO
    "acura": 194,         # Acura NSX GT3 EVO 22
}

_GTE_MAP: dict[str, int] = {
    "porsche": 102,       # Porsche 911 RSR
    "ferrari": 93,        # Ferrari 488 GTE
    "bmw": 109,           # BMW M8 GTE
    "corvette": 127,      # Chevrolet Corvette C8.R GTE
    "chevrolet": 127,
    "ford": 92,           # Ford GTE
    "aston_martin": 206,  # Vantage fallback
}

_SUPERCARS_MAP: dict[str, int] = {
    "ford": 190,          # Supercars Ford Mustang Gen 3
    "chevrolet": 192,     # Supercars Chevrolet Camaro Gen 3
    "corvette": 192,
}

_HISTORIC_GT_MAP: dict[str, int] = {
    "aston_martin": 64,   # Aston Martin DBR9 GT1
    "corvette": 26,       # Chevrolet Corvette C6.R GT1
    "chevrolet": 26,
    "audi": 76,           # Audi 90 GTO
    "nissan": 77,         # Nissan GTP ZX-T
}


def _detect_marque_in_text(text: str) -> str | None:
    low = (text or "").lower()
    if not low:
        return None
    for marque, keywords in _MARQUE_PATTERNS:
        if any(k in low for k in keywords):
            return marque
    return None


def extract_driver_manufacturer(driver_name: str, year: int) -> str | None:
    """Extract a real driver's manufacturer for `year` from career_trajectory (or nearest year / notes)."""
    rd = _REAL_BY_NAME.get((driver_name or "").strip().lower())
    if not rd:
        return None
    traj = str(rd.get("career_trajectory") or "")
    best_dist = 999
    best_marque: str | None = None
    for part in traj.split(";"):
        m = re.match(r"\s*(\d{4})(?:\s*[–-]\s*(\d{4}))?\s*:\s*(.+)", part.strip())
        if not m:
            continue
        y1 = int(m.group(1))
        y2 = int(m.group(2)) if m.group(2) else y1
        snippet = m.group(3)
        marque = _detect_marque_in_text(snippet)
        if not marque:
            continue
        if y1 <= year <= y2:
            return marque
        dist = min(abs(year - y1), abs(year - y2))
        if dist < best_dist:
            best_dist = dist
            best_marque = marque
    if best_marque:
        return best_marque
    return _detect_marque_in_text(str(rd.get("notes") or ""))


def match_manufacturer_car_id(
    driver_name: str,
    year: int,
    class_bucket: str,
    *,
    allowed_car_ids: list[int] | None = None,
    fallback_car_id: int,
) -> tuple[int, str | None]:
    """Resolve the best iRacing `car_id` for a real driver in `(class_bucket, year)`.

    Returns `(car_id, matched_manufacturer_or_None)`.
    If `allowed_car_ids` is provided, the returned car_id is guaranteed to be in `allowed_car_ids`
    (or `fallback_car_id` if no match fits).
    """
    marque = extract_driver_manufacturer(driver_name, year)
    bucket = (class_bucket or "gt3").lower()
    allowed_set = set(int(x) for x in allowed_car_ids) if allowed_car_ids else None

    candidate: int | None = None
    if marque:
        if bucket in ("hypercar", "gtp", "lmp1"):
            table = _HYPERCAR_MODERN if year >= 2021 else _LMP1_HYBRID
            candidate = table.get(marque)
            if candidate is None and year < 2021:
                candidate = _HYPERCAR_MODERN.get(marque)
        elif bucket == "lmp2":
            candidate = 128 if year >= 2017 else 39
        elif bucket == "gte":
            candidate = _GTE_MAP.get(marque) or _GT3_MAP.get(marque)
        elif bucket == "gt3":
            candidate = _GT3_MAP.get(marque)
        elif bucket == "supercars":
            candidate = _SUPERCARS_MAP.get(marque)
        elif bucket == "historic_gt":
            candidate = _HISTORIC_GT_MAP.get(marque)
        elif bucket == "indycar":
            candidate = 99
        elif bucket == "historic_f1_60s":
            candidate = 42
        elif bucket == "historic_f1_70s":
            candidate = 25

    if candidate is not None:
        if allowed_set is None or candidate in allowed_set:
            return int(candidate), marque

    return int(fallback_car_id), marque
