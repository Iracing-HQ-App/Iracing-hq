"""Verified iRacing AI Season JSON builder (100% aligned with local samples/ guardrails)."""
from __future__ import annotations

import copy
import re
import unicodedata
import uuid
from typing import Any


def sanitize_iracing_season_name(name: str) -> str:
    """Sanitize AI season name to ASCII letters, numbers, spaces, and hyphens.

    iRacing's Electron `saveAiSeason` rejects non-ASCII characters such as em-dashes
    (`—`) or accented letters (`ü`, `ó`), causing completed AI race results not to save.
    """
    s = name.replace("\u2014", "-").replace("\u2013", "-")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9 -]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or "CareerHQ Season"


def build_default_dry_weather(
    simulated_start_time: str = "2026-05-15T12:00:00",
    simulated_time_offsets: list[int] | None = None,
    temp_c: int = 22,
    rel_humidity: int = 48,
    wind_value: int = 4,
    skies: int = 1,
    keyframes: list[dict[str, int]] | None = None,
) -> dict[str, Any]:
    """Construct verified iRacing type=3 weather dict with duplicated keyframes."""
    offsets = list(simulated_time_offsets or [])
    kfs = (
        copy.deepcopy(keyframes)
        if keyframes
        else [
            {"event_type": 0, "index": 0, "time_offset": -120},
            {"event_type": 1, "index": 1, "time_offset": 0},
            {"event_type": 1, "index": 2, "time_offset": 60},
            {"event_type": 1, "index": 3, "time_offset": 120},
        ]
    )
    weather_id = f"career_{uuid.uuid4()}"
    return {
        "type": 3,
        "temp_units": 1,
        "temp_value": int(temp_c),
        "rel_humidity": int(rel_humidity),
        "fog": 0,
        "wind_dir": 0,
        "wind_units": 1,
        "wind_value": int(wind_value),
        "skies": int(skies),
        "simulated_start_time": simulated_start_time,
        "simulated_time_multiplier": 1,
        "simulated_time_offsets": offsets,
        "version": 3,
        "weather_var_initial": 0,
        "weather_var_ongoing": 0,
        "time_of_day": 4,
        "track_water": 0,
        "weather_id": weather_id,
        "weather_timeline": {
            "keyframes": copy.deepcopy(kfs),
            "wind_direction_option": 0,
            "wind_speed_option": 0,
            "temperature_option": 0,
            "weatherId": weather_id,
        },
        "keyframes": copy.deepcopy(kfs),
    }


def _normalize_weather_for_subsessions(
    weather: dict[str, Any],
    simulated_time_offsets: list[int],
) -> dict[str, Any]:
    """Ensure weather has type=3, matching simulated_time_offsets, and duplicated keyframes."""
    w = copy.deepcopy(weather)
    w["type"] = 3
    w["version"] = 3
    w["simulated_time_offsets"] = list(simulated_time_offsets)
    kfs = (
        w.get("keyframes")
        or (w.get("weather_timeline") or {}).get("keyframes")
        or [
            {"event_type": 0, "index": 0, "time_offset": -120},
            {"event_type": 1, "index": 1, "time_offset": 0},
            {"event_type": 1, "index": 2, "time_offset": 120},
        ]
    )
    # Enforce Appendix A guardrail: never allow event_type 8 (Rain Heavy) in V1
    clean_kfs = []
    for idx, kf in enumerate(kfs):
        et = int(kf.get("event_type", 0))
        if et == 8:
            et = 7
        clean_kfs.append(
            {
                "event_type": et,
                "index": idx,
                "time_offset": int(kf.get("time_offset", 0)),
            }
        )
    wid = w.get("weather_id") or f"career_{uuid.uuid4()}"
    w["weather_id"] = wid
    w["keyframes"] = copy.deepcopy(clean_kfs)
    tl = dict(w.get("weather_timeline") or {})
    tl["keyframes"] = copy.deepcopy(clean_kfs)
    tl.setdefault("wind_direction_option", 0)
    tl.setdefault("wind_speed_option", 0)
    tl.setdefault("temperature_option", 0)
    tl["weatherId"] = wid
    w["weather_timeline"] = tl
    return w


