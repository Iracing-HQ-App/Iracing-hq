"""Career Mode V1 core engine: 50% testing gate, privateer economy, contracts, multi-championship years, and tier-below scouting."""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from typing import Any

from backend.db import utc_now_iso

TIER_ORDER = ["R", "D", "C", "B", "A"]
TIER_RANK = {t: i for i, t in enumerate(TIER_ORDER)}

MAX_CONCURRENT_CHAMPIONSHIPS_PER_YEAR = 2
MAX_ACTIVE_SPONSORS = 2
EVAL_PASS_RATING = 50.0
STARTER_FAMILY_GRANT_USD = 25000.0
FAMILY_STIPEND_PER_RACE_USD = 1200.0
RESALE_VALUE_RATIO = 0.70

DEFAULT_ENTRY_FEE_BY_TIER: dict[str, float] = {
    "R": 2500.0,
    "D": 10000.0,
    "C": 25000.0,
    "B": 45000.0,
    "A": 75000.0,
}

REPAIR_COST_PER_4X_BY_TIER: dict[str, float] = {
    "R": 1000.0,
    "D": 2500.0,
    "C": 5000.0,
    "B": 10000.0,
    "A": 15000.0,
}

COMMERCIAL_SPONSOR_BRANDS: list[tuple[str, str, str]] = [
    ("Apex Lubricants", "Top 5 in Championship", "top5_season"),
    ("Veloce Carbon Works", "Top 3 in Championship", "top3_season"),
    ("Meridian Precision Watches", "Top 3 in Championship", "top3_season"),
    ("Stratos Telemetry Systems", "Top 5 in Championship", "top5_season"),
    ("Kestrel Motorsport Fuel", "Top 5 in Championship", "top5_season"),
    ("Nordic Aero Dynamics", "Top 3 in Championship", "top3_season"),
]

VALID_CAREER_DISCIPLINES = ("sports_car", "formula", "oval", "dirt_road", "dirt_oval")

DISCIPLINE_LABELS = {
    "sports_car": "Sports Car / GT",
    "formula": "Formula / Single Seater",
    "oval": "Oval",
    "dirt_road": "Dirt Road",
    "dirt_oval": "Dirt Oval",
}

CAREER_TO_SIM_DISCIPLINE = {
    "sports_car": "Road",
    "formula": "Road",
    "oval": "Oval",
    "dirt_road": "Dirt Road",
    "dirt_oval": "Dirt Oval",
}

PRIVATEER_PAYOUTS: dict[str, dict[str, Any]] = {
    "R": {
        "positions": {
            1: 4000,
            2: 3000,
            3: 2200,
            4: 1500,
            5: 1300,
            6: 1100,
            7: 900,
            8: 700,
            9: 550,
            10: 400,
        },
        "outside_top10": 200,
        "bonus": 300,
        "season_bonus": {1: 10000, 2: 7000, 3: 5000},
    },
    "D": {
        "positions": {
            1: 8000,
            2: 6000,
            3: 4500,
            4: 3000,
            5: 2600,
            6: 2200,
            7: 1800,
            8: 1400,
            9: 1100,
            10: 800,
        },
        "outside_top10": 400,
        "bonus": 600,
        "season_bonus": {1: 25000, 2: 18000, 3: 12000},
    },
    "C": {
        "positions": {
            1: 15000,
            2: 11000,
            3: 8500,
            4: 6000,
            5: 5200,
            6: 4400,
            7: 3600,
            8: 2800,
            9: 2100,
            10: 1500,
        },
        "outside_top10": 750,
        "bonus": 1000,
        "season_bonus": {1: 45000, 2: 30000, 3: 20000},
    },
}

CONTRACT_RULES: dict[str, dict[str, Any]] = {
    "C": {
        "prev_tier": "D",
        "min_avg": 62.0,
        "retainer_per_race": 4000,
        "podium_bonus": 3000,
        "completion_bonus": 15000,
        "season_target_pos": 5,
        "label": "Class C (Hired Gun / Junior)",
    },
    "B": {
        "prev_tier": "C",
        "min_avg": 70.0,
        "retainer_per_race": 8000,
        "podium_bonus": 6000,
        "completion_bonus": 35000,
        "season_target_pos": 5,
        "label": "Class B (Pro / Factory)",
    },
    "A": {
        "prev_tier": "B",
        "min_avg": 75.0,
        "retainer_per_race": 15000,
        "podium_bonus": 10000,
        "completion_bonus": 75000,
        "season_target_pos": 3,
        "label": "Class A (Premier Factory)",
    },
}

TEAM_NAMES_BY_DISCIPLINE: dict[str, list[str]] = {
    "formula": [
        "Apex Grand Prix Racing",
        "Silverstone Motorsport",
        "Scuderia Valenti",
        "Vanguard Formula Works",
        "Nordic Racing Engineering",
        "Meridian GP Junior Team",
    ],
    "sports_car": [
        "Ironclad GT Motorsport",
        "Hockenheim Factory Racing",
        "Pacific Coast Endurance",
        "Albion Customer Racing",
        "Corsa Rossa Competizione",
        "Blackridge Works GT",
    ],
    "oval": [
        "Piedmont Stock Car Racing",
        "Heartland Motorsports",
        "Blue Ridge Racing Team",
        "Thunder Road Competition",
        "Carolina Heritage Racing",
    ],
    "dirt_road": [
        "Gravelworks Rallycross",
        "Nordic Off-Road Factory",
        "Redline Dirt Motorsport",
    ],
    "dirt_oval": [
        "Outlaw Clay Motorsports",
        "Midwest Sprint Racing",
        "High-Banks Competition",
    ],
}

DEFAULT_TEMPLATE_BY_DISCIPLINE: dict[str, str] = {
    "formula": "euro_formula",
    "sports_car": "imsa_endurance",
    "oval": "oval_cup",
    "dirt_road": "uk_club",
    "dirt_oval": "oval_cup",
}


def get_car_skill_rating(
    skill_data: dict[str, dict[str, float]],
    car_path: str,
    career_discipline: str = "sports_car",
) -> float | None:
    """Read a car's discipline-appropriate skilldata.ini rating (strictly read-only)."""
    if not skill_data or not car_path:
        return None
    norm = car_path.strip().lower()
    sec = skill_data.get(norm)
    if sec is None:
        # Also try matching last path segment (e.g., caterham\caterhamacademy)
        for k, v in skill_data.items():
            if k.lower() == norm or k.lower().endswith("\\" + norm):
                sec = v
                break
    if not sec:
        return None

    primary_key = "_oval" if career_discipline in ("oval", "dirt_oval") else "_road_course"
    if primary_key in sec:
        return float(sec[primary_key])
    if "__all" in sec:
        return float(sec["__all"])
    # Fallback to any available rating in that car's section
    vals = [float(v) for v in sec.values()]
    return round(sum(vals) / len(vals), 2) if vals else None


