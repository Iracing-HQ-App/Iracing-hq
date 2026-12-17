"""Mid-Week Track Days (Class R/D), Private Test Days (Class C/B/A), and Paid Arrive & Drive Rentals."""
from __future__ import annotations

import calendar as pycal
import datetime as dt
import hashlib
import sqlite3
from typing import Any

from backend.db import utc_now_iso

# Strictly road-derived club cars eligible for Track Days (mixed club grid)
TRACK_DAY_CLUB_CAR_IDS: frozenset[int] = frozenset(
    {
        217,  # Caterham Academy
        218,  # Caterham 420R
        67,   # Global Mazda MX-5 Cup
        160,  # Toyota GR86
        162,  # Renault Clio
        195,  # BMW M2 CS Racing
        216,  # BMW M2 Racing (G87)
        27,   # VW Jetta TDI Cup
        44,   # Kia Optima
        30,   # Ford Mustang FR500S
    }
)


def is_track_day_car(car_id: int) -> bool:
    """Return True if car_id is one of the 10 road-derived club cars eligible for Track Days."""
    return int(car_id) in TRACK_DAY_CLUB_CAR_IDS


# Realistic Arrive & Drive rental fees (on top of track fee) by license tier
ARRIVE_AND_DRIVE_RENTAL_FEES: dict[str, float] = {
    "R": 2000.0,
    "D": 6500.0,
    "C": 18000.0,
    "B": 45000.0,
    "A": 120000.0,
}

# Scouting pace rating benchmarks for boosting contract/academy offer likelihood on offer refresh
SCOUTING_PACE_THRESHOLD: dict[str, float] = {
    "R": 60.0,
    "D": 68.0,
    "C": 74.0,
    "B": 80.0,
    "A": 86.0,
}

