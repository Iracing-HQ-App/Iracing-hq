"""Step 2 tests: Local Paint Vault scan, import, managed write, opaque numberDesign, missing .tga warnings."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from backend.db import db_session
from backend.paint_vault import write_managed_roster_folder


def test_paint_vault_scan_import_and_managed_write(api_client):
    client, env = api_client
    sample_roster = Path("samples/Lotus 79 Expanded F1 - 111369")
    assert sample_roster.exists()

    # Copy sample roster (including tradingpaints.txt) into isolated airosters
    dest_src = env["docs_dir"] / "airosters" / sample_roster.name
    shutil.copytree(sample_roster, dest_src)
    assert (dest_src / "tradingpaints.txt").exists()

    # 1. Scan airosters
    scan_res = client.get("/api/paint-vault/scan")
    assert scan_res.status_code == 200
    rosters = scan_res.json()["rosters"]
    assert len(rosters) == 1
    assert rosters[0]["folder_name"] == sample_roster.name
    assert rosters[0]["car_path"] == "lotus79"
    assert rosters[0]["has_tradingpaints_txt"] is True
    assert len(rosters[0]["missing_tgas"]) > 0
    # Verify missing warning contains driver name and filename
    lauda_warn = next(
        (m for m in rosters[0]["missing_tgas"] if m["driverName"] == "Nicki Lauda"), None
    )
    assert lauda_warn is not None
    assert lauda_warn["carTgaName"] == "car_551599.tga"

    # 2. Import to Vault
    imp_res = client.post(
        "/api/paint-vault/import",
        json={"folder_name": sample_roster.name},
    )
    assert imp_res.status_code == 200
    imp = imp_res.json()
    assert imp["copied_tgas"] >= 16
    vault_id = imp["vault_entry"]["id"]
    vault_folder = Path(imp["vault_entry"]["vault_path"])
    assert (vault_folder / "roster.json").exists()
    assert not (vault_folder / "tradingpaints.txt").exists()

    # 3. Write managed championship roster folder
    with db_session(env["db_path"]) as conn:
        managed = write_managed_roster_folder(
            conn=conn,
            airosters_dir=env["docs_dir"] / "airosters",
            managed_folder_name="CareerHQ_Lotus79_1978",
            vault_roster_id=vault_id,
            car_id=25,
            car_path="lotus79",
        )

    managed_dir = Path(managed["dest_dir"])
    assert managed_dir.exists()
    assert managed["tradingpaints_txt_omitted"] is True
    assert not (managed_dir / "tradingpaints.txt").exists()
    assert (managed_dir / "car_550120.tga").exists()

    # Verify opaque numberDesign strings passed through untouched and carClassId == 0
    written = json.loads((managed_dir / "roster.json").read_text(encoding="utf-8"))
    by_name = {d["driverName"]: d for d in written["drivers"]}
    assert by_name["Nicki Lauda"]["numberDesign"] == "37,0,,,"
    assert by_name["Mario Andretti"]["numberDesign"] == "0,0,f1ddb6,232323,f1ddb6"
    assert by_name["Aric Blaney"]["numberDesign"] == "45,0,#9c2217,#ffd000,#ffd000"
    assert by_name["Ricky Lindsey"]["numberDesign"] == "5"
    assert all(d["carClassId"] == 0 for d in written["drivers"])


def test_roster_preview_and_tga_thumbnail(api_client):
    """Verify full driver preview (airosters + vault), Trading Paints ID extraction, and .tga thumbnail rendering."""
    from urllib.parse import urlencode
    from backend.livery_colors import extract_tp_paint_id, render_tga_thumbnail

    assert extract_tp_paint_id("car_143974.tga") == "143974"
    assert extract_tp_paint_id("car_num_550120.tga") == "550120"
    assert extract_tp_paint_id("custom_paint.tga") is None

    client, env = api_client
    sample_roster = Path("samples/Lotus 79 Expanded F1 - 111369")
    assert sample_roster.exists()

    dest_src = env["docs_dir"] / "airosters" / sample_roster.name
    shutil.copytree(sample_roster, dest_src)

    # 1. Preview directly from airosters/ (unimported)
    qs = urlencode({"source": "airosters", "folder_name": sample_roster.name})
    res = client.get(f"/api/paint-vault/roster-preview?{qs}")
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "airosters"
    assert body["total_drivers"] == len(body["drivers"])
    assert body["total_drivers"] > 25  # Ensure all drivers returned, not truncated to 25

    with_tga = [d for d in body["drivers"] if d["tga_exists"]]
    assert len(with_tga) >= 14
    first_tga = with_tga[0]
    assert first_tga["tga_preview_url"] is not None
    assert "tga-preview" in first_tga["tga_preview_url"]
    assert first_tga["tp_paint_id"] is not None
    assert first_tga["paint_preview_url"] == f"/api/paint-vault/tp-preview/{first_tga['tp_paint_id']}"
    assert isinstance(first_tga["livery_colors"], list)
    assert len(first_tga["livery_colors"]) == 3

    # 2. Direct TGA thumbnail rendering from read-only sample RLE .tga
    sample_tga = sample_roster / "car_550120.tga"
    assert sample_tga.exists()
    thumb = render_tga_thumbnail(sample_tga, size=160)
    assert thumb is not None and thumb.exists()
    assert thumb.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

    # 3. Serve TGA preview endpoint (200 for existing, 404 for missing)
    img_qs = urlencode({
        "source": "airosters",
        "folder_name": sample_roster.name,
        "tga_name": "car_550120.tga",
    })
    img_res = client.get(f"/api/paint-vault/tga-preview?{img_qs}")
    assert img_res.status_code == 200

    miss_qs = urlencode({
        "source": "airosters",
        "folder_name": sample_roster.name,
        "tga_name": "car_does_not_exist.tga",
    })
    miss_res = client.get(f"/api/paint-vault/tga-preview?{miss_qs}")
    assert miss_res.status_code == 404

    # 4. Import to vault and preview via source=vault
    imp = client.post(
        "/api/paint-vault/import",
        json={"folder_name": sample_roster.name},
    ).json()
    vault_id = imp["vault_entry"]["id"]
    vqs = urlencode({"source": "vault", "vault_id": vault_id})
    vres = client.get(f"/api/paint-vault/roster-preview?{vqs}")
    assert vres.status_code == 200
    vbody = vres.json()
    assert vbody["source"] == "vault"
    assert vbody["total_drivers"] == body["total_drivers"]

