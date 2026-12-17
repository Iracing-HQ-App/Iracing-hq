"""Infosec tests: strict localhost-only CORS and path-traversal rejection."""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.file_safety import FileSafetyError, ensure_within_dir
from backend.main import ALLOWED_LOCAL_ORIGINS


def test_cors_restricted_to_localhost_only():
    assert "*" not in ALLOWED_LOCAL_ORIGINS
    assert all(
        origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:")
        for origin in ALLOWED_LOCAL_ORIGINS
    )


def test_ensure_within_dir_blocks_path_traversal(tmp_path: Path):
    root = tmp_path / "vault"
    root.mkdir()
    ok_file = root / "roster_a" / "car_1.tga"
    assert ensure_within_dir(ok_file, root) == ok_file.resolve()

    evil = root / ".." / ".." / "Windows" / "win.ini"
    with pytest.raises(FileSafetyError):
        ensure_within_dir(evil, root)


def test_paint_vault_endpoints_reject_traversal(api_client):
    client, _env = api_client
    r1 = client.get("/api/paint-vault/roster-preview?source=airosters&folder_name=..\\..\\Windows")
    assert r1.status_code == 400
    r2 = client.get("/api/paint-vault/tga-preview?source=airosters&folder_name=ok&tga_name=..\\secret.tga")
    assert r2.status_code == 400
