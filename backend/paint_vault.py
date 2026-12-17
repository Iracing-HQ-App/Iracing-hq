"""Local Paint Vault (Trading Paints Level 1 + 2).

- Scans Documents\\iRacing\\airosters\\ for existing rosters and .tga files.
- Imports roster.json and all referenced .tga files into local paint_vault/.
- Writes managed championship roster folders with .tga files copied and tradingpaints.txt OMITTED.
- Preserves driver numberDesign as an opaque string untouched.
- Warns by driver name and filename for any missing carTgaName .tga file.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from backend import config as cfg_mod
from backend.db import utc_now_iso
from backend.file_safety import atomic_write_json, safe_read_json


def _sanitize_folder_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name).strip().strip(".")
    return cleaned or "roster"


def _extract_drivers_list(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict):
        d = data.get("drivers", [])
        return d if isinstance(d, list) else []
    if isinstance(data, list):
        return data
    return []


def check_missing_tgas(roster_data: Any, folder: Path) -> list[dict[str, str]]:
    """Return list of {driverName, carTgaName} warnings for any missing .tga file."""
    missing: list[dict[str, str]] = []
    drivers = _extract_drivers_list(roster_data)
    for drv in drivers:
        if not isinstance(drv, dict):
            continue
        tga = (drv.get("carTgaName") or "").strip()
        if not tga:
            continue
        if not (folder / tga).exists():
            missing.append(
                {
                    "driverName": str(drv.get("driverName") or "Unknown Driver"),
                    "carTgaName": tga,
                }
            )
    return missing


def scan_airosters_folder(airosters_dir: Path) -> list[dict[str, Any]]:
    """Scan Documents\\iRacing\\airosters\\ for subfolders containing roster.json."""
    if not airosters_dir.exists() or not airosters_dir.is_dir():
        return []
    results: list[dict[str, Any]] = []
    for entry in sorted(airosters_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        roster_file = entry / "roster.json"
        if not roster_file.exists():
            continue
        try:
            data = safe_read_json(roster_file)
        except Exception as exc:
            results.append(
                {
                    "folder_name": entry.name,
                    "source_path": str(entry),
                    "error": str(exc),
                    "drivers_count": 0,
                    "tga_count": 0,
                    "missing_tgas": [],
                }
            )
            continue
        drivers = _extract_drivers_list(data)
        first = drivers[0] if drivers and isinstance(drivers[0], dict) else {}
        tga_files = [p.name for p in entry.iterdir() if p.is_file() and p.suffix.lower() == ".tga"]
        missing = check_missing_tgas(data, entry)
        results.append(
            {
                "folder_name": entry.name,
                "source_path": str(entry),
                "car_path": str(first.get("carPath") or ""),
                "car_id": int(first.get("carId") or 0),
                "drivers_count": len(drivers),
                "tga_count": len(tga_files),
                "has_tradingpaints_txt": (entry / "tradingpaints.txt").exists(),
                "missing_tgas": missing,
                "error": None,
            }
        )
    return results


def import_roster_to_vault(
    conn: sqlite3.Connection,
    source_folder: Path,
    vault_name: str | None = None,
    vault_root: Path | None = None,
) -> dict[str, Any]:
    """Copy roster.json and all referenced (and present) .tga files into permanent local paint_vault."""
    roster_file = source_folder / "roster.json"
    if not roster_file.exists():
        raise FileNotFoundError(f"roster.json not found in {source_folder}")

    data = safe_read_json(roster_file)
    drivers = _extract_drivers_list(data)
    first = drivers[0] if drivers and isinstance(drivers[0], dict) else {}
    car_path = str(first.get("carPath") or "")
    car_id = int(first.get("carId") or 0)

    display_name = (vault_name or source_folder.name).strip()
    folder_name = _sanitize_folder_name(display_name)
    vroot = vault_root if vault_root is not None else cfg_mod.PAINT_VAULT_DIR
    dest_dir = vroot / folder_name
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Write roster.json untouched (preserving opaque numberDesign strings etc.)
    atomic_write_json(dest_dir / "roster.json", data, backup=False)

    # Copy all referenced .tga files (and any extra .tga files in source folder)
    copied_tgas = 0
    referenced_tgas: set[str] = set()
    for drv in drivers:
        if not isinstance(drv, dict):
            continue
        for key in ("carTgaName", "helmetTgaName", "suitTgaName"):
            tga = (drv.get(key) or "").strip()
            if tga:
                referenced_tgas.add(tga)

    for tga_name in referenced_tgas:
        src_tga = source_folder / tga_name
        if src_tga.exists() and src_tga.is_file():
            shutil.copy2(str(src_tga), str(dest_dir / tga_name))
            copied_tgas += 1

    # Also copy any additional .tga files in source_folder for paint swapping
    for p in source_folder.iterdir():
        if p.is_file() and p.suffix.lower() == ".tga":
            target = dest_dir / p.name
            if not target.exists():
                shutil.copy2(str(p), str(target))
                copied_tgas += 1

    # Ensure tradingpaints.txt is NEVER copied into vault
    tp_file = dest_dir / "tradingpaints.txt"
    if tp_file.exists():
        tp_file.unlink()

    missing = check_missing_tgas(data, dest_dir)
    now = utc_now_iso()

    conn.execute(
        """
        INSERT INTO paint_vault_rosters (
            name, folder_name, car_path, car_id, driver_count,
            source_folder, missing_tgas_json, imported_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(folder_name) DO UPDATE SET
            name = excluded.name,
            car_path = excluded.car_path,
            car_id = excluded.car_id,
            driver_count = excluded.driver_count,
            source_folder = excluded.source_folder,
            missing_tgas_json = excluded.missing_tgas_json,
            imported_at = excluded.imported_at
        """,
        (
            display_name,
            folder_name,
            car_path,
            car_id,
            len(drivers),
            str(source_folder),
            json.dumps(missing),
            now,
        ),
    )
    row = conn.execute(
        "SELECT * FROM paint_vault_rosters WHERE folder_name = ?", (folder_name,)
    ).fetchone()
    return {
        "vault_entry": _format_vault_row(row, vroot),
        "copied_tgas": copied_tgas,
        "missing_tgas": missing,
    }


def _format_vault_row(row: sqlite3.Row, vault_root: Path | None = None) -> dict[str, Any]:
    vroot = vault_root if vault_root is not None else cfg_mod.PAINT_VAULT_DIR
    d = dict(row)
    d["missing_tgas"] = json.loads(d.pop("missing_tgas_json", "[]") or "[]")
    folder = vroot / d["folder_name"]
    d["vault_path"] = str(folder)
    d["exists_on_disk"] = folder.exists()
    if folder.exists():
        d["tga_count"] = sum(
            1 for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".tga"
        )
    else:
        d["tga_count"] = 0
    return d


def list_vault_rosters(
    conn: sqlite3.Connection,
    car_path: str | None = None,
    vault_root: Path | None = None,
) -> list[dict[str, Any]]:
    if car_path:
        rows = conn.execute(
            "SELECT * FROM paint_vault_rosters WHERE LOWER(car_path) = LOWER(?) ORDER BY name ASC",
            (car_path,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM paint_vault_rosters ORDER BY name ASC"
        ).fetchall()
    return [_format_vault_row(r, vault_root) for r in rows]


def get_vault_roster_preview(
    conn: sqlite3.Connection,
    vault_id: int,
    limit: int = 20,
    vault_root: Path | None = None,
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM paint_vault_rosters WHERE id = ?", (vault_id,)
    ).fetchone()
    if not row:
        raise KeyError(f"Vault roster {vault_id} not found")
    vroot = vault_root if vault_root is not None else cfg_mod.PAINT_VAULT_DIR
    folder = vroot / row["folder_name"]
    data = safe_read_json(folder / "roster.json")
    drivers = _extract_drivers_list(data)
    missing = check_missing_tgas(data, folder)
    return {
        "vault_entry": _format_vault_row(row, vroot),
        "total_drivers": len(drivers),
        "drivers": drivers[:limit],
        "missing_tgas": missing,
    }


def write_managed_roster_folder(
    conn: sqlite3.Connection,
    airosters_dir: Path,
    managed_folder_name: str,
    vault_roster_id: int | None,
    car_id: int,
    car_path: str,
    paint_set_vault_id: int | None = None,
    vault_root: Path | None = None,
    multiclass_classes: list[dict[str, Any]] | None = None,
    custom_drivers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Write a managed championship roster folder into Documents\\iRacing\\airosters\\.

    - Copies .tga files from the vault (or paint_set_vault_id if swapping paints).
    - OMITS tradingpaints.txt so Trading Paints cannot overwrite or purge custom liveries.
    - Preserves driver numberDesign as an opaque string untouched.
    - Single-class: carClassId = 0 on all drivers.
    - Multiclass: preserves per-driver carClassId/carId/carPath for multi-car rosters,
      or assigns balanced drivers across each selected class in multiclass_classes.
    - Returns missing .tga warnings by driver name & filename.
    """
    vroot = vault_root if vault_root is not None else cfg_mod.PAINT_VAULT_DIR
    safe_name = _sanitize_folder_name(managed_folder_name)
    dest_dir = airosters_dir / safe_name
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Remove tradingpaints.txt if a previous folder had one
    tp_file = dest_dir / "tradingpaints.txt"
    if tp_file.exists():
        tp_file.unlink()

    if custom_drivers:
        src_folder = None
        roster_data = {"drivers": list(custom_drivers)}
    elif vault_roster_id is not None:
        row = conn.execute(
            "SELECT * FROM paint_vault_rosters WHERE id = ?", (vault_roster_id,)
        ).fetchone()
        if not row:
            raise KeyError(f"Vault roster {vault_roster_id} not found")
        src_folder = vroot / row["folder_name"]
        roster_data = safe_read_json(src_folder / "roster.json")
    else:
        src_folder = None
        if multiclass_classes and len(multiclass_classes) > 1:
            roster_data = _generate_multiclass_roster(multiclass_classes)
        else:
            roster_data = _generate_default_roster(car_id=car_id, car_path=car_path)

    # Optional independent paint swap from another vault paint set
    paint_src_folder = src_folder
    swap_tgas: list[str] = []
    if paint_set_vault_id is not None and paint_set_vault_id != vault_roster_id:
        prow = conn.execute(
            "SELECT * FROM paint_vault_rosters WHERE id = ?", (paint_set_vault_id,)
        ).fetchone()
        if prow:
            paint_src_folder = vroot / prow["folder_name"]
            if paint_src_folder.exists():
                swap_tgas = sorted(
                    p.name
                    for p in paint_src_folder.iterdir()
                    if p.is_file() and p.suffix.lower() == ".tga"
                )

    drivers = _extract_drivers_list(roster_data)
    is_multi = bool(multiclass_classes and len(multiclass_classes) > 1)
    roster_has_multi_cars = len({int(d.get("carId") or 0) for d in drivers if isinstance(d, dict) and d.get("carId")}) > 1

    cleaned_drivers: list[dict[str, Any]] = []
    for idx, drv in enumerate(drivers):
        if not isinstance(drv, dict):
            continue
        item = dict(drv)
        # Preserve numberDesign untouched as an opaque string!
        if "numberDesign" in item and item["numberDesign"] is not None:
            item["numberDesign"] = str(item["numberDesign"])
        if is_multi:
            if roster_has_multi_cars:
                # Preserve multi-car roster's own carId/carPath/carClassId
                item["carId"] = int(item.get("carId") or car_id)
                item["carPath"] = str(item.get("carPath") or car_path)
                item["carClassId"] = int(item.get("carClassId") or 0)
            else:
                # Try manufacturer-accurate car matching for real-world drivers before round-robin fallback
                cls_info = None
                d_name = str(item.get("driverName") or "").strip()
                if d_name:
                    from backend.manufacturer_matching import match_manufacturer_car_id

                    allowed_cids = [int(mc["car_id"]) for mc in multiclass_classes]
                    cls_by_cid = {int(mc["car_id"]): mc for mc in multiclass_classes}
                    for bucket in ("hypercar", "gt3", "gte", "supercars", "historic_gt"):
                        m_cid, marque = match_manufacturer_car_id(
                            d_name,
                            2024,
                            bucket,
                            allowed_car_ids=allowed_cids,
                            fallback_car_id=-1,
                        )
                        if marque and m_cid in cls_by_cid:
                            cls_info = cls_by_cid[m_cid]
                            break
                if cls_info is None:
                    cls_info = multiclass_classes[idx % len(multiclass_classes)]
                item["carId"] = int(cls_info["car_id"])
                item["carPath"] = str(cls_info["car_path"])
                item["carClassId"] = int(cls_info["class_id"])
        else:
            # Single-class guardrail: carClassId = 0, matching championship car
            item["carClassId"] = 0
            item["carId"] = int(car_id)
            item["carPath"] = car_path
        if swap_tgas:
            item["carTgaName"] = swap_tgas[idx % len(swap_tgas)]
        cleaned_drivers.append(item)

    # Copy referenced .tga files into dest_dir
    copied = 0
    if paint_src_folder is not None and paint_src_folder.exists():
        for drv in cleaned_drivers:
            for key in ("carTgaName", "helmetTgaName", "suitTgaName"):
                tga = (drv.get(key) or "").strip()
                if not tga:
                    continue
                src_tga = paint_src_folder / tga
                if src_tga.exists() and src_tga.is_file():
                    shutil.copy2(str(src_tga), str(dest_dir / tga))
                    copied += 1

    final_payload = {"drivers": cleaned_drivers}
    atomic_write_json(dest_dir / "roster.json", final_payload, backup=True)

    missing = check_missing_tgas(final_payload, dest_dir)
    return {
        "managed_roster_name": safe_name,
        "dest_dir": str(dest_dir),
        "driver_count": len(cleaned_drivers),
        "copied_tgas": copied,
        "missing_tgas": missing,
        "tradingpaints_txt_omitted": not (dest_dir / "tradingpaints.txt").exists(),
    }


def _generate_default_roster(car_id: int, car_path: str) -> dict[str, Any]:
    names = [
        ("Henrik Voss", "7", 94), ("Marcus Calloway", "12", 91), ("Freya Lindqvist", "9", 89),
        ("Tomas Delacroix", "4", 87), ("Chidi Okafor", "18", 85), ("Alina Petrova", "22", 88),
        ("Jack Merrick", "3", 86), ("Sofia Marchetti", "15", 84), ("Kenji Sato", "27", 83),
        ("Dan Whitfield", "31", 81), ("Matteo Ricci", "5", 90), ("Jonas Weber", "11", 86),
        ("Theo Laurent", "14", 84), ("Kuba Nowak", "21", 82), ("Ellis Grant", "29", 80),
        ("Sander Vos", "33", 79), ("Graham Pye", "44", 78), ("Holly Brand", "51", 77),
        ("Priya Nair", "66", 76), ("Tom Beckett", "77", 75),
    ]
    colors = ["c8102e", "1c4f9c", "2fbf71", "f5a623", "8e6cc8", "e2713a", "3d9bdc", "14181d"]
    drivers = []
    for idx, (name, num, skill) in enumerate(names):
        c1 = colors[idx % len(colors)]
        drivers.append(
            {
                "driverName": name,
                "carPath": car_path,
                "carId": int(car_id),
                "carClassId": 0,
                "carNumber": num,
                "carDesign": f"0,{c1},ffffff,14181d",
                "carTgaName": "",
                "numberDesign": "0,0,ffffff,000000,000000",
                "helmetDesign": "",
                "suitDesign": "",
                "sponsor1": 0,
                "sponsor2": 0,
                "helmetTgaName": "",
                "suitTgaName": "",
                "driverAge": 26 + (idx % 14),
                "driverSkill": skill,
                "driverOptimism": 75,
                "driverAggression": 68 + (idx % 20),
                "driverSmoothness": 78,
                "strategyRiskiness": 70,
                "pitCrewSkill": 82,
                "disableCarDecals": False,
            }
        )
    return {"drivers": drivers}


def _norm_car_path(p: str | None) -> str:
    return (p or "").strip().lower().replace("\\", " ").replace("/", " ")


def read_managed_roster_drivers(airosters_dir: Path, roster_name: str) -> list[dict[str, Any]]:
    """Read drivers list from a managed roster folder (handles dict and list formats)."""
    roster_file = airosters_dir / roster_name / "roster.json"
    if not roster_file.exists():
        return []
    try:
        data = safe_read_json(roster_file)
        return [d for d in _extract_drivers_list(data) if isinstance(d, dict)]
    except Exception:
        return []


def count_roster_drivers(airosters_dir: Path, roster_name: str) -> int:
    """Return number of AI opponents in a managed roster.json."""
    return len(read_managed_roster_drivers(airosters_dir, roster_name))


def _roster_matches_car(
    drivers: list[dict[str, Any]],
    car_path: str | None,
    car_id: int | None,
) -> bool:
    target_path = _norm_car_path(car_path)
    target_id = int(car_id) if car_id else None
    for d in drivers:
        if not isinstance(d, dict):
            continue
        dp = _norm_car_path(d.get("carPath"))
        did = d.get("carId")
        if target_path and dp and dp == target_path:
            return True
        if target_id and did is not None:
            try:
                if int(did) == target_id:
                    return True
            except (TypeError, ValueError):
                pass
    return False


def list_available_rosters(
    conn: sqlite3.Connection,
    airosters_dir: Path,
    *,
    car_path: str | None = None,
    car_id: int | None = None,
    show_all: bool = False,
    vault_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Return unified list of rosters from BOTH Local Paint Vault and Documents\\iRacing\\airosters\\.

    Matches selected car via carPath (case-insensitive, slash/space-normalized) OR carId.
    When show_all=True, returns all rosters regardless of car match.
    """
    vroot = vault_root if vault_root is not None else cfg_mod.PAINT_VAULT_DIR
    unified: list[dict[str, Any]] = []
    seen_folders: set[str] = set()

    # 1. Local Paint Vault rosters
    vault_rows = conn.execute(
        "SELECT * FROM paint_vault_rosters ORDER BY name ASC"
    ).fetchall()
    for row in vault_rows:
        info = _format_vault_row(row, vroot)
        folder = Path(info["vault_path"])
        drivers: list[dict[str, Any]] = []
        if (folder / "roster.json").exists():
            try:
                drivers = _extract_drivers_list(safe_read_json(folder / "roster.json"))
            except Exception:
                drivers = []
        matched = (
            True
            if (show_all or (not car_path and not car_id))
            else _roster_matches_car(drivers, car_path, car_id)
        )
        seen_folders.add(row["folder_name"].lower())
        if row["source_folder"]:
            seen_folders.add(Path(row["source_folder"]).name.lower())
        if matched:
            car_ids_in_roster = sorted(
                {int(d["carId"]) for d in drivers if isinstance(d, dict) and d.get("carId")}
            )
            unified.append(
                {
                    "key": f"vault:{info['id']}",
                    "source": "vault",
                    "vault_id": info["id"],
                    "folder_name": info["folder_name"],
                    "name": info["name"],
                    "car_path": info["car_path"],
                    "car_id": info["car_id"],
                    "car_ids": car_ids_in_roster,
                    "is_multiclass": len(car_ids_in_roster) > 1,
                    "driver_count": info["driver_count"],
                    "tga_count": info["tga_count"],
                    "missing_tgas": info["missing_tgas"],
                }
            )

    # 2. Scanned folders in Documents\iRacing\airosters\ (skip CareerHQ_ managed folders & already-imported)
    scanned = scan_airosters_folder(airosters_dir)
    for item in scanned:
        if item.get("error"):
            continue
        fname = item["folder_name"]
        if fname.startswith("CareerHQ_") or fname.lower() in seen_folders:
            continue
        rf = Path(item["source_path"]) / "roster.json"
        try:
            drivers = _extract_drivers_list(safe_read_json(rf))
        except Exception:
            drivers = []
        matched = (
            True
            if (show_all or (not car_path and not car_id))
            else _roster_matches_car(drivers, car_path, car_id)
        )
        if matched:
            car_ids_in_roster = sorted(
                {int(d["carId"]) for d in drivers if isinstance(d, dict) and d.get("carId")}
            )
            unified.append(
                {
                    "key": f"airosters:{fname}",
                    "source": "airosters",
                    "vault_id": None,
                    "folder_name": fname,
                    "name": fname,
                    "car_path": item["car_path"],
                    "car_id": item["car_id"],
                    "car_ids": car_ids_in_roster,
                    "is_multiclass": len(car_ids_in_roster) > 1,
                    "driver_count": item["drivers_count"],
                    "tga_count": item["tga_count"],
                    "missing_tgas": item["missing_tgas"],
                }
            )

    return unified


def _generate_multiclass_roster(classes: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate a balanced multiclass AI roster (8 AI per class) across selected car classes."""
    base_names = [
        "Henrik Voss", "Marcus Calloway", "Freya Lindqvist", "Tomas Delacroix",
        "Chidi Okafor", "Alina Petrova", "Jack Merrick", "Sofia Marchetti",
        "Kenji Sato", "Dan Whitfield", "Matteo Ricci", "Jonas Weber",
        "Theo Laurent", "Kuba Nowak", "Ellis Grant", "Sander Vos",
        "Graham Pye", "Holly Brand", "Priya Nair", "Tom Beckett",
        "Lucas Meyer", "Nadia Rossi", "Owen Brooks", "Mei Lin",
        "Rafael Silva", "Anya Kowalski", "Liam Doyle", "Chloe Moreau",
        "Soren Berg", "Tessa Vance", "Hugo Costa", "Elena Novak",
    ]
    colors = ["c8102e", "1c4f9c", "2fbf71", "f5a623", "8e6cc8", "e2713a", "3d9bdc", "14181d"]
    drivers: list[dict[str, Any]] = []
    name_idx = 0
    for c_idx, cls in enumerate(classes):
        per_class = 8
        for j in range(per_class):
            dname = base_names[name_idx % len(base_names)]
            if name_idx >= len(base_names):
                dname = f"{dname} {name_idx}"
            num = str((c_idx + 1) * 100 + j + 2)
            c1 = colors[(c_idx * 2 + j) % len(colors)]
            drivers.append(
                {
                    "driverName": dname,
                    "carPath": str(cls["car_path"]),
                    "carId": int(cls["car_id"]),
                    "carClassId": int(cls["class_id"]),
                    "carNumber": num,
                    "carDesign": f"0,{c1},ffffff,14181d",
                    "carTgaName": "",
                    "numberDesign": "0,0,ffffff,000000,000000",
                    "helmetDesign": "",
                    "suitDesign": "",
                    "sponsor1": 0,
                    "sponsor2": 0,
                    "helmetTgaName": "",
                    "suitTgaName": "",
                    "driverAge": 25 + (name_idx % 15),
                    "driverSkill": 92 - (j * 2),
                    "driverOptimism": 75,
                    "driverAggression": 70 + (j % 15),
                    "driverSmoothness": 78,
                    "strategyRiskiness": 70,
                    "pitCrewSkill": 82,
                    "disableCarDecals": False,
                }
            )
            name_idx += 1
    return {"drivers": drivers}


def index_local_paints(
    airosters_dir: Path,
    vault_root: Path | None = None,
    *,
    exclude_folder: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Index all available .tga liveries across Local Paint Vault and Documents\\iRacing\\airosters\\.

    Returns a dict keyed by lowercase car_path (and string car_id) -> list of
    {tga_path, tga_name, driver_name, car_number, car_id, car_path}.
    """
    vroot = vault_root if vault_root is not None else cfg_mod.PAINT_VAULT_DIR
    by_car: dict[str, list[dict[str, Any]]] = {}
    seen_files: set[str] = set()

    roots = [r for r in (vroot, airosters_dir) if r and r.exists()]
    for root in roots:
        for folder in sorted(root.iterdir()):
            if not folder.is_dir():
                continue
            if exclude_folder and folder.name.lower() == exclude_folder.lower():
                continue
            rjson = folder / "roster.json"
            if not rjson.exists():
                continue
            try:
                data = safe_read_json(rjson)
            except Exception:
                continue
            for drv in _extract_drivers_list(data):
                tga_name = str(drv.get("carTgaName") or "").strip()
                if not tga_name:
                    continue
                tga_path = folder / tga_name
                if not tga_path.exists():
                    continue
                fkey = str(tga_path.resolve()).lower()
                if fkey in seen_files:
                    continue
                seen_files.add(fkey)
                cpath = str(drv.get("carPath") or "").strip().lower().replace("/", "\\")
                cid = str(drv.get("carId") or "").strip()
                entry = {
                    "tga_path": tga_path,
                    "tga_name": tga_name,
                    "driver_name": str(drv.get("driverName") or "").strip(),
                    "car_number": str(drv.get("carNumber") or "").strip(),
                    "car_id": cid,
                    "car_path": cpath,
                }
                if cpath:
                    by_car.setdefault(cpath, []).append(entry)
                if cid and cid != "0":
                    by_car.setdefault(f"id:{cid}", []).append(entry)
    return by_car


def auto_bind_paints_for_managed_roster(
    airosters_dir: Path,
    managed_folder_name: str,
    vault_root: Path | None = None,
) -> dict[str, Any]:
    """3-Step Auto-Binding onto a managed championship roster folder:
    1. Exact Match: match .tga by driverName (case-insensitive) or carNumber for the exact car.
    2. Same-Car Pool: assign unused real .tga liveries for that exact car model to remaining drivers.
    3. Procedural Hex Fallback: keep native roster.json hex colors if no .tga files exist for that car.
    Always omits tradingpaints.txt so Trading Paints cannot purge custom liveries.
    """
    safe_name = _sanitize_folder_name(managed_folder_name)
    dest_dir = airosters_dir / safe_name
    rjson = dest_dir / "roster.json"
    if not rjson.exists():
        raise FileNotFoundError(f"Managed roster not found: {rjson}")

    # Ensure tradingpaints.txt is absent
    tp_file = dest_dir / "tradingpaints.txt"
    if tp_file.exists():
        tp_file.unlink()

    data = safe_read_json(rjson)
    drivers = _extract_drivers_list(data)
    paint_index = index_local_paints(airosters_dir, vault_root, exclude_folder=safe_name)

    exact_matches = 0
    pool_matches = 0
    hex_fallbacks = 0
    used_tgas: set[str] = set()

    def _pool_for(drv: dict[str, Any]) -> list[dict[str, Any]]:
        cpath = str(drv.get("carPath") or "").strip().lower().replace("/", "\\")
        cid = str(drv.get("carId") or "").strip()
        seen: set[str] = set()
        out: list[dict[str, Any]] = []
        for k in (cpath, f"id:{cid}" if cid and cid != "0" else ""):
            if not k:
                continue
            for item in paint_index.get(k, []):
                fp = str(item["tga_path"])
                if fp not in seen:
                    seen.add(fp)
                    out.append(item)
        return out

    # Pass 1: Exact driverName or carNumber match
    unmatched_indices: list[int] = []
    for idx, drv in enumerate(drivers):
        pool = _pool_for(drv)
        dname = str(drv.get("driverName") or "").strip().lower()
        cnum = str(drv.get("carNumber") or "").strip()
        chosen = None
        for item in pool:
            if str(item["tga_path"]) in used_tgas:
                continue
            if dname and item["driver_name"].lower() == dname:
                chosen = item
                break
        if chosen is None and cnum:
            for item in pool:
                if str(item["tga_path"]) in used_tgas:
                    continue
                if item["car_number"] == cnum:
                    chosen = item
                    break
        if chosen is not None:
            used_tgas.add(str(chosen["tga_path"]))
            dest_tga_name = f"car_bound_{idx + 1}_{chosen['tga_name']}"
            shutil.copy2(chosen["tga_path"], dest_dir / dest_tga_name)
            drv["carTgaName"] = dest_tga_name
            exact_matches += 1
        else:
            unmatched_indices.append(idx)

    # Pass 2: Same-Car Pool assignment for remaining drivers
    for idx in unmatched_indices:
        drv = drivers[idx]
        pool = _pool_for(drv)
        chosen = next((item for item in pool if str(item["tga_path"]) not in used_tgas), None)
        if chosen is not None:
            used_tgas.add(str(chosen["tga_path"]))
            dest_tga_name = f"car_bound_{idx + 1}_{chosen['tga_name']}"
            shutil.copy2(chosen["tga_path"], dest_dir / dest_tga_name)
            drv["carTgaName"] = dest_tga_name
            pool_matches += 1
        else:
            # Step 3: Procedural Hex Fallback (keep carDesign/suitDesign/helmetDesign intact)
            hex_fallbacks += 1

    atomic_write_json(rjson, data)
    return {
        "managed_folder": safe_name,
        "total_drivers": len(drivers),
        "exact_matches": exact_matches,
        "pool_matches": pool_matches,
        "hex_fallbacks": hex_fallbacks,
    }