def _upgrade_profile_tier(conn: sqlite3.Connection, career_id: int, candidate_tier: str) -> None:
    row = conn.execute(
        "SELECT career_tier FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not row:
        return
    cur = row["career_tier"] or "R"
    if TIER_RANK.get(candidate_tier, 0) > TIER_RANK.get(cur, 0):
        conn.execute(
            "UPDATE career_profiles SET career_tier = ? WHERE id = ?",
            (candidate_tier, career_id),
        )
        # Retire Day-1 Family Business Backing once driver reaches Class C+
        if TIER_RANK.get(candidate_tier, 0) >= TIER_RANK["C"]:
            conn.execute(
                """
                UPDATE career_sponsors SET status = 'completed'
                WHERE career_id = ? AND sponsor_type = 'family' AND status = 'active'
                """,
                (career_id,),
            )


def log_transaction(
    conn: sqlite3.Connection,
    career_id: int,
    season_year: int,
    amount: float,
    reason: str,
) -> None:
    conn.execute(
        """
        INSERT INTO career_transactions (career_id, season_year, amount, reason, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (career_id, season_year, round(float(amount), 2), reason, utc_now_iso()),
    )


def create_career_profile(
    conn: sqlite3.Connection,
    driver_name: str,
    discipline: str,
    starter_car_id: int,
    start_year: int | None = None,
    driver_world_mode: str = "real",
) -> dict[str, Any]:
    """Create a new Career Profile with 1 free R/D starter car (is_evaluated=False)."""
    if discipline not in VALID_CAREER_DISCIPLINES:
        raise ValueError(f"Invalid career discipline: {discipline}")
    car = conn.execute("SELECT * FROM cars WHERE car_id = ?", (starter_car_id,)).fetchone()
    if not car:
        raise ValueError(f"Unknown starter car_id: {starter_car_id}")
    if car["license_tier"] not in ("R", "D"):
        raise ValueError("Starter car must be Rookie (R) or Class D")

    year = int(start_year or datetime.now().year)
    mode = "fictional" if (driver_world_mode or "real").lower() == "fictional" else "real"
    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO career_profiles (
            driver_name, discipline, career_tier, money_balance,
            start_year, current_year, driver_world_mode, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            driver_name.strip() or "Driver",
            discipline,
            car["license_tier"],
            STARTER_FAMILY_GRANT_USD,
            year,
            year,
            mode,
            now,
        ),
    )
    career_id = int(cur.lastrowid)

    conn.execute(
        """
        INSERT INTO career_garage (
            career_id, car_id, acquisition_type, is_evaluated,
            eval_test_count, eval_rating, raced_count, acquired_year, created_at
        ) VALUES (?, ?, 'starter', 0, 0, NULL, 0, ?, ?)
        """,
        (career_id, starter_car_id, year, now),
    )
    # Day-1 grassroots Family Business backing sponsor
    conn.execute(
        """
        INSERT INTO career_sponsors (
            career_id, season_year, sponsor_name, sponsor_type, min_tier,
            ai_pace_basis, signing_bonus, retainer_per_race,
            objective_label, objective_type, objective_bonus, status, created_at
        ) VALUES (?, ?, 'Family Business Backing', 'family', 'R', NULL, 0, ?, 'Grassroots Support', 'none', 0, 'active', ?)
        """,
        (career_id, year, FAMILY_STIPEND_PER_RACE_USD, now),
    )
    log_transaction(
        conn,
        career_id,
        year,
        STARTER_FAMILY_GRANT_USD,
        f"Day-1 Family Business Grant + Free Starter Car: {car['car_name']} (Class {car['license_tier']})",
    )
    from backend.world_engine import ensure_world_seeded

    ensure_world_seeded(conn, career_id)
    return dict(
        conn.execute("SELECT * FROM career_profiles WHERE id = ?", (career_id,)).fetchone()
    )


def effective_car_buy_price(car: sqlite3.Row | dict[str, Any]) -> float | None:
    """Return real-world USD purchase price for purchasable cars, or None for Factory/Contract-Only."""
    price_basis = (car["price_basis"] or "").strip().lower()
    if price_basis == "factory / not sold":
        return None
    if car["career_price"] is None:
        return None
    real_p = car["real_price_usd"]
    if real_p is not None and float(real_p) > 0:
        return float(real_p)
    return float(car["career_price"])


def purchase_career_car(
    conn: sqlite3.Connection,
    career_id: int,
    car_id: int,
) -> dict[str, Any]:
    """Purchase any R/D/C customer car (across any discipline!) at real-world USD price."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    car = conn.execute("SELECT * FROM cars WHERE car_id = ?", (car_id,)).fetchone()
    if not car:
        raise KeyError(f"Car {car_id} not found")

    price_basis = (car["price_basis"] or "").strip()
    if price_basis.lower() == "factory / not sold":
        raise ValueError(
            f"{car['car_name']} is Factory Works / Contract Only and cannot be purchased outright."
        )

    price = effective_car_buy_price(car)
    if price is None:
        raise ValueError(
            f"{car['car_name']} (Class {car['license_tier']}) is Contract Offer Only and cannot be purchased."
        )

    existing = conn.execute(
        "SELECT id FROM career_garage WHERE career_id = ? AND car_id = ?",
        (career_id, car_id),
    ).fetchone()
    if existing:
        raise ValueError(f"{car['car_name']} is already in your Career Garage.")

    balance = float(prof["money_balance"])
    if balance < float(price):
        raise ValueError(
            f"Insufficient funds: need ${int(price):,}, have ${int(balance):,}."
        )

    new_balance = round(balance - float(price), 2)
    conn.execute(
        "UPDATE career_profiles SET money_balance = ? WHERE id = ?",
        (new_balance, career_id),
    )
    conn.execute(
        """
        INSERT INTO career_garage (
            career_id, car_id, acquisition_type, is_evaluated,
            eval_test_count, eval_rating, raced_count, acquired_year, created_at
        ) VALUES (?, ?, 'purchased', 0, 0, NULL, 0, ?, ?)
        """,
        (career_id, car_id, prof["current_year"], utc_now_iso()),
    )
    _upgrade_profile_tier(conn, career_id, car["license_tier"])
    log_transaction(
        conn,
        career_id,
        prof["current_year"],
        -float(price),
        f"Purchased {car['car_name']} (Class {car['license_tier']})",
    )
    return {
        "career_id": career_id,
        "car_id": car_id,
        "car_name": car["car_name"],
        "price_paid": float(price),
        "new_balance": new_balance,
    }


def sell_career_car(
    conn: sqlite3.Connection,
    career_id: int,
    car_id: int,
) -> dict[str, Any]:
    """Sell a privateer/starter car from the career garage at 70% resale value."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    g_row = conn.execute(
        "SELECT * FROM career_garage WHERE career_id = ? AND car_id = ?",
        (career_id, car_id),
    ).fetchone()
    if not g_row:
        raise KeyError("Car not found in your Career Garage")
    if g_row["acquisition_type"] == "contract":
        raise ValueError("Contract team cars cannot be sold.")

    active_use = conn.execute(
        "SELECT id FROM championships WHERE career_id = ? AND car_id = ? AND status = 'active'",
        (career_id, car_id),
    ).fetchone()
    if active_use:
        raise ValueError("Cannot sell a car while it is entered in an active championship.")

    car = conn.execute("SELECT * FROM cars WHERE car_id = ?", (car_id,)).fetchone()
    base_val = (
        float(car["real_price_usd"])
        if (car and car["real_price_usd"])
        else float(car["career_price"] or 20000.0)
    )
    sale_value = round(base_val * RESALE_VALUE_RATIO, 2)
    new_balance = round(float(prof["money_balance"]) + sale_value, 2)

    conn.execute("DELETE FROM career_garage WHERE id = ?", (g_row["id"],))
    conn.execute(
        "UPDATE career_profiles SET money_balance = ? WHERE id = ?",
        (new_balance, career_id),
    )
    log_transaction(
        conn,
        career_id,
        int(prof["current_year"]),
        sale_value,
        f"Sold {car['car_name'] if car else f'Car #{car_id}'} (70% resale value)",
    )
    return {
        "career_id": career_id,
        "car_id": car_id,
        "sale_value": sale_value,
        "new_balance": new_balance,
    }


def charge_career_entry_fee(
    conn: sqlite3.Connection,
    career_id: int,
    car_tier: str,
    championship_name: str,
    entry_fee: float | None = None,
    is_contract: bool = False,
) -> float:
    """Charge upfront season entry fee for Privateer championships ($0 on Contract Drives)."""
    if is_contract:
        return 0.0
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        return 0.0
    fee = float(entry_fee) if (entry_fee is not None and entry_fee >= 0) else DEFAULT_ENTRY_FEE_BY_TIER.get(car_tier, 5000.0)
    if fee <= 0:
        return 0.0
    bal = float(prof["money_balance"])
    loan_bal = float(prof["bailout_loan_balance"] or 0.0)
    if bal < fee:
        # Family Business Bailout Loan (Bankruptcy Protection): cover entry fee deficit so career never soft-locks
        deficit = round(fee - bal, 2)
        loan_bal = round(loan_bal + deficit, 2)
        bal = round(bal + deficit, 2)
        log_transaction(
            conn,
            career_id,
            int(prof["current_year"]),
            deficit,
            f"Family Business Bailout Loan (entry fee coverage — {championship_name})",
        )
    new_bal = round(bal - fee, 2)
    conn.execute(
        "UPDATE career_profiles SET money_balance = ?, bailout_loan_balance = ? WHERE id = ?",
        (new_bal, loan_bal, career_id),
    )
    log_transaction(
        conn,
        career_id,
        int(prof["current_year"]),
        -fee,
        f"Season Entry Fee — {championship_name}",
    )
    return fee


def compute_driver_ai_pace_avg(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]],
) -> float | None:
    """Average live skilldata.ini pace % across all raced cars in the driver's garage."""
    rows = conn.execute(
        """
        SELECT g.eval_rating, c.car_path, c.career_discipline
        FROM career_garage g
        JOIN cars c ON c.car_id = g.car_id
        WHERE g.career_id = ? AND g.raced_count >= 1
        """,
        (career_id,),
    ).fetchall()
    vals: list[float] = []
    for r in rows:
        live = get_car_skill_rating(skill_data, r["car_path"], r["career_discipline"])
        eff = live if live is not None else r["eval_rating"]
        if eff is not None:
            vals.append(float(eff))
    return round(sum(vals) / len(vals), 2) if vals else None


def refresh_sponsor_offers(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]],
) -> list[dict[str, Any]]:
    """Generate Commercial Sponsor offers once driver reaches Class C+, scaled by AI pace % + results."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        return []
    cur_tier = prof["career_tier"] or "R"
    if TIER_RANK.get(cur_tier, 0) < TIER_RANK["C"]:
        return []

    season_year = int(prof["current_year"])
    existing = conn.execute(
        """
        SELECT sponsor_name FROM career_sponsors
        WHERE career_id = ? AND season_year = ? AND sponsor_type = 'commercial'
          AND status IN ('offer', 'active')
        """,
        (career_id, season_year),
    ).fetchall()
    existing_names = {r["sponsor_name"] for r in existing}
    if len(existing_names) >= 3:
        return []

    ai_avg = compute_driver_ai_pace_avg(conn, career_id, skill_data)
    pace = float(ai_avg) if ai_avg is not None else 62.0

    # Count career podiums/wins to add a results reputation multiplier
    podiums = conn.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM session_results sr
        JOIN sessions s ON s.id = sr.session_id
        JOIN championships ch ON ch.id = sr.championship_id
        WHERE ch.career_id = ? AND s.session_type = 6 AND sr.is_player = 1 AND sr.position <= 3
        """,
        (career_id,),
    ).fetchone()["cnt"]

    # AI pace multiplier: 60% -> 1.0x, 70% -> 1.6x, 80% -> 2.4x, 90%+ -> 3.2x (rebalanced ~45% lower)
    pace_mult = max(0.8, 1.0 + max(0.0, pace - 60.0) * 0.05)
    rep_mult = 1.0 + min(0.45, int(podiums) * 0.03)
    tier_mult = {"C": 0.75, "B": 1.15, "A": 1.75}.get(cur_tier, 0.75)
    scale = pace_mult * rep_mult * tier_mult

    created: list[dict[str, Any]] = []
    now = utc_now_iso()
    for idx, (brand, obj_label, obj_type) in enumerate(COMMERCIAL_SPONSOR_BRANDS):
        if brand in existing_names:
            continue
        if len(existing_names) + len(created) >= 3:
            break
        signing = round(15000.0 * scale * (1.0 + idx * 0.12), -2)
        retainer = round(4500.0 * scale * (1.0 + idx * 0.08), -2)
        obj_bonus = round(20000.0 * scale * (1.0 + idx * 0.15), -2)
        cur = conn.execute(
            """
            INSERT INTO career_sponsors (
                career_id, season_year, sponsor_name, sponsor_type, min_tier,
                ai_pace_basis, signing_bonus, retainer_per_race,
                objective_label, objective_type, objective_bonus, status, created_at
            ) VALUES (?, ?, ?, 'commercial', ?, ?, ?, ?, ?, ?, ?, 'offer', ?)
            """,
            (
                career_id,
                season_year,
                brand,
                cur_tier,
                pace,
                signing,
                retainer,
                obj_label,
                obj_type,
                obj_bonus,
                now,
            ),
        )
        created.append({"id": int(cur.lastrowid), "sponsor_name": brand})
    return created


