"""Crown Jewel Guest Drive Invitationals:
7 iconic one-off marquee events (Le Mans 24h, Indy 500 Oval, Daytona 24h, Spa 24h,
Bathurst 1000, Nürburgring 24h, and Goodwood Revival at Thruxton) with cross-discipline
invitations, team-supplied iRacing-owned loaned cars ($0 entry fee), scheduled mid-week
Pre-Event Test Days, authentic weekend formats, and clean post-race car return.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from typing import Any

from backend.career_calendar import _next_open_wednesday, _parse_iso_date, ensure_career_current_date
from backend.db import db_session, utc_now_iso
from backend.master_data import MASTER_SERIES, snap_month_day_to_sunday

CROWN_JEWEL_EVENTS: list[dict[str, Any]] = [
    {
        "key": "daytona_24h",
        "name": "Rolex 24 at Daytona",
        "short_name": "Daytona 24h",
        "track_id": 192,
        "fallback_track_id": 26,
        "month": 1,
        "day": 26,
        "series_id": "imsa_weathertech",
        "discipline": "sports_car",
        "eligible_series_ids": ["imsa_weathertech", "fia_wec", "gt_world_challenge_europe"],
        "eligible_car_tiers": ["A", "B"],
        "eligible_car_disciplines": ["sports_car"],
        "race_type": "time",
        "race_value": 90.0,
        "tod": "Afternoon — 13:40",
        "appearance_fee": 25000.0,
        "podium_bonus": 35000.0,
        "win_bonus": 85000.0,
        "teams": [
            "Cadillac Racing Action Express",
            "Porsche Penske Motorsport",
            "Wayne Taylor Racing with Andretti",
            "Heart of Racing Aston Martin",
        ],
        "weekend_schedule": [
            {"key": "p1", "label": "Roar Practice 1", "kind": "practice", "day_offset": -2, "tod": "Morning — 10:00", "length_min": 45},
            {"key": "p2", "label": "Night Practice", "kind": "practice", "day_offset": -2, "tod": "Night — 20:00", "length_min": 45},
            {"key": "q1", "label": "Qualifying", "kind": "qualifying", "day_offset": -1, "tod": "Afternoon — 14:00", "length_min": 15},
            {"key": "r1", "label": "Rolex 24 Feature", "kind": "race", "day_offset": 0, "tod": "Afternoon — 13:40"},
        ],
    },
    {
        "key": "indy_500",
        "name": "Indianapolis 500",
        "short_name": "Indy 500",
        "track_id": 453,  # Indianapolis Motor Speedway — Open Wheel Oval
        "fallback_track_id": 178,
        "month": 5,
        "day": 25,
        "series_id": "ntt_indycar",
        "discipline": "formula",
        "eligible_series_ids": ["ntt_indycar"],
        "eligible_car_tiers": ["A"],
        "eligible_car_disciplines": ["formula"],
        "race_type": "distance",
        "race_value": 150.0,
        "tod": "Afternoon — 12:45",
        "appearance_fee": 35000.0,
        "podium_bonus": 50000.0,
        "win_bonus": 125000.0,
        "teams": [
            "Arrow McLaren Special Entry",
            "Andretti Global 500 Entry",
            "Chip Ganassi Racing",
            "Rahal Letterman Lanigan Racing",
        ],
        "weekend_schedule": [
            {"key": "p1", "label": "Fast Friday Practice", "kind": "practice", "day_offset": -2, "tod": "Afternoon — 14:00", "length_min": 45},
            {"key": "q1", "label": "4-Lap Qualifying", "kind": "qualifying", "day_offset": -1, "tod": "Afternoon — 13:00", "length_min": 15},
            {"key": "p2", "label": "Carb Day Final Practice", "kind": "practice", "day_offset": -1, "tod": "Late Afternoon — 16:30", "length_min": 30},
            {"key": "r1", "label": "Indianapolis 500", "kind": "race", "day_offset": 0, "tod": "Afternoon — 12:45"},
        ],
    },
    {
        "key": "nurburgring_24h",
        "name": "Nürburgring 24 Hours",
        "short_name": "Nürburgring 24h",
        "track_id": 252,  # Nürburgring Combined — Gesamtstrecke 24h
        "fallback_track_id": 262,
        "month": 6,
        "day": 1,
        "series_id": "gt_world_challenge_europe",
        "discipline": "sports_car",
        "eligible_series_ids": ["gt_world_challenge_europe", "gt4_european_series"],
        "eligible_car_tiers": ["B", "C"],
        "eligible_car_disciplines": ["sports_car"],
        "race_type": "time",
        "race_value": 90.0,
        "tod": "Afternoon — 15:30",
        "appearance_fee": 20000.0,
        "podium_bonus": 30000.0,
        "win_bonus": 75000.0,
        "teams": [
            "Manthey EMA Porsche",
            "ROWE Racing BMW M",
            "Mercedes-AMG Team GetSpeed",
            "Frikadelli Racing Ferrari",
        ],
        "weekend_schedule": [
            {"key": "p1", "label": "Qualifying Practice 1", "kind": "practice", "day_offset": -2, "tod": "Afternoon — 14:00", "length_min": 45},
            {"key": "p2", "label": "Night Practice", "kind": "practice", "day_offset": -2, "tod": "Night — 20:30", "length_min": 45},
            {"key": "q1", "label": "Top Qualifying", "kind": "qualifying", "day_offset": -1, "tod": "Afternoon — 15:00", "length_min": 20},
            {"key": "r1", "label": "Nürburgring 24h Feature", "kind": "race", "day_offset": 0, "tod": "Afternoon — 15:30"},
        ],
    },
    {
        "key": "le_mans_24h",
        "name": "24 Hours of Le Mans",
        "short_name": "Le Mans 24h",
        "track_id": 268,  # Circuit des 24 Heures du Mans
        "fallback_track_id": 269,
        "month": 6,
        "day": 15,
        "series_id": "fia_wec",
        "discipline": "sports_car",
        "eligible_series_ids": ["fia_wec", "european_le_mans_series", "imsa_weathertech", "gt_world_challenge_europe"],
        "eligible_car_tiers": ["A", "B"],
        "eligible_car_disciplines": ["sports_car"],
        "race_type": "time",
        "race_value": 90.0,
        "tod": "Afternoon — 16:00",
        "appearance_fee": 35000.0,
        "podium_bonus": 50000.0,
        "win_bonus": 125000.0,
        "teams": [
            "AF Corse Ferrari Factory",
            "Porsche Penske Motorsport",
            "United Autosports LMP2",
            "BMW M Team WRT",
        ],
        "weekend_schedule": [
            {"key": "p1", "label": "Free Practice 1", "kind": "practice", "day_offset": -3, "tod": "Afternoon — 14:00", "length_min": 45},
            {"key": "q1", "label": "Qualifying Practice", "kind": "qualifying", "day_offset": -3, "tod": "Evening — 19:00", "length_min": 20, "cutoff": 8},
            {"key": "p2", "label": "Night Practice (FP2)", "kind": "practice", "day_offset": -2, "tod": "Night — 22:00", "length_min": 45},
            {"key": "q2", "label": "Hyperpole", "kind": "qualifying", "day_offset": -2, "tod": "Evening — 20:00", "length_min": 15},
            {"key": "r1", "label": "24 Hours of Le Mans", "kind": "race", "day_offset": 0, "tod": "Afternoon — 16:00"},
        ],
    },
    {
        "key": "spa_24h",
        "name": "CrowdStrike 24 Hours of Spa",
        "short_name": "Spa 24h",
        "track_id": 525,  # Circuit de Spa-Francorchamps — Endurance
        "fallback_track_id": 523,
        "month": 7,
        "day": 27,
        "series_id": "gt_world_challenge_europe",
        "discipline": "sports_car",
        "eligible_series_ids": ["gt_world_challenge_europe"],
        "eligible_car_tiers": ["B"],
        "eligible_car_disciplines": ["sports_car"],
        "race_type": "time",
        "race_value": 90.0,
        "tod": "Afternoon — 16:30",
        "appearance_fee": 22000.0,
        "podium_bonus": 32000.0,
        "win_bonus": 80000.0,
        "teams": [
            "Team WRT Belgium",
            "Iron Lynx Motorsport",
            "Comtoyou Racing Aston Martin",
            "Rutronik Racing Porsche",
        ],
        "weekend_schedule": [
            {"key": "p1", "label": "Free Practice", "kind": "practice", "day_offset": -2, "tod": "Morning — 11:00", "length_min": 45},
            {"key": "p2", "label": "Night Practice", "kind": "practice", "day_offset": -2, "tod": "Night — 21:00", "length_min": 45},
            {"key": "q1", "label": "Super Pole", "kind": "qualifying", "day_offset": -1, "tod": "Afternoon — 15:30", "length_min": 15},
            {"key": "r1", "label": "24 Hours of Spa Feature", "kind": "race", "day_offset": 0, "tod": "Afternoon — 16:30"},
        ],
    },
    {
        "key": "goodwood_revival",
        "name": "Goodwood Revival",
        "short_name": "Goodwood Revival",
        "track_id": 532,  # Thruxton Circuit
        "fallback_track_id": 146,
        "month": 9,
        "day": 7,
        "series_id": "historic_gp_1967",
        "discipline": "formula",
        "eligible_series_ids": ["historic_gp_1967", "historic_gp_1979", "historic_imsa_classics"],
        "explicit_car_ids": [42, 25, 76, 77, 64],
        "eligible_car_tiers": ["C", "B", "A"],
        "eligible_car_disciplines": ["formula", "sports_car"],
        "race_type": "time",
        "race_value": 30.0,
        "tod": "Afternoon — 14:30",
        "appearance_fee": 15000.0,
        "podium_bonus": 20000.0,
        "win_bonus": 45000.0,
        "teams": [
            "Classic Team Lotus Heritage",
            "Goodwood Paddock Works",
            "Donington Historic Collection",
            "Stirling Moss Trophy Entries",
        ],
        "weekend_schedule": [
            {"key": "p1", "label": "Historic Practice", "kind": "practice", "day_offset": -1, "tod": "Morning — 10:30", "length_min": 30},
            {"key": "q1", "label": "Qualifying", "kind": "qualifying", "day_offset": -1, "tod": "Afternoon — 14:30", "length_min": 15},
            {"key": "r1", "label": "Goodwood Revival Trophy", "kind": "race", "day_offset": 0, "tod": "Afternoon — 14:30"},
        ],
    },
    {
        "key": "bathurst_1000",
        "name": "Repco Bathurst 1000",
        "short_name": "Bathurst 1000",
        "track_id": 219,  # Mount Panorama (Bathurst)
        "fallback_track_id": 219,
        "month": 10,
        "day": 12,
        "series_id": "repco_supercars",
        "discipline": "sports_car",
        "eligible_series_ids": ["repco_supercars", "gt_world_challenge_europe"],
        "eligible_car_tiers": ["A", "B"],
        "eligible_car_disciplines": ["sports_car"],
        "race_type": "distance",
        "race_value": 120.0,
        "tod": "Morning — 11:15",
        "appearance_fee": 25000.0,
        "podium_bonus": 35000.0,
        "win_bonus": 85000.0,
        "teams": [
            "Triple Eight Race Engineering Wildcard",
            "Tickford Racing Bathurst Entry",
            "Walkinshaw Andretti United",
            "Dick Johnson Racing",
        ],
        "weekend_schedule": [
            {"key": "p1", "label": "Practice 1", "kind": "practice", "day_offset": -2, "tod": "Morning — 10:00", "length_min": 45},
            {"key": "q1", "label": "Qualifying", "kind": "qualifying", "day_offset": -1, "tod": "Morning — 11:30", "length_min": 15, "cutoff": 10},
            {"key": "q2", "label": "Top 10 Shootout", "kind": "qualifying", "day_offset": -1, "tod": "Late Afternoon — 17:00", "length_min": 10},
            {"key": "r1", "label": "Bathurst 1000 Feature", "kind": "race", "day_offset": 0, "tod": "Morning — 11:15"},
        ],
    },
]

CROWN_JEWEL_BY_KEY: dict[str, dict[str, Any]] = {e["key"]: e for e in CROWN_JEWEL_EVENTS}


def select_goodwood_allstar_drivers(
    year: int,
    count: int = 22,
    used_names: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Build a star-studded All-Star Real-World Invitational Grid for Goodwood Revival.

    Deterministically seeded by `year` from `real_drivers_catalog.json` (including both
    active and recently retired real drivers):
      - ~4-6 F1 / Class A stars & legends
      - ~6-8 Class B GT / Prototype / IndyCar stars
      - ~6-8+ Class C / Touring / Feeder aces
    """
    import random as _random
    from backend.world_engine import REAL_DRIVERS_CATALOG

    seen = used_names if used_names is not None else set()
    rng = _random.Random(int(hashlib.sha256(f"goodwood-allstars:{int(year)}".encode()).hexdigest()[:8], 16))

    # For modern years (>= 2006), include active drivers and recently retired legends (within 15 yrs)
    # For classic Goodwood era presets (e.g. 1967 / 1979), draw from the full catalog of real stars & legends
    eligible: list[dict[str, Any]] = []
    for rd in REAL_DRIVERS_CATALOG:
        name = str(rd.get("full_name") or "").strip()
        if not name or name in seen:
            continue
        a_start = int(rd.get("active_start") or 2006)
        a_end = int(rd.get("active_end") or 2026)
        if year >= 2006:
            if a_start <= year and a_end >= (year - 15):
                eligible.append(rd)
        else:
            eligible.append(rd)

    if len(eligible) < count:
        eligible = [
            rd for rd in REAL_DRIVERS_CATALOG
            if str(rd.get("full_name") or "").strip() and str(rd.get("full_name") or "").strip() not in seen
        ]

    tier_a_stars: list[dict[str, Any]] = []
    tier_b_stars: list[dict[str, Any]] = []
    tier_c_aces: list[dict[str, Any]] = []

    for rd in eligible:
        pt = str(rd.get("peak_tier") or "C").upper()
        psid = str(rd.get("primary_series_id") or "")
        sk = float(rd.get("peak_skill") or 80.0)
        if pt == "A" and (psid == "fia_formula_one" or sk >= 90.0):
            tier_a_stars.append(rd)
        elif pt in ("A", "B") or psid in (
            "gt_world_challenge_europe",
            "european_le_mans_series",
            "fia_wec",
            "imsa_weathertech",
            "ntt_indycar",
            "repco_supercars",
            "porsche_mobil1_supercup",
        ):
            tier_b_stars.append(rd)
        else:
            tier_c_aces.append(rd)

    rng.shuffle(tier_a_stars)
    rng.shuffle(tier_b_stars)
    rng.shuffle(tier_c_aces)

    n_a = min(len(tier_a_stars), rng.randint(4, 6))
    n_b = min(len(tier_b_stars), rng.randint(6, 8))
    n_c = max(0, count - n_a - n_b)

    picked: list[dict[str, Any]] = []
    for bucket, quota in ((tier_a_stars, n_a), (tier_b_stars, n_b), (tier_c_aces, n_c)):
        for rd in bucket[:quota]:
            nm = str(rd["full_name"]).strip()
            if nm not in seen:
                seen.add(nm)
                picked.append(rd)

    if len(picked) < count:
        remainder = tier_a_stars[n_a:] + tier_b_stars[n_b:] + tier_c_aces[n_c:]
        for rd in remainder:
            if len(picked) >= count:
                break
            nm = str(rd["full_name"]).strip()
            if nm not in seen:
                seen.add(nm)
                picked.append(rd)

    return picked[:count]


