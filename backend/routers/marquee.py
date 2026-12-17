"""Standalone Marquee Events API:
7 iconic one-off events (Le Mans 24h, Indy 500, Rolex 24 at Daytona, Spa 24h, Bathurst 1000,
Nürburgring 24h, Goodwood Revival) with themed Event Pages, Year/Class/Car/Race Length pickers,
Manufacturer-Accurate Real-World AI Grids, and dedicated Active/Completed Marquee History.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.crown_jewels import CROWN_JEWEL_BY_KEY, select_goodwood_allstar_drivers
from backend.db import db_session, get_settings, utc_now_iso
from backend.manufacturer_matching import match_manufacturer_car_id
from backend.master_data import snap_month_day_to_sunday
from backend.paint_vault import atomic_write_json
from backend.routers.championships import compute_standings
from backend.weather_engine import fetch_weekend_historical_weather
from backend.world_engine import REAL_DRIVERS_CATALOG, historical_series_for_year

router = APIRouter(prefix="/api/marquee", tags=["marquee"])

# Rich themed metadata, classes, car pools & playable race-length presets for all 7 Marquee Events
MARQUEE_CATALOG: list[dict[str, Any]] = [
    {
        "key": "le_mans_24h",
        "accent_hex": "#1d4ed8",
        "icon": "nightlight",
        "location": "Le Mans, France",
        "tagline": "The Ultimate Endurance Classic — Night Practice, Sunset Hyperpole & 24-Hour Glory",
        "era_history": (
            "First run in 1923 on the 13.6 km Circuit de la Sarthe, Le Mans pits factory prototypes "
            "and GT machinery down the Mulsanne Straight from afternoon through the dead of night into Sunday's checkered flag."
        ),
        "years": list(range(2010, 2027)),
        "default_year": 2024,
        "race_type": "time",
        "race_length_options": [
            {"label": "1 Hour", "value": 60.0},
            {"label": "2 Hours", "value": 120.0},
            {"label": "3 Hours", "value": 180.0},
            {"label": "6 Hours", "value": 360.0},
            {"label": "24 Hours (Full)", "value": 1440.0},
        ],
        "default_race_value": 120.0,
        "is_multiclass_event": True,
        "grid_size": 32,
        "classes": [
            {
                "key": "hypercar",
                "label": "Hypercar / LMP1",
                "bucket": "hypercar",
                "car_ids": [174, 196, 159, 168, 170, 212, 100, 98],
                "series_sources": ["fia_wec", "imsa_weathertech"],
            },
            {
                "key": "lmp2",
                "label": "LMP2",
                "bucket": "lmp2",
                "car_ids": [128, 39],
                "series_sources": ["european_le_mans_series", "fia_wec"],
            },
            {
                "key": "gt3",
                "label": "LMGT3 / GTE",
                "bucket": "gt3",
                "car_ids": [169, 173, 132, 206, 184, 185, 188, 133, 102, 93, 127, 92],
                "series_sources": ["fia_wec", "gt_world_challenge_europe"],
            },
        ],
    },
    {
        "key": "indy_500",
        "accent_hex": "#dc2626",
        "icon": "speed",
        "location": "Indianapolis, USA",
        "tagline": "The Greatest Spectacle in Racing — 230+ mph Pack Drafting at the Brickyard",
        "era_history": (
            "Held every Memorial Day weekend since 1911 on the famed 2.5-mile Indianapolis Motor Speedway oval. "
            "Master Fast Friday tow speeds, 4-lap qualifying trim, and Carb Day setup before the 500-mile duel."
        ),
        "years": list(range(2010, 2027)),
        "default_year": 2024,
        "race_type": "distance",
        "race_length_options": [
            {"label": "100 Miles (40 Laps)", "value": 100.0},
            {"label": "250 Miles (100 Laps)", "value": 250.0},
            {"label": "500 Miles (Full)", "value": 500.0},
        ],
        "default_race_value": 100.0,
        "is_multiclass_event": False,
        "grid_size": 32,
        "classes": [
            {
                "key": "indycar",
                "label": "NTT IndyCar Oval",
                "bucket": "indycar",
                "car_ids": [99],
                "series_sources": ["ntt_indycar"],
            },
        ],
    },
    {
        "key": "daytona_24h",
        "accent_hex": "#0284c7",
        "icon": "stadium",
        "location": "Daytona Beach, USA",
        "tagline": "North America's Season-Opening Twice-Around-the-Clock Banking Battle",
        "era_history": (
            "Every January, the world's top prototype and GT stars descend on Daytona's 31-degree high banking "
            "and technical infield road course to kick off the international motorsport calendar."
        ),
        "years": list(range(2010, 2027)),
        "default_year": 2024,
        "race_type": "time",
        "race_length_options": [
            {"label": "1 Hour", "value": 60.0},
            {"label": "2 Hours", "value": 120.0},
            {"label": "3 Hours", "value": 180.0},
            {"label": "6 Hours", "value": 360.0},
            {"label": "24 Hours (Full)", "value": 1440.0},
        ],
        "default_race_value": 120.0,
        "is_multiclass_event": True,
        "grid_size": 32,
        "classes": [
            {
                "key": "gtp",
                "label": "GTP / Prototype",
                "bucket": "gtp",
                "car_ids": [168, 174, 159, 170, 212],
                "series_sources": ["imsa_weathertech", "fia_wec"],
            },
            {
                "key": "lmp2",
                "label": "LMP2",
                "bucket": "lmp2",
                "car_ids": [128, 39],
                "series_sources": ["imsa_weathertech", "european_le_mans_series"],
            },
            {
                "key": "gtd",
                "label": "GTD Pro / GT3",
                "bucket": "gt3",
                "car_ids": [169, 173, 132, 184, 156, 185, 206, 133, 188, 194, 176],
                "series_sources": ["imsa_weathertech", "gt_world_challenge_europe"],
            },
        ],
    },
    {
        "key": "spa_24h",
        "accent_hex": "#ea580c",
        "icon": "terrain",
        "location": "Stavelot, Belgium",
        "tagline": "The World's Largest GT3 Endurance Showdown Through Eau Rouge & Raidillon",
        "era_history": (
            "The crown jewel of GT3 endurance racing in the unpredictable Ardennes forest, where factory "
            "Porsche, Ferrari, BMW, Mercedes-AMG, Audi, Aston Martin, and McLaren squads clash day and night."
        ),
        "years": list(range(2010, 2027)),
        "default_year": 2024,
        "race_type": "time",
        "race_length_options": [
            {"label": "1 Hour", "value": 60.0},
            {"label": "2 Hours", "value": 120.0},
            {"label": "3 Hours", "value": 180.0},
            {"label": "6 Hours", "value": 360.0},
            {"label": "24 Hours (Full)", "value": 1440.0},
        ],
        "default_race_value": 120.0,
        "is_multiclass_event": False,
        "grid_size": 32,
        "classes": [
            {
                "key": "gt3",
                "label": "GT3 Pro",
                "bucket": "gt3",
                "car_ids": [169, 173, 132, 156, 176, 206, 188, 133, 185, 184],
                "series_sources": ["gt_world_challenge_europe", "fia_wec"],
            },
        ],
    },
    {
        "key": "bathurst_1000",
        "accent_hex": "#16a34a",
        "icon": "landscape",
        "location": "Bathurst, Australia",
        "tagline": "The Great Race — Top 10 Shootout & Relentless Concrete Walls Across the Mountain",
        "era_history": (
            "Australia's legendary 1,000-kilometer touring car classic at Mount Panorama. Thread the needle "
            "through Skyline, The Dipper, and Forrest's Elbow in thunderous Ford vs. Chevrolet V8 Supercars."
        ),
        "years": list(range(2010, 2027)),
        "default_year": 2024,
        "race_type": "time",
        "race_length_options": [
            {"label": "1 Hour", "value": 60.0},
            {"label": "2 Hours", "value": 120.0},
            {"label": "3 Hours", "value": 180.0},
            {"label": "6 Hours (Full 1000 km)", "value": 360.0},
        ],
        "default_race_value": 120.0,
        "is_multiclass_event": False,
        "grid_size": 24,
        "classes": [
            {
                "key": "supercars",
                "label": "Repco Supercars",
                "bucket": "supercars",
                "car_ids": [190, 192],
                "series_sources": ["repco_supercars"],
            },
        ],
    },
    {
        "key": "nurburgring_24h",
        "accent_hex": "#d97706",
        "icon": "forest",
        "location": "Nürburg, Germany",
        "tagline": "25.3 km of the Green Hell — Nordschleife Night Traffic & Eifel Microclimates",
        "era_history": (
            "Over 170 corners, towering elevation shifts, and infamous Eifel fog and rain make the "
            "ADAC 24h Nürburgring the ultimate test of bravery and car control on the full Gesamtstrecke 24h layout."
        ),
        "years": list(range(2010, 2027)),
        "default_year": 2024,
        "race_type": "time",
        "race_length_options": [
            {"label": "1 Hour", "value": 60.0},
            {"label": "2 Hours", "value": 120.0},
            {"label": "3 Hours", "value": 180.0},
            {"label": "6 Hours", "value": 360.0},
            {"label": "24 Hours (Full)", "value": 1440.0},
        ],
        "default_race_value": 120.0,
        "is_multiclass_event": False,
        "grid_size": 30,
        "classes": [
            {
                "key": "gt3",
                "label": "SP9 / GT3",
                "bucket": "gt3",
                "car_ids": [169, 132, 156, 176, 173, 206, 133, 185],
                "series_sources": ["gt_world_challenge_europe", "fia_wec"],
            },
        ],
    },
    {
        "key": "goodwood_revival",
        "accent_hex": "#9333ea",
        "icon": "history_edu",
        "location": "Hampshire, UK (Thruxton)",
        "tagline": "Golden-Era Historic Grand Prix & Vintage GT Classics — Pure Mechanical Racing",
        "era_history": (
            "Celebrating classic motorsport heritage on Thruxton's ultra-fast British airfield sweepers "
            "every early September — featuring 1960s Grand Prix cigars, 1970s ground-effect icons, and thunderous GT1/IMSA classics."
        ),
        "years": [1967, 1979, 2006],
        "year_labels": {
            "1967": "1967 · 1960s Grand Prix Era",
            "1979": "1979 · 1970s Ground-Effect Era",
            "2006": "2006 · GT1 & IMSA Heritage",
        },
        "default_year": 1967,
        "race_type": "time",
        "race_length_options": [
            {"label": "20 Minutes", "value": 20.0},
            {"label": "30 Minutes", "value": 30.0},
            {"label": "45 Minutes", "value": 45.0},
            {"label": "60 Minutes", "value": 60.0},
        ],
        "default_race_value": 30.0,
        "is_multiclass_event": False,
        "grid_size": 22,
        "classes": [
            {
                "key": "historic_f1_60s",
                "label": "1960s Grand Prix (Lotus 49)",
                "bucket": "historic_f1_60s",
                "car_ids": [42],
                "series_sources": ["historic_gp_1967"],
            },
            {
                "key": "historic_f1_70s",
                "label": "1970s Grand Prix (Lotus 79)",
                "bucket": "historic_f1_70s",
                "car_ids": [25],
                "series_sources": ["historic_gp_1979"],
            },
            {
                "key": "historic_gt",
                "label": "Historic GT1 & IMSA Classics",
                "bucket": "historic_gt",
                "car_ids": [64, 26, 76, 77],
                "series_sources": ["historic_imsa_classics"],
            },
        ],
    },
]

MARQUEE_BY_KEY: dict[str, dict[str, Any]] = {m["key"]: m for m in MARQUEE_CATALOG}


class StartMarqueeRequest(BaseModel):
    year: int
    class_key: str
    car_id: int
    race_value: float | None = None


def _resolve_event_track(conn, cj: dict[str, Any]) -> dict[str, Any]:
    for tid in (cj["track_id"], cj.get("fallback_track_id")):
        if not tid:
            continue
        row = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (int(tid),)).fetchone()
        if row:
            return dict(row)
    row = conn.execute("SELECT * FROM tracks LIMIT 1").fetchone()
    return dict(row)


def _select_real_drivers_for_event(
    series_sources: list[str],
    year: int,
    count: int,
    used_names: set[str],
) -> list[dict[str, Any]]:
    """Select era-matched real drivers from real_drivers_catalog.json for a Marquee Event class."""
    source_set = set(series_sources)
    scored: list[tuple[int, float, dict[str, Any]]] = []
    for rd in REAL_DRIVERS_CATALOG:
        name = str(rd.get("full_name") or "").strip()
        if not name or name in used_names:
            continue
        a_start = int(rd.get("active_start") or 2010)
        a_end = int(rd.get("active_end") or 2026)
        in_era = (a_start <= year <= a_end) or (year < 2006 and str(rd.get("primary_series_id") or "") in source_set)
        hist = historical_series_for_year(name, year, exact_only=True)
        exact_match = hist is not None and hist[0] in source_set
        primary_match = str(rd.get("primary_series_id") or "") in source_set
        if not (exact_match or (primary_match and in_era)):
            continue
        priority = 0 if exact_match else 1
        scored.append((priority, -float(rd.get("peak_skill") or 80.0), rd))

    scored.sort(key=lambda x: (x[0], x[1], str(x[2].get("full_name") or "")))
    picked: list[dict[str, Any]] = []
    for _prio, _neg_sk, rd in scored:
        if len(picked) >= count:
            break
        used_names.add(str(rd["full_name"]))
        picked.append(rd)
    return picked


def _build_marquee_grid_plan(
    conn,
    meta: dict[str, Any],
    year: int,
    player_class_key: str,
    player_car_id: int,
) -> dict[str, Any]:
    """Build a manufacturer-accurate AI grid plan respecting iRacing's 7-car multiclass limit."""
    cars_by_id = {
        int(r["car_id"]): dict(r)
        for r in conn.execute(
            "SELECT *, COALESCE(owned_override, installed) AS effective_owned FROM cars WHERE hidden = 0 AND is_ai_enabled = 1"
        ).fetchall()
    }
    if player_car_id not in cars_by_id:
        raise ValueError(f"Car {player_car_id} is not available or not AI-enabled")

    classes_cfg = meta["classes"]
    player_cls = next((c for c in classes_cfg if c["key"] == player_class_key), classes_cfg[0])
    total_ai = int(meta.get("grid_size") or 28)

    # Determine which classes run on track (multiclass for Le Mans & Daytona; single class for others)
    active_classes = classes_cfg if (meta.get("is_multiclass_event") and len(classes_cfg) > 1) else [player_cls]
    # Allocate seats across active classes
    per_class_counts: dict[str, int] = {}
    if len(active_classes) == 1:
        per_class_counts[active_classes[0]["key"]] = total_ai
    else:
        base_n = total_ai // len(active_classes)
        rem = total_ai % len(active_classes)
        for idx, c in enumerate(active_classes):
            per_class_counts[c["key"]] = base_n + (1 if idx < rem else 0)

    # Respect iRacing's safe multiclass cap (max 7 distinct car models per session)
    max_distinct_models = 7
    chosen_models: list[int] = [int(player_car_id)]
    # Reserve at least 1 model per other active class first
    for c in active_classes:
        if c["key"] == player_cls["key"]:
            continue
        for cid in c["car_ids"]:
            if cid in cars_by_id and cid not in chosen_models and len(chosen_models) < max_distinct_models:
                chosen_models.append(cid)
                break

    used_names: set[str] = set()
    used_nums: set[str] = {"1"}
    rng = random.Random(int(hashlib.sha256(f"marquee:{meta['key']}:{year}:{player_car_id}".encode()).hexdigest()[:8], 16))
    entries: list[dict[str, Any]] = []

    for c in active_classes:
        seat_n = per_class_counts[c["key"]]
        valid_pool = [cid for cid in c["car_ids"] if cid in cars_by_id]
        if c["key"] == player_cls["key"] and player_car_id not in valid_pool:
            valid_pool.insert(0, player_car_id)
        fallback_cid = player_car_id if c["key"] == player_cls["key"] else (valid_pool[0] if valid_pool else player_car_id)

        if meta["key"] == "goodwood_revival":
            real_drvs = select_goodwood_allstar_drivers(year, seat_n, used_names)
        else:
            real_drvs = _select_real_drivers_for_event(c["series_sources"], year, seat_n, used_names)
        for idx in range(seat_n):
            if idx < len(real_drvs):
                rd = real_drvs[idx]
                dname = str(rd["full_name"])
                cnum = str(rd.get("car_number") or rng.randint(2, 99))
                raw_hex = str(rd.get("livery_hex") or "#1c4f9c,#ffffff,#141921")
                skill = int(round(max(55, min(98, float(rd.get("peak_skill") or 82.0)))))
                aggr = int(rd.get("aggression") or 60)
                is_real = True
            else:
                dname = f"{c['label'].split()[0]} Pro #{idx + 1}"
                cnum = str(rng.randint(2, 99))
                raw_hex = "#334155,#f97316,#ffffff"
                skill = rng.randint(68, 88)
                aggr = rng.randint(45, 75)
                is_real = False

            while cnum in used_nums:
                cnum = str(rng.randint(2, 99))
            used_nums.add(cnum)

            # Manufacturer-accurate car match!
            matched_cid, marque = match_manufacturer_car_id(
                dname,
                year,
                c["bucket"],
                allowed_car_ids=valid_pool,
                fallback_car_id=fallback_cid,
            )
            # Enforce max 7 distinct models across the entire session
            if matched_cid not in chosen_models:
                if len(chosen_models) < max_distinct_models:
                    chosen_models.append(matched_cid)
                else:
                    # Pick an already-chosen model in this same class
                    same_cls_chosen = [x for x in chosen_models if x in valid_pool]
                    matched_cid = same_cls_chosen[idx % len(same_cls_chosen)] if same_cls_chosen else fallback_cid

            car_obj = cars_by_id[matched_cid]
            entries.append(
                {
                    "driver_name": dname,
                    "car_number": cnum,
                    "livery_hex": raw_hex,
                    "skill": skill,
                    "aggression": aggr,
                    "is_real": is_real,
                    "manufacturer": marque,
                    "class_key": c["key"],
                    "class_label": c["label"],
                    "car_id": int(matched_cid),
                    "car_name": str(car_obj["car_name"]),
                    "car_path": str(car_obj["car_path"]),
                }
            )

    # Assign sequential carClassId per distinct model if >1 model is on track
    is_multi = len(chosen_models) > 1
    class_id_by_car: dict[int, int] = {}
    multiclass_config: list[dict[str, Any]] = []
    if is_multi:
        for idx_m, cid_m in enumerate(chosen_models, start=1):
            class_id_by_car[cid_m] = idx_m
            co = cars_by_id[cid_m]
            multiclass_config.append(
                {
                    "class_id": idx_m,
                    "car_id": cid_m,
                    "car_path": str(co["car_path"]),
                    "class_name": str(co["car_name"]),
                }
            )
    user_class_id = class_id_by_car.get(int(player_car_id), 0)

    return {
        "entries": entries,
        "is_multiclass": is_multi,
        "chosen_models": chosen_models,
        "class_id_by_car": class_id_by_car,
        "multiclass_config": multiclass_config,
        "user_car_class_id": user_class_id,
    }


