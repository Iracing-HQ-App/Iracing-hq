"""Championship points systems and lap distance calculator."""
from __future__ import annotations

import math
from typing import Any

POINTS_SYSTEMS: dict[str, dict[str, Any]] = {
    "modern_f1": {
        "name": "Modern F1",
        "description": "25-18-15-12-10-8-6-4-2-1",
        "table": [25, 18, 15, 12, 10, 8, 6, 4, 2, 1],
    },
    "classic_f1_2003": {
        "name": "Classic F1 (2003)",
        "description": "10-8-6-5-4-3-2-1",
        "table": [10, 8, 6, 5, 4, 3, 2, 1],
    },
    "classic_f1_1991": {
        "name": "Classic F1 (1991)",
        "description": "10-6-4-3-2-1",
        "table": [10, 6, 4, 3, 2, 1],
    },
    "classic_f1_1961": {
        "name": "Classic F1 (1961)",
        "description": "9-6-4-3-2-1",
        "table": [9, 6, 4, 3, 2, 1],
    },
    "indycar": {
        "name": "IndyCar",
        "description": "50-40-35-32-30-28-26-24-22-20-...-5",
        "table": [
            50, 40, 35, 32, 30, 28, 26, 24, 22, 20,
            19, 18, 17, 16, 15, 14, 13, 12, 11, 10,
            9, 8, 7, 6, 5,
        ],
    },
    "top20_club": {
        "name": "Top 20 Club",
        "description": "20 down to 1 for Top 20 finishers",
        "table": list(range(20, 0, -1)),
    },
    "custom": {
        "name": "Custom",
        "description": "User-defined points per finishing position",
        "table": [25, 18, 15, 12, 10, 8, 6, 4, 2, 1],
    },
}


def get_points_table(
    system_key: str, custom_points: list[int | float] | None = None
) -> list[float]:
    if system_key == "custom" and custom_points:
        return [float(x) for x in custom_points]
    spec = POINTS_SYSTEMS.get(system_key, POINTS_SYSTEMS["modern_f1"])
    return [float(x) for x in spec["table"]]


def score_position(
    position_1_indexed: int,
    table: list[float],
    *,
    is_fastest_lap: bool = False,
    is_pole: bool = False,
    fastest_lap_bonus: bool = False,
    pole_bonus: bool = False,
) -> float:
    """Award points for 1-indexed finishing position plus optional FL & Pole bonuses."""
    pts = 0.0
    if 1 <= position_1_indexed <= len(table):
        pts += float(table[position_1_indexed - 1])
    if fastest_lap_bonus and is_fastest_lap:
        pts += 1.0
    if pole_bonus and is_pole:
        pts += 1.0
    return pts


def calculate_race_laps(target_miles: float, track_length_miles: float) -> int:
    """Round DOWN so total race distance never exceeds target miles: max(1, floor(target / length))."""
    if track_length_miles <= 0:
        return 1
    return max(1, math.floor(float(target_miles) / float(track_length_miles)))
