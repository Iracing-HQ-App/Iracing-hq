"""FastAPI application entrypoint for iRacing Career App V1."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import FRONTEND_DIST_DIR, ensure_app_dirs
from backend.db import db_session, get_settings, init_db
from backend.owned_content import scan_installed_content
from backend.routers import career, catalog, championships, driver_stats, marquee, paint_vault, settings, testing, weekend


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_app_dirs()
    init_db()
    # Best-effort scan of installed iRacing content on startup
    try:
        with db_session() as conn:
            cfg = get_settings(conn)
            scan_installed_content(conn, cfg["iracing_install_dir"])
    except Exception:
        pass
    yield


app = FastAPI(title="iRacing Career App V1", version="1.0.0", lifespan=lifespan)

ALLOWED_LOCAL_ORIGINS = [
    "http://127.0.0.1:8765",
    "http://localhost:8765",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_LOCAL_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Accept"],
)

app.include_router(settings.router)
app.include_router(catalog.router)
app.include_router(paint_vault.router)
app.include_router(testing.router)
app.include_router(championships.router)
app.include_router(weekend.router)
app.include_router(career.router)
app.include_router(driver_stats.router)
app.include_router(marquee.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": "1.0.0"}


# Serve built React frontend if frontend/dist exists
if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return {"detail": "Not found"}
        index = FRONTEND_DIST_DIR / "index.html"
        if index.exists():
            return FileResponse(str(index))
        return {"status": "frontend not built"}
