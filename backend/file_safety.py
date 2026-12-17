"""Safe atomic file I/O with backup-before-overwrite, OneDrive lock retries, and skilldata.ini guard."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import BACKUP_DIR


class FileSafetyError(RuntimeError):
    """Raised when a protected file is targeted or file I/O fails after retries."""


def _guard_not_skilldata(path: Path) -> None:
    if path.name.lower() == "skilldata.ini":
        raise PermissionError(
            "skilldata.ini is strictly READ-ONLY and must never be modified or deleted."
        )


def backup_file_if_exists(
    target_path: Path, backup_dir: Path | None = None
) -> Path | None:
    """Create a timestamped backup copy before overwriting a managed iRacing file."""
    if not target_path.exists():
        return None
    bdir = backup_dir if backup_dir is not None else BACKUP_DIR
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    safe_parent = target_path.parent.name.replace(" ", "_")
    dest = bdir / f"{ts}__{safe_parent}__{target_path.name}"
    shutil.copy2(str(target_path), str(dest))
    return dest


def atomic_write_bytes(
    target_path: Path,
    data: bytes,
    *,
    backup: bool = True,
    backup_dir: Path | None = None,
    retries: int = 5,
    base_delay: float = 0.1,
) -> Path | None:
    """Atomically write bytes with short retries for OneDrive/AV locks."""
    _guard_not_skilldata(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path = backup_file_if_exists(target_path, backup_dir) if backup else None

    last_err: Exception | None = None
    for attempt in range(retries):
        tmp_path: Path | None = None
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=".tmp_career_", dir=str(target_path.parent)
            )
            tmp_path = Path(tmp_name)
            try:
                os.write(fd, data)
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(str(tmp_path), str(target_path))
            return backup_path
        except (PermissionError, OSError) as exc:
            last_err = exc
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            if attempt < retries - 1:
                time.sleep(base_delay * (2**attempt))
    raise FileSafetyError(
        f"Failed to atomically write {target_path} after {retries} attempts: {last_err}"
    )


def atomic_write_json(
    target_path: Path,
    payload: Any,
    *,
    backup: bool = True,
    backup_dir: Path | None = None,
) -> Path | None:
    text = json.dumps(payload, indent="\t", ensure_ascii=False)
    return atomic_write_bytes(
        target_path,
        text.encode("utf-8"),
        backup=backup,
        backup_dir=backup_dir,
    )


def safe_read_json(path: Path) -> Any:
    """Read and parse JSON, reporting exact file path and error on failure without modifying it."""
    try:
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)
    except Exception as exc:
        raise FileSafetyError(f"Failed to parse JSON file '{path}': {exc}") from exc


def ensure_within_dir(target_path: Path, allowed_root: Path) -> Path:
    """Resolve target_path and verify it stays strictly inside allowed_root (prevents path traversal)."""
    root_res = allowed_root.resolve()
    target_res = target_path.resolve()
    try:
        target_res.relative_to(root_res)
    except ValueError as exc:
        raise FileSafetyError(
            f"Path traversal blocked: '{target_path}' is outside '{allowed_root}'."
        ) from exc
    return target_res


def safe_delete_file(
    target_path: Path,
    *,
    retries: int = 5,
    base_delay: float = 0.1,
) -> bool:
    """Delete a managed temporary file with retries. Refuses to delete skilldata.ini."""
    _guard_not_skilldata(target_path)
    if not target_path.exists():
        return False
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            target_path.unlink()
            return True
        except (PermissionError, OSError) as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(base_delay * (2**attempt))
    raise FileSafetyError(
        f"Failed to delete '{target_path}' after {retries} attempts: {last_err}"
    )