def _pick_owned_loan_car(
    conn: sqlite3.Connection, event: dict[str, Any]
) -> dict[str, Any] | None:
    """Strictly pick an iRacing-owned, AI-enabled car eligible for this Crown Jewel event."""
    series_by_id = {s["series_id"]: s for s in MASTER_SERIES}
    candidate_ids: list[int] = list(event.get("explicit_car_ids") or [])
    for sid in event.get("eligible_series_ids") or []:
        ms = series_by_id.get(sid)
        if ms and ms.get("car_ids"):
            candidate_ids.extend(int(c) for c in ms["car_ids"])

    if candidate_ids:
        uniq_ids = list(dict.fromkeys(candidate_ids))
        placeholders = ",".join("?" for _ in uniq_ids)
        row = conn.execute(
            f"""
            SELECT * FROM cars
            WHERE car_id IN ({placeholders})
              AND COALESCE(owned_override, installed) = 1
              AND is_ai_enabled = 1
              AND hidden = 0
              AND car_name NOT LIKE '[Legacy]%'
            ORDER BY CASE license_tier WHEN 'A' THEN 0 WHEN 'B' THEN 1 ELSE 2 END, car_id ASC
            LIMIT 1
            """,
            uniq_ids,
        ).fetchone()
        if row:
            return dict(row)

    # Fallback by tier & discipline (still strictly owned in iRacing!)
    tiers = event.get("eligible_car_tiers") or ["B", "A"]
    discs = event.get("eligible_car_disciplines") or ["sports_car"]
    t_ph = ",".join("?" for _ in tiers)
    d_ph = ",".join("?" for _ in discs)
    row = conn.execute(
        f"""
        SELECT * FROM cars
        WHERE license_tier IN ({t_ph})
          AND career_discipline IN ({d_ph})
          AND COALESCE(owned_override, installed) = 1
          AND is_ai_enabled = 1
          AND hidden = 0
          AND car_name NOT LIKE '[Legacy]%'
        ORDER BY CASE license_tier WHEN 'A' THEN 0 WHEN 'B' THEN 1 ELSE 2 END, car_id ASC
        LIMIT 1
        """,
        [*tiers, *discs],
    ).fetchone()
    return dict(row) if row else None


