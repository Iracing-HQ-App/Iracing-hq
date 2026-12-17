"""Unit tests for Phase A: Era-based car/name resolution, AI-Enabled Auto-Bridge,
Historic series separation, and 689-driver real-world feeder catalog.
"""
from __future__ import annotations

import json
from pathlib import Path

from backend.master_data import MASTER_SERIES
from backend.series_eras import resolve_series_for_year
from backend.world_engine import REAL_DRIVERS_CATALOG, parse_driver_trajectory


def _load_cars_by_id() -> dict[int, dict]:
    p = Path(__file__).resolve().parent.parent / "backend" / "data" / "cars_catalog.json"
    cars = json.loads(p.read_text(encoding="utf-8"))
    return {int(c["car_id"]): dict(c) for c in cars}


def test_series_catalog_has_feeder_and_historic_series():
    by_id = {s["series_id"]: s for s in MASTER_SERIES}
    assert len(MASTER_SERIES) >= 43
    for sid in (
        "fia_formula_2",
        "gp3_series",
        "formula_bmw_europe",
        "formula_regional_europe",
        "historic_gp_1967",
        "historic_gp_1979",
        "historic_imsa_classics",
    ):
        assert sid in by_id, f"Missing series {sid}"

    # Historic cars separated from modern F1 & IMSA
    assert 42 not in by_id["fia_formula_one"]["car_ids"]
    assert 25 not in by_id["fia_formula_one"]["car_ids"]
    assert 76 not in by_id["imsa_weathertech"]["car_ids"]
    assert 77 not in by_id["imsa_weathertech"]["car_ids"]
    assert by_id["historic_gp_1967"]["is_historic"] is True
    assert by_id["historic_imsa_classics"]["is_historic"] is True


def test_real_drivers_catalog_enriched_and_unique():
    assert len(REAL_DRIVERS_CATALOG) >= 680
    names = [d["full_name"].strip().lower() for d in REAL_DRIVERS_CATALOG]
    assert len(names) == len(set(names)), "Duplicate real driver names found"

    # Verify trajectory parsing maps GP2/F2, GP3, FRECA, Formula BMW, Formula Nippon & year ranges
    parsed = parse_driver_trajectory(
        "2009: Formula BMW Europe (JKR) [1st]; 2012: GP3 Series (ART) [1st]; "
        "2014–2016: GP2 Series (DAMS) [2nd]; 2021: FRECA (Prema) [1st]",
        "formula",
    )
    assert parsed[2009][0] == "formula_bmw_europe"
    assert parsed[2012][0] == "gp3_series"
    assert parsed[2014][0] == "fia_formula_2"
    assert parsed[2015][0] == "fia_formula_2"
    assert parsed[2016][0] == "fia_formula_2"
    assert parsed[2021][0] == "formula_regional_europe"


def test_name_eras_and_proxy_chassis_resolution():
    cars_by_id = _load_cars_by_id()
    by_id = {s["series_id"]: s for s in MASTER_SERIES}

    f2_2012 = resolve_series_for_year(by_id["fia_formula_2"], 2012, cars_by_id)
    assert f2_2012["display_name"] == "GP2 Series"
    assert f2_2012["era_car_ids"] == [105]
    assert f2_2012["is_proxy"] is True

    f2_2024 = resolve_series_for_year(by_id["fia_formula_2"], 2024, cars_by_id)
    assert f2_2024["display_name"] == "FIA Formula 2 Championship"
    assert set(f2_2024["era_car_ids"]) == {171, 172}
    assert f2_2024["is_proxy"] is True

    sf_2010 = resolve_series_for_year(by_id["super_formula"], 2010, cars_by_id)
    assert sf_2010["display_name"] == "Formula Nippon"
    sf_2024 = resolve_series_for_year(by_id["super_formula"], 2024, cars_by_id)
    assert sf_2024["display_name"] == "Super Formula Championship"


def test_ai_enabled_auto_bridge_and_owned_fallback():
    cars_by_id = _load_cars_by_id()
    by_id = {s["series_id"]: s for s in MASTER_SERIES}

    # F1 2017 targets MP4-30 (71, non-AI) -> must auto-bridge to FW31 (33)
    f1_2017 = resolve_series_for_year(by_id["fia_formula_one"], 2017, cars_by_id)
    assert f1_2017["era_car_ids"] == [33]
    assert f1_2017["auto_bridged"] is True

    # F1 2021 -> W12 (145), F1 2024 -> W13 (161)
    assert resolve_series_for_year(by_id["fia_formula_one"], 2021, cars_by_id)["era_car_ids"] == [145]
    assert resolve_series_for_year(by_id["fia_formula_one"], 2024, cars_by_id)["era_car_ids"] == [161]

    # IndyCar 2010 (IR-05 non-AI) -> must auto-bridge to IR18 (99)
    indy_2010 = resolve_series_for_year(by_id["ntt_indycar"], 2010, cars_by_id)
    assert indy_2010["era_car_ids"] == [99]
    assert indy_2010["auto_bridged"] is True

    # Owned-car fallback: mark all cars unowned except FIA F4 (148)
    for c in cars_by_id.values():
        c["is_owned"] = False
        c["installed"] = False
    cars_by_id[148]["is_owned"] = True
    cars_by_id[148]["career_discipline"] = "formula"
    cars_by_id[148]["license_tier"] = "D"

    f1_unowned = resolve_series_for_year(by_id["fia_formula_one"], 2024, cars_by_id)
    assert f1_unowned["has_owned_era_car"] is False
    assert f1_unowned["substitute_owned_car"] is not None
    assert f1_unowned["substitute_owned_car"]["car_id"] == 148