def build_season_json(
    *,
    name: str,
    car_id: int,
    category_id: int,
    roster_name: str,
    track_id: int,
    mode: str,  # "testing" | "practice" | "quali_only" | "quali_race" | "race_only" | "full_weekend"
    practice_length: int = 45,
    qualify_length: int = 15,
    qualify_laps: int = 3,
    race_length_type: int = 3,  # 3 = Laps, 2 = Time in minutes
    race_laps: int = 15,
    race_length: int = 30,
    min_skill: int = 40,
    max_skill: int = 60,
    grid_position: int = 1,
    ai_driver_count: int | None = None,
    max_drivers: int | None = None,
    weather: dict[str, Any] | None = None,
    simulated_start_time: str = "2026-05-15T12:00:00",
    ai_car_class_ids: list[int] | None = None,
    user_car_class_id: int = 0,
    car_settings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a verified single-event iRacing AI season JSON.

    CRITICAL SCHEMA GUARDRAILS ENFORCED:
    - Season title key is "name" (NOT "seasonName").
    - Practice & Testing: adaptiveAIEnabled=True, adaptiveAIDifficulty=2 (HIGH).
    - Qualifying + Race: adaptiveAIEnabled=False, fixed [minSkill, maxSkill] clamped to [1, 125].
    - Single-class: aiCarClassIds=[], userCarClassId=0.
    - max_drivers = len(ai_drivers) + 1 (total cars on track INCLUDING player) so iRacing never warns "not enough opponents".
    - Subsessions & simulated_time_offsets duplicated at root and events[0].
    - Weather duplicated at root and events[0], with keyframes duplicated at weather.keyframes and weather.weather_timeline.keyframes.
    """
    clamped_min = max(1, min(125, int(min_skill)))
    clamped_max = max(clamped_min, min(125, int(max_skill)))
    if ai_driver_count is not None:
        resolved_max_drivers = max(2, int(ai_driver_count) + 1)
    elif max_drivers is not None:
        resolved_max_drivers = max(2, int(max_drivers))
    else:
        resolved_max_drivers = 21  # default 20 AI + 1 player

    if mode == "testing":
        subsessions = [3]
        time_offsets: list[int] = []
        adaptive_enabled = True
        adaptive_difficulty = 2
        practice_length = 120
    elif mode == "practice":
        subsessions = [3]
        time_offsets = []
        adaptive_enabled = True
        adaptive_difficulty = 2
    elif mode == "quali_only":
        subsessions = [5]
        time_offsets = []
        adaptive_enabled = False
        adaptive_difficulty = 2
    elif mode == "quali_race":
        subsessions = [5, 6]
        time_offsets = [int(qualify_length) + 10]
        adaptive_enabled = False
        adaptive_difficulty = 2
    elif mode == "race_only":
        subsessions = [6]
        time_offsets = []
        adaptive_enabled = False
        adaptive_difficulty = 2
    elif mode == "full_weekend":
        subsessions = [3, 5, 6]
        time_offsets = [
            int(practice_length) + 10,
            int(practice_length) + int(qualify_length) + 20,
        ]
        adaptive_enabled = True
        adaptive_difficulty = 2
    else:
        raise ValueError(f"Unsupported season mode: {mode}")

    base_weather = (
        weather
        if weather is not None
        else build_default_dry_weather(
            simulated_start_time=simulated_start_time,
            simulated_time_offsets=time_offsets,
        )
    )
    norm_weather = _normalize_weather_for_subsessions(base_weather, time_offsets)

    event_obj: dict[str, Any] = {
        "trackId": int(track_id),
        "num_opt_laps": 0,
        "short_parade_lap": False,
        "must_use_diff_tire_types_in_race": False,
        "subsessions": list(subsessions),
        "eventId": str(uuid.uuid4()),
        "weather": copy.deepcopy(norm_weather),
    }
    if int(race_length_type) == 3:
        event_obj["race_laps"] = max(1, int(race_laps))
    else:
        event_obj["race_length"] = max(1, int(race_length))

    resolved_car_settings = (
        list(car_settings)
        if car_settings
        else [
            {
                "car_id": int(car_id),
                "max_pct_fuel_fill": 100,
                "max_dry_tire_sets": 0,
            }
        ]
    )
    resolved_class_ids = list(ai_car_class_ids) if ai_car_class_ids else []

    return {
        "adaptiveAIEnabled": adaptive_enabled,
        "adaptiveAIDifficulty": adaptive_difficulty,
        "aiCarClassIds": resolved_class_ids,
        "alt_asset_id": 0,
        "avoidUser": False,
        "carId": int(car_id),
        "carSettings": resolved_car_settings,
        "category_id": int(category_id),
        "damage_model": 0,
        "do_not_count_caution_laps": False,
        "full_course_cautions": False,
        "gridPosition": max(1, int(grid_position)),
        "heatID": None,
        "incident_limit": 0,
        "incident_warn_mode": 0,
        "incident_warn_param1": 0,
        "incident_warn_param2": 0,
        "lucky_dog": False,
        "max_drivers": resolved_max_drivers,
        "maxSkill": clamped_max,
        "minSkill": clamped_min,
        "max_visor_tearoffs": -1,
        "multiclassType": 2,
        "must_use_diff_tire_types_in_race": False,
        "no_lapper_wave_arounds": True,
        "num_fast_tows": -1,
        "practice_length": int(practice_length),
        "qualify_laps": int(qualify_laps),
        "qualify_length": int(qualify_length),
        "race_laps": max(1, int(race_laps)),
        "race_length_type": int(race_length_type),
        "race_length": max(1, int(race_length)),
        "restarts": 2,
        "rolling_starts": False,
        "rosterName": roster_name,
        "short_parade_lap": False,
        "start_on_qual_tire": False,
        "startZone": 0,
        "subsessions": list(subsessions),
        "time_of_day": 0,
        "track_state": {
            "leave_marbles": True,
            "practice_rubber": 35,
            "qualify_rubber": -1,
            "race_rubber": -1,
            "warmup_rubber": -1,
        },
        "heatRacing": False,
        "unsport_conduct_rule_mode": 5,
        "userCarClassId": int(user_car_class_id),
        "weather": copy.deepcopy(norm_weather),
        "events": [event_obj],
        "points_system_id": 4,
        "name": sanitize_iracing_season_name(name),
    }
