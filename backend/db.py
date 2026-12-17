"""SQLite database schema and connection helpers (V1 + future-proof V2 nullable columns)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config import DB_PATH, default_iracing_docs_dir, default_iracing_install_dir


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else DB_PATH
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cars (
    car_id INTEGER PRIMARY KEY,
    car_name TEXT NOT NULL,
    car_path TEXT NOT NULL UNIQUE,
    ai_car_class_id INTEGER NOT NULL DEFAULT 0,
    is_rain_enabled INTEGER NOT NULL DEFAULT 0,
    discipline TEXT NOT NULL DEFAULT 'Road',
    car_type TEXT NOT NULL DEFAULT 'Sports Car / GT',
    category_id INTEGER NOT NULL DEFAULT 6,
    career_discipline TEXT NOT NULL DEFAULT 'sports_car',
    license_tier TEXT NOT NULL DEFAULT 'D',
    career_price INTEGER,
    is_ai_enabled INTEGER NOT NULL DEFAULT 1,
    era_years TEXT,
    real_price_usd INTEGER,
    price_basis TEXT,
    season_budget_usd INTEGER,
    real_world_series_json TEXT,
    same_class_competitors_json TEXT,
    multiclass_companions_json TEXT,
    real_world_notes TEXT,
    installed INTEGER NOT NULL DEFAULT 0,
    owned_override INTEGER,
    hidden INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tracks (
    track_id INTEGER PRIMARY KEY,
    track_name TEXT NOT NULL,
    config_name TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL,
    country TEXT NOT NULL DEFAULT '',
    discipline TEXT NOT NULL DEFAULT 'Road',
    skill_data_track_key TEXT NOT NULL,
    track_folder TEXT NOT NULL DEFAULT '',
    track_length_miles REAL NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    svg_path TEXT NOT NULL DEFAULT '',
    installed INTEGER NOT NULL DEFAULT 0,
    owned_override INTEGER,
    hidden INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS skill_baselines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    car_path TEXT NOT NULL,
    track_key TEXT NOT NULL,
    rating REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'skilldata.ini',
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_skill_baselines_car_track
    ON skill_baselines (car_path, track_key, recorded_at DESC);

CREATE TABLE IF NOT EXISTS paint_vault_rosters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    folder_name TEXT NOT NULL UNIQUE,
    car_path TEXT NOT NULL DEFAULT '',
    car_id INTEGER NOT NULL DEFAULT 0,
    driver_count INTEGER NOT NULL DEFAULT 0,
    source_folder TEXT NOT NULL DEFAULT '',
    missing_tgas_json TEXT NOT NULL DEFAULT '[]',
    imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS championships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    discipline TEXT NOT NULL,
    car_id INTEGER NOT NULL,
    car_name TEXT NOT NULL,
    car_path TEXT NOT NULL,
    roster_vault_id INTEGER,
    managed_roster_name TEXT NOT NULL DEFAULT '',
    paint_set_vault_id INTEGER,
    points_system_key TEXT NOT NULL DEFAULT 'modern_f1',
    custom_points_json TEXT,
    fastest_lap_bonus INTEGER NOT NULL DEFAULT 0,
    pole_bonus INTEGER NOT NULL DEFAULT 0,
    default_practice_min INTEGER NOT NULL DEFAULT 45,
    default_quali_min INTEGER NOT NULL DEFAULT 15,
    default_quali_laps INTEGER NOT NULL DEFAULT 3,
    default_race_type TEXT NOT NULL DEFAULT 'distance',
    default_race_value REAL NOT NULL DEFAULT 60.0,
    default_tod TEXT NOT NULL DEFAULT 'Afternoon — 14:00',
    season_year INTEGER,
    career_tier TEXT,
    money_balance REAL,
    career_id INTEGER,
    is_contract INTEGER NOT NULL DEFAULT 0,
    contract_offer_id INTEGER,
    career_season_year INTEGER,
    entry_fee REAL,
    series_id TEXT,
    champion_prize_usd REAL,
    teammate_driver_id INTEGER,
    teammate_name TEXT,
    ai_low_offset INTEGER NOT NULL DEFAULT -7,
    ai_high_offset INTEGER NOT NULL DEFAULT 8,
    is_multiclass INTEGER NOT NULL DEFAULT 0,
    multiclass_config_json TEXT,
    user_car_class_id INTEGER NOT NULL DEFAULT 0,
    untested_car INTEGER NOT NULL DEFAULT 0,
    is_wildcard INTEGER NOT NULL DEFAULT 0,
    is_crown_jewel INTEGER NOT NULL DEFAULT 0,
    crown_jewel_key TEXT,
    joined_midseason_round INTEGER,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rounds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    championship_id INTEGER NOT NULL REFERENCES championships(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL,
    track_id INTEGER NOT NULL,
    track_name TEXT NOT NULL,
    config_name TEXT NOT NULL DEFAULT '',
    skill_data_track_key TEXT NOT NULL,
    track_length_miles REAL NOT NULL,
    round_date TEXT NOT NULL,
    tod TEXT NOT NULL DEFAULT 'Afternoon — 14:00',
    practice_min INTEGER NOT NULL DEFAULT 45,
    quali_min INTEGER NOT NULL DEFAULT 15,
    quali_laps INTEGER NOT NULL DEFAULT 3,
    race_type TEXT NOT NULL DEFAULT 'distance',
    race_value REAL NOT NULL DEFAULT 60.0,
    race_laps_calc INTEGER NOT NULL DEFAULT 10,
    weather_json TEXT,
    weather_summary TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'upcoming',
    practice_rating REAL,
    practice_rating_source TEXT,
    practice_results_json TEXT,
    ai_min_skill INTEGER,
    ai_max_skill INTEGER,
    ai_override_min INTEGER,
    ai_override_max INTEGER,
    temp_practice_file TEXT,
    temp_race_file TEXT,
    pending_results_json TEXT,
    pending_telemetry_json TEXT,
    race_report_headline TEXT,
    race_report_body TEXT,
    weekend_sessions_json TEXT,
    quali_results_json TEXT,
    is_wildcard INTEGER NOT NULL DEFAULT 0,
    is_crown_jewel INTEGER NOT NULL DEFAULT 0,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_rounds_champ_num
    ON rounds (championship_id, round_number);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
    session_type INTEGER NOT NULL,
    session_name TEXT NOT NULL,
    ran INTEGER NOT NULL DEFAULT 0,
    official INTEGER NOT NULL DEFAULT 0,
    num_cautions INTEGER NOT NULL DEFAULT 0,
    num_caution_laps INTEGER NOT NULL DEFAULT 0,
    num_lead_changes INTEGER NOT NULL DEFAULT 0,
    telemetry_file_path TEXT,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    round_id INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
    championship_id INTEGER NOT NULL REFERENCES championships(id) ON DELETE CASCADE,
    driver_name TEXT NOT NULL,
    cust_id INTEGER NOT NULL,
    car_number TEXT NOT NULL DEFAULT '',
    car_id INTEGER,
    car_class_id INTEGER NOT NULL DEFAULT 0,
    is_player INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL,
    finish_position_in_class INTEGER,
    starting_position INTEGER,
    laps_complete INTEGER NOT NULL DEFAULT 0,
    best_lap_ms REAL,
    last_lap_sec REAL,
    race_time_sec REAL,
    interval_ms REAL,
    incidents INTEGER NOT NULL DEFAULT 0,
    laps_lead INTEGER NOT NULL DEFAULT 0,
    reason_out TEXT NOT NULL DEFAULT 'Running',
    points_awarded REAL NOT NULL DEFAULT 0,
    fastest_lap_flag INTEGER NOT NULL DEFAULT 0,
    pole_flag INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_session_results_round
    ON session_results (round_id, session_id, position);

CREATE TABLE IF NOT EXISTS lap_telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
    lap_number INTEGER NOT NULL,
    driver_name TEXT NOT NULL,
    car_idx INTEGER NOT NULL DEFAULT 0,
    cust_id INTEGER NOT NULL DEFAULT 0,
    is_player INTEGER NOT NULL DEFAULT 0,
    lap_time_sec REAL,
    running_position INTEGER,
    player_incidents_cumulative INTEGER
);
CREATE INDEX IF NOT EXISTS idx_lap_telemetry_round
    ON lap_telemetry (round_id, lap_number);

CREATE TABLE IF NOT EXISTS test_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    car_id INTEGER NOT NULL,
    car_name TEXT NOT NULL,
    car_path TEXT NOT NULL,
    track_id INTEGER NOT NULL,
    track_name TEXT NOT NULL,
    temp_season_file TEXT NOT NULL,
    is_wildcard INTEGER NOT NULL DEFAULT 0,
    is_crown_jewel INTEGER NOT NULL DEFAULT 0,
    crown_jewel_key TEXT,
    joined_midseason_round INTEGER,
    status TEXT NOT NULL DEFAULT 'active',
    baseline_all REAL,
    baseline_road REAL,
    career_id INTEGER,
    created_at TEXT NOT NULL,
    synced_at TEXT
);

CREATE TABLE IF NOT EXISTS career_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_name TEXT NOT NULL,
    discipline TEXT NOT NULL DEFAULT 'sports_car',
    career_tier TEXT NOT NULL DEFAULT 'R',
    money_balance REAL NOT NULL DEFAULT 0,
    start_year INTEGER NOT NULL DEFAULT 2026,
    current_year INTEGER NOT NULL DEFAULT 2026,
    current_date TEXT,
    driver_world_mode TEXT NOT NULL DEFAULT 'real',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS career_garage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    car_id INTEGER NOT NULL,
    acquisition_type TEXT NOT NULL DEFAULT 'starter',
    is_evaluated INTEGER NOT NULL DEFAULT 0,
    eval_test_count INTEGER NOT NULL DEFAULT 0,
    eval_rating REAL,
    raced_count INTEGER NOT NULL DEFAULT 0,
    acquired_year INTEGER NOT NULL DEFAULT 2026,
    created_at TEXT NOT NULL,
    UNIQUE(career_id, car_id)
);

CREATE TABLE IF NOT EXISTS career_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    season_year INTEGER NOT NULL DEFAULT 2026,
    amount REAL NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_career_tx_career
    ON career_transactions (career_id, id DESC);

CREATE TABLE IF NOT EXISTS career_offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    season_year INTEGER NOT NULL DEFAULT 2026,
    target_tier TEXT NOT NULL,
    discipline TEXT NOT NULL DEFAULT 'sports_car',
    car_id INTEGER NOT NULL,
    team_name TEXT NOT NULL,
    template_key TEXT NOT NULL DEFAULT 'uk_club',
    retainer_per_race REAL NOT NULL DEFAULT 4000,
    podium_bonus REAL NOT NULL DEFAULT 3000,
    completion_bonus REAL NOT NULL DEFAULT 15000,
    season_target_pos INTEGER NOT NULL DEFAULT 5,
    teammate_driver_id INTEGER,
    teammate_name TEXT,
    offer_type TEXT NOT NULL DEFAULT 'contract',
    series_id TEXT,
    crown_jewel_key TEXT,
    event_date TEXT,
    deadline_date TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_career_offers_career
    ON career_offers (career_id, status);

CREATE TABLE IF NOT EXISTS career_sponsors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    season_year INTEGER NOT NULL DEFAULT 2026,
    sponsor_name TEXT NOT NULL,
    sponsor_type TEXT NOT NULL DEFAULT 'commercial',
    min_tier TEXT NOT NULL DEFAULT 'C',
    ai_pace_basis REAL,
    signing_bonus REAL NOT NULL DEFAULT 0,
    retainer_per_race REAL NOT NULL DEFAULT 0,
    objective_label TEXT NOT NULL DEFAULT '',
    objective_type TEXT NOT NULL DEFAULT 'top5_season',
    objective_bonus REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'offer',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_career_sponsors_career
    ON career_sponsors (career_id, status);

CREATE TABLE IF NOT EXISTS world_drivers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL,
    nationality TEXT NOT NULL DEFAULT 'GBR',
    age INTEGER NOT NULL DEFAULT 21,
    discipline TEXT NOT NULL DEFAULT 'sports_car',
    current_tier TEXT NOT NULL DEFAULT 'R',
    assigned_series_id TEXT NOT NULL,
    car_number TEXT NOT NULL DEFAULT '10',
    skill REAL NOT NULL DEFAULT 55.0,
    potential REAL NOT NULL DEFAULT 70.0,
    aggression INTEGER NOT NULL DEFAULT 60,
    livery_hex TEXT NOT NULL DEFAULT '#e8521a,#ffffff,#141921',
    is_wildcard INTEGER NOT NULL DEFAULT 0,
    is_crown_jewel INTEGER NOT NULL DEFAULT 0,
    crown_jewel_key TEXT,
    joined_midseason_round INTEGER,
    status TEXT NOT NULL DEFAULT 'active',
    debut_year INTEGER NOT NULL DEFAULT 2026,
    retired_year INTEGER,
    career_starts INTEGER NOT NULL DEFAULT 0,
    career_wins INTEGER NOT NULL DEFAULT 0,
    career_podiums INTEGER NOT NULL DEFAULT 0,
    career_titles INTEGER NOT NULL DEFAULT 0,
    is_real_driver INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_world_drivers_career_series
    ON world_drivers (career_id, status, assigned_series_id);

CREATE TABLE IF NOT EXISTS world_series_standings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    season_year INTEGER NOT NULL,
    series_id TEXT NOT NULL,
    driver_id INTEGER NOT NULL REFERENCES world_drivers(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 1,
    points REAL NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    podiums INTEGER NOT NULL DEFAULT 0,
    rounds_completed INTEGER NOT NULL DEFAULT 0,
    UNIQUE(career_id, season_year, series_id, driver_id)
);
CREATE INDEX IF NOT EXISTS idx_world_standings_lookup
    ON world_series_standings (career_id, season_year, series_id, position);

CREATE TABLE IF NOT EXISTS world_driver_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    driver_id INTEGER NOT NULL REFERENCES world_drivers(id) ON DELETE CASCADE,
    season_year INTEGER NOT NULL,
    series_id TEXT NOT NULL,
    series_name TEXT NOT NULL,
    license_tier TEXT NOT NULL,
    final_position INTEGER NOT NULL,
    points REAL NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    podiums INTEGER NOT NULL DEFAULT 0,
    rounds_raced INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_world_history_driver
    ON world_driver_history (career_id, driver_id, season_year DESC);

CREATE TABLE IF NOT EXISTS world_news (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    season_year INTEGER NOT NULL,
    category TEXT NOT NULL DEFAULT 'transfer',
    headline TEXT NOT NULL,
    driver_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_world_news_career
    ON world_news (career_id, season_year DESC, id DESC);

CREATE TABLE IF NOT EXISTS career_test_invites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id INTEGER NOT NULL REFERENCES career_profiles(id) ON DELETE CASCADE,
    season_year INTEGER NOT NULL DEFAULT 2026,
    team_name TEXT NOT NULL,
    discipline TEXT NOT NULL DEFAULT 'sports_car',
    target_tier TEXT NOT NULL DEFAULT 'C',
    car_id INTEGER NOT NULL,
    car_name TEXT NOT NULL,
    car_path TEXT NOT NULL,
    track_id INTEGER NOT NULL,
    track_name TEXT NOT NULL,
    skill_data_track_key TEXT NOT NULL,
    target_rating REAL NOT NULL DEFAULT 62.0,
    is_cross_discipline INTEGER NOT NULL DEFAULT 0,
    invite_kind TEXT NOT NULL DEFAULT 'factory_test',
    scheduled_date TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    achieved_rating REAL,
    temp_season_file TEXT,
    temp_roster_name TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_career_test_invites_career
    ON career_test_invites (career_id, status);
"""


