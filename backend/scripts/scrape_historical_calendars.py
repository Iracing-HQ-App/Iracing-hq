"""Scrape authentic 2010-2026 real-world motorsport calendars into backend/data/historical_calendars.json.

Sources:
- Formula 1: Jolpica-F1 API (https://api.jolpi.ca/ergast/f1/{year}.json)
- IndyCar, WEC, IMSA, F2/GP2, F3/GP3, Super Formula, Supercars, GTWC Europe, ELMS:
  Wikipedia MediaWiki API (https://en.wikipedia.org/w/api.php) with polite User-Agent.
"""
from __future__ import annotations

import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
TRACKS_PATH = ROOT / "backend" / "data" / "tracks_catalog.json"
OUT_PATH = ROOT / "backend" / "data" / "historical_calendars.json"

HEADERS = {
    "User-Agent": "iRacingCareerHQ/1.1 (https://github.com/local/iracing-career-hq; motorsport calendar sync)",
    "Accept": "application/json",
}

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

# Load authoritative iRacing track display names
_TRACK_NAMES: dict[int, str] = {
    int(t["track_id"]): str(t["display_name"])
    for t in json.loads(TRACKS_PATH.read_text(encoding="utf-8"))
}


def _track_entry(
    track_id: int,
    month: int,
    day: int,
    *,
    is_substitute: bool = False,
    substitute_for: str | None = None,
    event_name: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "track_id": int(track_id),
        "track_name": _TRACK_NAMES.get(int(track_id), f"Track {track_id}"),
        "month": int(month),
        "day": int(day),
        "is_substitute": bool(is_substitute),
        "substitute_for": substitute_for if is_substitute else None,
    }
    if event_name:
        out["event_name"] = event_name
    return out


