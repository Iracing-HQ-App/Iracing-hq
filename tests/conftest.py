"""Shared pytest fixtures isolating DB, backups, paint vault, and mock iRacing folders."""
from __future__ import annotations

import inspect
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.params import Query as QueryParam
from fastapi.routing import APIRoute
from pydantic import BaseModel
from starlette.routing import Match

import backend.config as cfg_mod
import backend.db as db_mod
import backend.file_safety as fs_mod


@dataclass
class _Response:
    status_code: int
    _data: Any

    def json(self) -> Any:
        return self._data


class SyncFastAPIClient:
    """Zero-socket synchronous FastAPI route client for sandbox-safe pytest runs."""

    def __init__(self, app: Any):
        self._app = app

    def _coerce(self, val: str, annotation: Any) -> Any:
        if annotation in (bool, "bool"):
            return val.lower() in ("1", "true", "yes", "on")
        if annotation in (int, "int"):
            return int(val)
        if annotation in (float, "float"):
            return float(val)
        return val

    def _iter_routes(self, routes: Any):
        for route in routes:
            if isinstance(route, APIRoute):
                yield route
            elif hasattr(route, "original_router"):
                yield from self._iter_routes(route.original_router.routes)
            elif hasattr(route, "routes"):
                yield from self._iter_routes(route.routes)

    def _request(self, method: str, url: str, json: Any = None) -> _Response:
        parts = urlsplit(url)
        path = parts.path
        qs = {k: v[0] for k, v in parse_qs(parts.query).items()}
        scope = {"type": "http", "method": method.upper(), "path": path, "root_path": ""}

        for route in self._iter_routes(self._app.routes):
            match, child_scope = route.matches(scope)
            if match != Match.FULL:
                continue
            path_params = child_scope.get("path_params", {})
            body_param_map = {
                bp.name: getattr(bp, "type_", None) or bp.field_info.annotation
                for bp in (route.dependant.body_params or [])
            }
            sig = inspect.signature(route.endpoint)
            kwargs: dict[str, Any] = {}
            for name, param in sig.parameters.items():
                ann = param.annotation
                if name in path_params:
                    kwargs[name] = path_params[name]
                elif name in body_param_map:
                    model_cls = body_param_map[name]
                    if not (isinstance(model_cls, type) and issubclass(model_cls, BaseModel)):
                        from typing import get_args
                        for arg in get_args(model_cls):
                            if isinstance(arg, type) and issubclass(arg, BaseModel):
                                model_cls = arg
                                break
                    if isinstance(model_cls, type) and issubclass(model_cls, BaseModel):
                        kwargs[name] = model_cls.model_validate(json or {})
                    else:
                        kwargs[name] = json
                elif name in qs:
                    kwargs[name] = self._coerce(qs[name], ann)
                elif isinstance(param.default, QueryParam):
                    kwargs[name] = param.default.default
                elif param.default is not inspect.Parameter.empty:
                    kwargs[name] = param.default
            try:
                result = route.endpoint(**kwargs)
                return _Response(200, jsonable_encoder(result))
            except HTTPException as exc:
                return _Response(exc.status_code, {"detail": exc.detail})
        return _Response(404, {"detail": f"No route for {method} {path}"})

    def get(self, url: str) -> _Response:
        return self._request("GET", url)

    def post(self, url: str, json: Any = None) -> _Response:
        return self._request("POST", url, json=json)

    def put(self, url: str, json: Any = None) -> _Response:
        return self._request("PUT", url, json=json)

    def patch(self, url: str, json: Any = None) -> _Response:
        return self._request("PATCH", url, json=json)

    def delete(self, url: str) -> _Response:
        return self._request("DELETE", url)


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_career.db"
    backup_dir = tmp_path / "backups"
    vault_dir = tmp_path / "paint_vault"
    asset_cache_dir = tmp_path / "asset_cache"
    docs_dir = tmp_path / "iracing_docs"
    install_dir = tmp_path / "iracing_install"

    (docs_dir / "aiseasons").mkdir(parents=True)
    (docs_dir / "airosters").mkdir(parents=True)
    (install_dir / "cars" / "lotus79").mkdir(parents=True)
    (install_dir / "cars" / "formularenault35").mkdir(parents=True)
    (install_dir / "tracks" / "brandshatch").mkdir(parents=True)
    (install_dir / "tracks" / "adelaide").mkdir(parents=True)

    sample_skill = Path("samples/skilldata.ini")
    if sample_skill.exists():
        shutil.copy2(sample_skill, docs_dir / "skilldata.ini")

    monkeypatch.setattr(cfg_mod, "DB_PATH", db_file)
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    monkeypatch.setattr(cfg_mod, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(fs_mod, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(cfg_mod, "PAINT_VAULT_DIR", vault_dir)
    monkeypatch.setattr(cfg_mod, "ASSET_CACHE_DIR", asset_cache_dir)

    db_mod.init_db(db_file)
    with db_mod.db_session(db_file) as conn:
        db_mod.set_setting(conn, "iracing_docs_dir", str(docs_dir))
        db_mod.set_setting(conn, "iracing_install_dir", str(install_dir))

    return {
        "tmp_path": tmp_path,
        "db_path": db_file,
        "backup_dir": backup_dir,
        "vault_dir": vault_dir,
        "docs_dir": docs_dir,
        "install_dir": install_dir,
    }


@pytest.fixture()
def api_client(isolated_env):
    from backend.main import app

    return SyncFastAPIClient(app), isolated_env
