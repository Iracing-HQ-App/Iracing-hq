"""Unit tests for Phase D: 3-Step Smart Paint Vault Auto-Binding (Exact -> Same-Car Pool -> Hex Fallback)."""
from __future__ import annotations

import json
from pathlib import Path

from backend.paint_vault import auto_bind_paints_for_managed_roster


def test_three_step_paint_auto_binding(tmp_path: Path):
    airosters = tmp_path / "airosters"
    vault = tmp_path / "paint_vault"
    airosters.mkdir()
    vault.mkdir()

    # 1. Seed a community carset in Paint Vault with 2 real .tga files for FIA F4 (carId=148)
    src = vault / "F4_Community_Pack"
    src.mkdir()
    (src / "car_freddie.tga").write_bytes(b"TGA-FREDDIE")
    (src / "car_generic.tga").write_bytes(b"TGA-GENERIC")
    (src / "roster.json").write_text(
        json.dumps(
            {
                "drivers": [
                    {
                        "driverName": "Freddie Slater",
                        "carNumber": "27",
                        "carId": 148,
                        "carPath": "formulaf4",
                        "carTgaName": "car_freddie.tga",
                    },
                    {
                        "driverName": "Other Driver",
                        "carNumber": "99",
                        "carId": 148,
                        "carPath": "formulaf4",
                        "carTgaName": "car_generic.tga",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    # 2. Seed a managed Career roster with 3 drivers (1 exact match, 1 pool match, 1 hex fallback)
    managed = airosters / "CareerHQ_F4_2025"
    managed.mkdir()
    (managed / "tradingpaints.txt").write_text("should be deleted", encoding="utf-8")
    (managed / "roster.json").write_text(
        json.dumps(
            {
                "drivers": [
                    {
                        "driverName": "Freddie Slater",
                        "carNumber": "27",
                        "carId": 148,
                        "carPath": "formulaf4",
                        "carDesign": "1,00205b,d40000,ffffff",
                    },
                    {
                        "driverName": "Alex Dunne",
                        "carNumber": "17",
                        "carId": 148,
                        "carPath": "formulaf4",
                        "carDesign": "1,000000,ff9900,ffffff",
                    },
                    {
                        "driverName": "Rookie Regen",
                        "carNumber": "55",
                        "carId": 148,
                        "carPath": "formulaf4",
                        "carDesign": "1,2276c3,ffffff,141921",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    res = auto_bind_paints_for_managed_roster(airosters, "CareerHQ_F4_2025", vault_root=vault)
    assert res["exact_matches"] == 1
    assert res["pool_matches"] == 1
    assert res["hex_fallbacks"] == 1
    assert not (managed / "tradingpaints.txt").exists()

    updated = json.loads((managed / "roster.json").read_text(encoding="utf-8"))["drivers"]
    assert updated[0]["carTgaName"].endswith("car_freddie.tga")
    assert (managed / updated[0]["carTgaName"]).exists()
    assert updated[1]["carTgaName"].endswith("car_generic.tga")
    assert (managed / updated[1]["carTgaName"]).exists()
    assert not updated[2].get("carTgaName")  # Hex fallback preserved
    assert updated[2]["carDesign"] == "1,2276c3,ffffff,141921"