# Ordered list of (regex_pattern, track_id, is_substitute, canonical_real_name)
# Series-specific overrides are applied before this table.
VENUE_RULES: list[tuple[str, int, bool, str | None]] = [
    # --- Authentic iRacing Circuits (exact venues) ---
    (r"spa[- ]francorchamps", 523, False, None),
    (r"monza", 239, False, None),
    (r"silverstone", 341, False, None),
    (r"suzuka", 168, False, None),
    (r"interlagos|jos[eé] carlos pace", 212, False, None),
    (r"gilles villeneuve|montr[eé]al", 218, False, None),
    (r"barcelona|catalunya", 345, False, None),
    (r"red bull ring|spielberg|a1[- ]ring", 403, False, None),
    (r"hungaroring", 413, False, None),
    (r"zandvoort", 485, False, None),
    (r"imola|enzo e dino ferrari", 266, False, None),
    (r"mugello", 498, False, None),
    (r"hockenheim", 390, False, None),
    (r"n[uü]rburgring", 250, False, None),
    (r"circuit of the americas|cota|austin", 229, False, None),
    (r"miami international autodrome|miami gardens|hard rock", 539, False, None),
    (r"hermanos rodr[ií]guez|mexico city", 572, False, None),
    (r"algarve|portim[aã]o", 509, False, None),
    (r"jerez|[aá]ngel nieto", 473, False, None),
    (r"motorland|arag[oó]n", 475, False, None),
    (r"misano|marco simoncelli", 501, False, None),
    (r"magny[- ]cours", 463, False, None),
    (r"brands hatch", 145, False, None),
    (r"donington", 233, False, None),
    (r"oulton park", 180, False, None),
    (r"snetterton", 297, False, None),
    (r"knockhill", 423, False, None),
    (r"cadwell", 527, False, None),
    (r"thruxton", 532, False, None),
    (r"oschersleben", 449, False, None),
    (r"zolder", 199, False, None),
    (r"navarra", 515, False, None),
    (r"l[eé]denon", 489, False, None),
    (r"rudskogen", 451, False, None),
    (r"le mans|sarthe", 268, False, None),
    (r"fuji", 444, False, None),
    (r"motegi|twin ring", 195, False, None),
    (r"okayama", 166, False, None),
    (r"tsukuba", 324, False, None),
    # North America
    (r"daytona", 192, False, None),
    (r"sebring", 95, False, None),
    (r"watkins glen", 434, False, None),
    (r"road atlanta", 127, False, None),
    (r"road america", 596, False, None),
    (r"laguna seca", 586, False, None),
    (r"long beach", 179, False, None),
    (r"canadian tire|mosport", 144, False, None),
    (r"virginia international|vir\b", 465, False, None),
    (r"lime rock", 353, False, None),
    (r"mid[- ]ohio", 153, False, None),
    (r"barber motorsports", 46, False, None),
    (r"portland international", 536, False, None),
    (r"sonoma|infineon", 570, False, None),
    (r"detroit|belle isle", 319, False, None),
    (r"indianapolis.*road|ims road|indianapolis gp|grand prix of indianapolis|sonsio|gmr grand prix|gallagher", 448, False, None),
    (r"indianapolis motor speedway|indy 500|brickyard", 453, False, None),
    (r"gateway|world wide technology|madison", 560, False, None),
    (r"iowa speedway", 559, False, None),
    (r"milwaukee", 94, False, None),
    (r"texas motor speedway|fort worth", 357, False, None),
    (r"pocono", 277, False, None),
    (r"auto club|fontana", 225, False, None),
    (r"phoenix|ism raceway", 418, False, None),
    (r"nashville superspeedway|lebanon", 400, False, None),
    (r"homestead", 362, False, None),
    (r"kentucky speedway", 371, False, None),
    (r"kansas speedway", 214, False, None),
    (r"chicagoland", 123, False, None),
    (r"new hampshire|loudon", 131, False, None),
    (r"charlotte.*roval", 554, False, None),
    (r"charlotte", 556, False, None),
    (r"richmond", 561, False, None),
    (r"new jersey|thunderbolt", 220, False, None),
    # Australia / NZ
    (r"bathurst|mount panorama", 219, False, None),
    (r"adelaide", 580, False, None),
    (r"phillip island", 152, False, None),
    (r"sandown", 443, False, None),
    (r"winton", 439, False, None),
    (r"oran park", 202, False, None),

    # --- Clean Stand-Ins for Circuits Not in iRacing ---
    # F1 / International Street & Modern GP Circuits
    (r"monaco|monte carlo", 179, True, "Circuit de Monaco"),
    (r"albert park|melbourne", 580, True, "Albert Park Circuit"),
    (r"bahrain|sakhir", 229, True, "Bahrain International Circuit"),
    (r"jeddah|corniche", 179, True, "Jeddah Corniche Circuit"),
    (r"baku|azerbaijan", 580, True, "Baku City Circuit"),
    (r"singapore|marina bay", 179, True, "Marina Bay Street Circuit"),
    (r"las vegas strip|las vegas street", 179, True, "Las Vegas Strip Circuit"),
    (r"las vegas motor", 103, False, None),
    (r"yas marina|abu dhabi", 509, True, "Yas Marina Circuit"),
    (r"lusail|losail|qatar", 229, True, "Lusail International Circuit"),
    (r"shanghai", 229, True, "Shanghai International Circuit"),
    (r"sepang|malaysia", 444, True, "Sepang International Circuit"),
    (r"paul ricard|le castellet", 463, True, "Circuit Paul Ricard"),
    (r"sochi", 403, True, "Sochi Autodrom"),
    (r"istanbul", 509, True, "Istanbul Park"),
    (r"buddh|india", 229, True, "Buddh International Circuit"),
    (r"korea|yeongam", 444, True, "Korea International Circuit"),
    (r"valencia street", 179, True, "Valencia Street Circuit"),
    (r"valencia|ricardo tormo|cheste", 475, True, "Circuit Ricardo Tormo"),
    (r"madrid|madring", 539, True, "Madring (Madrid)"),
    # IndyCar / North America Street Circuits
    (r"st\.?\s*petersburg", 179, True, "Streets of St. Petersburg"),
    (r"toronto|exhibition place", 218, True, "Exhibition Place (Toronto)"),
    (r"nashville street|music city", 179, True, "Nashville Street Circuit"),
    (r"houston|reliant|nrg park", 179, True, "Reliant Park (Houston)"),
    (r"baltimore", 179, True, "Streets of Baltimore"),
    (r"edmonton|city centre airport", 144, True, "Edmonton City Centre Airport"),
    (r"s[aã]o paulo|anhembi", 212, True, "Anhembi Sambadrome (São Paulo)"),
    (r"thermal club", 586, True, "The Thermal Club"),
    (r"arlington", 179, True, "Streets of Arlington"),
    (r"markham", 218, True, "Streets of Markham"),
    # Super Formula (Japan)
    (r"sugo|sportsland", 324, True, "Sportsland SUGO"),
    (r"autopolis", 166, True, "Autopolis"),
    # Supercars (Australia / NZ)
    (r"sydney motorsport|eastern creek|homebush|sydney olympic", 202, True, "Sydney Motorsport Park"),
    (r"gold coast|surfers paradise", 580, True, "Surfers Paradise Street Circuit"),
    (r"townsville|reid park", 580, True, "Reid Park (Townsville)"),
    (r"newcastle", 580, True, "Newcastle Street Circuit"),
    (r"hidden valley|darwin", 439, True, "Hidden Valley Raceway"),
    (r"symmons plains|tasmania", 439, True, "Symmons Plains Raceway"),
    (r"barbagallo|wanneroo|perth", 439, True, "Wanneroo Raceway (Perth)"),
    (r"queensland|ipswich", 439, True, "Queensland Raceway"),
    (r"tailem bend|the bend", 152, True, "The Bend Motorsport Park"),
    (r"pukekohe|hamilton|taupo|hampton downs", 152, True, "New Zealand Circuit"),
    (r"albert park", 580, True, "Albert Park Circuit"),
    # European GT / Endurance
    (r"estoril", 509, True, "Autódromo do Estoril"),
    (r"vallelunga", 498, True, "Autodromo Vallelunga"),
    (r"nogaro", 463, True, "Circuit Paul Armagnac (Nogaro)"),
    (r"slovakia ring", 413, True, "Slovakia Ring"),
    (r"moscow raceway", 449, True, "Moscow Raceway"),
    (r"zandvoort", 485, False, None),
    (r"assen", 485, True, "TT Circuit Assen"),
    (r"lausitzring", 449, True, "Lausitzring"),
    (r"sachsenring", 449, True, "Sachsenring"),
    (r"norisring", 199, True, "Norisring"),
    (r"most", 451, True, "Autodrom Most"),
    (r"brno", 403, True, "Brno Circuit"),
    (r"macau|guia", 219, True, "Guia Circuit (Macau)"),
    (r"zhuhai", 166, True, "Zhuhai International Circuit"),
    (r"kyalami", 509, True, "Kyalami Grand Prix Circuit"),
]