def refresh_crown_jewel_invites(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]] | None = None,
) -> list[dict[str, Any]]:
    """Generate Cross-Discipline Crown Jewel Guest Drive Invitationals for Class B/A drivers (or Class C+ champs)."""
    from backend.career_engine import (
        TIER_RANK,
        compute_career_stats_and_trophies,
        compute_driver_ai_pace_avg,
    )

    prof = conn.execute("SELECT * FROM career_profiles WHERE id = ?", (career_id,)).fetchone()
    if not prof:
        return []

    cur_date_str = ensure_career_current_date(conn, career_id)
    cur_dt = _parse_iso_date(cur_date_str) or dt.date(int(prof["current_year"]), 3, 1)
    season_year = int(prof["current_year"])
    primary_disc = str(prof["discipline"] or "sports_car")
    current_tier = str(prof["career_tier"] or "R")
    my_rank = TIER_RANK.get(current_tier, 0)

    stats = compute_career_stats_and_trophies(conn, career_id)
    ai_avg = compute_driver_ai_pace_avg(conn, career_id, skill_data or {})
    has_strong_results = (
        int(stats.get("wins") or 0) >= 1
        or int(stats.get("podiums") or 0) >= 1
        or int(stats.get("championships_won") or 0) >= 1
        or (ai_avg is not None and float(ai_avg) >= 65.0)
    )

    # Eligible if Class B/A with strong results, OR won a Class C+ title
    eligible = (my_rank >= TIER_RANK["B"] and has_strong_results) or (
        my_rank >= TIER_RANK["C"] and int(stats.get("championships_won") or 0) >= 1
    )
    if not eligible:
        return []

    # Check existing Crown Jewel offers this year (max 2 active/pending per year)
    existing = conn.execute(
        """
        SELECT crown_jewel_key, status FROM career_offers
        WHERE career_id = ? AND season_year = ? AND offer_type = 'crown_jewel'
        """,
        (career_id, season_year),
    ).fetchall()
    seen_keys = {str(r["crown_jewel_key"]) for r in existing if r["crown_jewel_key"]}
    active_count = sum(1 for r in existing if r["status"] in ("pending", "accepted"))
    if active_count >= 2:
        return []

    # Collect enrolled/wildcard round dates & venues in season_year for geographic clash checking
    from backend.career_calendar import _is_geographic_clash

    busy_rounds: list[tuple[dt.date, int, str]] = []
    for row in conn.execute(
        """
        SELECT r.round_date, r.track_id, r.track_name FROM rounds r
        JOIN championships ch ON ch.id = r.championship_id
        WHERE ch.career_id = ? AND COALESCE(ch.career_season_year, ch.season_year) = ?
        """,
        (career_id, season_year),
    ).fetchall():
        d = _parse_iso_date(row["round_date"])
        if d:
            busy_rounds.append((d, int(row["track_id"]), str(row["track_name"])))

    # Deprioritize Crown Jewels already raced last season so multi-year careers cycle through all 7 marquee events!
    prev_year_rows = conn.execute(
        """
        SELECT crown_jewel_key FROM championships
        WHERE career_id = ? AND is_crown_jewel = 1
          AND COALESCE(career_season_year, season_year) = ?
        """,
        (career_id, season_year - 1),
    ).fetchall()
    raced_last_year = {str(r["crown_jewel_key"]) for r in prev_year_rows if r["crown_jewel_key"]}

    # Cross-discipline priority pools with deterministic year-by-year rotation
    if primary_disc == "formula":
        base_order = ["indy_500", "le_mans_24h", "daytona_24h", "goodwood_revival", "spa_24h", "bathurst_1000", "nurburgring_24h"]
    elif primary_disc == "oval":
        base_order = ["indy_500", "daytona_24h", "bathurst_1000", "goodwood_revival", "le_mans_24h", "spa_24h", "nurburgring_24h"]
    else:
        base_order = ["daytona_24h", "le_mans_24h", "nurburgring_24h", "spa_24h", "goodwood_revival", "bathurst_1000", "indy_500"]

    rot = (int(career_id) + int(season_year)) % len(base_order)
    rotated = base_order[rot:] + base_order[:rot]
    order = [k for k in rotated if k not in raced_last_year] + [k for k in rotated if k in raced_last_year]

    now = utc_now_iso()
    created: list[dict[str, Any]] = []

    for key in order:
        if active_count + len(created) >= 2:
            break
        if key in seen_keys:
            continue
        ev = CROWN_JEWEL_BY_KEY[key]

        # Snap event date to nearest Sunday of season_year
        sm, sd = snap_month_day_to_sunday(season_year, int(ev["month"]), int(ev["day"]))
        ev_dt = dt.date(season_year, sm, sd)

        # Must be at least 10 days ahead of current_date (time for pre-event test)
        if ev_dt <= cur_dt + dt.timedelta(days=10):
            continue

        # Geographic clash check: different circuit +/- 2 days blocked; same-track double duty allowed
        if any(
            _is_geographic_clash(ev_dt, int(ev["track_id"]), ev["name"], bd, btid, btname)
            for bd, btid, btname in busy_rounds
        ):
            continue

        # Team MUST supply an iRacing-owned eligible car
        car = _pick_owned_loan_car(conn, ev)
        if not car:
            continue

        seed = int(hashlib.sha256(f"cj:{career_id}:{season_year}:{key}".encode()).hexdigest()[:8], 16)
        team_name = ev["teams"][seed % len(ev["teams"])]
        deadline_dt = max(cur_dt + dt.timedelta(days=3), ev_dt - dt.timedelta(days=14))

        cur = conn.execute(
            """
            INSERT INTO career_offers (
                career_id, season_year, target_tier, discipline, car_id,
                team_name, template_key, retainer_per_race, podium_bonus,
                completion_bonus, season_target_pos, offer_type, series_id,
                crown_jewel_key, event_date, deadline_date, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'crown_jewel', ?, ?, ?, ?, 'pending', ?)
            """,
            (
                career_id,
                season_year,
                car["license_tier"] or "A",
                ev["discipline"],
                int(car["car_id"]),
                team_name,
                key,
                float(ev["appearance_fee"]),
                float(ev["podium_bonus"]),
                float(ev["win_bonus"]),
                ev["series_id"],
                key,
                ev_dt.isoformat(),
                deadline_dt.isoformat(),
                now,
            ),
        )
        seen_keys.add(key)
        created.append(
            dict(conn.execute("SELECT * FROM career_offers WHERE id = ?", (cur.lastrowid,)).fetchone())
        )

    return created


