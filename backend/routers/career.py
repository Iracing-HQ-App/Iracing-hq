"""Career Mode V1 REST API: multi-profile management, garage/dealership, contract offers, and year progression."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.career_engine import (
    CAREER_TO_SIM_DISCIPLINE,
    DISCIPLINE_LABELS,
    MAX_ACTIVE_SPONSORS,
    MAX_CONCURRENT_CHAMPIONSHIPS_PER_YEAR,
    RESALE_VALUE_RATIO,
    advance_career_year,
    compute_career_stats_and_trophies,
    compute_driver_ai_pace_avg,
    compute_scouting_status,
    count_year_championships,
    create_career_profile,
    effective_car_buy_price,
    get_car_skill_rating,
    purchase_career_car,
    refresh_contract_offers,
    refresh_sponsor_offers,
    sell_career_car,
    sign_career_sponsor,
    validate_can_start_career_championship,
)
from backend.db import db_session, get_settings, utc_now_iso
from backend.master_data import (
    CALENDAR_TEMPLATES,
    MASTER_SERIES,
    resolve_series_rounds_for_year,
)
from backend.routers.championships import (
    ChampionshipCreateInput,
    RoundCreateInput,
    compute_standings,
    create_championship,
)
from backend.skilldata import read_skilldata_file

router = APIRouter(prefix="/api/career", tags=["career"])


class CreateCareerRequest(BaseModel):
    driver_name: str
    discipline: str = "sports_car"
    starter_car_id: int
    start_year: int | None = None
    driver_world_mode: str = "real"  # "real" | "fictional"


class BuyCarRequest(BaseModel):
    car_id: int


class AcceptOfferRequest(BaseModel):
    roster_vault_id: int | None = None
    roster_source_folder: str | None = None
    points_system_key: str = "modern_f1"


def _load_skilldata(conn) -> dict[str, dict[str, float]]:
    cfg = get_settings(conn)
    skill_path = Path(cfg["iracing_docs_dir"]) / "skilldata.ini"
    return read_skilldata_file(skill_path)


def _enrich_championship_summary(conn, row) -> dict[str, Any]:
    c = dict(row)
    rounds = conn.execute(
        "SELECT id, round_number, track_name, status, round_date FROM rounds "
        "WHERE championship_id = ? ORDER BY round_number ASC",
        (c["id"],),
    ).fetchall()
    completed = [r for r in rounds if r["status"] == "completed"]
    upcoming = [r for r in rounds if r["status"] != "completed"]
    next_r = upcoming[0] if upcoming else None

    st = compute_standings(conn, c["id"])
    player_row = next((s for s in st["standings"] if s["is_player"]), None)
    if player_row:
        user_pos = f"P{player_row['position']}"
        pts_gap = (
            "Leader"
            if player_row["position"] == 1
            else f"{player_row['gap']} pts off P1"
        )
        player_points = float(player_row.get("points") or 0)
        player_wins = int(player_row.get("wins") or 0)
        player_podiums = int(player_row.get("podiums") or 0)
    else:
        user_pos = "—"
        pts_gap = "Season not started"
        player_points = 0.0
        player_wins = 0
        player_podiums = 0

    c["total_rounds"] = len(rounds)
    c["completed_rounds"] = len(completed)
    c["next_round_id"] = next_r["id"] if next_r else None
    c["next_round_number"] = next_r["round_number"] if next_r else None
    c["next_round_track"] = next_r["track_name"] if next_r else None
    c["next_round_date"] = str(next_r["round_date"])[:10] if (next_r and next_r["round_date"]) else None
    c["user_position"] = user_pos
    c["points_gap"] = pts_gap
    c["player_points"] = player_points
    c["player_wins"] = player_wins
    c["player_podiums"] = player_podiums
    c["is_wildcard"] = bool(c.get("is_wildcard"))
    c["is_crown_jewel"] = bool(c.get("is_crown_jewel"))
    return c


@router.get("/profiles")
def list_career_profiles() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM career_profiles ORDER BY id DESC"
        ).fetchall()
        out = []
        for r in rows:
            p = dict(r)
            total_yr, active_yr = count_year_championships(conn, p["id"], int(p["current_year"]))
            garage_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM career_garage WHERE career_id = ?",
                (p["id"],),
            ).fetchone()["cnt"]
            pending_offers = conn.execute(
                "SELECT COUNT(*) AS cnt FROM career_offers WHERE career_id = ? AND status = 'pending'",
                (p["id"],),
            ).fetchone()["cnt"]
            p["discipline_label"] = DISCIPLINE_LABELS.get(p["discipline"], p["discipline"])
            p["year_championships"] = total_yr
            p["active_championships"] = active_yr
            p["garage_count"] = garage_cnt
            p["pending_offers"] = pending_offers
            out.append(p)
        return {"profiles": out}


@router.post("/profiles")
def api_create_career_profile(body: CreateCareerRequest) -> dict[str, Any]:
    with db_session() as conn:
        try:
            prof = create_career_profile(
                conn,
                driver_name=body.driver_name,
                discipline=body.discipline,
                starter_car_id=body.starter_car_id,
                start_year=body.start_year,
                driver_world_mode=body.driver_world_mode,
            )
            return {"profile": prof}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/profiles/{career_id}")
def delete_career_profile(career_id: int) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, driver_name FROM career_profiles WHERE id = ?", (career_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Career profile {career_id} not found")
        conn.execute("DELETE FROM championships WHERE career_id = ?", (career_id,))
        conn.execute("DELETE FROM career_profiles WHERE id = ?", (career_id,))
        return {"deleted": True, "career_id": career_id, "driver_name": row["driver_name"]}


@router.get("/dealership")
def get_dealership_cars(
    career_discipline: str | None = Query(default=None),
    license_tier: str | None = Query(default=None),
    ownership: str = Query(default="owned"),
    starter_only: bool = Query(default=False),
    hide_legacy: bool = Query(default=True),
) -> dict[str, Any]:
    with db_session() as conn:
        clauses = ["hidden = 0"]
        params: list[Any] = []
        if career_discipline and career_discipline != "all":
            clauses.append("career_discipline = ?")
            params.append(career_discipline)
        if starter_only:
            clauses.append("license_tier IN ('R', 'D')")
        elif license_tier and license_tier != "all":
            clauses.append("license_tier = ?")
            params.append(license_tier)
        if ownership == "owned":
            clauses.append("COALESCE(owned_override, installed) = 1")
        if hide_legacy:
            clauses.append("car_name NOT LIKE '[Legacy]%'")

        where = " AND ".join(clauses)
        rows = conn.execute(
            f"""
            SELECT *, COALESCE(owned_override, installed) AS effective_owned
            FROM cars
            WHERE {where}
            ORDER BY
                CASE license_tier
                    WHEN 'R' THEN 0 WHEN 'D' THEN 1 WHEN 'C' THEN 2 WHEN 'B' THEN 3 ELSE 4
                END,
                car_name ASC
            """,
            params,
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["effective_buy_price"] = effective_car_buy_price(d)
            for jf, key in (
                ("real_world_series_json", "real_world_series"),
                ("same_class_competitors_json", "same_class_competitors"),
                ("multiclass_companions_json", "multiclass_companions"),
            ):
                try:
                    d[key] = json.loads(d[jf]) if d.get(jf) else []
                except Exception:
                    d[key] = []
            out.append(d)
        return {"cars": out}


@router.get("/profiles/{career_id}")
def get_career_hub(career_id: int) -> dict[str, Any]:
    with db_session() as conn:
        prof_row = conn.execute(
            "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
        ).fetchone()
        if not prof_row:
            raise HTTPException(status_code=404, detail=f"Career profile {career_id} not found")

        prof = dict(prof_row)
        from backend.career_calendar import ensure_career_current_date

        prof["current_date"] = ensure_career_current_date(conn, career_id)
        prof["discipline_label"] = DISCIPLINE_LABELS.get(prof["discipline"], prof["discipline"])
        cur_year = int(prof["current_year"])
        skill_data = _load_skilldata(conn)

        # Refresh contract, sponsor, and test drive invitations if eligible
        from backend.career_immersion import (
            build_career_annual_calendar,
            build_career_biography_and_rivals,
            build_year_paddock_feed,
            refresh_historic_invitations,
            refresh_test_invites,
        )

        refresh_contract_offers(conn, career_id, skill_data)
        refresh_sponsor_offers(conn, career_id, skill_data)
        refresh_test_invites(conn, career_id, skill_data)
        refresh_historic_invitations(conn, career_id)
        from backend.crown_jewels import CROWN_JEWEL_BY_KEY, refresh_crown_jewel_invites

        refresh_crown_jewel_invites(conn, career_id, skill_data)

        # Garage with car metadata + live skilldata rating + resale value
        g_rows = conn.execute(
            """
            SELECT g.*, c.car_name, c.car_path, c.discipline, c.car_type,
                   c.career_discipline, c.license_tier, c.career_price,
                   c.real_price_usd, c.price_basis, c.is_rain_enabled
            FROM career_garage g
            JOIN cars c ON c.car_id = g.car_id
            WHERE g.career_id = ?
            ORDER BY g.id DESC
            """,
            (career_id,),
        ).fetchall()
        garage = []
        for g in g_rows:
            item = dict(g)
            item["live_skill_rating"] = get_car_skill_rating(
                skill_data, g["car_path"], g["career_discipline"]
            )
            base_val = float(g["real_price_usd"] or g["career_price"] or 20000.0)
            item["resale_value"] = (
                None if g["acquisition_type"] == "contract" else round(base_val * RESALE_VALUE_RATIO, 2)
            )
            garage.append(item)

        # Championships grouped by current year vs past years
        ch_rows = conn.execute(
            """
            SELECT * FROM championships
            WHERE career_id = ?
            ORDER BY COALESCE(career_season_year, season_year) DESC, id DESC
            """,
            (career_id,),
        ).fetchall()
        current_year_champs = []
        history_map: dict[int, list[dict[str, Any]]] = {}
        for row in ch_rows:
            enriched = _enrich_championship_summary(conn, row)
            yr = int(enriched.get("career_season_year") or enriched.get("season_year") or cur_year)
            if yr == cur_year:
                current_year_champs.append(enriched)
            else:
                history_map.setdefault(yr, []).append(enriched)

        history_by_year = [
            {"year": yr, "championships": items}
            for yr, items in sorted(history_map.items(), reverse=True)
        ]

        total_yr, active_yr = count_year_championships(conn, career_id, cur_year)
        can_advance_year = total_yr >= 1 and active_yr == 0

        # Offers
        offer_rows = conn.execute(
            """
            SELECT o.*, c.car_name, c.car_path, c.car_type, c.license_tier
            FROM career_offers o
            JOIN cars c ON c.car_id = o.car_id
            WHERE o.career_id = ?
            ORDER BY
                CASE o.status WHEN 'pending' THEN 0 WHEN 'accepted' THEN 1 ELSE 2 END,
                o.id DESC
            """,
            (career_id,),
        ).fetchall()
        tpl_names = {t["key"]: t["name"] for t in CALENDAR_TEMPLATES}
        series_by_id = {s["series_id"]: s for s in MASTER_SERIES}
        from backend.series_eras import resolve_series_name_for_year

        offers = []
        for o in offer_rows:
            od = dict(o)
            od["template_name"] = tpl_names.get(o["template_key"], o["template_key"])
            if od.get("series_id") and od["series_id"] in series_by_id:
                ms = series_by_id[od["series_id"]]
                od["series_name"] = resolve_series_name_for_year(ms, cur_year)
                od["total_rounds"] = len(ms.get("rounds") or [])
                od["round_preview"] = ", ".join(
                    r["track_name"].split("—")[0].strip() for r in (ms.get("rounds") or [])[:5]
                )
            if od.get("offer_type") == "crown_jewel":
                cj = CROWN_JEWEL_BY_KEY.get(str(od.get("crown_jewel_key") or od.get("template_key") or ""))
                if cj:
                    od["crown_jewel_name"] = cj["name"]
                    od["crown_jewel_short_name"] = cj["short_name"]
                    trow = conn.execute("SELECT display_name FROM tracks WHERE track_id = ?", (int(cj["track_id"]),)).fetchone()
                    od["venue_name"] = trow["display_name"] if trow else cj["name"]
            offers.append(od)

        # Ledger
        tx_rows = conn.execute(
            """
            SELECT * FROM career_transactions
            WHERE career_id = ?
            ORDER BY id DESC LIMIT 100
            """,
            (career_id,),
        ).fetchall()

        # Sponsors
        sp_rows = conn.execute(
            """
            SELECT * FROM career_sponsors
            WHERE career_id = ?
            ORDER BY
                CASE status WHEN 'active' THEN 0 WHEN 'offer' THEN 1 ELSE 2 END,
                id DESC
            """,
            (career_id,),
        ).fetchall()
        sponsors = [dict(s) for s in sp_rows]
        driver_ai_pace_avg = compute_driver_ai_pace_avg(conn, career_id, skill_data)

        scouting = compute_scouting_status(conn, career_id, skill_data)
        stats = compute_career_stats_and_trophies(conn, career_id)
        test_invites = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM career_test_invites
                WHERE career_id = ?
                ORDER BY CASE status WHEN 'launched' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, id DESC
                """,
                (career_id,),
            ).fetchall()
        ]
        annual_calendar = build_career_annual_calendar(conn, career_id, cur_year)
        year_paddock_feed = build_year_paddock_feed(conn, career_id, cur_year)
        bio_rivals = build_career_biography_and_rivals(conn, career_id)

        # Chronological Upcoming Race Entries & Test Invites for the Overview Hub
        cur_date_str = str(prof["current_date"] or f"{cur_year}-03-01")[:10]
        upcoming_events: list[dict[str, Any]] = []
        up_round_rows = conn.execute(
            """
            SELECT r.id AS round_id, r.round_number, r.round_date, r.track_id, r.track_name,
                   r.status, r.weather_json,
                   ch.id AS championship_id, ch.name AS championship_name, ch.car_id, ch.car_name,
                   ch.career_tier, ch.series_id,
                   COALESCE(ch.is_wildcard, 0) AS is_wildcard,
                   COALESCE(ch.is_crown_jewel, 0) AS is_crown_jewel
            FROM rounds r
            JOIN championships ch ON ch.id = r.championship_id
            WHERE ch.career_id = ?
              AND COALESCE(ch.career_season_year, ch.season_year) = ?
              AND r.status != 'completed'
              AND r.round_date IS NOT NULL
            ORDER BY r.round_date ASC, r.round_number ASC, ch.id ASC
            """,
            (career_id, cur_year),
        ).fetchall()
        for r in up_round_rows:
            rd_str = str(r["round_date"])[:10]
            weather_preview = None
            if r["weather_json"]:
                try:
                    wj = json.loads(r["weather_json"])
                    cond = wj.get("condition") or wj.get("summary") or wj.get("sky_label")
                    temp = wj.get("temp_c") or wj.get("air_temp_c")
                    rain = wj.get("rain_chance_pct")
                    parts = []
                    if cond:
                        parts.append(str(cond))
                    if temp is not None:
                        parts.append(f"{round(float(temp))}°C")
                    if rain is not None and float(rain) > 0:
                        parts.append(f"{round(float(rain))}% rain")
                    if parts:
                        weather_preview = " · ".join(parts)
                except Exception:
                    weather_preview = None
            is_cj = bool(r["is_crown_jewel"])
            is_wc = bool(r["is_wildcard"])
            upcoming_events.append(
                {
                    "id": f"round-{r['round_id']}",
                    "kind": "crown_jewel_race" if is_cj else ("wildcard_race" if is_wc else "enrolled_race"),
                    "date": rd_str,
                    "title": r["championship_name"] if (is_cj or is_wc) else f"R{r['round_number']} · {r['championship_name']}",
                    "series_name": r["championship_name"],
                    "round_number": int(r["round_number"]),
                    "track_id": int(r["track_id"]),
                    "track_name": r["track_name"],
                    "car_id": int(r["car_id"]),
                    "car_name": r["car_name"],
                    "championship_id": int(r["championship_id"]),
                    "round_id": int(r["round_id"]),
                    "license_tier": r["career_tier"] or prof["career_tier"],
                    "weather_preview": weather_preview,
                    "is_ready": rd_str <= cur_date_str,
                    "is_wildcard": is_wc,
                    "is_crown_jewel": is_cj,
                }
            )

        for t in test_invites:
            if t.get("status") not in ("pending", "launched") or not t.get("scheduled_date"):
                continue
            td_str = str(t["scheduled_date"])[:10]
            inv_kind = str(t.get("invite_kind") or "factory_test")
            is_rental = bool(t.get("is_rental"))
            if inv_kind == "eval_test":
                ev_kind = "eval_test"
                ev_title = f"Eval Test · {t['car_name']}"
            elif inv_kind == "track_day":
                ev_kind = "track_day"
                ev_title = f"{'Arrive & Drive ' if is_rental else ''}Track Day · {t['car_name']}"
            elif inv_kind == "private_test":
                ev_kind = "private_test"
                ev_title = f"{'Arrive & Drive ' if is_rental else ''}Private Test Day · {t['car_name']}"
            else:
                ev_kind = "test_invite"
                ev_title = f"Test Invite · {t['team_name']}"
            upcoming_events.append(
                {
                    "id": f"test-{t['id']}",
                    "kind": ev_kind,
                    "invite_kind": inv_kind,
                    "date": td_str,
                    "title": ev_title,
                    "series_name": t["team_name"],
                    "track_id": int(t["track_id"]),
                    "track_name": t["track_name"],
                    "car_id": int(t["car_id"]),
                    "car_name": t["car_name"],
                    "invite_id": int(t["id"]),
                    "license_tier": t["target_tier"],
                    "target_rating": t.get("target_rating"),
                    "is_rental": is_rental,
                    "session_tod": t.get("session_tod"),
                    "weather_preview": None,
                    "is_ready": td_str <= cur_date_str,
                    "is_wildcard": False,
                    "is_crown_jewel": False,
                }
            )

        upcoming_events.sort(
            key=lambda e: (
                e["date"],
                0 if e["kind"] in ("enrolled_race", "wildcard_race", "crown_jewel_race") else 1,
                e["title"],
            )
        )
        next_event = upcoming_events[0] if upcoming_events else None

        # Garage AI Pace & Personal Track Records / Recent Results per garage car
        tracks_by_key = {
            str(tr["skill_data_track_key"]).strip().lower(): str(tr["display_name"])
            for tr in conn.execute(
                "SELECT skill_data_track_key, display_name FROM tracks WHERE skill_data_track_key IS NOT NULL"
            ).fetchall()
            if tr["skill_data_track_key"]
        }
        garage_car_ids = [int(g["car_id"]) for g in garage]
        garage_records: dict[str, dict[str, Any]] = {}
        if garage_car_ids:
            placeholders = ",".join("?" for _ in garage_car_ids)
            rec_rows = conn.execute(
                f"""
                SELECT c.car_id, r.track_id, r.track_name,
                       MIN(sr.best_lap_ms) AS best_lap_ms,
                       c.season_year, c.name AS championship_name
                FROM session_results sr
                JOIN rounds r ON r.id = sr.round_id
                JOIN championships c ON c.id = sr.championship_id
                WHERE sr.is_player = 1
                  AND sr.best_lap_ms IS NOT NULL
                  AND sr.best_lap_ms > 0
                  AND c.car_id IN ({placeholders})
                GROUP BY c.car_id, r.track_id
                ORDER BY r.track_name ASC
                """,
                garage_car_ids,
            ).fetchall()
            recent_rows = conn.execute(
                f"""
                SELECT c.car_id, r.round_date, r.track_name, c.name AS championship_name,
                       sr.position, sr.best_lap_ms, sr.incidents
                FROM session_results sr
                JOIN sessions s ON s.id = sr.session_id
                JOIN rounds r ON r.id = sr.round_id
                JOIN championships c ON c.id = sr.championship_id
                WHERE sr.is_player = 1
                  AND s.session_type = 6
                  AND c.car_id IN ({placeholders})
                ORDER BY COALESCE(r.round_date, '') DESC, r.id DESC
                """,
                garage_car_ids,
            ).fetchall()

            recs_by_car: dict[int, list[dict[str, Any]]] = {}
            for rr in rec_rows:
                recs_by_car.setdefault(int(rr["car_id"]), []).append(
                    {
                        "track_id": int(rr["track_id"]),
                        "track_name": rr["track_name"],
                        "best_lap_ms": int(rr["best_lap_ms"]),
                        "season_year": rr["season_year"],
                        "championship_name": rr["championship_name"],
                    }
                )
            recent_by_car: dict[int, list[dict[str, Any]]] = {}
            for rx in recent_rows:
                lst = recent_by_car.setdefault(int(rx["car_id"]), [])
                if len(lst) < 8:
                    lst.append(
                        {
                            "round_date": str(rx["round_date"] or "")[:10],
                            "track_name": rx["track_name"],
                            "championship_name": rx["championship_name"],
                            "position": int(rx["position"]) if rx["position"] is not None else None,
                            "best_lap_ms": int(rx["best_lap_ms"]) if rx["best_lap_ms"] else None,
                            "incidents": int(rx["incidents"] or 0),
                        }
                    )

            for g in garage:
                cid_i = int(g["car_id"])
                cp = str(g.get("car_path") or "").strip().lower()
                sec = skill_data.get(cp, {})
                track_ratings = [
                    {
                        "track_key": k,
                        "track_name": tracks_by_key.get(k, k),
                        "rating": round(float(val), 1),
                    }
                    for k, val in sorted(sec.items())
                    if not k.startswith("_")
                ]
                garage_records[str(cid_i)] = {
                    "car_id": cid_i,
                    "car_name": g["car_name"],
                    "global_rating": g.get("live_rating"),
                    "track_ratings": track_ratings,
                    "track_records": recs_by_car.get(cid_i, []),
                    "recent_results": recent_by_car.get(cid_i, []),
                }

        return {
            "profile": prof,
            "current_year": cur_year,
            "max_championships_per_year": MAX_CONCURRENT_CHAMPIONSHIPS_PER_YEAR,
            "max_active_sponsors": MAX_ACTIVE_SPONSORS,
            "year_championships_count": total_yr,
            "can_start_more_this_year": True,
            "can_advance_year": can_advance_year,
            "current_year_championships": current_year_champs,
            "history_by_year": history_by_year,
            "garage": garage,
            "garage_records": garage_records,
            "upcoming_events": upcoming_events,
            "next_event": next_event,
            "scouting": scouting,
            "stats": stats,
            "offers": offers,
            "test_invites": test_invites,
            "annual_calendar": annual_calendar,
            "year_paddock_feed": year_paddock_feed,
            "top_rivals": bio_rivals["top_rivals"],
            "career_biography": bio_rivals["career_biography"],
            "sponsors": sponsors,
            "driver_ai_pace_avg": driver_ai_pace_avg,
            "transactions": [dict(t) for t in tx_rows],
        }