def map_venue(
    raw_text: str,
    series_id: str,
    year: int,
    event_text: str = "",
) -> tuple[int, bool, str | None] | None:
    """Map a raw circuit/venue string to (track_id, is_substitute, substitute_for)."""
    combined = f"{raw_text} {event_text}".lower()
    combined = re.sub(r"\s+", " ", combined).strip()

    # Series-specific authentic layout overrides
    if series_id in ("fia_wec", "european_le_mans_series", "gt_world_challenge_europe"):
        if re.search(r"spa[- ]francorchamps", combined):
            return (525, False, None)  # Spa Endurance Pits
    if series_id == "gt_world_challenge_europe":
        if re.search(r"n[uü]rburgring", combined):
            return (255, False, None)  # Nurburgring BES/WEC
    if series_id == "ntt_indycar":
        if re.search(r"sonoma|infineon", combined):
            return (564 if year <= 2011 else 565, False, None)
        if re.search(r"motegi|twin ring", combined):
            # 2010 was Oval, 2011 moved to Road Course after earthquake!
            return (198 if year <= 2010 else 195, False, None)
        if re.search(r"indianapolis", combined):
            if re.search(r"road|gp|grand prix|sonsio|gmr|gallagher|harvest", combined):
                return (448, False, None)
            return (453, False, None)
    if series_id == "imsa_weathertech":
        if re.search(r"indianapolis", combined):
            return (448, False, None)
        if re.search(r"charlotte", combined):
            return (554, False, None)

    for pat, tid, is_sub, sub_for in VENUE_RULES:
        if re.search(pat, combined):
            return (tid, is_sub, sub_for)
    return None


