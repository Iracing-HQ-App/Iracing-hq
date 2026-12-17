"""Strictly READ-ONLY skilldata.ini parser and AI spread calculator."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

AI_PRESETS: dict[str, dict[str, Any]] = {
    "backmarker": {"label": "Backmarker", "low_offset": -2, "high_offset": 13},
    "midpack": {"label": "Midpack (Default)", "low_offset": -7, "high_offset": 8},
    "frontrunner": {"label": "Frontrunner", "low_offset": -12, "high_offset": 3},
}


@dataclass(frozen=True)
class SkillSpread:
    rating: float
    min_skill: int
    max_skill: int
    source_key: str
    low_offset: int
    high_offset: int


def parse_skilldata_text(text: str) -> dict[str, dict[str, float]]:
    """Parse iRacing skilldata.ini text.

    - Uses car shortnames as [section] headers (normalized lowercase).
    - Keeps backslash track keys (e.g. brandshatch\\grandprix), plus __all and _road_course.
    - Strips trailing '; ...' inline comments before parsing floats.
    """
    sections: dict[str, dict[str, float]] = {}
    current_section: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        if line.startswith("[") and "]" in line:
            header = line[1 : line.index("]")].strip().lower()
            current_section = header
            sections.setdefault(current_section, {})
            continue
        if "=" in line and current_section is not None:
            key_part, val_part = line.split("=", 1)
            key = key_part.strip().lower()
            # Strip trailing '; ' inline comments (critical schema guardrail)
            val_clean = val_part.split(";", 1)[0].strip()
            if not key or not val_clean:
                continue
            try:
                sections[current_section][key] = float(val_clean)
            except ValueError:
                continue

    return sections


def read_skilldata_file(skilldata_path: Path) -> dict[str, dict[str, float]]:
    """Read skilldata.ini strictly read-only. Returns empty dict if file does not exist."""
    if not skilldata_path.exists():
        return {}
    text = skilldata_path.read_text(encoding="utf-8", errors="replace")
    return parse_skilldata_text(text)


def lookup_rating(
    parsed: dict[str, dict[str, float]],
    car_path: str,
    track_key: str | None = None,
) -> tuple[float | None, str | None]:
    """Resolve the best available rating for (car_path, track_key).

    Priority:
      1. Exact track key (e.g. brandshatch\\grandprix)
      2. _road_course (or discipline fallback)
      3. __all
    """
    car_sec = parsed.get(car_path.strip().lower())
    if not car_sec:
        return None, None
    if track_key:
        tk = track_key.strip().lower()
        if tk in car_sec:
            return car_sec[tk], tk
    for fallback in ("_road_course", "__all"):
        if fallback in car_sec:
            return car_sec[fallback], fallback
    return None, None


def calculate_ai_spread(
    rating: float,
    low_offset: int = -7,
    high_offset: int = 8,
    source_key: str = "__all",
) -> SkillSpread:
    """Compute fixed AI [minSkill, maxSkill] from a skilldata rating.

    CRITICAL: Never clamp minSkill to 0 (iRacing treats 0 as random skill).
    Always clamp minSkill to [1, 125] and maxSkill to [minSkill, 125].
    """
    min_skill = max(1, min(125, round(rating + low_offset)))
    max_skill = max(min_skill, min(125, round(rating + high_offset)))
    return SkillSpread(
        rating=round(float(rating), 3),
        min_skill=int(min_skill),
        max_skill=int(max_skill),
        source_key=source_key,
        low_offset=int(low_offset),
        high_offset=int(high_offset),
    )