def accept_crown_jewel_offer(career_id: int, offer_id: int) -> dict[str, Any]:
    """Accept a Crown Jewel Guest Drive Invite:
    - Does NOT add the loaned car to career_garage
    - Schedules a mid-week Pre-Event Test Day 7-14 days before the event
    - Schedules the Marquee Race Weekend (is_crown_jewel=1, is_wildcard=1, $0 entry fee)
    """
    from backend.routers.championships import (
        ChampionshipCreateInput,
        RoundCreateInput,
        create_championship,
    )

    with db_session() as conn:
        offer = conn.execute(
            """
            SELECT o.*, c.car_name, c.car_path, c.discipline AS sim_discipline,
                   c.career_discipline, c.license_tier
            FROM career_offers o
            JOIN cars c ON c.car_id = o.car_id
            WHERE o.id = ? AND o.career_id = ?
            """,
            (offer_id, career_id),
        ).fetchone()
        if not offer:
            raise KeyError("Crown Jewel invitation not found")
        if offer["status"] != "pending":
            raise ValueError(f"Invitation is already {offer['status']}")
        if offer["offer_type"] != "crown_jewel":
            raise ValueError("Offer is not a Crown Jewel Guest Drive Invitational")

        ev_key = str(offer["crown_jewel_key"] or offer["template_key"] or "")
        ev = CROWN_JEWEL_BY_KEY.get(ev_key)
        if not ev:
            raise ValueError(f"Unknown Crown Jewel event: {ev_key}")

        cur_date_str = ensure_career_current_date(conn, career_id)
        cur_dt = _parse_iso_date(cur_date_str) or dt.date(int(offer["season_year"]), 3, 1)
        season_year = int(offer["season_year"])
        ev_dt = _parse_iso_date(offer["event_date"])
        if not ev_dt:
            sm, sd = snap_month_day_to_sunday(season_year, int(ev["month"]), int(ev["day"]))
            ev_dt = dt.date(season_year, sm, sd)

        # Resolve track_id in DB
        trow = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (int(ev["track_id"]),)).fetchone()
        if not trow and ev.get("fallback_track_id"):
            trow = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (int(ev["fallback_track_id"]),)).fetchone()
        if not trow:
            trow = conn.execute("SELECT * FROM tracks WHERE discipline = 'Road' LIMIT 1").fetchone()
        track_id = int(trow["track_id"])
        track_name = trow["display_name"]
        track_key = trow["skill_data_track_key"]

        # Schedule mid-week Pre-Event Test Day (open Wednesday 7-14 days before the event)
        busy_dates: set[dt.date] = set()
        for r in conn.execute(
            """
            SELECT r.round_date FROM rounds r
            JOIN championships ch ON ch.id = r.championship_id
            WHERE ch.career_id = ? AND COALESCE(ch.career_season_year, ch.season_year) = ?
            """,
            (career_id, season_year),
        ).fetchall():
            d = _parse_iso_date(r["round_date"])
            if d:
                busy_dates.add(d)
        test_window_start = max(cur_dt, ev_dt - dt.timedelta(days=14))
        test_dt = _next_open_wednesday(test_window_start, busy_dates, before_date=ev_dt - dt.timedelta(days=4))

        now = utc_now_iso()
        cur_test = conn.execute(
            """
            INSERT INTO career_test_invites (
                career_id, season_year, team_name, discipline, target_tier,
                car_id, car_name, car_path, track_id, track_name, skill_data_track_key,
                target_rating, is_cross_discipline, invite_kind, scheduled_date,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 50.0, 1, 'crown_jewel_test', ?, 'pending', ?, ?)
            """,
            (
                career_id,
                season_year,
                f"{offer['team_name']} · {ev['short_name']} Test",
                ev["discipline"],
                offer["target_tier"],
                int(offer["car_id"]),
                offer["car_name"],
                offer["car_path"],
                track_id,
                track_name,
                track_key,
                test_dt.isoformat(),
                now,
                now,
            ),
        )
        test_invite_id = int(cur_test.lastrowid)

        sim_disc = offer["sim_discipline"] or "Road"
        car_id = int(offer["car_id"])
        car_name = offer["car_name"]
        team_name = offer["team_name"]

    # Create the 1-round Marquee Championship outside the outer db_session to avoid SQLite lock contention
    body = ChampionshipCreateInput(
        name=f"{ev['name']} {season_year} ({team_name})",
        discipline=sim_disc,
        car_id=car_id,
        points_system_key="modern_f1",
        fastest_lap_bonus=False,
        pole_bonus=False,
        default_practice_min=45,
        default_quali_min=15,
        default_quali_laps=3,
        default_race_type=str(ev["race_type"]),
        default_race_value=float(ev["race_value"]),
        default_tod=str(ev["tod"]),
        season_year=season_year,
        career_id=career_id,
        is_contract=True,  # $0 entry fee, team-supplied car
        contract_offer_id=offer_id,
        entry_fee=0.0,
        series_id=ev["series_id"],
        champion_prize_usd=0.0,
        rounds=[
            RoundCreateInput(
                track_id=track_id,
                month=int(ev_dt.month),
                day=int(ev_dt.day),
                practice_min=45,
                quali_min=15,
                quali_laps=3,
                race_type=str(ev["race_type"]),
                race_value=float(ev["race_value"]),
                tod=str(ev["tod"]),
            )
        ],
    )
    created = create_championship(body)
    champ_id = int(created["championship_id"])

    with db_session() as conn:
        conn.execute(
            """
            UPDATE championships
            SET is_wildcard = 1, is_crown_jewel = 1, crown_jewel_key = ?, contract_team_name = ?
            WHERE id = ?
            """,
            (ev_key, team_name, champ_id),
        )
        # For Goodwood Revival, populate the managed roster with an All-Star Real-World Invitational Grid
        if ev_key == "goodwood_revival":
            from pathlib import Path as _Path
            from backend.db import get_settings as _get_settings
            from backend.paint_vault import atomic_write_json as _atomic_write_json

            ch_row = conn.execute(
                "SELECT managed_roster_name, car_id, car_path FROM championships WHERE id = ?",
                (champ_id,),
            ).fetchone()
            if ch_row and ch_row["managed_roster_name"]:
                cfg = _get_settings(conn)
                rdir = _Path(cfg["iracing_docs_dir"]) / "airosters" / str(ch_row["managed_roster_name"])
                rdir.mkdir(parents=True, exist_ok=True)
                allstars = select_goodwood_allstar_drivers(season_year, count=22)
                ai_drivers: list[dict[str, Any]] = []
                used_nums: set[str] = {"1"}
                for idx_a, rd in enumerate(allstars):
                    cnum = str(rd.get("car_number") or (idx_a + 10))
                    while cnum in used_nums:
                        cnum = str(((int(cnum) if cnum.isdigit() else idx_a + 10) % 97) + 2)
                    used_nums.add(cnum)
                    hexes = [h.strip().lstrip("#") for h in str(rd.get("livery_hex") or "#1c4f9c,#ffffff,#141921").split(",")]
                    while len(hexes) < 3:
                        hexes.append("141921")
                    ai_drivers.append(
                        {
                            "driverName": str(rd["full_name"]),
                            "carNumber": cnum,
                            "carDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                            "suitDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                            "helmetDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                            "numberDesign": "0,0,ffffff,141921,ffffff",
                            "driverSkill": max(55, min(98, int(round(float(rd.get("peak_skill") or 82.0))))),
                            "driverAggression": max(35, min(95, int(rd.get("aggression") or 60))),
                            "driverOptimism": 55,
                            "driverSmoothness": 65,
                            "pitCrewSkill": 65,
                            "strategyRiskiness": 50,
                            "carId": int(ch_row["car_id"]),
                            "carPath": str(ch_row["car_path"]),
                            "carClassId": 0,
                            "rowIndex": idx_a,
                            "id": 9901 + idx_a,
                        }
                    )
                _atomic_write_json(rdir / "roster.json", {"drivers": ai_drivers})
        # Apply authentic Crown Jewel weekend_schedule (e.g. Le Mans Night Practices + Hyperpole, Bathurst Top 10 Shootout)
        r_row = conn.execute(
            "SELECT id, round_date, weekend_sessions_json FROM rounds WHERE championship_id = ? ORDER BY round_number ASC LIMIT 1",
            (champ_id,),
        ).fetchone()
        round_id = int(r_row["id"]) if r_row else None
        if r_row:
            sched_sessions = []
            for s in ev.get("weekend_schedule") or []:
                s_dt = ev_dt + dt.timedelta(days=int(s.get("day_offset", 0)))
                sched_sessions.append(
                    {
                        "key": s["key"],
                        "label": s["label"],
                        "kind": s["kind"],
                        "date": s_dt.isoformat(),
                        "tod": s.get("tod") or ev["tod"],
                        "length_min": s.get("length_min"),
                        "cutoff": s.get("cutoff"),
                        "status": "upcoming",
                    }
                )
            conn.execute(
                "UPDATE rounds SET is_wildcard = 1, is_crown_jewel = 1, weekend_sessions_json = ? WHERE id = ?",
                (json.dumps(sched_sessions), round_id),
            )
        conn.execute(
            "UPDATE career_offers SET status = 'accepted' WHERE id = ?",
            (offer_id,),
        )

    return {
        "accepted": True,
        "offer_id": offer_id,
        "championship_id": champ_id,
        "round_id": round_id,
        "test_invite_id": test_invite_id,
        "test_date": test_dt.isoformat(),
        "event_date": ev_dt.isoformat(),
        "event_name": ev["name"],
        "car_name": car_name,
        "team_name": team_name,
    }
