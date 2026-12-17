"""Varied offline template-based race report generator (zero external AI APIs)."""
from __future__ import annotations

import hashlib
from typing import Any


def _fmt_lap_ms(ms: float | None) -> str:
    if not ms or ms <= 0:
        return "—"
    sec = ms / 1000.0
    m = int(sec // 60)
    s = sec - m * 60
    return f"{m}:{s:06.3f}"


def generate_race_report(
    *,
    championship_id: int,
    championship_name: str,
    round_number: int,
    track_name: str,
    race_results: list[dict[str, Any]],
    num_cautions: int,
    num_lead_changes: int,
    fastest_lap_driver: str | None,
    standings_after: list[dict[str, Any]],
) -> tuple[str, str]:
    """Generate a varied journalistic headline + race summary paragraph."""
    if not race_results:
        return (
            f"Round {round_number} at {track_name} completed",
            "Official race results have been recorded.",
        )

    winner = race_results[0]
    p2 = race_results[1] if len(race_results) > 1 else None
    p3 = race_results[2] if len(race_results) > 2 else None
    player = next((r for r in race_results if r.get("is_player")), None)

    seed = int(
        hashlib.sha256(
            f"{championship_id}|{round_number}|{winner['driver_name']}".encode("utf-8")
        ).hexdigest()[:8],
        16,
    )

    # Headline selection
    if player and player["position"] == 1:
        headlines = [
            f"Victory at {track_name}! You take Round {round_number}",
            f"Commanding win at {track_name} puts you on top",
            f"Checkered flag at {track_name}: P1 in Round {round_number}",
        ]
    elif player and player["position"] <= 3:
        headlines = [
            f"{winner['driver_name']} wins {track_name} as you claim P{player['position']}",
            f"Podium finish at {track_name} — {winner['driver_name']} takes Round {round_number}",
            f"{winner['driver_name']} tops {track_name}; strong P{player['position']} podium for you",
        ]
    else:
        headlines = [
            f"{winner['driver_name']} conquers {track_name} in Round {round_number}",
            f"{winner['driver_name']} takes the checkered flag at {track_name}",
            f"Round {round_number} belongs to {winner['driver_name']} at {track_name}",
        ]
    headline = headlines[seed % len(headlines)]

    # Narrative parts
    parts: list[str] = []

    podium_str = f"{winner['driver_name']} won Round {round_number} at {track_name}"
    if p2 and p3:
        podium_str += f" ahead of {p2['driver_name']} (P2) and {p3['driver_name']} (P3)."
    elif p2:
        podium_str += f" ahead of {p2['driver_name']} (P2)."
    else:
        podium_str += "."
    parts.append(podium_str)

    # Player position change
    if player:
        sp = player.get("starting_position")
        fp = player["position"]
        inc = player.get("incidents", 0)
        if sp:
            delta = sp - fp
            if delta > 0:
                move = f"charging up {delta} place{'s' if delta != 1 else ''} from P{sp}"
            elif delta < 0:
                move = f"slipping {abs(delta)} spot{'s' if abs(delta) != 1 else ''} from P{sp}"
            else:
                move = f"holding station from P{sp} on the grid"
            parts.append(
                f"You finished P{fp} ({move}) with {inc}x incidents and scored {player.get('points_awarded', 0):g} pts."
            )
        else:
            parts.append(
                f"You crossed the line in P{fp} with {inc}x incidents ({player.get('points_awarded', 0):g} pts)."
            )

    # Fastest lap
    if fastest_lap_driver:
        fl_row = next(
            (r for r in race_results if r["driver_name"] == fastest_lap_driver), None
        )
        fl_time = _fmt_lap_ms(fl_row.get("best_lap_ms") if fl_row else None)
        parts.append(f"Fastest lap went to {fastest_lap_driver} ({fl_time}).")

    # Cautions, lead changes, total field incidents
    total_inc = sum(int(r.get("incidents") or 0) for r in race_results)
    if num_cautions > 0 or num_lead_changes > 0:
        parts.append(
            f"The race featured {num_lead_changes} lead change{'s' if num_lead_changes != 1 else ''} "
            f"and {num_cautions} caution{'s' if num_cautions != 1 else ''}, with {total_inc}x total field incidents."
        )
    else:
        parts.append(
            f"It ran green from start to finish with {total_inc}x total incidents across the field."
        )

    # Championship standings swing
    if standings_after:
        leader = standings_after[0]
        p_st = next((s for s in standings_after if s.get("is_player")), None)
        if p_st:
            if p_st["position"] == 1:
                parts.append(
                    f"In the {championship_name} standings, you lead on {p_st['points']:g} pts."
                )
            else:
                parts.append(
                    f"In the {championship_name} standings, {leader['driver_name']} leads on {leader['points']:g} pts "
                    f"with you in P{p_st['position']} ({p_st['gap']} pts)."
                )

    return headline, " ".join(parts)