def sign_career_sponsor(
    conn: sqlite3.Connection,
    career_id: int,
    sponsor_id: int,
) -> dict[str, Any]:
    """Sign a commercial sponsor offer (max 2 active sponsors; replaces family backing if full)."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError("Career profile not found")

    sp = conn.execute(
        "SELECT * FROM career_sponsors WHERE id = ? AND career_id = ?",
        (sponsor_id, career_id),
    ).fetchone()
    if not sp:
        raise KeyError("Sponsor offer not found")
    if sp["status"] != "offer":
        raise ValueError(f"Sponsor is already {sp['status']}")

    active_rows = conn.execute(
        "SELECT * FROM career_sponsors WHERE career_id = ? AND status = 'active' ORDER BY id ASC",
        (career_id,),
    ).fetchall()
    # If full, graduate out Family Business Backing automatically; otherwise enforce max 2
    if len(active_rows) >= MAX_ACTIVE_SPONSORS:
        fam = next((r for r in active_rows if r["sponsor_type"] == "family"), None)
        if fam:
            conn.execute(
                "UPDATE career_sponsors SET status = 'completed' WHERE id = ?",
                (fam["id"],),
            )
        else:
            raise ValueError(f"Maximum {MAX_ACTIVE_SPONSORS} active sponsors reached for this season.")

    conn.execute(
        "UPDATE career_sponsors SET status = 'active' WHERE id = ?",
        (sponsor_id,),
    )
    bonus = float(sp["signing_bonus"] or 0.0)
    new_bal = round(float(prof["money_balance"]) + bonus, 2)
    if bonus > 0:
        conn.execute(
            "UPDATE career_profiles SET money_balance = ? WHERE id = ?",
            (new_bal, career_id),
        )
        log_transaction(
            conn,
            career_id,
            int(prof["current_year"]),
            bonus,
            f"Sponsor Signing Bonus — {sp['sponsor_name']}",
        )
    return {
        "signed": True,
        "sponsor_id": sponsor_id,
        "sponsor_name": sp["sponsor_name"],
        "signing_bonus": bonus,
        "new_balance": new_bal,
    }


def record_career_eval_test(
    conn: sqlite3.Connection,
    career_id: int,
    car_id: int,
    rating: float | None,
) -> dict[str, Any]:
    """Record a synced Career Testing session and evaluate the 50% Testing Gate."""
    entry = conn.execute(
        "SELECT * FROM career_garage WHERE career_id = ? AND car_id = ?",
        (career_id, car_id),
    ).fetchone()
    if not entry:
        return {"updated": False, "reason": "Car not in career garage"}

    new_count = int(entry["eval_test_count"] or 0) + 1
    passed = bool(entry["is_evaluated"]) or (
        new_count >= 1 and rating is not None and float(rating) >= EVAL_PASS_RATING
    )
    conn.execute(
        """
        UPDATE career_garage
        SET eval_test_count = ?, eval_rating = ?, is_evaluated = ?
        WHERE id = ?
        """,
        (new_count, rating, 1 if passed else 0, entry["id"]),
    )
    return {
        "updated": True,
        "career_id": career_id,
        "car_id": car_id,
        "eval_test_count": new_count,
        "eval_rating": rating,
        "is_evaluated": passed,
        "threshold": EVAL_PASS_RATING,
    }


def count_year_championships(
    conn: sqlite3.Connection, career_id: int, season_year: int
) -> tuple[int, int]:
    """Return (total_in_year, active_in_year) for a career profile's full-season championships (excludes wildcards)."""
    rows = conn.execute(
        """
        SELECT status FROM championships
        WHERE career_id = ?
          AND COALESCE(career_season_year, season_year) = ?
          AND COALESCE(is_wildcard, 0) = 0
        """,
        (career_id, season_year),
    ).fetchall()
    total = len(rows)
    active = sum(1 for r in rows if r["status"] == "active")
    return total, active


