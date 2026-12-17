"""Calendar-First Career Hub service:
- Live career clock (`current_date`) with backward-compatible initialization
- Monthly Google Calendar-style event aggregation (enrolled rounds, wildcards, mid-week tests, offer deadlines, ghost series pills)
- Weekend clash detection & availability/license class filtering
- One-Off Wildcard Race entry (requires owned + evaluated car + entry fee)
- Mid-Season Series Entry (requires owned + evaluated car + pro-rated entry fee; marks prior rounds already run)
- Mid-Week Eval Test scheduling
"""
from __future__ import annotations

import calendar as pycal
import datetime as dt
import json
import sqlite3
from typing import Any

from backend.career_engine import (
    DEFAULT_ENTRY_FEE_BY_TIER,
    charge_career_entry_fee,
    effective_car_buy_price,
    validate_can_start_career_championship,
)
from backend.db import utc_now_iso
from backend.master_data import MASTER_SERIES, resolve_series_rounds_for_year
from backend.series_eras import is_series_active_in_year, resolve_series_name_for_year


def _venue_key(track_name: str | None) -> str:
    """Normalize a circuit name to its physical venue (ignoring layout suffix after '—' or '-')."""
    base = str(track_name or "").split("—")[0].split(" - ")[0].strip().lower()
    return base


def _is_geographic_clash(
    d1: dt.date,
    track_id_1: int | None,
    track_name_1: str | None,
    d2: dt.date,
    track_id_2: int | None,
    track_name_2: str | None,
) -> bool:
    """Two races within +/- 2 days clash ONLY if they are at different physical circuits (same-track double duty is allowed)."""
    if abs((d1 - d2).days) > 2:
        return False
    if track_id_1 and track_id_2 and int(track_id_1) == int(track_id_2):
        return False
    v1, v2 = _venue_key(track_name_1), _venue_key(track_name_2)
    if v1 and v2 and v1 == v2:
        return False
    return True


def _parse_iso_date(val: str | None) -> dt.date | None:
    if not val:
        return None
    try:
        return dt.date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def _next_open_wednesday(
    start_date: dt.date,
    busy_dates: set[dt.date],
    *,
    before_date: dt.date | None = None,
) -> dt.date:
    """Find the nearest open Wednesday on or after `start_date` (optionally before `before_date`)."""
    # If before_date is given and there is a Wednesday between start_date and before_date - 1, prefer it
    if before_date is not None and before_date > start_date:
        # Walk backward from before_date - 2 days to find the Wednesday immediately preceding the race weekend
        cand = before_date - dt.timedelta(days=2)
        while cand >= start_date:
            if cand.weekday() == 2 and cand not in busy_dates:
                return cand
            cand -= dt.timedelta(days=1)
        # Fallback: any non-busy weekday before the race
        cand = before_date - dt.timedelta(days=2)
        while cand >= start_date:
            if cand.weekday() < 5 and cand not in busy_dates:
                return cand
            cand -= dt.timedelta(days=1)

    # Otherwise find the next open Wednesday on or after start_date
    days_ahead = (2 - start_date.weekday()) % 7
    cand = start_date + dt.timedelta(days=days_ahead)
    for _ in range(16):
        if cand not in busy_dates:
            return cand
        cand += dt.timedelta(days=7)
    return start_date + dt.timedelta(days=1)


