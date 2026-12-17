"""Historical Real-Date Weather Engine (Open-Meteo Archive API + offline seeded fallback).

Verified Appendix A weather event_type codes:
  0 = Clear
  1 = Partly Cloudy
  2 = Mostly Cloudy
  3 = Overcast
  4 = Fog Light
  5 = Fog Heavy
  6 = Rain Light
  7 = Rain
  8 = Rain Heavy (EXCLUDED in V1 — capped at 7)
  9 = Rain Spotty
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import random
import uuid
from typing import Any

import httpx

EVENT_TYPE_LABELS: dict[int, str] = {
    0: "Clear",
    1: "Partly Cloudy",
    2: "Mostly Cloudy",
    3: "Overcast",
    4: "Fog Light",
    5: "Fog Heavy",
    6: "Rain Light",
    7: "Rain",
    9: "Rain Spotty",
}

TOD_TO_HOUR: dict[str, int] = {
    "Morning — 09:00": 9,
    "Late morning — 11:00": 11,
    "Afternoon — 14:00": 14,
    "Late afternoon — 16:30": 16,
    "Sunset — 18:30": 18,
    "Night — 21:00": 21,
}


def parse_start_hour(tod_label: str) -> tuple[int, int]:
    """Return (hour, minute) from a Time-of-Day UI label."""
    if "16:30" in tod_label:
        return 16, 30
    if "18:30" in tod_label:
        return 18, 30
    for k, h in TOD_TO_HOUR.items():
        if k.lower() in tod_label.lower() or f"{h:02d}:00" in tod_label:
            return h, 0
    return 14, 0


def wmo_to_event_type(
    wmo_code: int,
    precip_mm: float,
    cloud_cover: float,
    *,
    is_rain_enabled: bool,
) -> int:
    """Map WMO weather code + precipitation + cloud cover to verified Appendix A event_type.

    - Excludes event_type 8 (Rain Heavy) in V1 (caps at 7).
    - Forces dry (0..3) when car is NOT rain-enabled.
    """
    is_rain = precip_mm >= 0.2 or wmo_code in {
        51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99
    }
    if is_rain and is_rain_enabled:
        if wmo_code in {80, 81, 82} or (0.2 <= precip_mm < 0.7):
            return 9  # Rain Spotty
        if precip_mm < 2.2 or wmo_code in {51, 53, 55, 61}:
            return 6  # Rain Light
        return 7  # Rain (capped at moderate; event_type 8 excluded in V1)

    if wmo_code in {45, 48}:
        return 4 if is_rain_enabled else 3  # Fog Light (or Overcast for dry-only cars)

    # Dry sky states from cloud cover
    if cloud_cover < 20:
        return 0  # Clear
    if cloud_cover < 50:
        return 1  # Partly Cloudy
    if cloud_cover < 80:
        return 2  # Mostly Cloudy
    return 3  # Overcast


def _build_weather_dict(
    *,
    simulated_start_time: str,
    temp_c: int,
    rel_humidity: int,
    wind_ms: int,
    wind_dir_deg: int,
    keyframes: list[dict[str, int]],
    source: str,
) -> tuple[dict[str, Any], str]:
    """Assemble verified iRacing type=3 weather dict and human-readable summary."""
    # Enforce V1 guardrails: never allow event_type 8
    clean_kfs = []
    for idx, kf in enumerate(keyframes):
        et = int(kf["event_type"])
        if et == 8:
            et = 7
        clean_kfs.append(
            {
                "event_type": et,
                "index": idx,
                "time_offset": int(kf["time_offset"]),
            }
        )

    skies_map = {0: 0, 1: 1, 2: 2, 3: 3, 4: 3, 5: 3, 6: 3, 7: 3, 9: 2}
    main_et = clean_kfs[len(clean_kfs) // 2]["event_type"] if clean_kfs else 1
    wid = f"career_{uuid.uuid4()}"
    weather_obj: dict[str, Any] = {
        "type": 3,
        "temp_units": 1,
        "temp_value": max(4, min(42, int(round(temp_c)))),
        "rel_humidity": max(15, min(98, int(round(rel_humidity)))),
        "fog": 0,
        "wind_dir": int(wind_dir_deg) % 360,
        "wind_units": 1,
        "wind_value": max(0, min(25, int(round(wind_ms)))),
        "skies": skies_map.get(main_et, 1),
        "simulated_start_time": simulated_start_time,
        "simulated_time_multiplier": 1,
        "simulated_time_offsets": [],
        "version": 3,
        "weather_var_initial": 0,
        "weather_var_ongoing": 0,
        "time_of_day": 4,
        "track_water": 0,
        "weather_id": wid,
        "weather_timeline": {
            "keyframes": copy.deepcopy(clean_kfs),
            "wind_direction_option": 0,
            "wind_speed_option": 0,
            "temperature_option": 0,
            "weatherId": wid,
        },
        "keyframes": copy.deepcopy(clean_kfs),
        "_source": source,
    }

    has_rain = any(kf["event_type"] in {6, 7, 9} for kf in clean_kfs)
    start_label = EVENT_TYPE_LABELS.get(clean_kfs[0]["event_type"], "Partly Cloudy")
    mid_label = EVENT_TYPE_LABELS.get(main_et, "Partly Cloudy")
    condition = (
        f"{start_label} → {mid_label}" if start_label != mid_label else mid_label
    )
    rain_tag = "Wet risk" if has_rain else "Dry"
    summary = f"{condition} · {weather_obj['temp_value']}°C · {rain_tag}"
    return weather_obj, summary


def _seeded_offline_weather(
    *,
    latitude: float,
    longitude: float,
    round_date: str,
    tod_label: str,
    is_rain_enabled: bool,
) -> tuple[dict[str, Any], str]:
    """Deterministic local weather generator used when offline or for future dates."""
    hour, minute = parse_start_hour(tod_label)
    simulated_start_time = f"{round_date}T{hour:02d}:{minute:02d}:00"
    seed_str = f"{latitude:.3f}|{longitude:.3f}|{round_date}|{hour}"
    seed_int = int(hashlib.sha256(seed_str.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed_int)

    try:
        month = int(round_date.split("-")[1])
    except Exception:
        month = 6

    # Simple hemisphere-aware seasonal temperature model
    hemisphere_shift = 0 if latitude >= 0 else 6
    season_month = ((month - 1 + hemisphere_shift) % 12) + 1
    seasonal_base = 10 + 14 * (1 - abs(season_month - 7) / 6.0)
    lat_adj = max(-8, min(8, (45 - abs(latitude)) * 0.25))
    temp_c = int(round(seasonal_base + lat_adj + rng.uniform(-3, 4)))
    humidity = rng.randint(38, 78)
    wind_ms = rng.randint(2, 9)
    wind_dir = rng.randint(0, 359)

    # Offsets in minutes: -120 to +150
    offsets = [-120, -60, 0, 30, 60, 90, 120, 150]
    wet_roll = rng.random()
    keyframes: list[dict[str, int]] = []
    if is_rain_enabled and wet_roll < 0.28:
        # Realistic passing light/moderate shower (never event_type 8)
        pattern = [1, 2, 3, 9, 6, 7 if wet_roll < 0.12 else 6, 3, 2]
    else:
        base_sky = rng.choice([0, 1, 1, 2, 3])
        pattern = [
            max(0, min(3, base_sky + rng.choice([-1, 0, 0, 1]))) for _ in offsets
        ]

    for idx, (off, et) in enumerate(zip(offsets, pattern)):
        keyframes.append({"event_type": et, "index": idx, "time_offset": off})

    return _build_weather_dict(
        simulated_start_time=simulated_start_time,
        temp_c=temp_c,
        rel_humidity=humidity,
        wind_ms=wind_ms,
        wind_dir_deg=wind_dir,
        keyframes=keyframes,
        source="Seeded Local",
    )


def fetch_historical_weather(
    *,
    latitude: float,
    longitude: float,
    round_date: str,  # YYYY-MM-DD (supports historical years back to 1940)
    tod_label: str,
    is_rain_enabled: bool,
    allow_network: bool = True,
    timeout_sec: float = 4.0,
) -> tuple[dict[str, Any], str]:
    """Fetch actual historical hourly weather via Open-Meteo Archive API with offline fallback."""
    hour, minute = parse_start_hour(tod_label)
    simulated_start_time = f"{round_date}T{hour:02d}:{minute:02d}:00"

    # Open-Meteo archive covers 1940-01-01 up to ~5 days ago
    today = dt.date.today()
    try:
        parsed_date = dt.date.fromisoformat(round_date)
    except ValueError:
        parsed_date = dt.date(2024, 6, 15)
        round_date = parsed_date.isoformat()
        simulated_start_time = f"{round_date}T{hour:02d}:{minute:02d}:00"

    # If date is in the future (or within last 5 days), query same Month/Day from most recent complete historical year
    query_date = parsed_date
    if query_date > today - dt.timedelta(days=5):
        fallback_year = today.year - 1
        try:
            query_date = parsed_date.replace(year=fallback_year)
        except ValueError:
            # Feb 29 -> Feb 28
            query_date = dt.date(fallback_year, 2, 28)

    if not allow_network or query_date.year < 1940:
        return _seeded_offline_weather(
            latitude=latitude,
            longitude=longitude,
            round_date=round_date,
            tod_label=tod_label,
            is_rain_enabled=is_rain_enabled,
        )

    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": round(latitude, 4),
        "longitude": round(longitude, 4),
        "start_date": query_date.isoformat(),
        "end_date": query_date.isoformat(),
        "hourly": "temperature_2m,relative_humidity_2m,precipitation,weather_code,cloud_cover,wind_speed_10m,wind_direction_10m",
        "wind_speed_unit": "ms",
        "timezone": "auto",
    }

    try:
        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
        hourly = data.get("hourly") or {}
        temps = hourly.get("temperature_2m") or []
        hums = hourly.get("relative_humidity_2m") or []
        precs = hourly.get("precipitation") or []
        codes = hourly.get("weather_code") or []
        clouds = hourly.get("cloud_cover") or []
        winds = hourly.get("wind_speed_10m") or []
        wdirs = hourly.get("wind_direction_10m") or []

        if len(temps) < 24:
            raise ValueError("Incomplete hourly data from Open-Meteo")

        # Build keyframes from -120 min (hour-2) to +180 min (hour+3)
        hour_offsets = [-2, -1, 0, 1, 2, 3]
        keyframes: list[dict[str, int]] = []
        for idx, dh in enumerate(hour_offsets):
            h_idx = max(0, min(23, hour + dh))
            et = wmo_to_event_type(
                int(codes[h_idx] or 0),
                float(precs[h_idx] or 0.0),
                float(clouds[h_idx] or 0.0),
                is_rain_enabled=is_rain_enabled,
            )
            keyframes.append(
                {"event_type": et, "index": idx, "time_offset": dh * 60}
            )

        base_idx = max(0, min(23, hour))
        src_label = f"Open-Meteo {query_date.isoformat()}"
        return _build_weather_dict(
            simulated_start_time=simulated_start_time,
            temp_c=int(round(float(temps[base_idx] or 20))),
            rel_humidity=int(round(float(hums[base_idx] or 50))),
            wind_ms=int(round(float(winds[base_idx] or 3))),
            wind_dir_deg=int(round(float(wdirs[base_idx] or 0))),
            keyframes=keyframes,
            source=src_label,
        )
    except Exception:
        return _seeded_offline_weather(
            latitude=latitude,
            longitude=longitude,
            round_date=round_date,
            tod_label=tod_label,
            is_rain_enabled=is_rain_enabled,
        )


def fetch_weekend_historical_weather(
    *,
    latitude: float,
    longitude: float,
    race_date: str,  # YYYY-MM-DD (day_offset == 0)
    sessions: list[dict[str, Any]],
    is_rain_enabled: bool,
    allow_network: bool = True,
    timeout_sec: float = 5.0,
) -> list[dict[str, Any]]:
    """Fetch multi-day historical weather for an entire race weekend in ONE Open-Meteo call.

    Each session dict should contain `day_offset` (int, e.g. -2=Fri, -1=Sat, 0=Sun) and `tod`.
    Returns a copy of `sessions` enriched with `date`, `weather`, and `weather_summary`.
    """
    if not sessions:
        return []

    today = dt.date.today()
    try:
        base_race_dt = dt.date.fromisoformat(race_date)
    except ValueError:
        base_race_dt = dt.date(2024, 6, 15)

    offsets = [int(s.get("day_offset") or 0) for s in sessions]
    min_off = min(offsets)
    max_off = max(offsets)

    # Determine Open-Meteo query date range (shift future dates to previous complete year)
    query_race_dt = base_race_dt
    if query_race_dt + dt.timedelta(days=max_off) > today - dt.timedelta(days=5):
        fallback_year = today.year - 1
        try:
            query_race_dt = base_race_dt.replace(year=fallback_year)
        except ValueError:
            query_race_dt = dt.date(fallback_year, 2, 28)

    start_q = query_race_dt + dt.timedelta(days=min_off)
    end_q = query_race_dt + dt.timedelta(days=max_off)

    hourly_by_date: dict[str, dict[str, list[Any]]] = {}
    if allow_network and start_q.year >= 1940:
        url = "https://archive-api.open-meteo.com/v1/archive"
        params = {
            "latitude": round(latitude, 4),
            "longitude": round(longitude, 4),
            "start_date": start_q.isoformat(),
            "end_date": end_q.isoformat(),
            "hourly": "temperature_2m,relative_humidity_2m,precipitation,weather_code,cloud_cover,wind_speed_10m,wind_direction_10m",
            "wind_speed_unit": "ms",
            "timezone": "auto",
        }
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
            hourly = data.get("hourly") or {}
            times = hourly.get("time") or []
            temps = hourly.get("temperature_2m") or []
            hums = hourly.get("relative_humidity_2m") or []
            precs = hourly.get("precipitation") or []
            codes = hourly.get("weather_code") or []
            clouds = hourly.get("cloud_cover") or []
            winds = hourly.get("wind_speed_10m") or []
            wdirs = hourly.get("wind_direction_10m") or []
            for idx, tstr in enumerate(times):
                dkey = str(tstr)[:10]
                bucket = hourly_by_date.setdefault(
                    dkey,
                    {
                        "temps": [],
                        "hums": [],
                        "precs": [],
                        "codes": [],
                        "clouds": [],
                        "winds": [],
                        "wdirs": [],
                    },
                )
                bucket["temps"].append(temps[idx] if idx < len(temps) else 20)
                bucket["hums"].append(hums[idx] if idx < len(hums) else 50)
                bucket["precs"].append(precs[idx] if idx < len(precs) else 0.0)
                bucket["codes"].append(codes[idx] if idx < len(codes) else 0)
                bucket["clouds"].append(clouds[idx] if idx < len(clouds) else 25.0)
                bucket["winds"].append(winds[idx] if idx < len(winds) else 3.0)
                bucket["wdirs"].append(wdirs[idx] if idx < len(wdirs) else 0)
        except Exception:
            hourly_by_date = {}

    enriched: list[dict[str, Any]] = []
    for s in sessions:
        item = dict(s)
        off = int(item.get("day_offset") or 0)
        sess_dt = base_race_dt + dt.timedelta(days=off)
        q_dt = query_race_dt + dt.timedelta(days=off)
        sess_date_str = sess_dt.isoformat()
        tod_label = str(item.get("tod") or "Afternoon — 14:00")
        hour, minute = parse_start_hour(tod_label)
        sim_start = f"{sess_date_str}T{hour:02d}:{minute:02d}:00"
        item["date"] = sess_date_str

        bucket = hourly_by_date.get(q_dt.isoformat())
        if bucket and len(bucket["temps"]) >= 24:
            hour_offsets = [-2, -1, 0, 1, 2, 3]
            keyframes: list[dict[str, int]] = []
            for kidx, dh in enumerate(hour_offsets):
                h_idx = max(0, min(23, hour + dh))
                et = wmo_to_event_type(
                    int(bucket["codes"][h_idx] or 0),
                    float(bucket["precs"][h_idx] or 0.0),
                    float(bucket["clouds"][h_idx] or 0.0),
                    is_rain_enabled=is_rain_enabled,
                )
                keyframes.append({"event_type": et, "index": kidx, "time_offset": dh * 60})
            base_idx = max(0, min(23, hour))
            w_obj, w_sum = _build_weather_dict(
                simulated_start_time=sim_start,
                temp_c=int(round(float(bucket["temps"][base_idx] or 20))),
                rel_humidity=int(round(float(bucket["hums"][base_idx] or 50))),
                wind_ms=int(round(float(bucket["winds"][base_idx] or 3))),
                wind_dir_deg=int(round(float(bucket["wdirs"][base_idx] or 0))),
                keyframes=keyframes,
                source=f"Open-Meteo {q_dt.isoformat()}",
            )
        else:
            w_obj, w_sum = _seeded_offline_weather(
                latitude=latitude,
                longitude=longitude,
                round_date=sess_date_str,
                tod_label=tod_label,
                is_rain_enabled=is_rain_enabled,
            )
        item["weather"] = w_obj
        item["weather_summary"] = w_sum
        enriched.append(item)

    return enriched