def _clean_wikitext(s: str) -> str:
    s = re.sub(r"<ref[^>]*>.*?</ref>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<ref[^/>]*/\s*>", " ", s, flags=re.I)
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    s = re.sub(r"\{\{flagicon\|[^}]+\}\}", " ", s, flags=re.I)
    s = re.sub(r"\{\{flag\|([^|}]+)[^}]*\}\}", r"\1", s, flags=re.I)
    s = re.sub(r"\{\{dts\|([^}]+)\}\}", r"\1", s, flags=re.I)
    s = re.sub(r"\{\{nowrap\|([^}]+)\}\}", r"\1", s, flags=re.I)
    s = re.sub(r"\{\{[^}]+\}\}", " ", s)
    s = re.sub(r"\[\[(?:[^|\]]+\|)?([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("'''", "").replace("''", "").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", s).strip()


def _parse_month_day(text: str) -> tuple[int, int] | None:
    """Extract (month, day) from strings like '23 May', 'May 23', '22–23 May', '14–15 June 2024', '2024-05-23'."""
    t = text.strip()
    m_iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m_iso:
        return int(m_iso.group(2)), int(m_iso.group(3))

    # Day Month (possibly range like "22–23 May" or "28 April – 1 May") -> pick end/race day
    m_dm_range = re.search(
        r"(\d{1,2})\s*[–\-–]\s*(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b",
        t,
        flags=re.I,
    )
    if m_dm_range:
        return MONTHS[m_dm_range.group(3).lower()], int(m_dm_range.group(2))

    # Cross-month range "30 April – 2 May" -> pick end month/day
    m_cross = re.search(
        r"[–\-]\s*(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b",
        t,
        flags=re.I,
    )
    if m_cross:
        return MONTHS[m_cross.group(2).lower()], int(m_cross.group(1))

    # Month Day range "May 22–23"
    m_md_range = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+(\d{1,2})\s*[–\-]\s*(\d{1,2})\b",
        t,
        flags=re.I,
    )
    if m_md_range:
        return MONTHS[m_md_range.group(1).lower()], int(m_md_range.group(3))

    # Simple "23 May"
    m_dm = re.search(
        r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b",
        t,
        flags=re.I,
    )
    if m_dm:
        return MONTHS[m_dm.group(2).lower()], int(m_dm.group(1))

    # Simple "May 23"
    m_md = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+(\d{1,2})\b",
        t,
        flags=re.I,
    )
    if m_md:
        return MONTHS[m_md.group(1).lower()], int(m_md.group(2))

    return None


def scrape_f1(client: httpx.Client) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for year in range(2010, 2027):
        url = f"https://api.jolpi.ca/ergast/f1/{year}.json"
        try:
            resp = client.get(url, timeout=15.0)
            resp.raise_for_status()
            races = resp.json().get("MRData", {}).get("RaceTable", {}).get("Races", [])
            rounds: list[dict[str, Any]] = []
            for r in races:
                c = r.get("Circuit") or {}
                cname = str(c.get("circuitName") or "")
                loc = c.get("Location") or {}
                loc_str = f"{loc.get('locality', '')} {loc.get('country', '')}"
                rname = str(r.get("raceName") or "")
                date_str = str(r.get("date") or "")
                md = _parse_month_day(date_str)
                if not md:
                    continue
                mapped = map_venue(f"{cname} {loc_str}", "fia_formula_one", year, rname)
                if not mapped:
                    print(f"  [F1 {year}] UNMAPPED: {cname} ({loc_str}) - {rname}")
                    continue
                tid, is_sub, sub_for = mapped
                rounds.append(
                    _track_entry(
                        tid,
                        md[0],
                        md[1],
                        is_substitute=is_sub,
                        substitute_for=sub_for or (cname if is_sub else None),
                        event_name=rname,
                    )
                )
            if rounds:
                out[str(year)] = rounds
            time.sleep(0.2)
        except Exception as exc:
            print(f"  [F1 {year}] ERROR: {exc}")
    return out


class _WikiTableParser(HTMLParser):
    """Extract all wikitable rows as lists of cleaned text cells (expanding rowspans)."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._table_depth = 0
        self._in_wikitable = False
        self._cur_table: list[list[tuple[str, int]]] = []
        self._cur_row: list[tuple[str, int]] | None = None
        self._in_cell = False
        self._cell_buf: list[str] = []
        self._cell_rowspan = 1
        self._skip_depth = 0  # skip <sup class="reference"> / <style>

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "table":
            self._table_depth += 1
            cls = (attr_map.get("class") or "").lower()
            if not self._in_wikitable and "wikitable" in cls:
                self._in_wikitable = True
                self._cur_table = []
        elif self._in_wikitable and self._table_depth == 1:
            if tag == "tr":
                self._cur_row = []
            elif tag in ("td", "th") and self._cur_row is not None:
                self._in_cell = True
                self._cell_buf = []
                try:
                    self._cell_rowspan = max(1, int(attr_map.get("rowspan") or 1))
                except ValueError:
                    self._cell_rowspan = 1
            elif tag in ("sup", "style", "script") and self._in_cell:
                self._skip_depth += 1
            elif tag == "br" and self._in_cell:
                self._cell_buf.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "table":
            if self._in_wikitable and self._table_depth == 1:
                # Expand rowspans into rectangular string rows
                expanded: list[list[str]] = []
                active_spans: dict[int, tuple[str, int]] = {}
                for raw_r in self._cur_table:
                    row_out: list[str] = []
                    col = 0
                    cell_idx = 0
                    while cell_idx < len(raw_r) or col in active_spans:
                        if col in active_spans:
                            txt, rem = active_spans[col]
                            row_out.append(txt)
                            if rem <= 1:
                                del active_spans[col]
                            else:
                                active_spans[col] = (txt, rem - 1)
                            col += 1
                        elif cell_idx < len(raw_r):
                            txt, rspan = raw_r[cell_idx]
                            cell_idx += 1
                            row_out.append(txt)
                            if rspan > 1:
                                active_spans[col] = (txt, rspan - 1)
                            col += 1
                        else:
                            break
                    if row_out:
                        expanded.append(row_out)
                self.tables.append(expanded)
                self._in_wikitable = False
            self._table_depth = max(0, self._table_depth - 1)
        elif self._in_wikitable and self._table_depth == 1:
            if tag in ("sup", "style", "script") and self._skip_depth > 0:
                self._skip_depth -= 1
            elif tag in ("td", "th") and self._in_cell:
                txt = re.sub(r"\s+", " ", "".join(self._cell_buf)).strip()
                if self._cur_row is not None:
                    self._cur_row.append((txt, self._cell_rowspan))
                self._in_cell = False
            elif tag == "tr" and self._cur_row is not None:
                if self._cur_row:
                    self._cur_table.append(self._cur_row)
                self._cur_row = None

    def handle_data(self, data: str) -> None:
        if self._in_cell and self._skip_depth == 0:
            self._cell_buf.append(data)


def fetch_wiki_html(client: httpx.Client, title: str) -> str | None:
    url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "parse",
        "page": title,
        "prop": "text",
        "format": "json",
        "redirects": "1",
    }
    try:
        resp = client.get(url, params=params, timeout=15.0)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if "error" in data:
            return None
        return data.get("parse", {}).get("text", {}).get("*", "")
    except Exception:
        return None


def extract_calendar_from_html(
    html_text: str,
    series_id: str,
    year: int,
    *,
    dedup_same_weekend: bool = False,
) -> list[dict[str, Any]]:
    """Parse rendered Wikipedia calendar/schedule HTML tables into mapped iRacing rounds."""
    parser = _WikiTableParser()
    parser.feed(html_text)
    best_rounds: list[dict[str, Any]] = []

    for tbl in parser.tables:
        if len(tbl) < 3:
            continue
        headers = [h.lower() for h in tbl[0]]
        header_join = " ".join(headers)
        if not any(k in header_join for k in ("circuit", "track", "venue", "location", "race", "round")):
            continue
        if not any(k in header_join for k in ("date", "feature", "sprint", "day", "race 1", "race 2")):
            continue
        # Skip championship points/standings tables (keep combined Calendar+Results tables!)
        if "pts" in headers or "points" in headers or "pos" in headers or "pos." in headers:
            continue

        date_col = next((i for i, h in enumerate(headers) if any(k in h for k in ("date", "feature", "sprint", "race 2", "race 1"))), None)
        venue_col = next(
            (i for i, h in enumerate(headers) if any(k in h for k in ("circuit", "track", "venue", "location"))),
            None,
        )
        event_col = next(
            (i for i, h in enumerate(headers) if any(k in h for k in ("event", "race", "grand prix", "title"))),
            None,
        )

        parsed: list[dict[str, Any]] = []
        for row in tbl[1:]:
            row_join = " ".join(row).lower()
            if "cancelled" in row_join or "canceled" in row_join or "postponed" in row_join or "tba" in row_join:
                continue
            md = None
            if date_col is not None and date_col < len(row):
                md = _parse_month_day(row[date_col])
            if not md:
                for c in row:
                    md = _parse_month_day(c)
                    if md:
                        break
            if not md:
                continue

            v_text = row[venue_col] if (venue_col is not None and venue_col < len(row)) else ""
            e_text = row[event_col] if (event_col is not None and event_col < len(row)) else ""
            mapped = map_venue(v_text, series_id, year, e_text)
            if not mapped:
                mapped = map_venue(row_join, series_id, year, "")
            if not mapped:
                continue

            tid, is_sub, sub_for = mapped
            if dedup_same_weekend and parsed:
                prev = parsed[-1]
                if prev["track_id"] == tid and abs((prev["month"] * 31 + prev["day"]) - (md[0] * 31 + md[1])) <= 3:
                    continue
            parsed.append(
                _track_entry(
                    tid,
                    md[0],
                    md[1],
                    is_substitute=is_sub,
                    substitute_for=sub_for,
                    event_name=e_text[:80] if e_text else None,
                )
            )

        if len(parsed) > len(best_rounds):
            best_rounds = parsed
    return best_rounds


WIKI_SERIES_SPECS: list[tuple[str, bool, list[tuple[int, int, str]]]] = [
    # (series_id, dedup_same_weekend, [(start_yr, end_yr, page_template), ...])
    ("ntt_indycar", False, [(2010, 2026, "{y}_IndyCar_Series")]),
    (
        "fia_wec",
        True,
        [
            (2012, 2017, "{y}_FIA_World_Endurance_Championship"),
            (2018, 2018, "2018–19_FIA_World_Endurance_Championship"),
            (2019, 2019, "2019–20_FIA_World_Endurance_Championship"),
            (2020, 2020, "2019–20_FIA_World_Endurance_Championship"),
            (2021, 2026, "{y}_FIA_World_Endurance_Championship"),
        ],
    ),
    (
        "imsa_weathertech",
        True,
        [
            (2014, 2015, "{y}_United_SportsCar_Championship"),
            (2016, 2026, "{y}_IMSA_SportsCar_Championship"),
        ],
    ),
    (
        "fia_formula_2",
        True,
        [
            (2010, 2016, "{y}_GP2_Series"),
            (2017, 2026, "{y}_Formula_2_Championship"),
        ],
    ),
    (
        "gp3_series",
        True,
        [
            (2010, 2018, "{y}_GP3_Series"),
        ],
    ),
    (
        "fia_formula_3",
        True,
        [
            (2010, 2018, "{y}_GP3_Series"),
            (2019, 2026, "{y}_FIA_Formula_3_Championship"),
        ],
    ),
    (
        "super_formula",
        True,
        [
            (2010, 2012, "{y}_Formula_Nippon_Championship"),
            (2013, 2026, "{y}_Super_Formula_Championship"),
        ],
    ),
    (
        "repco_supercars",
        True,
        [
            (2010, 2010, "{y}_V8_Supercar_Championship_Series"),
            (2011, 2015, "{y}_International_V8_Supercars_Championship"),
            (2016, 2026, "{y}_Supercars_Championship"),
        ],
    ),
    (
        "gt_world_challenge_europe",
        True,
        [
            (2011, 2015, "{y}_Blancpain_Endurance_Series"),
            (2016, 2019, "{y}_Blancpain_GT_Series_Endurance_Cup"),
            (2020, 2026, "{y}_GT_World_Challenge_Europe_Endurance_Cup"),
        ],
    ),
    (
        "european_le_mans_series",
        True,
        [
            (2010, 2011, "{y}_Le_Mans_Series"),
            (2012, 2026, "{y}_European_Le_Mans_Series"),
        ],
    ),
]


def main() -> None:
    calendars: dict[str, dict[str, list[dict[str, Any]]]] = {}
    with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
        print("Scraping Formula 1 (2010-2026) via Jolpica-F1 API...")
        calendars["fia_formula_one"] = scrape_f1(client)
        print(f"  -> F1 years scraped: {len(calendars['fia_formula_one'])}")

        for series_id, dedup, ranges in WIKI_SERIES_SPECS:
            print(f"Scraping {series_id} via Wikipedia MediaWiki API...")
            series_map: dict[str, list[dict[str, Any]]] = {}
            for y_start, y_end, tpl in ranges:
                for y in range(y_start, y_end + 1):
                    page = tpl.format(y=y)
                    html_txt = fetch_wiki_html(client, page)
                    if not html_txt:
                        print(f"  [{series_id} {y}] page not found: {page}")
                        continue
                    rounds = extract_calendar_from_html(
                        html_txt, series_id, y, dedup_same_weekend=dedup
                    )
                    if len(rounds) >= 3:
                        series_map[str(y)] = rounds
                    else:
                        print(f"  [{series_id} {y}] only {len(rounds)} rounds parsed from {page}")
                    time.sleep(0.15)
            calendars[series_id] = series_map
            print(f"  -> {series_id}: {len(series_map)} years scraped")

    OUT_PATH.write_text(json.dumps(calendars, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved historical calendars to {OUT_PATH}")


if __name__ == "__main__":
    main()