def ensure_career_current_date(conn: sqlite3.Connection, career_id: int) -> str:
    """Ensure `career_profiles.current_date` is populated (backward-compatible) and backfill test/offer dates."""
    prof = conn.execute(
        'SELECT id, current_year, "current_date" FROM career_profiles WHERE id = ?',
        (career_id,),
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    cur_year = int(prof["current_year"])
    cur_date_str = prof["current_date"]

    if not cur_date_str:
        # Backward compatibility: default to the next upcoming round date in current_year
        next_r = conn.execute(
            """
            SELECT r.round_date
            FROM rounds r
            JOIN championships ch ON ch.id = r.championship_id
            WHERE ch.career_id = ?
              AND COALESCE(ch.career_season_year, ch.season_year) = ?
              AND r.status != 'completed'
            ORDER BY r.round_date ASC, r.round_number ASC
            LIMIT 1
            """,
            (career_id, cur_year),
        ).fetchone()
        if next_r and _parse_iso_date(next_r["round_date"]):
            cur_date_str = str(next_r["round_date"])[:10]
        else:
            # Or last completed round date in current_year, else March 1 of current_year
            last_r = conn.execute(
                """
                SELECT r.round_date
                FROM rounds r
                JOIN championships ch ON ch.id = r.championship_id
                WHERE ch.career_id = ?
                  AND COALESCE(ch.career_season_year, ch.season_year) = ?
                ORDER BY r.round_date DESC
                LIMIT 1
                """,
                (career_id, cur_year),
            ).fetchone()
            cur_date_str = (
                str(last_r["round_date"])[:10]
                if (last_r and _parse_iso_date(last_r["round_date"]))
                else f"{cur_year}-03-01"
            )
        conn.execute(
            'UPDATE career_profiles SET "current_date" = ? WHERE id = ?',
            (cur_date_str, career_id),
        )

    cur_dt = _parse_iso_date(cur_date_str) or dt.date(cur_year, 3, 1)

    # Collect busy dates (enrolled rounds + already scheduled tests)
    busy_dates: set[dt.date] = set()
    for row in conn.execute(
        """
        SELECT r.round_date
        FROM rounds r
        JOIN championships ch ON ch.id = r.championship_id
        WHERE ch.career_id = ? AND COALESCE(ch.career_season_year, ch.season_year) = ?
        """,
        (career_id, cur_year),
    ).fetchall():
        d = _parse_iso_date(row["round_date"])
        if d:
            busy_dates.add(d)

    # Backfill scheduled_date on pending/launched test invites
    unscheduled_tests = conn.execute(
        """
        SELECT id FROM career_test_invites
        WHERE career_id = ? AND season_year = ? AND status IN ('pending', 'launched')
          AND (scheduled_date IS NULL OR scheduled_date = '')
        ORDER BY id ASC
        """,
        (career_id, cur_year),
    ).fetchall()
    for row in unscheduled_tests:
        sched = _next_open_wednesday(cur_dt, busy_dates)
        busy_dates.add(sched)
        conn.execute(
            "UPDATE career_test_invites SET scheduled_date = ? WHERE id = ?",
            (sched.isoformat(), row["id"]),
        )

    # Backfill deadline_date on pending contract offers
    unscheduled_offers = conn.execute(
        """
        SELECT id FROM career_offers
        WHERE career_id = ? AND season_year = ? AND status = 'pending'
          AND (deadline_date IS NULL OR deadline_date = '')
        ORDER BY id ASC
        """,
        (career_id, cur_year),
    ).fetchall()
    for row in unscheduled_offers:
        dl = cur_dt + dt.timedelta(days=14)
        conn.execute(
            "UPDATE career_offers SET deadline_date = ? WHERE id = ?",
            (dl.isoformat(), row["id"]),
        )

    return cur_date_str


def _load_cars_index(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT *, COALESCE(owned_override, installed) AS effective_owned
        FROM cars
        WHERE hidden = 0 AND is_ai_enabled = 1
        """
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["effective_buy_price"] = effective_car_buy_price(d)
        try:
            d["real_world_series"] = (
                json.loads(d["real_world_series_json"]) if d.get("real_world_series_json") else []
            )
        except Exception:
            d["real_world_series"] = []
        out.append(d)
    return out


def _match_series_car(
    series: dict[str, Any],
    all_cars: list[dict[str, Any]],
    garage_by_car_id: dict[int, dict[str, Any]],
    balance: float,
) -> dict[str, Any] | None:
    """Pick the best eligible car for `series` (preferring garage-owned, then affordable, then catalog)."""
    explicit_ids = [int(x) for x in (series.get("car_ids") or []) if x]
    candidates: list[dict[str, Any]] = []
    if explicit_ids:
        id_set = set(explicit_ids)
        candidates = [c for c in all_cars if int(c["car_id"]) in id_set]
    if not candidates:
        tier = str(series.get("license_tier") or "D")
        disc = str(series.get("discipline") or "sports_car")
        candidates = [
            c
            for c in all_cars
            if str(c.get("license_tier") or "") == tier
            and str(c.get("career_discipline") or "") == disc
            and not str(c.get("car_name") or "").startswith("[Legacy]")
        ]
    if not candidates:
        return None

    def _rank(c: dict[str, Any]) -> tuple[int, int, int, int]:
        cid = int(c["car_id"])
        in_g = cid in garage_by_car_id
        is_eval = bool(garage_by_car_id[cid].get("is_evaluated")) if in_g else False
        price = c.get("effective_buy_price")
        is_factory = str(c.get("price_basis") or "").lower() == "factory / not sold"
        can_buy = (not is_factory) and (price is not None) and balance >= float(price)
        ir_owned = 1 if c.get("effective_owned") else 0
        return (
            0 if (in_g and is_eval) else 1 if in_g else 2 if can_buy else 3,
            0 if ir_owned else 1,
            int(price or 9999999),
            cid,
        )

    best = sorted(candidates, key=_rank)[0]
    cid = int(best["car_id"])
    g_entry = garage_by_car_id.get(cid)
    price = best.get("effective_buy_price")
    is_factory = str(best.get("price_basis") or "").lower() == "factory / not sold"
    if g_entry:
        status = "owned"
    elif is_factory or price is None:
        status = "contract_only"
    elif balance >= float(price):
        status = "affordable"
    else:
        status = "locked"

    return {
        "car_id": cid,
        "car_name": best["car_name"],
        "car_path": best["car_path"],
        "license_tier": best["license_tier"],
        "discipline": best["career_discipline"],
        "ownership_status": status,
        "is_evaluated": bool(g_entry["is_evaluated"]) if g_entry else False,
        "buy_price": price if (not is_factory and price is not None) else None,
        "iracing_owned": bool(best.get("effective_owned")),
    }


def _series_entry_fees(series: dict[str, Any], total_rounds: int, remaining_rounds: int) -> tuple[float, float]:
    tier = str(series.get("license_tier") or "D")
    season_fee = float(series.get("entry_fee_usd") or DEFAULT_ENTRY_FEE_BY_TIER.get(tier, 5000.0))
    n_total = max(1, int(total_rounds))
    n_rem = max(1, int(remaining_rounds))
    wildcard_fee = max(500.0, round(season_fee / max(n_total, 5), -2))
    midseason_fee = max(wildcard_fee, round(season_fee * (n_rem / n_total), -2))
    return wildcard_fee, midseason_fee


def _find_next_upcoming_event(
    conn: sqlite3.Connection, career_id: int, cur_year: int, cur_date_str: str
) -> dict[str, Any] | None:
    """Return the earliest upcoming enrolled race, wildcard, scheduled test, or offer deadline >= current_date."""
    candidates: list[dict[str, Any]] = []

    # 1. Enrolled / Wildcard rounds
    r_rows = conn.execute(
        """
        SELECT r.id AS round_id, r.round_number, r.track_name, r.round_date,
               r.status, COALESCE(r.is_wildcard, ch.is_wildcard, 0) AS is_wildcard,
               COALESCE(r.is_crown_jewel, ch.is_crown_jewel, 0) AS is_crown_jewel,
               ch.id AS championship_id, ch.name AS championship_name
        FROM rounds r
        JOIN championships ch ON ch.id = r.championship_id
        WHERE ch.career_id = ?
          AND COALESCE(ch.career_season_year, ch.season_year) = ?
          AND r.status != 'completed'
          AND r.round_date >= ?
        ORDER BY r.round_date ASC, r.round_number ASC
        LIMIT 5
        """,
        (career_id, cur_year, cur_date_str),
    ).fetchall()
    for r in r_rows:
        candidates.append(
            {
                "date": str(r["round_date"])[:10],
                "priority": 1,
                "kind": "crown_jewel_race" if r["is_crown_jewel"] else ("wildcard_race" if r["is_wildcard"] else "enrolled_race"),
                "title": f"Crown Jewel: {r['championship_name']}" if r["is_crown_jewel"] else f"{r['championship_name']} · R{r['round_number']}",
                "subtitle": r["track_name"],
                "championship_id": int(r["championship_id"]),
                "round_id": int(r["round_id"]),
            }
        )

    # 2. Scheduled Test Invites & Eval Tests
    t_rows = conn.execute(
        """
        SELECT id, team_name, car_id, car_name, track_name, scheduled_date, invite_kind, status
        FROM career_test_invites
        WHERE career_id = ?
          AND season_year = ?
          AND status IN ('pending', 'launched')
          AND scheduled_date IS NOT NULL
          AND scheduled_date >= ?
        ORDER BY scheduled_date ASC, id ASC
        LIMIT 5
        """,
        (career_id, cur_year, cur_date_str),
    ).fetchall()
    for t in t_rows:
        inv_kind = str(t["invite_kind"] or "factory_test")
        if inv_kind == "eval_test":
            ev_kind = "eval_test"
            ev_title = f"Eval Test · {t['car_name']}"
        elif inv_kind == "track_day":
            ev_kind = "track_day"
            ev_title = f"Track Day · {t['track_name'].split('—')[0].strip()}"
        elif inv_kind == "private_test":
            ev_kind = "private_test"
            ev_title = f"Private Test Day · {t['track_name'].split('—')[0].strip()}"
        else:
            ev_kind = "test_invite"
            ev_title = f"Test Invite · {t['team_name']}"
        candidates.append(
            {
                "date": str(t["scheduled_date"])[:10],
                "priority": 2,
                "kind": ev_kind,
                "title": ev_title,
                "subtitle": f"{t['car_name']} @ {t['track_name']}",
                "invite_id": int(t["id"]),
                "car_id": int(t["car_id"]),
            }
        )

    # 3. Pending Contract Offer Deadlines
    o_rows = conn.execute(
        """
        SELECT o.id, o.team_name, o.target_tier, o.deadline_date, c.car_name
        FROM career_offers o
        JOIN cars c ON c.car_id = o.car_id
        WHERE o.career_id = ?
          AND o.season_year = ?
          AND o.status = 'pending'
          AND o.deadline_date IS NOT NULL
          AND o.deadline_date >= ?
        ORDER BY o.deadline_date ASC, o.id ASC
        LIMIT 5
        """,
        (career_id, cur_year, cur_date_str),
    ).fetchall()
    for o in o_rows:
        candidates.append(
            {
                "date": str(o["deadline_date"])[:10],
                "priority": 3,
                "kind": "offer_deadline",
                "title": f"Offer Deadline · {o['team_name']}",
                "subtitle": f"Class {o['target_tier']} · {o['car_name']}",
                "offer_id": int(o["id"]),
            }
        )

    if not candidates:
        return None
    candidates.sort(key=lambda x: (x["date"], x["priority"]))
    return candidates[0]


def build_monthly_career_calendar(
    conn: sqlite3.Connection,
    career_id: int,
    *,
    year: int | None = None,
    month: int | None = None,
    availability: str = "my_schedule",  # my_schedule | owned | affordable | all
    license_class: str = "ALL",  # ALL | R | D | C | B | A | S
    region: str = "ALL",  # ALL | uk_europe | north_america | asia_pacific | global
    show_track_days: bool = False,
) -> dict[str, Any]:
    """Build the monthly Google Calendar-style payload for Career Mode."""
    cur_date_str = ensure_career_current_date(conn, career_id)
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    cur_year = int(prof["current_year"])
    cur_dt = _parse_iso_date(cur_date_str) or dt.date(cur_year, 3, 1)
    view_year = int(year or cur_dt.year)
    view_month = max(1, min(12, int(month or cur_dt.month)))
    _, days_in_month = pycal.monthrange(view_year, view_month)
    month_start = dt.date(view_year, view_month, 1)
    month_end = dt.date(view_year, view_month, days_in_month)
    month_start_iso = month_start.isoformat()
    month_end_iso = month_end.isoformat()

    balance = float(prof["money_balance"] or 0.0)
    garage_rows = conn.execute(
        "SELECT * FROM career_garage WHERE career_id = ?", (career_id,)
    ).fetchall()
    garage_by_car_id = {int(g["car_id"]): dict(g) for g in garage_rows}

    # All enrolled/wildcard rounds in this year (for clash detection and display)
    all_enrolled_rows = conn.execute(
        """
        SELECT r.id AS round_id, r.round_number, r.track_id, r.track_name, r.round_date,
               r.status, COALESCE(r.is_wildcard, ch.is_wildcard, 0) AS is_wildcard,
               COALESCE(r.is_crown_jewel, ch.is_crown_jewel, 0) AS is_crown_jewel,
               ch.id AS championship_id, ch.name AS championship_name,
               ch.series_id, ch.car_id, ch.car_name, ch.career_tier
        FROM rounds r
        JOIN championships ch ON ch.id = r.championship_id
        WHERE ch.career_id = ?
          AND COALESCE(ch.career_season_year, ch.season_year) = ?
        ORDER BY r.round_date ASC, r.round_number ASC
        """,
        (career_id, view_year),
    ).fetchall()

    enrolled_series_ids: set[str] = set()
    enrolled_by_date: list[tuple[dt.date, int, str, str]] = []
    events: list[dict[str, Any]] = []

    next_event = _find_next_upcoming_event(conn, career_id, cur_year, cur_date_str)
    next_round_id = next_event.get("round_id") if next_event else None

    for r in all_enrolled_rows:
        if r["series_id"] and not r["is_wildcard"]:
            enrolled_series_ids.add(str(r["series_id"]))
        rd = _parse_iso_date(r["round_date"])
        if rd:
            enrolled_by_date.append(
                (
                    rd,
                    int(r["track_id"]),
                    str(r["track_name"]),
                    f"{r['championship_name']} R{r['round_number']} ({r['track_name']})",
                )
            )
            if month_start <= rd <= month_end:
                events.append(
                    {
                        "id": f"round-{r['round_id']}",
                        "kind": "crown_jewel_race" if r["is_crown_jewel"] else ("wildcard_race" if r["is_wildcard"] else "enrolled_race"),
                        "date": rd.isoformat(),
                        "title": f"{r['championship_name'].split('(')[0].strip()}" if r["is_crown_jewel"] else f"R{r['round_number']} · {r['track_name'].split('—')[0].strip()}",
                        "subtitle": r["track_name"] if r["is_crown_jewel"] else r["championship_name"],
                        "championship_id": int(r["championship_id"]),
                        "round_id": int(r["round_id"]),
                        "round_number": int(r["round_number"]),
                        "track_id": int(r["track_id"]),
                        "track_name": r["track_name"],
                        "series_id": r["series_id"],
                        "car_id": int(r["car_id"]),
                        "car_name": r["car_name"],
                        "license_tier": r["career_tier"] or prof["career_tier"],
                        "status": r["status"],
                        "is_completed": r["status"] == "completed",
                        "is_next": next_round_id == int(r["round_id"]),
                        "is_wildcard": bool(r["is_wildcard"]),
                        "is_crown_jewel": bool(r["is_crown_jewel"]),
                    }
                )

    # Scheduled Mid-Week Tests & Eval Tests in this month
    test_rows = conn.execute(
        """
        SELECT * FROM career_test_invites
        WHERE career_id = ?
          AND scheduled_date >= ? AND scheduled_date <= ?
          AND status IN ('pending', 'launched', 'completed')
        ORDER BY scheduled_date ASC, id ASC
        """,
        (career_id, month_start_iso, month_end_iso),
    ).fetchall()
    booked_test_dates: set[str] = set()
    for t in test_rows:
        inv_kind = str(t["invite_kind"] or "factory_test")
        t_date = str(t["scheduled_date"])[:10]
        booked_test_dates.add(t_date)
        is_rental = bool(t["is_rental"]) if "is_rental" in t.keys() else False
        if inv_kind == "eval_test":
            ev_kind = "eval_test"
            ev_title = f"Eval: {t['car_name']}"
        elif inv_kind == "track_day":
            ev_kind = "track_day"
            ev_title = f"Track Day · {t['track_name'].split('—')[0].strip()}"
        elif inv_kind == "private_test":
            ev_kind = "private_test"
            ev_title = f"Private Test · {t['track_name'].split('—')[0].strip()}"
        else:
            ev_kind = "test_invite"
            ev_title = f"Test: {t['team_name']}"
        events.append(
            {
                "id": f"test-{t['id']}",
                "kind": ev_kind,
                "invite_kind": inv_kind,
                "date": t_date,
                "title": ev_title,
                "subtitle": (
                    f"{'Arrive & Drive · ' if is_rental else ''}{t['car_name']} @ {t['track_name']}"
                ),
                "invite_id": int(t["id"]),
                "car_id": int(t["car_id"]),
                "car_name": t["car_name"],
                "track_id": int(t["track_id"]),
                "track_name": t["track_name"],
                "license_tier": t["target_tier"],
                "status": t["status"],
                "is_completed": t["status"] in ("completed", "passed"),
                "is_rental": is_rental,
                "booking_fee_usd": float(t["booking_fee_usd"] or 0.0) if "booking_fee_usd" in t.keys() else 0.0,
                "session_tod": t["session_tod"] if "session_tod" in t.keys() else "Afternoon — 14:00",
                "grid_mode": t["grid_mode"] if "grid_mode" in t.keys() else "same_class",
                "target_rating": t["target_rating"],
            }
        )

    # Contract Offer Deadlines in this month
    offer_rows = conn.execute(
        """
        SELECT o.*, c.car_name
        FROM career_offers o
        JOIN cars c ON c.car_id = o.car_id
        WHERE o.career_id = ?
          AND o.status = 'pending'
          AND o.deadline_date >= ? AND o.deadline_date <= ?
        ORDER BY o.deadline_date ASC
        """,
        (career_id, month_start_iso, month_end_iso),
    ).fetchall()
    for o in offer_rows:
        events.append(
            {
                "id": f"offer-{o['id']}",
                "kind": "offer_deadline",
                "date": str(o["deadline_date"])[:10],
                "title": f"Offer: {o['team_name']}",
                "subtitle": f"Class {o['target_tier']} · {o['car_name']}",
                "offer_id": int(o["id"]),
                "license_tier": o["target_tier"],
                "status": o["status"],
                "is_completed": False,
            }
        )

    # Ghost Series Pills (when availability != 'my_schedule')
    avail_norm = (availability or "my_schedule").lower()
    class_norm = (license_class or "ALL").upper()
    region_norm = (region or "ALL").lower()
    if avail_norm != "my_schedule":
        all_cars = _load_cars_index(conn)
        for series in MASTER_SERIES:
            sid = str(series["series_id"])
            if sid in enrolled_series_ids:
                continue
            if not is_series_active_in_year(series, view_year):
                continue

            series_region = str(series.get("region") or "global").lower()
            if region_norm != "all" and series_region != region_norm:
                continue

            tier = str(series.get("license_tier") or "D").upper()
            if class_norm != "ALL":
                if class_norm == "S":
                    if tier != "A":
                        continue
                elif tier != class_norm:
                    continue

            req_car = _match_series_car(series, all_cars, garage_by_car_id, balance)
            if not req_car:
                continue
            if avail_norm == "owned" and req_car["ownership_status"] != "owned":
                continue
            if avail_norm == "affordable" and req_car["ownership_status"] not in ("owned", "affordable"):
                continue

            resolved_rounds, _ = resolve_series_rounds_for_year(series, view_year)
            total_rounds = len(resolved_rounds)
            if total_rounds == 0:
                continue
            series_name = resolve_series_name_for_year(series, view_year)

            # Count rounds remaining on or after current_date for mid-season entry fee
            remaining_from_now = 0
            for rr in resolved_rounds:
                try:
                    rrd = dt.date(view_year, int(rr["month"]), int(rr["day"]))
                    if rrd >= cur_dt:
                        remaining_from_now += 1
                except ValueError:
                    pass

            for r_idx, rr in enumerate(resolved_rounds, start=1):
                try:
                    rd = dt.date(view_year, int(rr["month"]), int(rr["day"]))
                except ValueError:
                    continue
                if not (month_start <= rd <= month_end):
                    continue

                # Geographic clash check: +/- 2 days at a DIFFERENT circuit clashes; same circuit double-duty is allowed!
                clash_reason = None
                for busy_d, busy_tid, busy_tname, label in enrolled_by_date:
                    if _is_geographic_clash(
                        rd, int(rr["track_id"]), rr["track_name"], busy_d, busy_tid, busy_tname
                    ):
                        clash_reason = f"Geographic clash with {label}"
                        break

                wildcard_fee, midseason_fee = _series_entry_fees(
                    series, total_rounds, max(1, remaining_from_now)
                )
                events.append(
                    {
                        "id": f"ghost-{sid}-{view_year}-r{r_idx}",
                        "kind": "ghost_race",
                        "date": rd.isoformat(),
                        "title": f"{series_name}",
                        "subtitle": f"R{r_idx}/{total_rounds} · {rr['track_name']}",
                        "series_id": sid,
                        "series_name": series_name,
                        "region": series_region,
                        "license_tier": tier,
                        "round_number": r_idx,
                        "total_rounds": total_rounds,
                        "track_id": int(rr["track_id"]),
                        "track_name": rr["track_name"],
                        "required_car": req_car,
                        "wildcard_entry_fee": wildcard_fee,
                        "midseason_entry_fee": midseason_fee,
                        "remaining_rounds_from_date": remaining_from_now,
                        "is_past_date": rd < cur_dt,
                        "has_clash": clash_reason is not None,
                        "clash_reason": clash_reason,
                    }
                )

    # Curated Mid-Week Track Days & Private Test Days (when show_track_days=True)
    track_day_cars: dict[str, list[dict[str, Any]]] | None = None
    if show_track_days:
        from backend.track_days import (
            ARRIVE_AND_DRIVE_RENTAL_FEES,
            generate_monthly_track_days,
            is_track_day_car,
        )

        td_slots = generate_monthly_track_days(view_year, view_month, region=region_norm)
        for slot in td_slots:
            if slot["date"] in booked_test_dates:
                continue
            slot_dt = _parse_iso_date(slot["date"])
            slot["is_past_date"] = bool(slot_dt and slot_dt < cur_dt)
            events.append(slot)

        # Provide garage cars & owned-in-iRacing Arrive & Drive rental cars for the booking popover
        all_cars_td = _load_cars_index(conn)
        garage_td: list[dict[str, Any]] = []
        rental_td: list[dict[str, Any]] = []
        for c in sorted(all_cars_td, key=lambda x: (str(x.get("license_tier") or "D"), str(x.get("car_name") or ""))):
            cid_i = int(c["car_id"])
            ctier = str(c.get("license_tier") or "R").upper()
            item = {
                "car_id": cid_i,
                "car_name": str(c["car_name"]),
                "license_tier": ctier,
                "career_discipline": str(c.get("career_discipline") or "sports_car"),
                "is_track_day_car": is_track_day_car(cid_i),
                "rental_fee_usd": float(ARRIVE_AND_DRIVE_RENTAL_FEES.get(ctier, 2000.0)),
            }
            if cid_i in garage_by_car_id:
                garage_td.append(item)
            elif c.get("effective_owned") and not str(c.get("car_name") or "").startswith("[Legacy]"):
                rental_td.append(item)
        track_day_cars = {"garage": garage_td, "rentals": rental_td}

    events.sort(
        key=lambda e: (
            e["date"],
            0
            if e["kind"] in ("enrolled_race", "wildcard_race", "crown_jewel_race")
            else 1
            if e["kind"] in ("eval_test", "test_invite", "track_day", "private_test")
            else 2
            if e["kind"] == "offer_deadline"
            else 3
            if e["kind"] == "ghost_race"
            else 4,
            e.get("title") or e.get("track_name") or "",
        )
    )

    # Unread inbox count (pending offers + pending/launched test invites + pending sponsor offers)
    pending_offers_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM career_offers WHERE career_id = ? AND status = 'pending'",
        (career_id,),
    ).fetchone()["cnt"]
    pending_tests_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM career_test_invites WHERE career_id = ? AND status IN ('pending', 'launched')",
        (career_id,),
    ).fetchone()["cnt"]
    pending_sponsors_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM career_sponsors WHERE career_id = ? AND status = 'offer'",
        (career_id,),
    ).fetchone()["cnt"]

    return {
        "career_id": career_id,
        "year": view_year,
        "month": view_month,
        "current_year": cur_year,
        "current_date": cur_date_str,
        "balance": balance,
        "next_event": next_event,
        "unread_inbox_count": int(pending_offers_cnt + pending_tests_cnt + pending_sponsors_cnt),
        "track_day_cars": track_day_cars,
        "events": events,
    }


def advance_career_to_next_event(
    conn: sqlite3.Connection,
    career_id: int,
    skill_data: dict[str, dict[str, float]],
) -> dict[str, Any]:
    """Advance `current_date` to the next scheduled event (race, test invite, or offer deadline) and pause."""
    prev_date = ensure_career_current_date(conn, career_id)
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")

    cur_year = int(prof["current_year"])
    next_ev = _find_next_upcoming_event(conn, career_id, cur_year, prev_date)

    if not next_ev:
        return {
            "career_id": career_id,
            "previous_date": prev_date,
            "current_date": prev_date,
            "paused_for": None,
            "ready_to_advance_year": True,
            "message": f"No more scheduled events in {cur_year}. Complete any remaining seasons or advance to {cur_year + 1}.",
        }

    new_date = next_ev["date"]
    if new_date > prev_date:
        conn.execute(
            'UPDATE career_profiles SET "current_date" = ? WHERE id = ?',
            (new_date, career_id),
        )
        # Advance background world simulation proportionally to the date within the year
        try:
            d_obj = _parse_iso_date(new_date)
            if d_obj:
                # March (day 60) -> November (day 320) mapped to 0.05..0.95
                doy = d_obj.timetuple().tm_yday
                frac = max(0.05, min(0.95, (doy - 50) / 270.0))
                from backend.world_engine import simulate_world_rounds

                enrolled = conn.execute(
                    """
                    SELECT series_id FROM championships
                    WHERE career_id = ? AND COALESCE(career_season_year, season_year) = ?
                      AND series_id IS NOT NULL AND COALESCE(is_wildcard, 0) = 0
                    """,
                    (career_id, cur_year),
                ).fetchall()
                excl = {str(r["series_id"]) for r in enrolled if r["series_id"]}
                simulate_world_rounds(
                    conn, career_id, cur_year, target_fraction=frac, exclude_series_ids=excl
                )
        except Exception:
            pass

    return {
        "career_id": career_id,
        "previous_date": prev_date,
        "current_date": new_date,
        "paused_for": next_ev,
        "ready_to_advance_year": False,
        "message": f"Advanced to {new_date}: {next_ev['title']} ({next_ev['subtitle']})",
    }


def schedule_midweek_eval_test(
    conn: sqlite3.Connection,
    career_id: int,
    car_id: int,
    *,
    track_id: int | None = None,
    before_date: str | None = None,
    scheduled_date: str | None = None,
) -> dict[str, Any]:
    """Schedule a mid-week Evaluation Test for an owned garage car on the Career Calendar."""
    cur_date_str = ensure_career_current_date(conn, career_id)
    prof = conn.execute(
        "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    if not prof:
        raise KeyError(f"Career profile {career_id} not found")
    cur_year = int(prof["current_year"])
    cur_dt = _parse_iso_date(cur_date_str) or dt.date(cur_year, 3, 1)

    g_row = conn.execute(
        """
        SELECT g.*, c.car_name, c.car_path, c.career_discipline, c.license_tier
        FROM career_garage g
        JOIN cars c ON c.car_id = g.car_id
        WHERE g.career_id = ? AND g.car_id = ?
        """,
        (career_id, car_id),
    ).fetchone()
    if not g_row:
        raise ValueError("You must own this car in your Garage before scheduling an evaluation test.")

    # Check if an eval test is already scheduled for this car
    existing = conn.execute(
        """
        SELECT * FROM career_test_invites
        WHERE career_id = ? AND car_id = ? AND invite_kind = 'eval_test'
          AND status IN ('pending', 'launched')
        LIMIT 1
        """,
        (career_id, car_id),
    ).fetchone()
    if existing:
        return dict(existing)

    # Choose track
    trow = None
    if track_id:
        trow = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
    if not trow:
        trow = conn.execute(
            "SELECT * FROM tracks WHERE discipline = 'Road' ORDER BY COALESCE(owned_override, installed) DESC LIMIT 1"
        ).fetchone()
    if not trow:
        raise ValueError("No tracks available in database for test scheduling.")

    # Choose mid-week date
    if scheduled_date and _parse_iso_date(scheduled_date):
        chosen_iso = str(scheduled_date)[:10]
    else:
        busy: set[dt.date] = set()
        for row in conn.execute(
            """
            SELECT r.round_date FROM rounds r
            JOIN championships ch ON ch.id = r.championship_id
            WHERE ch.career_id = ? AND COALESCE(ch.career_season_year, ch.season_year) = ?
            """,
            (career_id, cur_year),
        ).fetchall():
            d = _parse_iso_date(row["round_date"])
            if d:
                busy.add(d)
        for row in conn.execute(
            "SELECT scheduled_date FROM career_test_invites WHERE career_id = ? AND status IN ('pending', 'launched')",
            (career_id,),
        ).fetchall():
            d = _parse_iso_date(row["scheduled_date"])
            if d:
                busy.add(d)
        before_dt = _parse_iso_date(before_date)
        chosen_iso = _next_open_wednesday(cur_dt, busy, before_date=before_dt).isoformat()

    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO career_test_invites (
            career_id, season_year, team_name, discipline, target_tier,
            car_id, car_name, car_path, track_id, track_name, skill_data_track_key,
            target_rating, is_cross_discipline, invite_kind, scheduled_date,
            status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 50.0, 0, 'eval_test', ?, 'pending', ?, ?)
        """,
        (
            career_id,
            cur_year,
            f"{g_row['car_name']} Eval Test",
            g_row["career_discipline"],
            g_row["license_tier"],
            int(car_id),
            g_row["car_name"],
            g_row["car_path"],
            int(trow["track_id"]),
            trow["display_name"],
            trow["skill_data_track_key"],
            chosen_iso,
            now,
            now,
        ),
    )
    return dict(
        conn.execute("SELECT * FROM career_test_invites WHERE id = ?", (cur.lastrowid,)).fetchone()
    )


def enter_wildcard_race(
    career_id: int,
    series_id: str,
    round_number: int,
    *,
    car_id: int | None = None,
) -> dict[str, Any]:
    """Enter a single round of a non-enrolled series as a One-Off Wildcard (requires owned + evaluated car + entry fee)."""
    from backend.db import db_session
    from backend.routers.championships import (
        ChampionshipCreateInput,
        RoundCreateInput,
        create_championship,
    )

    with db_session() as conn:
        ensure_career_current_date(conn, career_id)
        prof = conn.execute(
            "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
        ).fetchone()
        if not prof:
            raise KeyError(f"Career profile {career_id} not found")
        cur_year = int(prof["current_year"])

        series = next((s for s in MASTER_SERIES if s["series_id"] == series_id), None)
        if not series:
            raise ValueError(f"Unknown series_id: {series_id}")

        resolved_rounds, _ = resolve_series_rounds_for_year(series, cur_year)
        if round_number < 1 or round_number > len(resolved_rounds):
            raise ValueError(f"Round {round_number} is out of range for {series_id} in {cur_year}")
        target_rr = resolved_rounds[round_number - 1]
        rd = dt.date(cur_year, int(target_rr["month"]), int(target_rr["day"]))
        rd_iso = rd.isoformat()

        # Geographic clash check: +/- 2 days at a DIFFERENT circuit is blocked; same circuit double-duty is allowed!
        existing_rounds = conn.execute(
            """
            SELECT r.round_date, r.track_id, r.track_name, ch.name AS championship_name
            FROM rounds r
            JOIN championships ch ON ch.id = r.championship_id
            WHERE ch.career_id = ? AND COALESCE(ch.career_season_year, ch.season_year) = ?
            """,
            (career_id, cur_year),
        ).fetchall()
        for er in existing_rounds:
            ed = _parse_iso_date(er["round_date"])
            if ed and _is_geographic_clash(
                rd,
                int(target_rr["track_id"]),
                target_rr["track_name"],
                ed,
                int(er["track_id"]),
                er["track_name"],
            ):
                raise ValueError(
                    f"Geographic clash: you are already racing at {er['track_name']} ({er['championship_name']}) on {er['round_date']}."
                )

        # Resolve & validate owned + evaluated car
        garage_rows = conn.execute(
            "SELECT * FROM career_garage WHERE career_id = ?", (career_id,)
        ).fetchall()
        garage_by_car_id = {int(g["car_id"]): dict(g) for g in garage_rows}
        all_cars = _load_cars_index(conn)

        chosen_car_id = car_id
        if not chosen_car_id:
            matched = _match_series_car(series, all_cars, garage_by_car_id, float(prof["money_balance"] or 0.0))
            chosen_car_id = matched["car_id"] if matched else None
        if not chosen_car_id or int(chosen_car_id) not in garage_by_car_id:
            raise ValueError("You must buy and own an eligible car for this series in your Garage first.")
        if not garage_by_car_id[int(chosen_car_id)]["is_evaluated"]:
            raise ValueError(
                "This car must pass its 50% Evaluation Test in a scheduled test session before entering a wildcard race."
            )

        car_row = conn.execute("SELECT * FROM cars WHERE car_id = ?", (int(chosen_car_id),)).fetchone()
        if not car_row:
            raise ValueError(f"Car {chosen_car_id} not found")
        car_disc = car_row["discipline"] or "Road"

    wildcard_fee, _ = _series_entry_fees(series, len(resolved_rounds), 1)
    series_name = resolve_series_name_for_year(series, cur_year)
    champ_name = f"Wildcard: {series_name} — {target_rr['track_name'].split('—')[0].strip()}"

    body = ChampionshipCreateInput(
        name=champ_name,
        discipline=car_disc,
        car_id=int(chosen_car_id),
        points_system_key=series.get("points_system_key") or "modern_f1",
        fastest_lap_bonus=bool(series.get("fastest_lap_bonus")),
        pole_bonus=bool(series.get("pole_bonus")),
        default_practice_min=int(series.get("practice_min") or 45),
        default_quali_min=int(series.get("quali_min") or 15),
        default_quali_laps=int(series.get("quali_laps") or 3),
        default_race_type=str(series.get("race_type") or "distance"),
        default_race_value=float(series.get("race_value") or 60.0),
        default_tod=str(series.get("tod") or "Afternoon — 14:00"),
        season_year=cur_year,
        career_id=career_id,
        is_contract=False,
        entry_fee=wildcard_fee,
        series_id=series_id,
        champion_prize_usd=0.0,
        rounds=[
            RoundCreateInput(
                track_id=int(target_rr["track_id"]),
                month=int(rd.month),
                day=int(rd.day),
                tod=str(series.get("tod") or "Afternoon — 14:00"),
                practice_min=int(series.get("practice_min") or 45),
                quali_min=int(series.get("quali_min") or 15),
                quali_laps=int(series.get("quali_laps") or 3),
                race_type=str(series.get("race_type") or "distance"),
                race_value=float(series.get("race_value") or 60.0),
            )
        ],
        fetch_online_weather=True,
    )
    created = create_championship(body)
    champ_id = int(created["championship_id"])

    with db_session() as conn:
        conn.execute("UPDATE championships SET is_wildcard = 1 WHERE id = ?", (champ_id,))
        conn.execute("UPDATE rounds SET is_wildcard = 1 WHERE championship_id = ?", (champ_id,))
        first_r = conn.execute(
            "SELECT id FROM rounds WHERE championship_id = ? ORDER BY round_number ASC LIMIT 1",
            (champ_id,),
        ).fetchone()
    return {
        "championship_id": champ_id,
        "round_id": int(first_r["id"]) if first_r else None,
        "series_name": series_name,
        "track_name": target_rr["track_name"],
        "round_date": rd_iso,
        "entry_fee": wildcard_fee,
    }


def join_series_midseason(
    career_id: int,
    series_id: str,
    *,
    car_id: int | None = None,
) -> dict[str, Any]:
    """Join an already-running series mid-season (requires owned + evaluated car + pro-rated entry fee)."""
    from backend.db import db_session
    from backend.routers.championships import (
        ChampionshipCreateInput,
        RoundCreateInput,
        create_championship,
    )

    with db_session() as conn:
        cur_date_str = ensure_career_current_date(conn, career_id)
        prof = conn.execute(
            "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
        ).fetchone()
        if not prof:
            raise KeyError(f"Career profile {career_id} not found")
        cur_year = int(prof["current_year"])
        cur_dt = _parse_iso_date(cur_date_str) or dt.date(cur_year, 3, 1)

        series = next((s for s in MASTER_SERIES if s["series_id"] == series_id), None)
        if not series:
            raise ValueError(f"Unknown series_id: {series_id}")

        already = conn.execute(
            """
            SELECT id FROM championships
            WHERE career_id = ? AND series_id = ?
              AND COALESCE(career_season_year, season_year) = ?
              AND COALESCE(is_wildcard, 0) = 0
            """,
            (career_id, series_id, cur_year),
        ).fetchone()
        if already:
            raise ValueError("You are already enrolled in this series for the current season.")

        garage_rows = conn.execute(
            "SELECT * FROM career_garage WHERE career_id = ?", (career_id,)
        ).fetchall()
        garage_by_car_id = {int(g["car_id"]): dict(g) for g in garage_rows}
        all_cars = _load_cars_index(conn)

        chosen_car_id = car_id
        if not chosen_car_id:
            matched = _match_series_car(series, all_cars, garage_by_car_id, float(prof["money_balance"] or 0.0))
            chosen_car_id = matched["car_id"] if matched else None
        if not chosen_car_id:
            raise ValueError("No eligible car found for this series.")

        validate_can_start_career_championship(conn, career_id, int(chosen_car_id), is_contract=False)

        car_row = conn.execute("SELECT * FROM cars WHERE car_id = ?", (int(chosen_car_id),)).fetchone()
        if not car_row:
            raise ValueError(f"Car {chosen_car_id} not found")
        car_disc = car_row["discipline"] or "Road"

    resolved_rounds, _ = resolve_series_rounds_for_year(series, cur_year)
    if not resolved_rounds:
        raise ValueError(f"No rounds defined for {series_id} in {cur_year}")

    round_inputs: list[RoundCreateInput] = []
    past_indices: list[int] = []
    first_upcoming_idx: int | None = None
    for idx, rr in enumerate(resolved_rounds, start=1):
        rd = dt.date(cur_year, int(rr["month"]), int(rr["day"]))
        if rd < cur_dt:
            past_indices.append(idx)
        elif first_upcoming_idx is None:
            first_upcoming_idx = idx
        round_inputs.append(
            RoundCreateInput(
                track_id=int(rr["track_id"]),
                month=int(rd.month),
                day=int(rd.day),
                tod=str(series.get("tod") or "Afternoon — 14:00"),
                practice_min=int(series.get("practice_min") or 45),
                quali_min=int(series.get("quali_min") or 15),
                quali_laps=int(series.get("quali_laps") or 3),
                race_type=str(series.get("race_type") or "distance"),
                race_value=float(series.get("race_value") or 60.0),
            )
        )

    remaining_count = len(resolved_rounds) - len(past_indices)
    if remaining_count <= 0:
        raise ValueError(f"All {len(resolved_rounds)} rounds of this series have already taken place in {cur_year}.")

    _, midseason_fee = _series_entry_fees(series, len(resolved_rounds), remaining_count)
    series_name = resolve_series_name_for_year(series, cur_year)

    body = ChampionshipCreateInput(
        name=f"{series_name} {cur_year}",
        discipline=car_disc,
        car_id=int(chosen_car_id),
        points_system_key=series.get("points_system_key") or "modern_f1",
        fastest_lap_bonus=bool(series.get("fastest_lap_bonus")),
        pole_bonus=bool(series.get("pole_bonus")),
        default_practice_min=int(series.get("practice_min") or 45),
        default_quali_min=int(series.get("quali_min") or 15),
        default_quali_laps=int(series.get("quali_laps") or 3),
        default_race_type=str(series.get("race_type") or "distance"),
        default_race_value=float(series.get("race_value") or 60.0),
        default_tod=str(series.get("tod") or "Afternoon — 14:00"),
        season_year=cur_year,
        career_id=career_id,
        is_contract=False,
        entry_fee=midseason_fee,
        series_id=series_id,
        champion_prize_usd=float(series.get("champion_prize_usd") or 0.0),
        rounds=round_inputs,
        fetch_online_weather=True,
    )
    created = create_championship(body)
    champ_id = int(created["championship_id"])

    with db_session() as conn:
        now = utc_now_iso()
        if past_indices:
            placeholders = ",".join("?" for _ in past_indices)
            conn.execute(
                f"""
                UPDATE rounds
                SET status = 'completed',
                    completed_at = ?,
                    race_report_headline = 'Prior Round — Joined Series Mid-Season',
                    race_report_body = 'This round took place before you entered the championship.'
                WHERE championship_id = ? AND round_number IN ({placeholders})
                """,
                [now, champ_id, *past_indices],
            )
            conn.execute(
                "UPDATE championships SET joined_midseason_round = ? WHERE id = ?",
                (first_upcoming_idx or 1, champ_id),
            )

        first_r = conn.execute(
            """
            SELECT id FROM rounds
            WHERE championship_id = ? AND status != 'completed'
            ORDER BY round_number ASC LIMIT 1
            """,
            (champ_id,),
        ).fetchone()
    return {
        "championship_id": champ_id,
        "first_round_id": int(first_r["id"]) if first_r else None,
        "joined_midseason_round": first_upcoming_idx or 1,
        "rounds_already_run": len(past_indices),
        "rounds_remaining": remaining_count,
        "entry_fee": midseason_fee,
        "series_name": series_name,
    }