DEFAULT_SETTINGS: dict[str, Any] = {
    "iracing_docs_dir": "",
    "iracing_install_dir": "",
    "ai_preset": "midpack",
    "ai_low_offset": -7,
    "ai_high_offset": 8,
    "autosync_enabled": True,
    "player_name": "You",
    "player_cust_id": 0,
    "enable_contract_targets": False,
    "dev_mode": False,
}


def _ensure_column(
    conn: sqlite3.Connection, table: str, column: str, col_def: str
) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def backup_database_file(db_path: Path | str | None = None, *, label: str = "auto") -> Path | None:
    """Create a timestamped backup copy of career.db in backups/db/, keeping the latest 10 copies."""
    import shutil
    from datetime import datetime, timezone

    src = Path(db_path) if db_path else DB_PATH
    if not src.exists() or src.stat().st_size == 0:
        return None
    bdir = src.parent / "backups" / "db"
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dst = bdir / f"{src.stem}_{label}_{ts}.db"
    shutil.copy2(src, dst)
    # Prune older auto backups beyond 10
    existing = sorted(bdir.glob(f"{src.stem}_auto_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in existing[10:]:
        try:
            old.unlink()
        except OSError:
            pass
    return dst


def init_db(db_path: Path | str | None = None) -> None:
    """Create tables, apply additive V1.1 column migrations, and seed default settings & master data."""
    from backend.master_data import seed_master_data

    # Automatic backup before applying schema migrations on an existing database
    backup_database_file(db_path, label="auto")

    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # Additive migrations for existing V1.0 / V1.1 databases
        _ensure_column(conn, "cars", "car_type", "TEXT NOT NULL DEFAULT 'Sports Car / GT'")
        _ensure_column(conn, "cars", "career_discipline", "TEXT NOT NULL DEFAULT 'sports_car'")
        _ensure_column(conn, "cars", "license_tier", "TEXT NOT NULL DEFAULT 'D'")
        _ensure_column(conn, "cars", "career_price", "INTEGER")
        _ensure_column(conn, "cars", "is_ai_enabled", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "cars", "era_years", "TEXT")
        _ensure_column(conn, "cars", "real_price_usd", "INTEGER")
        _ensure_column(conn, "cars", "price_basis", "TEXT")
        _ensure_column(conn, "cars", "season_budget_usd", "INTEGER")
        _ensure_column(conn, "cars", "real_world_series_json", "TEXT")
        _ensure_column(conn, "cars", "same_class_competitors_json", "TEXT")
        _ensure_column(conn, "cars", "multiclass_companions_json", "TEXT")
        _ensure_column(conn, "cars", "real_world_notes", "TEXT")
        _ensure_column(conn, "championships", "is_multiclass", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "championships", "multiclass_config_json", "TEXT")
        _ensure_column(conn, "championships", "user_car_class_id", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "championships", "career_id", "INTEGER")
        _ensure_column(conn, "championships", "is_contract", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "championships", "contract_offer_id", "INTEGER")
        _ensure_column(conn, "championships", "career_season_year", "INTEGER")
        _ensure_column(conn, "championships", "entry_fee", "REAL")
        _ensure_column(conn, "championships", "series_id", "TEXT")
        _ensure_column(conn, "championships", "champion_prize_usd", "REAL")
        _ensure_column(conn, "championships", "teammate_driver_id", "INTEGER")
        _ensure_column(conn, "championships", "teammate_name", "TEXT")
        _ensure_column(conn, "championships", "contract_team_name", "TEXT")
        _ensure_column(conn, "career_offers", "teammate_driver_id", "INTEGER")
        _ensure_column(conn, "career_offers", "teammate_name", "TEXT")
        _ensure_column(conn, "career_offers", "offer_type", "TEXT NOT NULL DEFAULT 'contract'")
        _ensure_column(conn, "career_offers", "series_id", "TEXT")
        _ensure_column(conn, "career_profiles", "driver_world_mode", "TEXT NOT NULL DEFAULT 'real'")
        _ensure_column(conn, "career_profiles", "current_date", "TEXT")
        _ensure_column(conn, "rounds", "weekend_sessions_json", "TEXT")
        _ensure_column(conn, "rounds", "quali_results_json", "TEXT")
        _ensure_column(conn, "rounds", "is_wildcard", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "rounds", "is_crown_jewel", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "championships", "is_wildcard", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "championships", "is_crown_jewel", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "championships", "crown_jewel_key", "TEXT")
        _ensure_column(conn, "championships", "joined_midseason_round", "INTEGER")
        _ensure_column(conn, "career_offers", "crown_jewel_key", "TEXT")
        _ensure_column(conn, "career_offers", "event_date", "TEXT")
        _ensure_column(conn, "career_offers", "deadline_date", "TEXT")
        _ensure_column(conn, "career_test_invites", "invite_kind", "TEXT NOT NULL DEFAULT 'factory_test'")
        _ensure_column(conn, "career_test_invites", "scheduled_date", "TEXT")
        _ensure_column(conn, "career_test_invites", "is_rental", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "career_test_invites", "booking_fee_usd", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "career_test_invites", "session_tod", "TEXT")
        _ensure_column(conn, "career_test_invites", "grid_mode", "TEXT NOT NULL DEFAULT 'same_class'")
        _ensure_column(conn, "career_profiles", "bailout_loan_balance", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "world_drivers", "is_real_driver", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "test_sessions", "career_id", "INTEGER")
        _ensure_column(conn, "session_results", "car_id", "INTEGER")
        _ensure_column(conn, "session_results", "car_class_id", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "session_results", "finish_position_in_class", "INTEGER")

        defaults = dict(DEFAULT_SETTINGS)
        defaults["iracing_docs_dir"] = str(default_iracing_docs_dir())
        defaults["iracing_install_dir"] = str(default_iracing_install_dir())
        for k, v in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, json.dumps(v)),
            )
        seed_master_data(conn)


def get_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    out = dict(DEFAULT_SETTINGS)
    for row in rows:
        try:
            out[row["key"]] = json.loads(row["value"])
        except Exception:
            out[row["key"]] = row["value"]
    return out


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )
