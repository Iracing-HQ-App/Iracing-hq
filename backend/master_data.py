"""Bundled static iRacing Car & Track master tables (full official catalog loaded from backend/data/)."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path
from typing import Any

_DATA_DIR = Path(__file__).resolve().parent / "data"

MASTER_CARS: list[dict[str, Any]] = json.loads(
    (_DATA_DIR / "cars_catalog.json").read_text(encoding="utf-8")
)

MASTER_TRACKS: list[dict[str, Any]] = json.loads(
    (_DATA_DIR / "tracks_catalog.json").read_text(encoding="utf-8")
)

MASTER_SERIES: list[dict[str, Any]] = json.loads(
    (_DATA_DIR / "series_catalog.json").read_text(encoding="utf-8")
)

_HIST_CAL_PATH = _DATA_DIR / "historical_calendars.json"
HISTORICAL_CALENDARS: dict[str, dict[str, list[dict[str, Any]]]] = (
    json.loads(_HIST_CAL_PATH.read_text(encoding="utf-8"))
    if _HIST_CAL_PATH.exists()
    else {}
)


def snap_month_day_to_sunday(year: int, month: int, day: int) -> tuple[int, int]:
    """Snap a (month, day) date in `year` to the nearest Sunday (weekday == 6)."""
    m = max(1, min(12, int(month)))
    d = max(1, min(31, int(day)))
    while d >= 28:
        try:
            base = dt.date(int(year), m, d)
            break
        except ValueError:
            d -= 1
    else:
        base = dt.date(int(year), m, d)
    wd = base.weekday()
    if wd == 6:
        return base.month, base.day
    delta = -(wd + 1) if wd <= 2 else (6 - wd)
    snapped = base + dt.timedelta(days=delta)
    return snapped.month, snapped.day


def resolve_series_rounds_for_year(
    series: dict[str, Any], year: int | None
) -> tuple[list[dict[str, Any]], bool]:
    """Return (rounds, is_historical_calendar) for `series` in `year`.

    - Uses authentic scraped calendar from historical_calendars.json when available for (series_id, year),
      preserving any per-track weekend_races / weekend_schedule overrides from series_catalog.json.
    - Otherwise uses series['rounds'] snapped to the nearest Sunday of `year` so Fri/Sat/Sun weather aligns.
    """
    sid = str(series.get("series_id") or "")
    overrides_by_tid: dict[int, dict[str, Any]] = {}
    for sr in series.get("rounds") or []:
        tid = int(sr["track_id"])
        ov: dict[str, Any] = {}
        if sr.get("weekend_races"):
            ov["weekend_races"] = sr["weekend_races"]
        if sr.get("weekend_schedule"):
            ov["weekend_schedule"] = sr["weekend_schedule"]
        if ov:
            overrides_by_tid[tid] = ov

    if year is not None:
        hist_rounds = (HISTORICAL_CALENDARS.get(sid) or {}).get(str(int(year)))
        if hist_rounds:
            out: list[dict[str, Any]] = []
            for r in hist_rounds:
                item = dict(r)
                tid = int(item["track_id"])
                if tid in overrides_by_tid:
                    for k, v in overrides_by_tid[tid].items():
                        item.setdefault(k, v)
                out.append(item)
            return out, True

    base_rounds = [dict(r) for r in (series.get("rounds") or [])]
    if year is not None:
        for r in base_rounds:
            sm, sd = snap_month_day_to_sunday(
                int(year), int(r.get("month") or 5), int(r.get("day") or 15)
            )
            r["month"] = sm
            r["day"] = sd
    return base_rounds, False

CAR_TYPES: list[str] = [
    "Formula / Single Seater",
    "Sports Car / GT",
    "Prototype",
    "Oval",
    "Dirt Road",
    "Dirt Oval",
]

# Suggested real-schedule templates (all track_ids synchronized with audited MASTER_TRACKS)
CALENDAR_TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "uk_club",
        "name": "UK Club Tour",
        "discipline": "Road",
        "description": "Classic British circuits from Brands Hatch to Oulton Park.",
        "rounds": [
            {"track_id": 145, "month": 4, "day": 12},
            {"track_id": 341, "month": 4, "day": 26},
            {"track_id": 233, "month": 5, "day": 17},
            {"track_id": 180, "month": 6, "day": 7},
            {"track_id": 297, "month": 6, "day": 28},
            {"track_id": 527, "month": 7, "day": 19},
            {"track_id": 423, "month": 8, "day": 9},
            {"track_id": 146, "month": 9, "day": 6},
        ],
    },
    {
        "key": "euro_formula",
        "name": "European Formula Tour",
        "discipline": "Road",
        "description": "10 iconic European Grand Prix venues across spring and summer.",
        "rounds": [
            {"track_id": 523, "month": 4, "day": 19},
            {"track_id": 485, "month": 5, "day": 3},
            {"track_id": 239, "month": 5, "day": 17},
            {"track_id": 199, "month": 5, "day": 31},
            {"track_id": 145, "month": 6, "day": 14},
            {"track_id": 250, "month": 6, "day": 28},
            {"track_id": 463, "month": 7, "day": 12},
            {"track_id": 413, "month": 7, "day": 26},
            {"track_id": 266, "month": 8, "day": 23},
            {"track_id": 345, "month": 9, "day": 6},
        ],
    },
    {
        "key": "historic_f1",
        "name": "Historic World Championship",
        "discipline": "Road",
        "description": "Classic F1 tour featuring Adelaide, Spa, Monza, Silverstone, Suzuka, and Interlagos.",
        "rounds": [
            {"track_id": 212, "month": 3, "day": 22},
            {"track_id": 266, "month": 4, "day": 19},
            {"track_id": 523, "month": 5, "day": 17},
            {"track_id": 341, "month": 7, "day": 12},
            {"track_id": 390, "month": 7, "day": 26},
            {"track_id": 239, "month": 9, "day": 6},
            {"track_id": 168, "month": 10, "day": 18},
            {"track_id": 580, "month": 11, "day": 8},
        ],
    },
    {
        "key": "imsa_endurance",
        "name": "North American GT Series",
        "discipline": "Road",
        "description": "Daytona, Sebring, Long Beach, Laguna Seca, Watkins Glen, Road America, and Road Atlanta.",
        "rounds": [
            {"track_id": 192, "month": 1, "day": 25},
            {"track_id": 95, "month": 3, "day": 15},
            {"track_id": 179, "month": 4, "day": 19},
            {"track_id": 586, "month": 5, "day": 10},
            {"track_id": 434, "month": 6, "day": 21},
            {"track_id": 596, "month": 8, "day": 2},
            {"track_id": 127, "month": 10, "day": 11},
        ],
    },
    {
        "key": "oval_cup",
        "name": "Stock Car Oval Tour",
        "discipline": "Oval",
        "description": "Daytona, Talladega, Charlotte, and Bristol short-track action.",
        "rounds": [
            {"track_id": 191, "month": 2, "day": 16},
            {"track_id": 101, "month": 4, "day": 13},
            {"track_id": 116, "month": 4, "day": 27},
            {"track_id": 556, "month": 5, "day": 25},
        ],
    },
]


def seed_master_data(conn: sqlite3.Connection) -> None:
    """Insert or update static car & track master rows and auto-heal legacy IDs."""
    valid_car_ids = [c["car_id"] for c in MASTER_CARS]
    valid_track_ids = [t["track_id"] for t in MASTER_TRACKS]

    placeholders_c = ",".join("?" for _ in valid_car_ids)
    conn.execute(f"DELETE FROM cars WHERE car_id NOT IN ({placeholders_c})", valid_car_ids)

    placeholders_t = ",".join("?" for _ in valid_track_ids)
    conn.execute(f"DELETE FROM tracks WHERE track_id NOT IN ({placeholders_t})", valid_track_ids)

    for car in MASTER_CARS:
        conn.execute(
            """
            INSERT INTO cars (
                car_id, car_name, car_path, ai_car_class_id,
                is_rain_enabled, discipline, car_type, category_id,
                career_discipline, license_tier, career_price,
                is_ai_enabled, era_years, real_price_usd, price_basis,
                season_budget_usd, real_world_series_json,
                same_class_competitors_json, multiclass_companions_json,
                real_world_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(car_id) DO UPDATE SET
                car_name = excluded.car_name,
                car_path = excluded.car_path,
                ai_car_class_id = excluded.ai_car_class_id,
                is_rain_enabled = excluded.is_rain_enabled,
                discipline = excluded.discipline,
                car_type = excluded.car_type,
                category_id = excluded.category_id,
                career_discipline = excluded.career_discipline,
                license_tier = excluded.license_tier,
                career_price = excluded.career_price,
                is_ai_enabled = excluded.is_ai_enabled,
                era_years = excluded.era_years,
                real_price_usd = excluded.real_price_usd,
                price_basis = excluded.price_basis,
                season_budget_usd = excluded.season_budget_usd,
                real_world_series_json = excluded.real_world_series_json,
                same_class_competitors_json = excluded.same_class_competitors_json,
                multiclass_companions_json = excluded.multiclass_companions_json,
                real_world_notes = excluded.real_world_notes
            """,
            (
                car["car_id"],
                car["car_name"],
                car["car_path"],
                car["ai_car_class_id"],
                car["is_rain_enabled"],
                car["discipline"],
                car.get("car_type") or "Sports Car / GT",
                car["category_id"],
                car.get("career_discipline") or "sports_car",
                car.get("license_tier") or "D",
                car.get("career_price"),
                1 if car.get("is_ai_enabled") else 0,
                car.get("era_years"),
                car.get("real_price_usd"),
                car.get("price_basis"),
                car.get("season_budget_usd"),
                json.dumps(car["real_world_series"]) if car.get("real_world_series") is not None else None,
                json.dumps(car["same_class_competitors"]) if car.get("same_class_competitors") is not None else None,
                json.dumps(car["multiclass_companions"]) if car.get("multiclass_companions") is not None else None,
                car.get("real_world_notes"),
            ),
        )

    for track in MASTER_TRACKS:
        conn.execute(
            """
            INSERT INTO tracks (
                track_id, track_name, config_name, display_name, country,
                discipline, skill_data_track_key, track_folder,
                track_length_miles, latitude, longitude, svg_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(track_id) DO UPDATE SET
                track_name = excluded.track_name,
                config_name = excluded.config_name,
                display_name = excluded.display_name,
                country = excluded.country,
                discipline = excluded.discipline,
                skill_data_track_key = excluded.skill_data_track_key,
                track_folder = excluded.track_folder,
                track_length_miles = excluded.track_length_miles,
                latitude = excluded.latitude,
                longitude = excluded.longitude,
                svg_path = excluded.svg_path
            """,
            (
                track["track_id"],
                track["track_name"],
                track["config_name"],
                track["display_name"],
                track["country"],
                track["discipline"],
                track["skill_data_track_key"],
                track["track_folder"],
                track["track_length_miles"],
                track["latitude"],
                track["longitude"],
                track["svg_path"],
            ),
        )

    # Auto-heal existing rounds and championships created before V1.1 ID audit
    conn.execute(
        """
        UPDATE rounds
        SET track_id = (
            SELECT t.track_id FROM tracks t
            WHERE LOWER(t.skill_data_track_key) = LOWER(rounds.skill_data_track_key)
            LIMIT 1
        )
        WHERE EXISTS (
            SELECT 1 FROM tracks t
            WHERE LOWER(t.skill_data_track_key) = LOWER(rounds.skill_data_track_key)
              AND t.track_id != rounds.track_id
        )
        """
    )
    conn.execute(
        """
        UPDATE championships
        SET car_id = (
            SELECT c.car_id FROM cars c
            WHERE LOWER(c.car_path) = LOWER(championships.car_path)
            LIMIT 1
        )
        WHERE EXISTS (
            SELECT 1 FROM cars c
            WHERE LOWER(c.car_path) = LOWER(championships.car_path)
              AND c.car_id != championships.car_id
        )
        """
    )
