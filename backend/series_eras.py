"""Era-based series naming (name_eras), chassis resolution (car_eras), AI-Enabled Auto-Bridge,
and Owned-Car Fallback for 2006–2026+ motorsport progression.
"""
from __future__ import annotations

from typing import Any


def resolve_series_name_for_year(series: dict[str, Any], year: int | None) -> str:
    """Return the historically accurate series name for a given season year."""
    if year is None:
        return str(series.get("series_name") or "")
    for era in series.get("name_eras") or []:
        if int(era.get("start_year", 0)) <= year <= int(era.get("end_year", 9999)):
            return str(era.get("name") or series.get("series_name") or "")
    return str(series.get("series_name") or "")


def is_series_active_in_year(series: dict[str, Any], year: int | None) -> bool:
    """Return True if the series ran in the given year (historic series are always optional/active)."""
    if year is None or series.get("is_historic"):
        return True
    active = series.get("active_years")
    if isinstance(active, list) and len(active) == 2:
        return int(active[0]) <= year <= int(active[1])
    return True


def _is_ai_car(cid: int, cars_by_id: dict[int, dict[str, Any]]) -> bool:
    car = cars_by_id.get(int(cid))
    if not car:
        return False
    # Treat explicit False or None as non-AI when is_ai_enabled key exists
    return bool(car.get("is_ai_enabled"))


def _is_owned_car(cid: int, cars_by_id: dict[int, dict[str, Any]]) -> bool:
    car = cars_by_id.get(int(cid))
    if not car:
        return False
    return bool(car.get("is_owned") or car.get("installed"))


def resolve_series_for_year(
    series: dict[str, Any],
    year: int | None,
    cars_by_id: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    """Resolve era name, AI-enabled era cars (with Auto-Bridge), proxy badge, and owned-car fallback."""
    display_name = resolve_series_name_for_year(series, year)
    is_historic = bool(series.get("is_historic", False))
    active_in_year = is_series_active_in_year(series, year)

    car_eras = series.get("car_eras") or []
    resolved_ids: list[int] = []
    is_proxy = False
    proxy_note: str | None = None
    auto_bridged = False

    if car_eras and year is not None:
        # Filter each era's car_ids to AI-enabled cars
        ai_eras: list[tuple[dict[str, Any], list[int]]] = []
        target_era: dict[str, Any] | None = None
        for era in car_eras:
            s_y = int(era.get("start_year", 0))
            e_y = int(era.get("end_year", 9999))
            ai_ids = [int(c) for c in (era.get("car_ids") or []) if _is_ai_car(int(c), cars_by_id)]
            if s_y <= year <= e_y:
                target_era = era
                if ai_ids:
                    resolved_ids = ai_ids
                    is_proxy = bool(era.get("is_proxy", False))
                    proxy_note = era.get("proxy_note")
            if ai_ids:
                ai_eras.append((era, ai_ids))

        # AI-Enabled Auto-Bridge: if target era had no AI-enabled cars (e.g. MP4-30, IR-05, DW12),
        # stretch the nearest AI-enabled era across those gap years.
        if not resolved_ids and ai_eras:
            def _era_dist(item: tuple[dict[str, Any], list[int]]) -> tuple[int, int]:
                era_obj = item[0]
                s_y = int(era_obj.get("start_year", 0))
                e_y = int(era_obj.get("end_year", 9999))
                if year < s_y:
                    dist = s_y - year
                elif year > e_y:
                    dist = year - e_y
                else:
                    dist = 0
                # Tie-breaker: prefer earlier era for historical continuity
                return (dist, s_y)

            best_era, best_ids = min(ai_eras, key=_era_dist)
            resolved_ids = best_ids
            is_proxy = bool(best_era.get("is_proxy", False))
            proxy_note = best_era.get("proxy_note")
            auto_bridged = target_era is not None

    if not resolved_ids:
        fallback_ids = [int(c) for c in (series.get("car_ids") or []) if _is_ai_car(int(c), cars_by_id)]
        resolved_ids = fallback_ids or [int(c) for c in (series.get("car_ids") or [])]

    has_owned_era_car = any(_is_owned_car(cid, cars_by_id) for cid in resolved_ids)
    substitute_owned_car: dict[str, Any] | None = None

    if not has_owned_era_car:
        # 1. Check other eras of this exact series for an owned AI-enabled car
        for cid in series.get("car_ids") or []:
            cid_i = int(cid)
            if cid_i not in resolved_ids and _is_ai_car(cid_i, cars_by_id) and _is_owned_car(cid_i, cars_by_id):
                cobj = cars_by_id[cid_i]
                substitute_owned_car = {
                    "car_id": cid_i,
                    "car_name": cobj.get("car_name", f"Car {cid_i}"),
                    "car_path": cobj.get("car_path", ""),
                }
                break

        # 2. Otherwise pick closest owned AI-enabled car in same discipline & tier
        if not substitute_owned_car:
            disc = str(series.get("discipline") or "sports_car").lower()
            tier = str(series.get("license_tier") or "D")
            tier_rank = {"R": 0, "D": 1, "C": 2, "B": 3, "A": 4}
            t_target = tier_rank.get(tier, 1)
            candidates = [
                c
                for c in cars_by_id.values()
                if c.get("is_ai_enabled")
                and (c.get("is_owned") or c.get("installed"))
                and str(c.get("career_discipline") or "").lower() == disc
            ]
            if candidates:
                candidates.sort(
                    key=lambda c: (
                        abs(tier_rank.get(str(c.get("license_tier") or "D"), 1) - t_target),
                        int(c.get("car_id", 9999)),
                    )
                )
                best = candidates[0]
                substitute_owned_car = {
                    "car_id": int(best["car_id"]),
                    "car_name": best.get("car_name", f"Car {best['car_id']}"),
                    "car_path": best.get("car_path", ""),
                }

    return {
        "display_name": display_name,
        "era_car_ids": resolved_ids,
        "is_proxy": is_proxy,
        "proxy_note": proxy_note,
        "auto_bridged": auto_bridged,
        "is_historic": is_historic,
        "active_in_year": active_in_year,
        "has_owned_era_car": has_owned_era_car,
        "substitute_owned_car": substitute_owned_car,
    }