def validate_can_start_career_championship(
    conn: sqlite3.Connection,
    career_id: int,
    car_id: int,
    is_contract: bool = False,
) -> dict[str, Any]:
    """Check 50% evaluation gate (for privateer cars). Unlimited concurrent championships allowed; geographic clashes are checked per round."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    if not is_contract:
        garage_row = conn.execute(
            "SELECT * FROM career_garage WHERE career_id = ? AND car_id = ?",
            (career_id, car_id),
        ).fetchone()
        if not garage_row:
            raise ValueError("This car is not in your Career Garage.")
        if not garage_row["is_evaluated"]:
            raise ValueError(
                "Evaluation required: complete at least 1 Career Testing session in this car "
                "with a skilldata.ini rating of 50.0% or higher before starting a Career Championship."
            )

    return dict(prof)


def compute_privateer_race_payout(
    tier: str,
    position: int,
    pole_flag: bool,
    fastest_lap_flag: bool,
    incidents: int,
) -> dict[str, Any]:
    """Compute Privateer race prize money & bonuses from spec table."""
    cfg = PRIVATEER_PAYOUTS.get(tier, PRIVATEER_PAYOUTS["R"])
    base = float(cfg["positions"].get(int(position), cfg["outside_top10"]))
    bonus_unit = float(cfg["bonus"])
    bonuses: list[dict[str, Any]] = []
    if pole_flag:
        bonuses.append({"label": "Pole Position", "amount": bonus_unit})
    if fastest_lap_flag:
        bonuses.append({"label": "Fastest Lap", "amount": bonus_unit})
    if int(incidents) == 0:
        bonuses.append({"label": "Clean Race (0x)", "amount": bonus_unit})
    bonus_total = sum(b["amount"] for b in bonuses)
    return {
        "base_payout": base,
        "bonuses": bonuses,
        "total": round(base + bonus_total, 2),
    }


def compute_scouting_status(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]],
) -> dict[str, Any]:
    """Evaluate strict tier-below scouting averages (no rookie padding, raced cars only)."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    tiers_report: dict[str, dict[str, Any]] = {}
    for target_tier in ("C", "B", "A"):
        rule = CONTRACT_RULES[target_tier]
        prev_tier = rule["prev_tier"]

        # Count completed Career Seasons in prev_tier
        completed_seasons = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM championships ch
            JOIN cars c ON c.car_id = ch.car_id
            WHERE ch.career_id = ? AND ch.status = 'completed' AND c.license_tier = ?
            """,
            (career_id, prev_tier),
        ).fetchone()["cnt"]

        # Strictly cars in prev_tier with >= 1 completed Career Race
        raced_rows = conn.execute(
            """
            SELECT g.car_id, g.raced_count, g.eval_rating,
                   c.car_name, c.car_path, c.career_discipline, c.license_tier
            FROM career_garage g
            JOIN cars c ON c.car_id = g.car_id
            WHERE g.career_id = ? AND c.license_tier = ? AND g.raced_count >= 1
            ORDER BY c.car_name
            """,
            (career_id, prev_tier),
        ).fetchall()

        counted_cars: list[dict[str, Any]] = []
        ratings: list[float] = []
        for r in raced_rows:
            live_rating = get_car_skill_rating(
                skill_data, r["car_path"], r["career_discipline"]
            )
            eff_rating = live_rating if live_rating is not None else r["eval_rating"]
            counted_cars.append(
                {
                    "car_id": r["car_id"],
                    "car_name": r["car_name"],
                    "car_path": r["car_path"],
                    "career_discipline": r["career_discipline"],
                    "raced_count": r["raced_count"],
                    "rating": round(float(eff_rating), 2) if eff_rating is not None else None,
                }
            )
            if eff_rating is not None:
                ratings.append(float(eff_rating))

        tier_avg = round(sum(ratings) / len(ratings), 2) if ratings else None
        unlocked = bool(
            completed_seasons >= 1
            and tier_avg is not None
            and tier_avg >= float(rule["min_avg"])
        )

        tiers_report[target_tier] = {
            "target_tier": target_tier,
            "label": rule["label"],
            "prev_tier": prev_tier,
            "required_average": rule["min_avg"],
            "tier_average": tier_avg,
            "completed_seasons_in_prev": int(completed_seasons),
            "counted_cars": counted_cars,
            "unlocked": unlocked,
            "retainer_per_race": rule["retainer_per_race"],
            "podium_bonus": rule["podium_bonus"],
            "completion_bonus": rule["completion_bonus"],
            "season_target_pos": rule["season_target_pos"],
        }

    # Pick the next relevant scouting target for the Hub summary card
    cur_tier = prof["career_tier"] or "R"
    next_target = "C" if cur_tier in ("R", "D") else ("B" if cur_tier == "C" else "A")
    return {
        "career_id": career_id,
        "current_tier": cur_tier,
        "next_target_tier": next_target,
        "tiers": tiers_report,
    }


def refresh_contract_offers(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]],
    owned_only: bool = True,
) -> list[dict[str, Any]]:
    """Generate 2-3 contract offers for any newly unlocked target tier (C/B/A)."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        return []

    scouting = compute_scouting_status(conn, career_id, skill_data)
    season_year = int(prof["current_year"])
    primary_disc = prof["discipline"]
    created: list[dict[str, Any]] = []

    # Check strong completed paid Arrive & Drive rental tests for scouting likelihood boost
    scouted_rentals = conn.execute(
        """
        SELECT car_id, discipline, target_tier, MAX(achieved_rating) AS best_rating, target_rating
        FROM career_test_invites
        WHERE career_id = ?
          AND invite_kind IN ('track_day', 'private_test')
          AND COALESCE(is_rental, 0) = 1
          AND status IN ('completed', 'passed')
          AND season_year >= ?
          AND achieved_rating >= target_rating
        GROUP BY car_id
        """,
        (career_id, season_year - 1),
    ).fetchall()
    scouted_car_ids: set[int] = {int(r["car_id"]) for r in scouted_rentals}
    scouted_discs: set[str] = {str(r["discipline"]) for r in scouted_rentals if r["discipline"]}

    for target_tier in ("C", "B", "A"):
        info = scouting["tiers"][target_tier]
        if not info["unlocked"]:
            continue

        # Already have pending or accepted formal offers for this tier this year?
        existing = conn.execute(
            """
            SELECT car_id FROM career_offers
            WHERE career_id = ? AND season_year = ? AND target_tier = ?
              AND COALESCE(offer_type, 'contract') = 'contract'
              AND status IN ('pending', 'accepted')
            """,
            (career_id, season_year, target_tier),
        ).fetchall()
        existing_car_ids = {r["car_id"] for r in existing}
        if len(existing_car_ids) >= 2:
            continue

        # Find owned cars in target_tier (excluding Legacy where possible)
        owned_clause = "AND COALESCE(owned_override, installed) = 1" if owned_only else ""
        candidates = conn.execute(
            f"""
            SELECT * FROM cars
            WHERE license_tier = ? AND hidden = 0 {owned_clause}
            ORDER BY
                CASE WHEN career_discipline = ? THEN 0
                     WHEN career_discipline IN ('sports_car', 'formula') THEN 1
                     ELSE 2 END,
                CASE WHEN car_name LIKE '[Legacy]%' THEN 1 ELSE 0 END,
                car_name
            """,
            (target_tier, primary_disc),
        ).fetchall()

        if not candidates and owned_only:
            # Fallback if user has no installed cars in that tier yet
            candidates = conn.execute(
                """
                SELECT * FROM cars
                WHERE license_tier = ? AND hidden = 0
                ORDER BY CASE WHEN career_discipline = ? THEN 0 ELSE 1 END, car_name
                """,
                (target_tier, primary_disc),
            ).fetchall()

        def _era_distance(era_str: str | None) -> int:
            if not era_str:
                return 5
            import re as _re

            yrs = [int(y) for y in _re.findall(r"\b(?:19|20)\d{2}\b", str(era_str))]
            if not yrs:
                return 5
            lo = yrs[0]
            hi = yrs[1] if len(yrs) >= 2 else (2035 if "+" in str(era_str) or "present" in str(era_str).lower() else lo + 4)
            if lo <= season_year <= hi:
                return 0
            return min(abs(season_year - lo), abs(season_year - hi))

        candidates = sorted(
            candidates,
            key=lambda c: (
                0 if int(c["car_id"]) in scouted_car_ids else 1,
                0 if c["career_discipline"] == primary_disc else (
                    0 if c["career_discipline"] in scouted_discs else (
                        1 if c["career_discipline"] in ("sports_car", "formula") else 2
                    )
                ),
                0 if not str(c["car_name"] or "").startswith("[Legacy]") else 1,
                _era_distance(c["era_years"]),
                str(c["car_name"] or ""),
            ),
        )

        rule = CONTRACT_RULES[target_tier]
        needed = 3 - len(existing_car_ids)
        picked = []
        # Try to include up to 2 from primary discipline and 1 cross-discipline if available
        for c in candidates:
            if c["car_id"] in existing_car_ids:
                continue
            picked.append(c)
            if len(picked) >= needed:
                break

        now = utc_now_iso()
        for idx, c in enumerate(picked):
            disc = c["career_discipline"] or primary_disc
            team_pool = TEAM_NAMES_BY_DISCIPLINE.get(disc, TEAM_NAMES_BY_DISCIPLINE["sports_car"])
            seed = int(
                hashlib.sha256(f"{career_id}:{season_year}:{c['car_id']}:{idx}".encode()).hexdigest()[:8],
                16,
            )
            team_name = team_pool[seed % len(team_pool)]
            tpl_key = DEFAULT_TEMPLATE_BY_DISCIPLINE.get(disc, "uk_club")
            # Assign an official World Pool teammate for this Contract Offer
            tm_row = conn.execute(
                """
                SELECT id, full_name FROM world_drivers
                WHERE career_id = ? AND status = 'active'
                ORDER BY
                    CASE WHEN current_tier = ? AND discipline = ? THEN 0
                         WHEN current_tier = ? THEN 1
                         ELSE 2 END,
                    skill DESC
                LIMIT 1 OFFSET ?
                """,
                (career_id, target_tier, disc, target_tier, idx),
            ).fetchone()
            tm_id = int(tm_row["id"]) if tm_row else None
            tm_name = str(tm_row["full_name"]) if tm_row else None
            cur = conn.execute(
                """
                INSERT INTO career_offers (
                    career_id, season_year, target_tier, discipline, car_id,
                    team_name, template_key, retainer_per_race, podium_bonus,
                    completion_bonus, season_target_pos, teammate_driver_id,
                    teammate_name, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    career_id,
                    season_year,
                    target_tier,
                    disc,
                    c["car_id"],
                    team_name,
                    tpl_key,
                    rule["retainer_per_race"],
                    rule["podium_bonus"],
                    rule["completion_bonus"],
                    rule["season_target_pos"],
                    tm_id,
                    tm_name,
                    now,
                ),
            )
            created.append(
                {
                    "id": int(cur.lastrowid),
                    "target_tier": target_tier,
                    "car_id": c["car_id"],
                    "car_name": c["car_name"],
                    "team_name": team_name,
                }
            )

    # Junior Academy part-funded Class D offer boost from strong Arrive & Drive rentals (probabilistic, not auto-grant)
    for sr in scouted_rentals:
        if str(sr["target_tier"] or "").upper() != "D":
            continue
        rcid = int(sr["car_id"])
        already = conn.execute(
            """
            SELECT 1 FROM career_offers
            WHERE career_id = ? AND season_year = ? AND car_id = ? AND status IN ('pending', 'accepted', 'declined')
            """,
            (career_id, season_year, rcid),
        ).fetchone()
        if already:
            continue
        best_r = float(sr["best_rating"] or 0.0)
        chance_pct = 80 if best_r >= 74.0 else 50
        roll = int(
            hashlib.sha256(f"rental-academy:{career_id}:{season_year}:{rcid}".encode()).hexdigest()[:8],
            16,
        ) % 100
        if roll < chance_pct:
            disc = str(sr["discipline"] or primary_disc)
            team_pool = TEAM_NAMES_BY_DISCIPLINE.get(disc, TEAM_NAMES_BY_DISCIPLINE["sports_car"])
            team_name = f"{team_pool[roll % len(team_pool)]} Junior Academy"
            tpl_key = DEFAULT_TEMPLATE_BY_DISCIPLINE.get(disc, "uk_club")
            car_row = conn.execute("SELECT car_name FROM cars WHERE car_id = ?", (rcid,)).fetchone()
            cur = conn.execute(
                """
                INSERT INTO career_offers (
                    career_id, season_year, target_tier, discipline, car_id,
                    team_name, template_key, retainer_per_race, podium_bonus,
                    completion_bonus, season_target_pos, status, created_at
                ) VALUES (?, ?, 'D', ?, ?, ?, ?, 750.0, 1500.0, 5000.0, 6, 'pending', ?)
                """,
                (career_id, season_year, disc, rcid, team_name, tpl_key, utc_now_iso()),
            )
            created.append(
                {
                    "id": int(cur.lastrowid),
                    "target_tier": "D",
                    "car_id": rcid,
                    "car_name": car_row["car_name"] if car_row else f"Car {rcid}",
                    "team_name": team_name,
                }
            )

    return created


def award_career_race_payout(
    conn: sqlite3.Connection,
    championship_id: int,
    round_number: int,
    user_position: int,
    pole_flag: bool,
    fastest_lap_flag: bool,
    incidents: int,
    is_final_round: bool,
    final_standings_pos: int | None,
    skill_data: dict[str, dict[str, float]],
) -> dict[str, Any] | None:
    """Award Career prize money/retainer on Confirmed Race Results; returns payout breakdown or None for Custom."""
    champ = conn.execute(
        "SELECT * FROM championships WHERE id = ?", (championship_id,)
    ).fetchone()
    if not champ or not champ["career_id"]:
        return None

    career_id = int(champ["career_id"])
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        return None

    car = conn.execute(
        "SELECT * FROM cars WHERE car_id = ?", (champ["car_id"],)
    ).fetchone()
    car_tier = (car["license_tier"] if car else None) or champ["career_tier"] or "R"
    season_year = int(champ["career_season_year"] or prof["current_year"])

    # Ensure garage row exists & increment raced_count (NEVER persist loaned Crown Jewel cars!)
    is_crown_jewel = bool(champ["is_crown_jewel"]) if "is_crown_jewel" in champ.keys() else False
    g_row = conn.execute(
        "SELECT id, raced_count FROM career_garage WHERE career_id = ? AND car_id = ?",
        (career_id, champ["car_id"]),
    ).fetchone()
    if g_row:
        conn.execute(
            "UPDATE career_garage SET raced_count = raced_count + 1 WHERE id = ?",
            (g_row["id"],),
        )
    elif not is_crown_jewel:
        conn.execute(
            """
            INSERT INTO career_garage (
                career_id, car_id, acquisition_type, is_evaluated,
                eval_test_count, eval_rating, raced_count, acquired_year, created_at
            ) VALUES (?, ?, ?, 1, 1, NULL, 1, ?, ?)
            """,
            (
                career_id,
                champ["car_id"],
                "contract" if champ["is_contract"] else "purchased",
                season_year,
                utc_now_iso(),
            ),
        )

    line_items: list[dict[str, Any]] = []
    total_awarded = 0.0

    if champ["is_contract"]:
        offer = None
        if champ["contract_offer_id"]:
            offer = conn.execute(
                "SELECT * FROM career_offers WHERE id = ?",
                (champ["contract_offer_id"],),
            ).fetchone()
        rule = CONTRACT_RULES.get(car_tier, CONTRACT_RULES["C"])
        retainer = float(offer["retainer_per_race"]) if offer else float(rule["retainer_per_race"])
        podium_bonus = float(offer["podium_bonus"]) if offer else float(rule["podium_bonus"])
        completion_bonus = float(offer["completion_bonus"]) if offer else float(rule["completion_bonus"])
        target_pos = int(offer["season_target_pos"]) if offer else int(rule["season_target_pos"])

        line_items.append({"label": f"R{round_number} Contract Retainer", "amount": retainer})
        total_awarded += retainer
        if int(user_position) <= 3:
            line_items.append(
                {"label": f"R{round_number} P{user_position} Podium Bonus", "amount": podium_bonus}
            )
            total_awarded += podium_bonus

        log_transaction(
            conn,
            career_id,
            season_year,
            total_awarded,
            f"{champ['name']} R{round_number} (P{user_position}) — Contract Retainer"
            + (" + Podium Bonus" if int(user_position) <= 3 else ""),
        )

        if is_final_round:
            if final_standings_pos is not None and int(final_standings_pos) <= target_pos:
                line_items.append(
                    {
                        "label": f"Contract Target Met (P{final_standings_pos} <= Top {target_pos})",
                        "amount": completion_bonus,
                    }
                )
                total_awarded += completion_bonus
                log_transaction(
                    conn,
                    career_id,
                    season_year,
                    completion_bonus,
                    f"{champ['name']} — Contract Completion Bonus (P{final_standings_pos})",
                )
            if offer:
                conn.execute(
                    "UPDATE career_offers SET status = 'completed' WHERE id = ?",
                    (offer["id"],),
                )
    else:
        calc = compute_privateer_race_payout(
            car_tier, user_position, pole_flag, fastest_lap_flag, incidents
        )
        line_items.append(
            {"label": f"R{round_number} P{user_position} Finish (Class {car_tier})", "amount": calc["base_payout"]}
        )
        for b in calc["bonuses"]:
            line_items.append(b)
        race_total = calc["total"]
        total_awarded += race_total

        bonus_str = (
            " + " + ", ".join(b["label"] for b in calc["bonuses"]) if calc["bonuses"] else ""
        )
        log_transaction(
            conn,
            career_id,
            season_year,
            race_total,
            f"{champ['name']} R{round_number} P{user_position} Finish{bonus_str}",
        )

        if is_final_round and final_standings_pos is not None:
            pos_int = int(final_standings_pos)
            real_champ_prize = champ["champion_prize_usd"]
            if real_champ_prize is not None and float(real_champ_prize) > 0:
                share = {1: 1.0, 2: 0.50, 3: 0.25}.get(pos_int, 0.0)
                sb = round(float(real_champ_prize) * share, 2)
                prize_label = f"Season Championship P{pos_int} Prize / Scholarship"
            else:
                season_bonus_map = PRIVATEER_PAYOUTS.get(car_tier, PRIVATEER_PAYOUTS["R"])["season_bonus"]
                sb = float(season_bonus_map.get(pos_int, 0))
                prize_label = f"Season Championship P{pos_int} Bonus"
            if sb > 0:
                line_items.append({"label": prize_label, "amount": sb})
                total_awarded += sb
                log_transaction(
                    conn,
                    career_id,
                    season_year,
                    sb,
                    f"{champ['name']} — {prize_label}",
                )

    # 4x+ Crash Repair Bill (Privateer Official Races ONLY — waived 100% on Contract Drives!)
    # 1.5x heavy-damage multiplier for 8x+ incident races so chronic wreckers face real financial consequences
    if not champ["is_contract"] and int(incidents) >= 4:
        blocks = int(incidents) // 4
        repair_unit = REPAIR_COST_PER_4X_BY_TIER.get(car_tier, 1000.0)
        heavy_mult = 1.5 if int(incidents) >= 8 else 1.0
        repair_cost = round(blocks * repair_unit * heavy_mult, 2)
        line_items.append(
            {
                "label": f"R{round_number} Crash Repair Bill ({int(incidents)}x incidents)",
                "amount": -repair_cost,
            }
        )
        total_awarded -= repair_cost
        log_transaction(
            conn,
            career_id,
            season_year,
            -repair_cost,
            f"{champ['name']} R{round_number} — Crash Repair Bill ({int(incidents)}x incidents)",
        )

    # Active Sponsor Per-Race Retainers & Final-Round Objective Bonuses
    active_sponsors = conn.execute(
        "SELECT * FROM career_sponsors WHERE career_id = ? AND status = 'active'",
        (career_id,),
    ).fetchall()
    for sp in active_sponsors:
        s_ret = float(sp["retainer_per_race"] or 0.0)
        if s_ret > 0:
            line_items.append(
                {"label": f"Sponsor Retainer ({sp['sponsor_name']})", "amount": s_ret}
            )
            total_awarded += s_ret
            log_transaction(
                conn,
                career_id,
                season_year,
                s_ret,
                f"{champ['name']} R{round_number} — {sp['sponsor_name']} Retainer",
            )
        if is_final_round and sp["sponsor_type"] == "commercial" and final_standings_pos is not None:
            o_type = sp["objective_type"]
            o_bonus = float(sp["objective_bonus"] or 0.0)
            met = (o_type == "top5_season" and int(final_standings_pos) <= 5) or (
                o_type == "top3_season" and int(final_standings_pos) <= 3
            )
            if met and o_bonus > 0:
                line_items.append(
                    {
                        "label": f"Sponsor Objective Met ({sp['sponsor_name']}: {sp['objective_label']})",
                        "amount": o_bonus,
                    }
                )
                total_awarded += o_bonus
                log_transaction(
                    conn,
                    career_id,
                    season_year,
                    o_bonus,
                    f"{champ['name']} — {sp['sponsor_name']} Objective Bonus (P{final_standings_pos})",
                )

    loan_bal = float(prof["bailout_loan_balance"] or 0.0)
    new_balance = round(float(prof["money_balance"]) + total_awarded, 2)

    # Auto-repay 25% of positive race/season earnings toward any active Family Business Bailout Loan
    if total_awarded > 0 and loan_bal > 0:
        repay = round(min(loan_bal, total_awarded * 0.25), 2)
        if repay > 0:
            loan_bal = round(loan_bal - repay, 2)
            new_balance = round(new_balance - repay, 2)
            total_awarded = round(total_awarded - repay, 2)
            line_items.append(
                {
                    "label": f"Family Bailout Loan Repayment (remaining ${int(loan_bal):,})",
                    "amount": -repay,
                }
            )
            log_transaction(
                conn,
                career_id,
                season_year,
                -repay,
                f"Family Business Bailout Loan Repayment (remaining ${int(loan_bal):,})",
            )

    # Bankruptcy protection: if crash repairs pushed balance negative, auto-cover with Bailout Loan
    if new_balance < 0:
        deficit = round(-new_balance, 2)
        loan_bal = round(loan_bal + deficit, 2)
        new_balance = 0.0
        line_items.append(
            {
                "label": "Family Business Bailout Loan (repair coverage)",
                "amount": deficit,
            }
        )
        log_transaction(
            conn,
            career_id,
            season_year,
            deficit,
            "Family Business Bailout Loan (repair coverage)",
        )

    conn.execute(
        "UPDATE career_profiles SET money_balance = ?, bailout_loan_balance = ? WHERE id = ?",
        (new_balance, loan_bal, career_id),
    )
    # Keep career current_date in sync with completed round date
    try:
        r_dt_row = conn.execute("SELECT round_date FROM rounds WHERE id = ?", (round_id,)).fetchone()
        if r_dt_row and r_dt_row["round_date"]:
            r_iso = str(r_dt_row["round_date"])[:10]
            cur_iso = str(prof["current_date"] or "")[:10]
            if not cur_iso or r_iso > cur_iso:
                conn.execute(
                    'UPDATE career_profiles SET "current_date" = ? WHERE id = ?',
                    (r_iso, career_id),
                )
    except Exception:
        pass

    new_offers: list[dict[str, Any]] = []
    # Progress background World Racing championships proportionally as you race rounds
    try:
        from backend.world_engine import simulate_world_rounds

        total_r_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rounds WHERE championship_id = ?", (championship_id,)
        ).fetchone()["cnt"]
        done_r_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rounds WHERE championship_id = ? AND status = 'completed'",
            (championship_id,),
        ).fetchone()["cnt"]
        frac = min(1.0, max(0.15, float(done_r_cnt) / float(max(1, total_r_cnt))))
        excl = {champ["series_id"]} if champ["series_id"] else set()
        simulate_world_rounds(conn, career_id, season_year, target_fraction=frac, exclude_series_ids=excl)
    except Exception:
        pass

    if is_final_round:
        new_offers = refresh_contract_offers(conn, career_id, skill_data)
        refresh_sponsor_offers(conn, career_id, skill_data)

    return {
        "career_id": career_id,
        "season_year": season_year,
        "total_awarded": round(total_awarded, 2),
        "new_balance": new_balance,
        "line_items": line_items,
        "new_offers_generated": len(new_offers),
    }


def advance_career_year(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]],
) -> dict[str, Any]:
    """Advance career to next season year once all active championships for current year are complete."""
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    cur_year = int(prof["current_year"])
    total_yr, active_yr = count_year_championships(conn, career_id, cur_year)
    if active_yr > 0:
        raise ValueError(
            f"Finish your {active_yr} active championship(s) in {cur_year} before advancing to {cur_year + 1}."
        )
    if total_yr == 0:
        raise ValueError(
            f"Complete at least one championship in {cur_year} before advancing to {cur_year + 1}."
        )

    next_year = cur_year + 1
    # Expire unaccepted offers and annual commercial sponsors from the finished year
    conn.execute(
        """
        UPDATE career_offers SET status = 'expired'
        WHERE career_id = ? AND season_year = ? AND status = 'pending'
        """,
        (career_id, cur_year),
    )
    conn.execute(
        """
        UPDATE career_sponsors SET status = 'expired'
        WHERE career_id = ? AND sponsor_type = 'commercial' AND status IN ('active', 'offer')
        """,
        (career_id,),
    )
    conn.execute(
        'UPDATE career_profiles SET current_year = ?, "current_date" = ? WHERE id = ?',
        (next_year, f"{next_year}-01-02", career_id),
    )
    from backend.world_engine import advance_world_year

    world_summary = advance_world_year(conn, career_id, cur_year, next_year)
    new_offers = refresh_contract_offers(conn, career_id, skill_data)
    return {
        "career_id": career_id,
        "previous_year": cur_year,
        "current_year": next_year,
        "new_offers_generated": len(new_offers),
        "world_summary": world_summary,
    }


def compute_career_stats_and_trophies(
    conn: sqlite3.Connection,
    career_id: int,
) -> dict[str, Any]:
    """Compute lifetime Career statistics and P1/P2/P3 championship trophy cabinet."""
    from backend.routers.championships import compute_standings

    race_rows = conn.execute(
        """
        SELECT sr.position, sr.finish_position_in_class, sr.pole_flag,
               sr.fastest_lap_flag, sr.incidents, ch.is_multiclass
        FROM session_results sr
        JOIN sessions s ON s.id = sr.session_id
        JOIN championships ch ON ch.id = sr.championship_id
        WHERE ch.career_id = ? AND s.session_type = 6 AND sr.is_player = 1
        """,
        (career_id,),
    ).fetchall()

    starts = len(race_rows)
    wins = 0
    podiums = 0
    poles = 0
    fastest_laps = 0
    clean_races = 0
    for r in race_rows:
        eff_pos = (
            int(r["finish_position_in_class"])
            if (r["is_multiclass"] and r["finish_position_in_class"] is not None)
            else int(r["position"])
        )
        if eff_pos == 1:
            wins += 1
        if eff_pos <= 3:
            podiums += 1
        if r["pole_flag"]:
            poles += 1
        if r["fastest_lap_flag"]:
            fastest_laps += 1
        if int(r["incidents"] or 0) == 0:
            clean_races += 1

    total_earnings_row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM career_transactions WHERE career_id = ? AND amount > 0",
        (career_id,),
    ).fetchone()
    total_earnings = round(float(total_earnings_row["total"] or 0.0), 2)

    completed_champs = conn.execute(
        """
        SELECT id, name, car_name, career_season_year, season_year, is_contract, career_tier
        FROM championships
        WHERE career_id = ? AND status = 'completed'
        ORDER BY COALESCE(career_season_year, season_year) DESC, id DESC
        """,
        (career_id,),
    ).fetchall()

    trophies: list[dict[str, Any]] = []
    championships_won = 0
    for ch in completed_champs:
        st = compute_standings(conn, int(ch["id"]))
        p_row = next((s for s in st["standings"] if s["is_player"]), None)
        if p_row and int(p_row["position"]) <= 3:
            pos = int(p_row["position"])
            if pos == 1:
                championships_won += 1
            trophies.append(
                {
                    "championship_id": int(ch["id"]),
                    "name": ch["name"],
                    "car_name": ch["car_name"],
                    "season_year": int(ch["career_season_year"] or ch["season_year"] or 2026),
                    "position": pos,
                    "is_contract": bool(ch["is_contract"]),
                    "career_tier": ch["career_tier"] or "R",
                }
            )

    return {
        "starts": starts,
        "wins": wins,
        "podiums": podiums,
        "poles": poles,
        "fastest_laps": fastest_laps,
        "clean_races": clean_races,
        "championships_won": championships_won,
        "total_earnings": total_earnings,
        "trophies": trophies,
    }