@router.post("/profiles/{career_id}/buy-car")
def api_buy_car(career_id: int, body: BuyCarRequest) -> dict[str, Any]:
    with db_session() as conn:
        try:
            return purchase_career_car(conn, career_id, body.car_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/sell-car")
def api_sell_car(career_id: int, body: BuyCarRequest) -> dict[str, Any]:
    with db_session() as conn:
        try:
            return sell_career_car(conn, career_id, body.car_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/sponsors/{sponsor_id}/sign")
def api_sign_sponsor(career_id: int, sponsor_id: int) -> dict[str, Any]:
    with db_session() as conn:
        try:
            return sign_career_sponsor(conn, career_id, sponsor_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/sponsors/{sponsor_id}/decline")
def api_decline_sponsor(career_id: int, sponsor_id: int) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT id FROM career_sponsors WHERE id = ? AND career_id = ?",
            (sponsor_id, career_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Sponsor offer not found")
        conn.execute(
            "UPDATE career_sponsors SET status = 'declined' WHERE id = ?",
            (sponsor_id,),
        )
        return {"declined": True, "sponsor_id": sponsor_id}


@router.post("/profiles/{career_id}/offers/{offer_id}/decline")
def decline_offer(career_id: int, offer_id: int) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, status FROM career_offers WHERE id = ? AND career_id = ?",
            (offer_id, career_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Contract offer not found")
        conn.execute(
            "UPDATE career_offers SET status = 'declined' WHERE id = ?",
            (offer_id,),
        )
        return {"declined": True, "offer_id": offer_id}


@router.post("/profiles/{career_id}/offers/{offer_id}/accept")
def accept_offer(career_id: int, offer_id: int, body: AcceptOfferRequest) -> dict[str, Any]:
    """Accept a team contract offer or Crown Jewel Guest Drive Invitational."""
    # Check if this is a Crown Jewel invite first so it can manage its own transaction cleanly
    with db_session() as conn:
        peek = conn.execute(
            "SELECT offer_type FROM career_offers WHERE id = ? AND career_id = ?",
            (offer_id, career_id),
        ).fetchone()
    if peek and peek["offer_type"] == "crown_jewel":
        from backend.crown_jewels import accept_crown_jewel_offer

        try:
            return accept_crown_jewel_offer(career_id, offer_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    with db_session() as conn:
        offer = conn.execute(
            """
            SELECT o.*, c.car_name, c.car_path, c.career_discipline, c.license_tier
            FROM career_offers o
            JOIN cars c ON c.car_id = o.car_id
            WHERE o.id = ? AND o.career_id = ?
            """,
            (offer_id, career_id),
        ).fetchone()
        if not offer:
            raise HTTPException(status_code=404, detail="Contract offer not found")
        if offer["status"] != "pending":
            raise HTTPException(status_code=400, detail=f"Offer is already {offer['status']}")

        try:
            prof = validate_can_start_career_championship(
                conn, career_id, int(offer["car_id"]), is_contract=True
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        season_year = int(prof["current_year"])
        is_historic_invite = (offer["offer_type"] or "contract") == "historic_invite"
        # Ensure contract car is in career_garage (evaluated/cleared by team/collector entry)
        existing_g = conn.execute(
            "SELECT id FROM career_garage WHERE career_id = ? AND car_id = ?",
            (career_id, offer["car_id"]),
        ).fetchone()
        if not existing_g:
            conn.execute(
                """
                INSERT INTO career_garage (
                    career_id, car_id, acquisition_type, is_evaluated,
                    eval_test_count, eval_rating, raced_count, acquired_year, created_at
                ) VALUES (?, ?, ?, 1, 1, NULL, 0, ?, ?)
                """,
                (career_id, offer["car_id"], "historic_invite" if is_historic_invite else "contract", season_year, utc_now_iso()),
            )
        else:
            conn.execute(
                "UPDATE career_garage SET is_evaluated = 1 WHERE id = ?",
                (existing_g["id"],),
            )

        # Upgrade career tier if higher (skip for Historic Revival guest drives so ladder stays earned)
        if not is_historic_invite:
            from backend.career_engine import _upgrade_profile_tier

            _upgrade_profile_tier(conn, career_id, offer["target_tier"])

        # Prefer exact offer series_id (Historic Invites), else car's matched real-world series
        matched_series = None
        if offer["series_id"]:
            matched_series = next(
                (s for s in MASTER_SERIES if s["series_id"] == offer["series_id"]),
                None,
            )
        if not matched_series:
            matched_series = next(
                (s for s in MASTER_SERIES if int(offer["car_id"]) in (s.get("car_ids") or [])),
                None,
            )
        if matched_series:
            fmt_low = (matched_series.get("race_format") or "").lower()
            rpw = 3 if "tripleheader" in fmt_low else (2 if "doubleheader" in fmt_low else 1)
            r_type = matched_series.get("race_type") or "time"
            r_val = float(matched_series.get("race_value") or 30)
            series_specs = matched_series.get("weekend_races") or None
            tods = ["Afternoon — 14:00", "Late morning — 11:00", "Late afternoon — 16:30"]
            rounds_in = []
            resolved_rounds, _is_hist_cal = resolve_series_rounds_for_year(matched_series, season_year)
            for r in resolved_rounds:
                round_specs = r.get("weekend_races") or series_specs
                if round_specs:
                    for k, spec in enumerate(round_specs):
                        rounds_in.append(
                            RoundCreateInput(
                                track_id=int(r["track_id"]),
                                month=int(r["month"]),
                                day=min(28, int(r["day"]) + (0 if k == 0 else 1)),
                                practice_min=30 if k == 0 else 0,
                                race_type=str(spec.get("race_type") or r_type),
                                race_value=float(spec.get("race_value") or r_val),
                                tod=tods[k % len(tods)],
                            )
                        )
                else:
                    for k in range(rpw):
                        rounds_in.append(
                            RoundCreateInput(
                                track_id=int(r["track_id"]),
                                month=int(r["month"]),
                                day=min(28, int(r["day"]) + (0 if k == 0 else 1)),
                                practice_min=30 if k == 0 else 0,
                                race_type=r_type,
                                race_value=r_val,
                                tod=tods[k % len(tods)],
                            )
                        )
        else:
            tpl = next(
                (t for t in CALENDAR_TEMPLATES if t["key"] == offer["template_key"]),
                CALENDAR_TEMPLATES[0],
            )
            rounds_in = [
                RoundCreateInput(track_id=r["track_id"], month=r["month"], day=r["day"])
                for r in tpl["rounds"]
            ]
        sim_disc = CAREER_TO_SIM_DISCIPLINE.get(offer["discipline"], "Road")
        if is_historic_invite and matched_series:
            from backend.series_eras import resolve_series_name_for_year

            s_disp = resolve_series_name_for_year(matched_series, season_year)
            champ_title = f"{s_disp} — {offer['team_name']} ({season_year})"
        else:
            champ_title = f"{offer['team_name']} — {offer['car_name']} ({season_year})"

        conn.execute(
            "UPDATE career_offers SET status = 'accepted' WHERE id = ?",
            (offer_id,),
        )

    # Create the actual championship (writes managed roster + fetches cached weather)
    created = create_championship(
        ChampionshipCreateInput(
            name=champ_title,
            discipline=sim_disc,
            car_id=int(offer["car_id"]),
            roster_vault_id=body.roster_vault_id,
            roster_source_folder=body.roster_source_folder or ("__career_world__" if not body.roster_vault_id else None),
            points_system_key=(
                matched_series.get("points_system_key")
                if is_historic_invite and matched_series and matched_series.get("points_system_key")
                else body.points_system_key
            ),
            season_year=season_year,
            allow_untested=True,
            career_id=career_id,
            is_contract=True,
            contract_offer_id=offer_id,
            entry_fee=0.0 if is_historic_invite else None,
            series_id=matched_series["series_id"] if matched_series else None,
            champion_prize_usd=matched_series["champion_prize_usd"] if matched_series else None,
            teammate_driver_id=offer["teammate_driver_id"],
            teammate_name=offer["teammate_name"],
            rounds=rounds_in,
        )
    )
    with db_session() as conn:
        conn.execute(
            "UPDATE championships SET contract_team_name = ? WHERE id = ?",
            (offer["team_name"], created["championship_id"]),
        )
        ch_row = conn.execute(
            "SELECT * FROM championships WHERE id = ?",
            (created["championship_id"],),
        ).fetchone()
    return {
        "accepted": True,
        "offer_id": offer_id,
        "championship_id": created["championship_id"],
        "championship": dict(ch_row) if ch_row else None,
    }


@router.post("/test-invites/{invite_id}/launch")
def api_launch_test_invite(invite_id: int) -> dict[str, Any]:
    from backend.career_immersion import launch_test_invite

    with db_session() as conn:
        cfg = get_settings(conn)
        try:
            return launch_test_invite(conn, invite_id, cfg)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/test-invites/{invite_id}/sync")
def api_sync_test_invite(invite_id: int, rating_override: float | None = Query(default=None)) -> dict[str, Any]:
    from backend.career_immersion import sync_test_invite

    with db_session() as conn:
        cfg = get_settings(conn)
        try:
            return sync_test_invite(conn, invite_id, cfg, rating_override=rating_override)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/advance-year")
def api_advance_year(career_id: int) -> dict[str, Any]:
    from backend.career_immersion import (
        build_silly_season_digest,
        expire_test_invites,
        refresh_historic_invitations,
        refresh_test_invites,
    )

    with db_session() as conn:
        skill_data = _load_skilldata(conn)
        try:
            res = advance_career_year(conn, career_id, skill_data)
            finished_yr = int(res["previous_year"])
            next_yr = int(res["current_year"])
            expire_test_invites(conn, career_id, finished_yr)
            refresh_test_invites(conn, career_id, skill_data)
            refresh_historic_invitations(conn, career_id)
            res["silly_season_digest"] = build_silly_season_digest(conn, career_id, finished_yr, next_yr)
            return res
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/profiles/{career_id}/world")
def get_world_racing(
    career_id: int,
    season_year: int | None = Query(default=None),
    series_id: str | None = Query(default=None),
    discipline: str | None = Query(default=None),
    license_tier: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return the living World Racing view: all 36 series standings, driver grids, and off-season news."""
    from backend.world_engine import ensure_world_seeded

    with db_session() as conn:
        prof = conn.execute(
            "SELECT * FROM career_profiles WHERE id = ?", (career_id,)
        ).fetchone()
        if not prof:
            raise HTTPException(status_code=404, detail=f"Career profile {career_id} not found")

        ensure_world_seeded(conn, career_id)

        years = [
            int(r["season_year"])
            for r in conn.execute(
                "SELECT DISTINCT season_year FROM world_series_standings WHERE career_id = ? ORDER BY season_year DESC",
                (career_id,),
            ).fetchall()
        ]
        target_year = int(season_year) if season_year is not None else int(prof["current_year"])
        if years and target_year not in years:
            target_year = years[0]

        # Build era-accurate series overview list (only series active in target_year)
        from backend.series_eras import is_series_active_in_year, resolve_series_name_for_year

        series_summaries = []
        for s in MASTER_SERIES:
            if not is_series_active_in_year(s, target_year):
                continue
            if discipline and discipline != "all" and s["discipline"] != discipline:
                continue
            if license_tier and license_tier != "all" and s["license_tier"] != license_tier:
                continue
            sid = s["series_id"]
            st_meta = conn.execute(
                """
                SELECT COUNT(*) AS grid_size, MAX(rounds_completed) AS rnds_done
                FROM world_series_standings
                WHERE career_id = ? AND season_year = ? AND series_id = ?
                """,
                (career_id, target_year, sid),
            ).fetchone()
            leader = conn.execute(
                """
                SELECT wd.full_name, ws.points
                FROM world_series_standings ws
                JOIN world_drivers wd ON wd.id = ws.driver_id
                WHERE ws.career_id = ? AND ws.season_year = ? AND ws.series_id = ?
                ORDER BY ws.position ASC LIMIT 1
                """,
                (career_id, target_year, sid),
            ).fetchone()
            from backend.series_eras import resolve_series_name_for_year

            series_summaries.append(
                {
                    "series_id": sid,
                    "series_name": resolve_series_name_for_year(s, target_year),
                    "discipline": s["discipline"],
                    "license_tier": s["license_tier"],
                    "typical_rounds": s["typical_rounds"],
                    "race_format": s["race_format"],
                    "grid_size": int(st_meta["grid_size"] or 0),
                    "rounds_completed": int(st_meta["rnds_done"] or 0),
                    "leader_name": leader["full_name"] if leader else "—",
                    "leader_points": float(leader["points"]) if leader else 0.0,
                }
            )

        selected_sid = series_id or (series_summaries[0]["series_id"] if series_summaries else None)
        standings = []
        if selected_sid:
            st_rows = conn.execute(
                """
                SELECT ws.position, ws.points, ws.wins, ws.podiums, ws.rounds_completed,
                       wd.id AS driver_id, wd.full_name, wd.nationality, wd.age,
                       wd.car_number, wd.skill, wd.potential, wd.current_tier,
                       wd.livery_hex, wd.status, wd.career_titles, wd.career_wins
                FROM world_series_standings ws
                JOIN world_drivers wd ON wd.id = ws.driver_id
                WHERE ws.career_id = ? AND ws.season_year = ? AND ws.series_id = ?
                ORDER BY ws.position ASC
                """,
                (career_id, target_year, selected_sid),
            ).fetchall()
            standings = [dict(r) for r in st_rows]

        news = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM world_news
                WHERE career_id = ?
                ORDER BY season_year DESC, id DESC LIMIT 25
                """,
                (career_id,),
            ).fetchall()
        ]

        total_active = conn.execute(
            "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ? AND status = 'active'",
            (career_id,),
        ).fetchone()["cnt"]
        total_retired = conn.execute(
            "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ? AND status = 'retired'",
            (career_id,),
        ).fetchone()["cnt"]

        hall_of_fame = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id AS driver_id, full_name, nationality, age, current_tier, discipline,
                       status, debut_year, retired_year, career_titles, career_wins,
                       career_podiums, career_starts, is_real_driver
                FROM world_drivers
                WHERE career_id = ? AND (career_titles > 0 OR career_wins > 0)
                ORDER BY career_titles DESC, career_wins DESC, career_podiums DESC
                LIMIT 25
                """,
                (career_id,),
            ).fetchall()
        ]

        return {
            "career_id": career_id,
            "driver_name": prof["driver_name"],
            "current_year": int(prof["current_year"]),
            "selected_year": target_year,
            "available_years": years,
            "selected_series_id": selected_sid,
            "total_active_drivers": int(total_active),
            "total_retired_drivers": int(total_retired),
            "series": series_summaries,
            "standings": standings,
            "hall_of_fame": hall_of_fame,
            "news": news,
        }


@router.get("/profiles/{career_id}/world/drivers/{driver_id}")
def get_world_driver_profile(career_id: int, driver_id: int) -> dict[str, Any]:
    from backend.world_engine import get_driver_profile

    with db_session() as conn:
        try:
            return get_driver_profile(conn, career_id, driver_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


class ScheduleEvalTestRequest(BaseModel):
    car_id: int
    track_id: int | None = None
    before_date: str | None = None
    scheduled_date: str | None = None


class WildcardEntryRequest(BaseModel):
    series_id: str
    round_number: int
    car_id: int | None = None


class MidseasonJoinRequest(BaseModel):
    series_id: str
    car_id: int | None = None


class BookTrackDayRequest(BaseModel):
    track_id: int
    scheduled_date: str
    car_id: int
    session_tod: str = "Afternoon — 14:00"
    slot_kind: str | None = None


@router.get("/profiles/{career_id}/calendar")
def api_get_career_calendar(
    career_id: int,
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    availability: str = Query(default="my_schedule"),
    license_class: str = Query(default="ALL"),
    region: str = Query(default="ALL"),
    show_track_days: bool = Query(default=False),
) -> dict[str, Any]:
    from backend.career_calendar import build_monthly_career_calendar

    with db_session() as conn:
        try:
            return build_monthly_career_calendar(
                conn,
                career_id,
                year=year,
                month=month,
                availability=availability,
                license_class=license_class,
                region=region,
                show_track_days=show_track_days,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/book-track-day")
def api_book_track_day(career_id: int, body: BookTrackDayRequest) -> dict[str, Any]:
    from backend.track_days import book_track_day

    with db_session() as conn:
        try:
            return book_track_day(
                conn,
                career_id,
                track_id=body.track_id,
                scheduled_date=body.scheduled_date,
                car_id=body.car_id,
                session_tod=body.session_tod,
                slot_kind=body.slot_kind,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/advance-date")
def api_advance_career_date(career_id: int) -> dict[str, Any]:
    from backend.career_calendar import advance_career_to_next_event

    with db_session() as conn:
        try:
            skill_data = _load_skilldata(conn)
            return advance_career_to_next_event(conn, career_id, skill_data)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/schedule-eval-test")
def api_schedule_eval_test(career_id: int, body: ScheduleEvalTestRequest) -> dict[str, Any]:
    from backend.career_calendar import schedule_midweek_eval_test

    with db_session() as conn:
        try:
            return schedule_midweek_eval_test(
                conn,
                career_id,
                body.car_id,
                track_id=body.track_id,
                before_date=body.before_date,
                scheduled_date=body.scheduled_date,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/enter-wildcard")
def api_enter_wildcard(career_id: int, body: WildcardEntryRequest) -> dict[str, Any]:
    from backend.career_calendar import enter_wildcard_race

    try:
        return enter_wildcard_race(
            career_id,
            body.series_id,
            body.round_number,
            car_id=body.car_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/profiles/{career_id}/join-midseason")
def api_join_midseason(career_id: int, body: MidseasonJoinRequest) -> dict[str, Any]:
    from backend.career_calendar import join_series_midseason

    try:
        return join_series_midseason(
            career_id,
            body.series_id,
            car_id=body.car_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