@router.get("/events")
def list_marquee_events() -> dict[str, Any]:
    """Return all 7 themed Marquee Events plus standalone Active & Completed Marquee Event history."""
    with db_session() as conn:
        events_out: list[dict[str, Any]] = []
        for meta in MARQUEE_CATALOG:
            cj = CROWN_JEWEL_BY_KEY[meta["key"]]
            track = _resolve_event_track(conn, cj)
            events_out.append(
                {
                    **meta,
                    "name": cj["name"],
                    "short_name": cj["short_name"],
                    "track_id": int(track["track_id"]),
                    "track_name": str(track["display_name"]),
                    "track_length_miles": float(track.get("length_miles") or 0.0),
                    "month": int(cj["month"]),
                    "day": int(cj["day"]),
                    "weekend_schedule": cj["weekend_schedule"],
                }
            )

        # Standalone Marquee Events history (career_id IS NULL AND is_crown_jewel = 1)
        rows = conn.execute(
            """
            SELECT * FROM championships
            WHERE career_id IS NULL AND COALESCE(is_crown_jewel, 0) = 1
            ORDER BY updated_at DESC, id DESC
            """
        ).fetchall()
        active_events: list[dict[str, Any]] = []
        completed_events: list[dict[str, Any]] = []
        for row in rows:
            c = dict(row)
            r_row = conn.execute(
                "SELECT id, round_number, track_name, status, round_date FROM rounds WHERE championship_id = ? ORDER BY round_number ASC LIMIT 1",
                (c["id"],),
            ).fetchone()
            st = compute_standings(conn, c["id"])
            player_row = next((s for s in st["standings"] if s["is_player"]), None)
            item = {
                "championship_id": int(c["id"]),
                "round_id": int(r_row["id"]) if r_row else None,
                "crown_jewel_key": c.get("crown_jewel_key"),
                "name": c["name"],
                "car_id": int(c["car_id"]),
                "car_name": c["car_name"],
                "season_year": int(c["season_year"]),
                "track_name": r_row["track_name"] if r_row else "",
                "round_date": str(r_row["round_date"])[:10] if (r_row and r_row["round_date"]) else None,
                "status": c["status"],
                "user_position": f"P{player_row['position']}" if player_row else "—",
                "accent_hex": MARQUEE_BY_KEY.get(str(c.get("crown_jewel_key") or ""), {}).get("accent_hex", "#e8521a"),
            }
            if c["status"] == "completed":
                completed_events.append(item)
            else:
                active_events.append(item)

        return {
            "events": events_out,
            "active_events": active_events,
            "completed_events": completed_events,
        }


