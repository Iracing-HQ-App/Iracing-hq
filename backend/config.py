"""Dynamic path resolution and app directories (no hardcoded usernames)."""
from __future__ import annotations

import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = APP_ROOT / "career.db"
BACKUP_DIR = APP_ROOT / "backups"
PAINT_VAULT_DIR = APP_ROOT / "paint_vault"
ASSET_CACHE_DIR = APP_ROOT / "asset_cache"
LOGS_DIR = APP_ROOT / "logs"
FRONTEND_DIST_DIR = APP_ROOT / "frontend" / "dist"


def default_iracing_docs_dir() -> Path:
    """Resolve Documents\\iRacing dynamically, supporting OneDrive Documents redirection."""
    user_profile = Path(os.environ.get("USERPROFILE", str(Path.home())))
    candidates = [
        user_profile / "Documents" / "iRacing",
        user_profile / "OneDrive" / "Documents" / "iRacing",
        Path.home() / "Documents" / "iRacing",
    ]
    for candidate in candidates:
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return user_profile / "Documents" / "iRacing"


def default_iracing_install_dir() -> Path:
    """Resolve standard iRacing install location on Windows."""
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "iRacing",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "iRacing",
        Path(r"D:\Program Files (x86)\iRacing"),
        Path(r"D:\iRacing"),
    ]
    for candidate in candidates:
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "iRacing"


def ensure_app_dirs() -> None:
    """Ensure local runtime directories exist (gitignored)."""
    for d in (BACKUP_DIR, PAINT_VAULT_DIR, ASSET_CACHE_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
