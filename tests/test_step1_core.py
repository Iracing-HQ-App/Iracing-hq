"""Step 1 unit & API tests: SQLite schema, master data, owned content, skilldata.ini, file safety."""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.db import db_session
from backend.file_safety import (
    FileSafetyError,
    atomic_write_json,
    safe_delete_file,
    safe_read_json,
)
from backend.owned_content import scan_installed_content
from backend.skilldata import (
    AI_PRESETS,
    calculate_ai_spread,
    lookup_rating,
    read_skilldata_file,
)


def test_schema_has_future_proof_v2_nullable_columns(isolated_env):
    with db_session(isolated_env["db_path"]) as conn:
        champ_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(championships)").fetchall()
        }
        assert {"season_year", "career_tier", "money_balance"}.issubset(champ_cols)

        sess_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        assert "telemetry_file_path" in sess_cols


def test_master_data_seeded_with_verified_ids_and_svgs(isolated_env):
    with db_session(isolated_env["db_path"]) as conn:
        lotus = conn.execute("SELECT * FROM cars WHERE car_id = 25").fetchone()
        assert lotus is not None
        assert lotus["car_path"] == "lotus79"
        assert lotus["is_rain_enabled"] == 0

        adelaide = conn.execute("SELECT * FROM tracks WHERE track_id = 580").fetchone()
        assert adelaide is not None
        assert "Adelaide" in adelaide["track_name"]
        assert adelaide["svg_path"].startswith("M ")

        brands = conn.execute(
            "SELECT * FROM tracks WHERE skill_data_track_key = ?",
            (r"brandshatch\grandprix",),
        ).fetchone()
        assert brands is not None
        assert brands["track_length_miles"] == pytest.approx(2.43)


def test_skilldata_parser_against_real_sample_file():
    parsed = read_skilldata_file(Path("samples/skilldata.ini"))
    assert "radicalsr10" in parsed
    assert "formularenault35" in parsed
    assert parsed["radicalsr10"][r"oulton\international"] == pytest.approx(73.878)
    assert parsed["radicalsr10"][r"donington\gp"] == pytest.approx(78.615)
    assert parsed["radicalsr10"]["__all"] == pytest.approx(75.801)
    assert parsed["radicalsr10"]["_road_course"] == pytest.approx(75.801)
    assert parsed["formularenault35"]["hungaroring"] == pytest.approx(60.533)
    assert parsed["formularenault35"][r"brandshatch\grandprix"] == pytest.approx(52.947)

    rating, src = lookup_rating(parsed, "formularenault35", r"brandshatch\grandprix")
    assert rating == pytest.approx(52.947)
    assert src == r"brandshatch\grandprix"

    # Fallback to _road_course when track not present
    rating_fb, src_fb = lookup_rating(parsed, "formularenault35", "monza\\full")
    assert rating_fb == pytest.approx(56.740)
    assert src_fb == "_road_course"


def test_ai_spread_calculator_never_clamps_to_zero():
    # Normal midpack (-7 / +8)
    sp = calculate_ai_spread(52.947, -7, 8, r"brandshatch\grandprix")
    assert sp.min_skill == 46
    assert sp.max_skill == 61

    # Very low rating MUST clamp minSkill to 1, NEVER 0
    sp_low = calculate_ai_spread(2.0, -12, 3, "__all")
    assert sp_low.min_skill == 1
    assert sp_low.max_skill == 5

    # Very high rating clamps to 125
    sp_high = calculate_ai_spread(124.0, -2, 13, "__all")
    assert sp_high.min_skill == 122
    assert sp_high.max_skill == 125

    assert AI_PRESETS["backmarker"]["low_offset"] == -2
    assert AI_PRESETS["backmarker"]["high_offset"] == 13
    assert AI_PRESETS["midpack"]["low_offset"] == -7
    assert AI_PRESETS["midpack"]["high_offset"] == 8
    assert AI_PRESETS["frontrunner"]["low_offset"] == -12
    assert AI_PRESETS["frontrunner"]["high_offset"] == 3


def test_file_safety_backup_and_skilldata_guard(isolated_env):
    target = isolated_env["docs_dir"] / "aiseasons" / "test_season.json"
    atomic_write_json(target, {"name": "v1"}, backup_dir=isolated_env["backup_dir"])
    assert target.exists()

    # Overwriting must create a backup
    backup = atomic_write_json(target, {"name": "v2"}, backup_dir=isolated_env["backup_dir"])
    assert backup is not None
    assert backup.exists()
    assert safe_read_json(backup)["name"] == "v1"
    assert safe_read_json(target)["name"] == "v2"

    # skilldata.ini must NEVER be written or deleted
    skill = isolated_env["docs_dir"] / "skilldata.ini"
    with pytest.raises(PermissionError):
        atomic_write_json(skill, {"bad": True})
    with pytest.raises(PermissionError):
        safe_delete_file(skill)

    # Corrupted JSON reports exact path and leaves file untouched
    broken = isolated_env["docs_dir"] / "aiseasons" / "broken.json"
    broken.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(FileSafetyError) as exc_info:
        safe_read_json(broken)
    assert "broken.json" in str(exc_info.value)
    assert broken.read_text(encoding="utf-8") == "{not valid json"


def test_owned_content_scan_and_api_toggles(api_client):
    client, env = api_client
    r = client.post("/api/settings/scan-content")
    assert r.status_code == 200
    data = r.json()
    assert data["installed_cars_count"] == 2  # lotus79, formularenault35
    assert data["installed_tracks_count"] >= 2  # brandshatch (GP+Indy), adelaide

    # Owned-only filter returns installed cars
    cars_owned = client.get("/api/catalog/cars?owned_only=true").json()["cars"]
    paths = {c["car_path"] for c in cars_owned}
    assert "lotus79" in paths
    assert "formularenault35" in paths

    # Manual owned override + hidden toggle
    t = client.patch("/api/settings/cars/106", json={"owned_override": True})
    assert t.status_code == 200
    assert t.json()["effective_owned"] is True

    h = client.patch("/api/settings/cars/106", json={"hidden": True})
    assert h.status_code == 200
    cars_visible = client.get("/api/catalog/cars").json()["cars"]
    assert all(c["car_id"] != 106 for c in cars_visible)