@router.get("/events/{event_key}/preview")
def preview_marquee_event(
    event_key: str,
    year: int | None = Query(default=None),
    class_key: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return year-specific classes/cars, authentic weekend schedule + historical weather, and grid preview."""
    meta = MARQUEE_BY_KEY.get(event_key)
    cj = CROWN_JEWEL_BY_KEY.get(event_key)
    if not meta or not cj:
        raise HTTPException(status_code=404, detail=f"Marquee event '{event_key}' not found")

    target_year = int(year) if year is not None else int(meta["default_year"])
    with db_session() as conn:
        track = _resolve_event_track(conn, cj)
        cars_rows = conn.execute(
            """
            SELECT car_id, car_name, car_path, discipline, license_tier, is_rain_enabled,
                   COALESCE(owned_override, installed) AS effective_owned
            FROM cars WHERE hidden = 0 AND is_ai_enabled = 1
            """
        ).fetchall()
        cars_by_id = {int(r["car_id"]): dict(r) for r in cars_rows}

        classes_out: list[dict[str, Any]] = []
        for cls in meta["classes"]:
            cls_cars = []
            for cid in cls["car_ids"]:
                if cid in cars_by_id:
                    co = cars_by_id[cid]
                    cls_cars.append(
                        {
                            "car_id": int(co["car_id"]),
                            "car_name": str(co["car_name"]),
                            "license_tier": str(co["license_tier"] or "B"),
                            "effective_owned": bool(co["effective_owned"]),
                        }
                    )
            cls_cars.sort(key=lambda x: (0 if x["effective_owned"] else 1, x["car_name"]))
            classes_out.append(
                {
                    "key": cls["key"],
                    "label": cls["label"],
                    "bucket": cls["bucket"],
                    "cars": cls_cars,
                }
            )

        selected_cls = next((c for c in classes_out if c["key"] == class_key), classes_out[0])
        preview_car_id = (
            selected_cls["cars"][0]["car_id"]
            if selected_cls["cars"]
            else next(iter(cars_by_id.keys()))
        )

        # Resolve exact race Sunday date & weekend historical weather
        snap_m, snap_d = snap_month_day_to_sunday(target_year, int(cj["month"]), int(cj["day"]))
        race_date = dt.date(target_year, snap_m, snap_d).isoformat()
        is_rain_ok = bool(cars_by_id.get(preview_car_id, {}).get("is_rain_enabled", True))
        enriched_sessions = fetch_weekend_historical_weather(
            latitude=float(track.get("latitude") or 48.0),
            longitude=float(track.get("longitude") or 0.2),
            race_date=race_date,
            sessions=cj["weekend_schedule"],
            is_rain_enabled=is_rain_ok,
            allow_network=False,
        )
        schedule_preview = [
            {
                "key": s["key"],
                "label": s["label"],
                "kind": s["kind"],
                "date": s.get("date"),
                "tod": s.get("tod"),
                "length_min": s.get("length_min"),
                "weather_summary": s.get("weather_summary"),
            }
            for s in enriched_sessions
        ]

        grid_plan = _build_marquee_grid_plan(conn, meta, target_year, selected_cls["key"], preview_car_id)

        return {
            "event": {
                **meta,
                "name": cj["name"],
                "short_name": cj["short_name"],
                "track_id": int(track["track_id"]),
                "track_name": str(track["display_name"]),
                "track_length_miles": float(track.get("length_miles") or 0.0),
            },
            "year": target_year,
            "race_date": race_date,
            "classes": classes_out,
            "schedule_preview": schedule_preview,
            "grid_preview": [
                {
                    "driver_name": e["driver_name"],
                    "car_number": e["car_number"],
                    "car_name": e["car_name"],
                    "class_label": e["class_label"],
                    "manufacturer": e["manufacturer"],
                }
                for e in grid_plan["entries"][:16]
            ],
            "grid_total": len(grid_plan["entries"]),
            "distinct_cars": len(grid_plan["chosen_models"]),
        }


@router.post("/events/{event_key}/start")
def start_marquee_event(event_key: str, body: StartMarqueeRequest) -> dict[str, Any]:
    """Create a standalone 1-round Marquee Event with manufacturer-accurate real-world AI grid."""
    meta = MARQUEE_BY_KEY.get(event_key)
    cj = CROWN_JEWEL_BY_KEY.get(event_key)
    if not meta or not cj:
        raise HTTPException(status_code=404, detail=f"Marquee event '{event_key}' not found")

    with db_session() as conn:
        cfg = get_settings(conn)
        track = _resolve_event_track(conn, cj)
        car = conn.execute("SELECT * FROM cars WHERE car_id = ?", (int(body.car_id),)).fetchone()
        if not car:
            raise HTTPException(status_code=400, detail=f"Car {body.car_id} not found")

        try:
            grid_plan = _build_marquee_grid_plan(conn, meta, int(body.year), body.class_key, int(body.car_id))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        now = utc_now_iso()
        year = int(body.year)
        race_val = float(body.race_value) if body.race_value is not None else float(meta["default_race_value"])
        champ_name = f"{cj['name']} {year}"
        snap_m, snap_d = snap_month_day_to_sunday(year, int(cj["month"]), int(cj["day"]))
        race_date = dt.date(year, snap_m, snap_d).isoformat()

        # Write manufacturer-accurate managed AI roster
        docs_dir = Path(cfg["iracing_docs_dir"])
        airosters_dir = docs_dir / "airosters"
        airosters_dir.mkdir(parents=True, exist_ok=True)
        roster_folder = f"CareerHQ_Marquee_{event_key}_{year}_{int(dt.datetime.now().timestamp())}"
        roster_dir = airosters_dir / roster_folder
        roster_dir.mkdir(parents=True, exist_ok=True)

        ai_drivers: list[dict[str, Any]] = []
        for idx, e in enumerate(grid_plan["entries"]):
            hexes = [h.strip().lstrip("#") for h in str(e["livery_hex"]).split(",")]
            while len(hexes) < 3:
                hexes.append("141921")
            ai_drivers.append(
                {
                    "driverName": e["driver_name"],
                    "carNumber": str(e["car_number"]),
                    "carDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                    "suitDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                    "helmetDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                    "numberDesign": "0,0,ffffff,141921,ffffff",
                    "driverSkill": max(1, min(125, int(e["skill"]))),
                    "driverAggression": max(1, min(100, int(e["aggression"]))),
                    "driverOptimism": 55,
                    "driverSmoothness": 65,
                    "pitCrewSkill": 65,
                    "strategyRiskiness": 50,
                    "carId": int(e["car_id"]),
                    "carPath": str(e["car_path"]),
                    "carClassId": int(grid_plan["class_id_by_car"].get(int(e["car_id"]), 0)),
                    "rowIndex": idx,
                    "id": 9801 + idx,
                }
            )
        atomic_write_json(roster_dir / "roster.json", {"drivers": ai_drivers})

        # Create standalone 1-round championship (career_id = NULL, is_crown_jewel = 1)
        cur = conn.execute(
            """
            INSERT INTO championships (
                name, discipline, car_id, car_name, car_path,
                managed_roster_name, points_system_key,
                fastest_lap_bonus, pole_bonus,
                default_practice_min, default_quali_min, default_quali_laps,
                default_race_type, default_race_value, default_tod,
                season_year, series_id,
                is_multiclass, multiclass_config_json, user_car_class_id,
                is_crown_jewel, crown_jewel_key,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'modern_f1', 0, 0, 45, 15, 3, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 'active', ?, ?)
            """,
            (
                champ_name,
                str(car["discipline"] or "Road"),
                int(car["car_id"]),
                str(car["car_name"]),
                str(car["car_path"]),
                roster_folder,
                str(meta["race_type"]),
                race_val,
                str(cj["tod"]),
                year,
                str(cj["series_id"]),
                1 if grid_plan["is_multiclass"] else 0,
                json.dumps(grid_plan["multiclass_config"]) if grid_plan["is_multiclass"] else None,
                int(grid_plan["user_car_class_id"]),
                event_key,
                now,
                now,
            ),
        )
        champ_id = int(cur.lastrowid)

        # Fetch historical weekend weather for all sessions in the authentic schedule
        enriched_sessions = fetch_weekend_historical_weather(
            latitude=float(track.get("latitude") or 48.0),
            longitude=float(track.get("longitude") or 0.2),
            race_date=race_date,
            sessions=cj["weekend_schedule"],
            is_rain_enabled=bool(car["is_rain_enabled"]),
            allow_network=True,
        )
        race_sess = next((s for s in enriched_sessions if s["kind"] == "race"), enriched_sessions[-1])
        tlen = float(track.get("length_miles") or 3.0)
        race_laps_calc = max(5, int(race_val / tlen)) if meta["race_type"] == "distance" and tlen > 0 else 0

        rcur = conn.execute(
            """
            INSERT INTO rounds (
                championship_id, round_number, track_id, track_name, track_length_miles,
                skill_data_track_key, round_date, tod,
                practice_min, quali_min, quali_laps, race_type, race_value, race_laps_calc,
                weather_json, weather_summary, weekend_sessions_json,
                is_crown_jewel, status
            ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, 45, 15, 3, ?, ?, ?, ?, ?, ?, 1, 'upcoming')
            """,
            (
                champ_id,
                int(track["track_id"]),
                str(track["display_name"]),
                tlen,
                str(track.get("skill_data_track_key") or ""),
                race_date,
                str(cj["tod"]),
                str(meta["race_type"]),
                race_val,
                race_laps_calc,
                json.dumps(race_sess.get("weather")) if race_sess.get("weather") else None,
                race_sess.get("weather_summary"),
                json.dumps(enriched_sessions),
            ),
        )
        round_id = int(rcur.lastrowid)

        return {
            "championship_id": champ_id,
            "round_id": round_id,
            "name": champ_name,
            "roster_name": roster_folder,
            "grid_count": len(ai_drivers),
            "distinct_cars": len(grid_plan["chosen_models"]),
            "is_multiclass": grid_plan["is_multiclass"],
            "race_date": race_date,
        }
