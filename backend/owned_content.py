"""Owned Content scanner (V1): scans local iRacing install \\cars and \\tracks folders."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


def _scan_dir_tree(folder: Path, max_depth: int = 3) -> tuple[set[str], set[str], set[str]]:
    """Return (top_level_lower, all_rel_paths_lower, all_leaf_names_lower)."""
    if not folder.exists() or not folder.is_dir():
        return set(), set(), set()
    top: set[str] = set()
    rel_paths: set[str] = set()
    leaf_names: set[str] = set()

    def _walk(cur: Path, depth: int, prefix: str) -> None:
        if depth > max_depth:
            return
        try:
            for entry in cur.iterdir():
                if not entry.is_dir():
                    continue
                name = entry.name.lower()
                rel = f"{prefix}/{name}" if prefix else name
                if depth == 1:
                    top.add(name)
                rel_paths.add(rel)
                leaf_names.add(name)
                _walk(entry, depth + 1, rel)
        except OSError:
            return

    _walk(folder, 1, "")
    return top, rel_paths, leaf_names


def scan_installed_content(
    conn: sqlite3.Connection, install_dir: Path | str
) -> dict[str, Any]:
    """Scan <install_dir>\\cars and <install_dir>\\tracks and update `installed` flags.

    Supports single-level folders (e.g. `lotus79`) and nested folders
    (e.g. `caterham\\caterham420r`, `superformulasf23\\honda`, `mx5\\mx52016`, `stockcars2\\nextgenchevy`).
    Never overwrites user's manual `owned_override` or `hidden` flags.
    """
    base = Path(install_dir)
    cars_dir = base / "cars"
    tracks_dir = base / "tracks"

    top_cars, rel_cars, leaf_cars = _scan_dir_tree(cars_dir, max_depth=3)
    top_tracks, rel_tracks, leaf_tracks = _scan_dir_tree(tracks_dir, max_depth=2)

    car_rows = conn.execute("SELECT car_id, car_path FROM cars").fetchall()
    cars_matched = 0
    for row in car_rows:
        raw = row["car_path"].strip().lower().replace("\\", "/")
        parts = [p for p in raw.replace(" ", "/").split("/") if p]
        is_inst = 0
        if len(parts) >= 2:
            full_rel = "/".join(parts)
            rel2 = f"{parts[0]}/{parts[1]}"
            if full_rel in rel_cars or rel2 in rel_cars:
                is_inst = 1
            elif parts[-1] in leaf_cars and parts[0] in top_cars:
                is_inst = 1
            elif parts[0] in top_cars and not any(
                r.startswith(f"{parts[0]}/") for r in rel_cars
            ):
                is_inst = 1
        elif len(parts) == 1:
            if parts[0] in top_cars or parts[0] in leaf_cars:
                is_inst = 1
        cars_matched += is_inst
        conn.execute(
            "UPDATE cars SET installed = ? WHERE car_id = ?",
            (is_inst, row["car_id"]),
        )

    track_rows = conn.execute(
        "SELECT track_id, track_folder, skill_data_track_key FROM tracks"
    ).fetchall()
    tracks_matched = 0
    for row in track_rows:
        folder_key = (row["track_folder"] or "").strip().lower()
        skill_root = row["skill_data_track_key"].replace("/", "\\").split("\\")[0].lower()
        is_inst = (
            1
            if (
                (folder_key and (folder_key in top_tracks or folder_key in leaf_tracks))
                or (skill_root and skill_root in top_tracks)
            )
            else 0
        )
        tracks_matched += is_inst
        conn.execute(
            "UPDATE tracks SET installed = ? WHERE track_id = ?",
            (is_inst, row["track_id"]),
        )

    return {
        "install_dir": str(base),
        "install_dir_exists": base.exists(),
        "cars_dir_exists": cars_dir.exists(),
        "tracks_dir_exists": tracks_dir.exists(),
        "installed_cars_count": cars_matched,
        "installed_tracks_count": tracks_matched,
        "total_cars_folders_found": len(top_cars),
        "total_tracks_folders_found": len(top_tracks),
    }


def is_effective_owned(installed: int, owned_override: int | None) -> bool:
    """Resolve effective ownership: manual override wins over auto-detected install flag."""
    if owned_override is not None:
        return bool(owned_override)
    return bool(installed)