# Curated venues by region: Club circuits ($125-$200, Track Days) & GP circuits ($500-$650, Private Test Days)
TRACK_DAY_VENUES: dict[str, list[dict[str, Any]]] = {
    "uk_europe": [
        # Club circuits (Track Days — Class R/D)
        {"track_id": 527, "track_name": "Cadwell Park Circuit — Full", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 125.0},
        {"track_id": 146, "track_name": "Brands Hatch Circuit — Indy", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 150.0},
        {"track_id": 423, "track_name": "Knockhill Racing Circuit — International", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 140.0},
        {"track_id": 180, "track_name": "Oulton Park Circuit — International", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 175.0},
        {"track_id": 297, "track_name": "Snetterton Circuit — 300", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 160.0},
        {"track_id": 233, "track_name": "Donington Park Racing Circuit — Grand Prix", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 190.0},
        {"track_id": 489, "track_name": "Circuit de Lédenon", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 150.0},
        {"track_id": 199, "track_name": "Circuit Zolder — Grand Prix", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 200.0},
        # GP circuits (Private Test Days — Class C/B/A)
        {"track_id": 341, "track_name": "Silverstone Circuit — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 600.0},
        {"track_id": 523, "track_name": "Circuit de Spa-Francorchamps — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 650.0},
        {"track_id": 345, "track_name": "Circuit de Barcelona-Catalunya — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 580.0},
        {"track_id": 390, "track_name": "Hockenheimring Baden-Württemberg — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 540.0},
        {"track_id": 485, "track_name": "Circuit Zandvoort — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 520.0},
        {"track_id": 239, "track_name": "Autodromo Nazionale Monza — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 620.0},
    ],
    "north_america": [
        # Club circuits (Track Days — Class R/D)
        {"track_id": 9, "track_name": "Summit Point Raceway", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 135.0},
        {"track_id": 352, "track_name": "Lime Rock Park — Classic", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 175.0},
        {"track_id": 220, "track_name": "New Jersey Motorsports Park — Thunderbolt", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 165.0},
        {"track_id": 46, "track_name": "Barber Motorsports Park — Full Course", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 190.0},
        {"track_id": 154, "track_name": "Mid-Ohio Sports Car Course — Chicane", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 185.0},
        {"track_id": 586, "track_name": "WeatherTech Raceway at Laguna Seca", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 200.0},
        # GP circuits (Private Test Days — Class C/B/A)
        {"track_id": 434, "track_name": "Watkins Glen International — Boot", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 520.0},
        {"track_id": 596, "track_name": "Road America — Full Course", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 550.0},
        {"track_id": 465, "track_name": "Virginia International Raceway — Full Course", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 500.0},
        {"track_id": 95, "track_name": "Sebring International Raceway", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 580.0},
        {"track_id": 229, "track_name": "Circuit of the Americas — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 650.0},
    ],
    "asia_pacific": [
        # Club circuits (Track Days — Class R/D)
        {"track_id": 324, "track_name": "Tsukuba Circuit — 2000 Full", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 150.0},
        {"track_id": 439, "track_name": "Winton Motor Raceway — National Circuit", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 140.0},
        {"track_id": 202, "track_name": "Oran Park Raceway — Grand Prix", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 145.0},
        {"track_id": 443, "track_name": "Sandown International Motor Raceway", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 165.0},
        {"track_id": 166, "track_name": "Okayama International Circuit — Full Course", "track_tier": "club", "slot_kind": "track_day", "track_fee_usd": 185.0},
        # GP circuits (Private Test Days — Class C/B/A)
        {"track_id": 168, "track_name": "Suzuka International Racing Course — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 620.0},
        {"track_id": 444, "track_name": "Fuji International Speedway — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 580.0},
        {"track_id": 195, "track_name": "Mobility Resort Motegi — Grand Prix", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 540.0},
        {"track_id": 152, "track_name": "Phillip Island Circuit", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 520.0},
        {"track_id": 219, "track_name": "Mount Panorama Circuit — Bathurst", "track_tier": "gp", "slot_kind": "private_test", "track_fee_usd": 600.0},
    ],
}

VENUE_BY_TRACK_ID: dict[int, dict[str, Any]] = {
    int(v["track_id"]): {**v, "region": reg}
    for reg, items in TRACK_DAY_VENUES.items()
    for v in items
}


def get_track_day_venue(track_id: int) -> dict[str, Any]:
    """Return curated venue pricing metadata for track_id, falling back cleanly if custom."""
    meta = VENUE_BY_TRACK_ID.get(int(track_id))
    if meta:
        return dict(meta)
    return {
        "track_id": int(track_id),
        "track_name": f"Circuit #{track_id}",
        "track_tier": "club",
        "slot_kind": "track_day",
        "track_fee_usd": 175.0,
        "region": "global",
    }


def calculate_booking_cost(
    track_id: int,
    car_tier: str,
    is_rental: bool,
) -> dict[str, float]:
    venue = get_track_day_venue(track_id)
    track_fee = float(venue["track_fee_usd"])
    tier_u = str(car_tier or "R").upper()
    rental_fee = float(ARRIVE_AND_DRIVE_RENTAL_FEES.get(tier_u, 2000.0)) if is_rental else 0.0
    return {
        "track_fee_usd": track_fee,
        "rental_fee_usd": rental_fee,
        "total_fee_usd": track_fee + rental_fee,
    }


def _det_int(seed: str) -> int:
    return int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)


def generate_monthly_track_days(
    year: int,
    month: int,
    region: str = "ALL",
) -> list[dict[str, Any]]:
    """Deterministically generate 3-5 curated Tue-Thu mid-week Track/Test Days per month per region.

    Includes winter months (Jan-Feb, Nov-Dec) so players can book wet/cold winter practice sessions.
    """
    reg_norm = (region or "ALL").lower()
    if reg_norm in TRACK_DAY_VENUES:
        regions = [reg_norm]
    else:
        regions = ["uk_europe", "north_america", "asia_pacific"]

    _, last_day = pycal.monthrange(int(year), int(month))
    # All mid-week dates (Tue=1, Wed=2, Thu=3) in the month
    midweek_days = [
        dt.date(int(year), int(month), d)
        for d in range(1, last_day + 1)
        if dt.date(int(year), int(month), d).weekday() in (1, 2, 3)
    ]
    if not midweek_days:
        return []

    # Group midweek dates by ISO week so our 3-5 slots are cleanly spaced across the month
    by_week: dict[int, list[dt.date]] = {}
    for d in midweek_days:
        wk = d.isocalendar()[1]
        by_week.setdefault(wk, []).append(d)
    weeks = [by_week[k] for k in sorted(by_week.keys())]

    slots: list[dict[str, Any]] = []
    for reg in regions:
        venues = TRACK_DAY_VENUES[reg]
        club_venues = [v for v in venues if v["slot_kind"] == "track_day"]
        gp_venues = [v for v in venues if v["slot_kind"] == "private_test"]

        h = _det_int(f"trackdays:{year}:{month}:{reg}")
        # 3-5 curated slots per month per region (~50% more than original 2-3)
        if len(weeks) >= 5 and (h % 4 == 0):
            slot_count = 5
        elif len(weeks) >= 4 and (h % 2 == 0):
            slot_count = 4
        else:
            slot_count = min(3, len(weeks))

        # Pick evenly spaced weeks across the month
        if slot_count >= len(weeks):
            wk_indices = list(range(len(weeks)))
        elif slot_count == 4:
            wk_indices = [0, 1, len(weeks) - 2, len(weeks) - 1]
        elif slot_count == 3:
            wk_indices = [0, len(weeks) // 2, len(weeks) - 1]
        elif slot_count == 2:
            wk_indices = [0, len(weeks) - 1]
        else:
            wk_indices = [0]

        used_track_ids: set[int] = set()
        for idx, wk_idx in enumerate(wk_indices):
            wk_days = weeks[wk_idx]
            day_pick = wk_days[_det_int(f"td-day:{year}:{month}:{reg}:{idx}") % len(wk_days)]
            # Alternate Track Days and Private Tests so both stay balanced
            pool = club_venues if (idx % 2 == 0) else gp_venues
            available_pool = [v for v in pool if int(v["track_id"]) not in used_track_ids] or pool
            venue = available_pool[_det_int(f"td-venue:{year}:{month}:{reg}:{idx}") % len(available_pool)]
            used_track_ids.add(int(venue["track_id"]))
            is_private = venue["slot_kind"] == "private_test"
            tod = "Morning — 09:00" if ((_det_int(f"td-tod:{year}:{month}:{reg}:{idx}") % 3) == 0) else "Afternoon — 14:00"

            slots.append(
                {
                    "id": f"tdslot-{reg}-{day_pick.isoformat()}-{venue['track_id']}",
                    "kind": "track_day_slot",
                    "slot_kind": venue["slot_kind"],  # 'track_day' | 'private_test'
                    "slot_label": "Private Test" if is_private else "Track Day",
                    "date": day_pick.isoformat(),
                    "region": reg,
                    "track_id": int(venue["track_id"]),
                    "track_name": venue["track_name"],
                    "track_tier": venue["track_tier"],
                    "track_fee_usd": float(venue["track_fee_usd"]),
                    "default_tod": tod,
                    "duration_min": 120,
                    "grid_description": (
                        "Purpose-built race cars · Open circuit testing"
                        if is_private
                        else "Road-derived club cars · Open track day"
                    ),
                    "recommended_tiers": ["C", "B", "A"] if is_private else ["R", "D"],
                    "rental_fees_by_tier": dict(ARRIVE_AND_DRIVE_RENTAL_FEES),
                }
            )

    slots.sort(key=lambda s: (s["date"], s["region"], s["track_name"]))
    return slots


def book_track_day(
    conn: sqlite3.Connection,
    career_id: int,
    *,
    track_id: int,
    scheduled_date: str,
    car_id: int,
    session_tod: str = "Afternoon — 14:00",
    slot_kind: str | None = None,
) -> dict[str, Any]:
    """Book a Mid-Week Track Day (Class R/D) or Private Test Day (Class C/B/A), own car or Arrive & Drive."""
    prof = conn.execute("SELECT * FROM career_profiles WHERE id = ?", (career_id,)).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    car = conn.execute(
        """
        SELECT *, COALESCE(owned_override, installed) AS effective_owned
        FROM cars WHERE car_id = ?
        """,
        (int(car_id),),
    ).fetchone()
    if not car:
        raise ValueError(f"Car {car_id} not found")
    if not car["is_ai_enabled"]:
        raise ValueError(f"{car['car_name']} is not AI-enabled in iRacing")

    in_garage = conn.execute(
        "SELECT id FROM career_garage WHERE career_id = ? AND car_id = ?",
        (career_id, int(car_id)),
    ).fetchone()
    is_rental = in_garage is None
    if is_rental and not car["effective_owned"]:
        raise ValueError(
            f"You must own {car['car_name']} in iRacing to book an Arrive & Drive rental test."
        )

    track = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (int(track_id),)).fetchone()
    if not track:
        raise ValueError(f"Track {track_id} not found")

    date_clean = str(scheduled_date)[:10]
    try:
        parsed_dt = dt.date.fromisoformat(date_clean)
    except ValueError as exc:
        raise ValueError(f"Invalid scheduled_date: {scheduled_date}") from exc

    # Block double-booking on the exact same date
    clash_test = conn.execute(
        """
        SELECT id, track_name FROM career_test_invites
        WHERE career_id = ? AND scheduled_date = ? AND status IN ('pending', 'launched')
        """,
        (career_id, date_clean),
    ).fetchone()
    if clash_test:
        raise ValueError(
            f"You already have a test booked on {date_clean} at {clash_test['track_name']}."
        )

    car_tier = str(car["license_tier"] or "R").upper()
    costs = calculate_booking_cost(int(track_id), car_tier, is_rental)
    total_fee = float(costs["total_fee_usd"])
    balance = float(prof["money_balance"] or 0.0)
    if balance < total_fee:
        raise ValueError(
            f"Insufficient funds: need ${total_fee:,.0f} "
            f"(Track ${costs['track_fee_usd']:,.0f}"
            + (f" + Rental ${costs['rental_fee_usd']:,.0f}" if is_rental else "")
            + f"), but balance is ${balance:,.0f}."
        )

    # Strictly enforce Track Day (10 road-derived club cars) vs Private Test (purpose-built race cars)
    club_car = is_track_day_car(int(car_id))
    if slot_kind == "track_day" and not club_car:
        raise ValueError(
            f"{car['car_name']} is a purpose-built race car — book a Private Test instead of a Track Day."
        )
    if slot_kind == "private_test" and club_car:
        raise ValueError(
            f"{car['car_name']} is a road-derived club car — book a Track Day instead of a Private Test."
        )

    is_private = not club_car
    invite_kind = "private_test" if is_private else "track_day"
    grid_mode = "same_class" if is_private else "mixed_club"
    label = "Private Test" if is_private else "Track Day"
    if is_rental:
        team_name = f"Arrive & Drive {label}"
    else:
        team_name = label

    target_rating = float(SCOUTING_PACE_THRESHOLD.get(car_tier, 65.0))
    now = utc_now_iso()
    new_balance = balance - total_fee

    conn.execute(
        "UPDATE career_profiles SET money_balance = ? WHERE id = ?",
        (new_balance, career_id),
    )
    tx_desc = (
        f"{team_name}: {car['car_name']} @ {track['display_name']} ({date_clean}) "
        f"[Track ${costs['track_fee_usd']:,.0f}"
        + (f" + Rental ${costs['rental_fee_usd']:,.0f}]" if is_rental else "]")
    )
    conn.execute(
        """
        INSERT INTO career_transactions (career_id, season_year, amount, reason, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (career_id, parsed_dt.year, round(-total_fee, 2), tx_desc, now),
    )

    cur = conn.execute(
        """
        INSERT INTO career_test_invites (
            career_id, season_year, team_name, discipline, target_tier,
            car_id, car_name, car_path, track_id, track_name,
            skill_data_track_key, target_rating, is_cross_discipline,
            status, invite_kind, scheduled_date, is_rental, booking_fee_usd,
            session_tod, grid_mode, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            career_id,
            parsed_dt.year,
            team_name,
            str(car["career_discipline"] or "sports_car"),
            car_tier,
            int(car["car_id"]),
            str(car["car_name"]),
            str(car["car_path"]),
            int(track["track_id"]),
            str(track["display_name"]),
            str(track["skill_data_track_key"] or ""),
            target_rating,
            invite_kind,
            date_clean,
            1 if is_rental else 0,
            total_fee,
            session_tod or "Afternoon — 14:00",
            grid_mode,
            now,
            now,
        ),
    )
    invite_id = int(cur.lastrowid)
    return {
        "invite_id": invite_id,
        "invite_kind": invite_kind,
        "label": label,
        "team_name": team_name,
        "car_id": int(car["car_id"]),
        "car_name": str(car["car_name"]),
        "car_tier": car_tier,
        "track_id": int(track["track_id"]),
        "track_name": str(track["display_name"]),
        "scheduled_date": date_clean,
        "session_tod": session_tod or "Afternoon — 14:00",
        "grid_mode": grid_mode,
        "is_rental": is_rental,
        "track_fee_usd": costs["track_fee_usd"],
        "rental_fee_usd": costs["rental_fee_usd"],
        "total_fee_usd": total_fee,
        "balance_after": new_balance,
    }
