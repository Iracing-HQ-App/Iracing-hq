"""Living Motorsport World engine: ~900 persistent fictional drivers across all 36 series, background simulation, promotions, retirements, and career histories."""
from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
from pathlib import Path
from typing import Any

from backend.db import utc_now_iso
from backend.master_data import MASTER_SERIES
from backend.series_eras import is_series_active_in_year, resolve_series_name_for_year

_REAL_DRIVERS_PATH = Path(__file__).resolve().parent / "data" / "real_drivers_catalog.json"
REAL_DRIVERS_CATALOG: list[dict[str, Any]] = (
    json.loads(_REAL_DRIVERS_PATH.read_text(encoding="utf-8"))
    if _REAL_DRIVERS_PATH.exists()
    else []
)

_SERIES_TIER_MAP: dict[str, str] = {s["series_id"]: s["license_tier"] for s in MASTER_SERIES}
_SERIES_DISC_MAP: dict[str, str] = {s["series_id"]: s["discipline"] for s in MASTER_SERIES}
_SERIES_REGION_MAP: dict[str, str] = {s["series_id"]: str(s.get("region") or "global") for s in MASTER_SERIES}


def _map_trajectory_text_to_series(text: str, default_disc: str) -> tuple[str, str] | None:
    """Map a single career_trajectory snippet (e.g. 'FIA Formula 3 Championship') to (series_id, tier)."""
    t = (text or "").lower()
    if "1967–1970 formula 1" in t or "1967-1970 formula 1" in t or "lotus 49" in t:
        return "historic_gp_1967", "C"
    if "1978–1979 formula 1" in t or "1978-1979 formula 1" in t or "lotus 79" in t:
        return "historic_gp_1979", "C"
    if "imsa gto" in t or "2005–2008 gt1" in t or "2005-2008 gt1" in t:
        return "historic_imsa_classics", "C"
    if any(k in t for k in ("formula one", "formula 1", " f1")):
        return "fia_formula_one", "A"
    if "indycar" in t:
        return "ntt_indycar", "A"
    if "formula nippon" in t or ("super formula" in t and "lights" not in t):
        return "super_formula", "A"
    if "indy nxt" in t or "indy lights" in t:
        return "indy_nxt", "B"
    if "formula 2" in t or "fia f2" in t or "gp2" in t:
        return "fia_formula_2", "A"
    if "formula v8 3.5" in t or "renault 3.5" in t or "fr3.5" in t or "world series renault" in t:
        return "world_series_formula_v8_35", "B"
    if "gp3" in t:
        return "gp3_series", "B"
    if "formula 3" in t or "fia f3" in t or "f3 euro" in t or "euroformula" in t:
        return "fia_formula_3", "B"
    if "super formula lights" in t:
        return "super_formula_lights", "B"
    if "usf pro" in t or "indy pro" in t or "pro mazda" in t:
        return "indy_pro_2000", "C"
    if "freca" in t or "frec" in t or "formula regional" in t:
        return "formula_regional_europe", "C"
    if "formula renault 2.0" in t or "formula renault eurocup" in t or "fr2.0" in t:
        return "eurocup_formula_renault", "C"
    if "usf2000" in t:
        return "usf2000", "C"
    if "formula bmw" in t or "formula abarth" in t:
        return "formula_bmw_europe", "D"
    if "f4" in t or "formula 4" in t:
        return "fia_formula_4", "D"
    if "formula ford" in t or "ff1600" in t:
        return "british_formula_ford", "D"
    if "skip barber" in t:
        return "skip_barber_national", "D"
    if "australian formula vee" in t:
        return "australian_formula_vee", "R"
    if "formula vee" in t:
        return "scca_formula_vee", "R"
    if "spec racer ford" in t:
        return "scca_spec_racer_ford", "R"
    if "mustang challenge" in t:
        return "ford_mustang_challenge", "C"
    if "radical cup" in t:
        return "radical_cup", "C"
    if "whelen euro" in t or "euronascar" in t:
        return "nascar_whelen_euro", "C"
    if "fia wec" in t or "le mans" in t or "lmp1" in t or "hypercar" in t:
        return "fia_wec", "A"
    if "imsa weathertech" in t or "alms" in t or "gtp" in t or "dpi" in t:
        return "imsa_weathertech", "A"
    if "supercars" in t or "v8 supercar" in t:
        return "repco_supercars", "A"
    if "stock car pro series" in t or ("stock car" in t and "brasil" in t):
        return "stock_car_pro_series", "A"
    if "european le mans" in t or "elms" in t or "lmp2" in t:
        return "european_le_mans_series", "B"
    if "gt world challenge" in t or "gt3" in t or "dtm" in t or "adac gt" in t or "gtd" in t:
        return "gt_world_challenge_europe", "B"
    if "supercup" in t or "carrera cup" in t:
        return "porsche_mobil1_supercup", "B"
    if "ferrari challenge" in t:
        return "ferrari_challenge", "B"
    if "tcr" in t or "wtcr" in t or "wtcc" in t:
        return "tcr_world_tour", "B"
    if "michelin pilot" in t:
        return "imsa_michelin_pilot", "C"
    if "gt4" in t:
        return "gt4_european_series", "C"
    if "mx-5" in t or "miata" in t:
        return "imsa_mx5_cup", "D"
    if "gr cup" in t:
        return "toyota_gr_cup_na", "D"
    if "clio" in t:
        return "renault_clio_cup_europe", "D"
    if "m2" in t:
        return "bmw_m2_cup", "D"
    if "caterham 420r" in t or "caterham tracksport" in t or "caterham supersport" in t or "caterham roadsport" in t:
        return "caterham_420r_cup", "C"
    if "caterham" in t:
        return "caterham_academy_uk", "R"
    return None


def parse_driver_trajectory(traj: str, default_disc: str) -> dict[int, tuple[str, str]]:
    """Parse '2018: FIA F4 (...); 2020–2022: FIA F2 (...)' into {year: (series_id, tier)}."""
    out: dict[int, tuple[str, str]] = {}
    if not traj:
        return out
    for part in traj.split(";"):
        m = re.match(r"\s*(\d{4})(?:\s*[–-]\s*(\d{4}))?\s*:\s*(.+)", part.strip())
        if not m:
            continue
        yr_start = int(m.group(1))
        yr_end = int(m.group(2)) if m.group(2) else yr_start
        mapped = _map_trajectory_text_to_series(m.group(3), default_disc)
        if mapped:
            for yr in range(yr_start, min(yr_end, yr_start + 15) + 1):
                out[yr] = mapped
    return out


def _parse_driver_positions(traj: str) -> dict[int, int]:
    """Parse '2010: Formula One (Red Bull) [P1]; 2011: ... [16th]' into {year: finish_pos}."""
    out: dict[int, int] = {}
    if not traj:
        return out
    for part in traj.split(";"):
        m = re.match(r"\s*(\d{4})(?:\s*[–-]\s*(\d{4}))?\s*:\s*(.+)", part.strip())
        if not m:
            continue
        pm = re.search(r"\[(?:P)?(\d+)(?:st|nd|rd|th)?\]", m.group(3), re.IGNORECASE)
        if not pm:
            continue
        pos = int(pm.group(1))
        yr_start = int(m.group(1))
        yr_end = int(m.group(2)) if m.group(2) else yr_start
        for yr in range(yr_start, min(yr_end, yr_start + 15) + 1):
            out[yr] = pos
    return out


_REAL_DRIVER_BY_NAME: dict[str, dict[str, Any]] = {
    rd["full_name"].lower(): rd for rd in REAL_DRIVERS_CATALOG
}
_REAL_TRAJ_BY_NAME: dict[str, dict[int, tuple[str, str]]] = {
    rd["full_name"].lower(): parse_driver_trajectory(
        rd.get("career_trajectory") or "", rd.get("discipline") or "sports_car"
    )
    for rd in REAL_DRIVERS_CATALOG
}
_REAL_POS_BY_NAME: dict[str, dict[int, int]] = {
    rd["full_name"].lower(): _parse_driver_positions(rd.get("career_trajectory") or "")
    for rd in REAL_DRIVERS_CATALOG
}


def _season_form_skill(
    full_name: str,
    year: int,
    base_peak: float,
    age: int,
    rng: random.Random,
) -> float:
    """Compute realistic season-specific AI skill for 2006-2026 based on real-world championship finish."""
    if year <= 2026:
        pos_map = _REAL_POS_BY_NAME.get(full_name.lower()) or {}
        pos = pos_map.get(year)
        if pos is None and pos_map:
            # Check nearest recorded year in same series within +/- 2 years
            traj = _REAL_TRAJ_BY_NAME.get(full_name.lower()) or {}
            cur_sid = traj.get(year, (None,))[0]
            near = [
                (abs(y - year), p)
                for y, p in pos_map.items()
                if abs(y - year) <= 2 and (cur_sid is None or traj.get(y, (None,))[0] == cur_sid)
            ]
            if near:
                near.sort(key=lambda x: x[0])
                pos = near[0][1]

        if pos is not None:
            jitter = rng.uniform(-1.0, 1.0)
            if pos == 1:
                adj = 1.5
            elif pos <= 3:
                adj = 0.0
            elif pos <= 5:
                adj = -2.5
            elif pos <= 8:
                adj = -6.0
            elif pos <= 12:
                adj = -10.5
            elif pos <= 16:
                adj = -15.0
            else:
                adj = -19.0
            return round(max(62.0, min(99.0, base_peak + adj + jitter)), 1)

    # Fallback age curve (post-2026 or drivers without recorded year finish)
    if age <= 21:
        return round(max(45.0, base_peak - rng.uniform(6.0, 14.0)), 1)
    if age >= 37:
        return round(max(55.0, base_peak - rng.uniform(2.0, 7.0)), 1)
    return round(max(48.0, base_peak - rng.uniform(0.0, 4.0)), 1)


def historical_series_for_year(
    full_name: str, year: int, *, exact_only: bool = False
) -> tuple[str, str] | None:
    """Return (series_id, tier) for a real driver in a given year from their historical trajectory."""
    traj = _REAL_TRAJ_BY_NAME.get(full_name.lower())
    if not traj:
        return None
    if year in traj:
        return traj[year]
    if exact_only:
        return None
    # Most recent recorded series <= year (or earliest within +1 year)
    past = [y for y in traj if y <= year]
    if past:
        return traj[max(past)]
    earliest = min(traj)
    if earliest - year <= 1:
        return traj[earliest]
    return None

TIER_ORDER = ["R", "D", "C", "B", "A"]
TIER_NEXT = {"R": "D", "D": "C", "C": "B", "B": "A", "A": None}
TIER_PREV = {"R": None, "D": "R", "C": "D", "B": "C", "A": "B"}

# Authentic grid sizes per series (not capped at 16-20!)
SERIES_GRID_SIZE: dict[str, int] = {
    "gt_world_challenge_europe": 36,
    "imsa_weathertech": 34,
    "fia_wec": 32,
    "european_le_mans_series": 30,
    "imsa_michelin_pilot": 30,
    "fia_formula_3": 30,
    "fia_formula_2": 22,
    "gp3_series": 24,
    "formula_regional_europe": 32,
    "formula_bmw_europe": 24,
    "historic_gp_1967": 20,
    "historic_gp_1979": 22,
    "historic_imsa_classics": 24,
    "fia_formula_4": 28,
    "gt4_european_series": 28,
    "imsa_mx5_cup": 28,
    "porsche_mobil1_supercup": 28,
    "stock_car_pro_series": 28,
    "ntt_indycar": 27,
    "ferrari_challenge": 26,
    "toyota_gr_cup_na": 26,
    "renault_clio_cup_europe": 26,
    "repco_supercars": 24,
    "nascar_whelen_euro": 24,
    "scca_formula_vee": 24,
    "scca_spec_racer_ford": 24,
    "british_formula_ford": 24,
    "caterham_academy_uk": 24,
    "caterham_420r_cup": 24,
    "ford_mustang_challenge": 24,
    "eurocup_formula_renault": 24,
    "super_formula": 22,
    "tcr_world_tour": 22,
    "bmw_m2_cup": 22,
    "radical_cup": 22,
    "usf2000": 22,
    "indy_pro_2000": 22,
    "indy_nxt": 22,
    "world_series_formula_v8_35": 22,
    "skip_barber_national": 22,
    "australian_formula_vee": 22,
    "caterham_cup_europe": 24,
    "caterham_asia_pacific": 22,
    "japanese_mx5_roadster_cup": 24,
    "european_mx5_clubsport": 24,
    "f1600_usa": 22,
    "f4_united_states": 24,
    "australian_formula_ford": 22,
    "fia_formula_one": 20,
    "super_formula_lights": 20,
}

# Realistic international name pools (by nationality code)
NAME_POOLS: list[tuple[str, list[str], list[str]]] = [
    ("GBR", ["Oliver", "Callum", "Harry", "Jack", "George", "Charlie", "Alfie", "Ethan", "Sam", "Ben", "Jamie", "Liam", "Toby", "Finley", "Max", "Archie", "Owen", "Luke", "Harvey", "Lewis", "Josh", "Freddie", "Henry", "Adam"],
     ["Brooks", "Harrison", "Fletcher", "Bennett", "Palmer", "Clarke", "Ward", "Hughes", "Barker", "Turner", "Shaw", "Cooper", "Chapman", "Whitaker", "Dawson", "Pearce", "Sutton", "Pritchard", "Barton", "Kerr", "Atkinson", "Bates", "Nolan", "Spencer"]),
    ("DEU", ["Lukas", "Finn", "Jonas", "Leon", "Niklas", "Felix", "Maximilian", "Moritz", "Tim", "Jan", "Fabian", "Tobias", "Julian", "Philipp", "Dennis", "Marvin", "Stefan", "Florian"],
     ["Weber", "Richter", "Keller", "Hoffmann", "Bauer", "Vogel", "Schulz", "Krause", "Lehmann", "Berger", "Franke", "Seidel", "Brandt", "Albrecht", "Lindner", "Hartmann", "Krüger", "Schmitt", "Wagner", "Neumann"]),
    ("ITA", ["Matteo", "Lorenzo", "Leonardo", "Andrea", "Marco", "Davide", "Alessandro", "Federico", "Riccardo", "Gabriele", "Simone", "Filippo", "Tommaso", "Edoardo", "Niccolò", "Luca"],
     ["Conti", "Moretti", "Rossi", "Esposito", "Romano", "Gallo", "Ferrari", "Rinaldi", "Lombardi", "De Luca", "Marchetti", "Ferretti", "Sartori", "Valenti", "Bellini", "Caruso", "Cattaneo", "Santoro", "Greco", "Mancini"]),
    ("FRA", ["Hugo", "Lucas", "Théo", "Nathan", "Enzo", "Clément", "Antoine", "Baptiste", "Jules", "Mathis", "Romain", "Arthur", "Sébastien", "Maxime", "Alexandre", "Julien", "Nicolas", "Quentin", "Valentin", "Pierre"],
     ["Laurent", "Moreau", "Lefèvre", "Girard", "Bonnet", "Dupont", "Lambert", "Fontaine", "Rousseau", "Chevalier", "Mercier", "Blanc", "Gauthier", "Perrin", "Marchand", "Bertrand", "Roux", "Fournier", "Morel", "Lemaire", "Dumont"]),
    ("USA", ["Tyler", "Caleb", "Mason", "Logan", "Hunter", "Connor", "Chase", "Colton", "Austin", "Wyatt", "Parker", "Blake", "Dylan", "Grant", "Cole", "Carter", "Garrett", "Tanner", "Jackson", "Bryce", "Nolan", "Gavin", "Carson", "Spencer"],
     ["Calloway", "Mercer", "Reeves", "Vance", "Galloway", "Boyd", "Snyder", "Fowler", "Harlan", "Keller", "Horton", "Vaughn", "Prescott", "Maddox", "Cross", "Strickland", "Henderson", "Whitman", "Caldwell", "Sutton", "Delaney", "Kramer", "Dalton", "Preston"]),
    ("ESP", ["Alejandro", "Daniel", "Pablo", "Adrián", "Javier", "Carlos", "Miguel", "Sergio", "David", "Álvaro", "Raúl", "Iker", "Marcos", "Hugo", "Jorge", "Rubén"],
     ["Morales", "Ortega", "Delgado", "Navarro", "Castro", "Vargas", "Molina", "Herrera", "Ramos", "Serrano", "Ibáñez", "Cortés", "Soler", "Vidal", "Rojas", "Domínguez", "Medina", "Cano"]),
    ("BRA", ["Rafael", "Gabriel", "Lucas", "Matheus", "Pedro", "Felipe", "Bruno", "Thiago", "Enzo", "Caio", "Gustavo", "Henrique", "Vinícius", "Eduardo", "Leonardo", "Guilherme"],
     ["Silva", "Oliveira", "Souza", "Costa", "Pereira", "Almeida", "Ribeiro", "Carvalho", "Mendes", "Teixeira", "Barros", "Cardoso", "Nogueira", "Ferreira", "Rocha", "Martins", "Lopes"]),
    ("JPN", ["Kenji", "Haruto", "Yuki", "Ren", "Sota", "Kaito", "Daiki", "Ryota", "Shun", "Takumi", "Kazuki", "Hiroto", "Naoki", "Tatsuya", "Kohei", "Riku", "Yuto", "Shohei", "Masato", "Tsubasa"],
     ["Takahashi", "Sato", "Suzuki", "Tanaka", "Watanabe", "Nakamura", "Kobayashi", "Yamamoto", "Kato", "Yoshida", "Sasaki", "Fujimoto", "Matsumoto", "Inoue", "Kimura", "Hayashi", "Shimizu", "Yamazaki", "Ikeda", "Hashimoto"]),
    ("AUS", ["Lachlan", "Cooper", "Riley", "Brodie", "Will", "Cameron", "Mitchell", "Zac", "Declan", "Jaxon", "Harrison", "Hamish", "Callum", "Jordan", "Dylan", "Nathan", "Ryan", "Blake", "Connor", "Toby"],
     ["McAllister", "Kerrigan", "Doyle", "Callaghan", "Fraser", "Sinclair", "Brennan", "Walsh", "Reid", "Campbell", "Morrison", "Sutherland", "MacKenzie", "Byrne", "O'Connor", "Gallagher", "Thomson", "Stewart", "Kelly", "Murphy"]),
    ("NLD", ["Noah", "Daan", "Sem", "Milan", "Bram", "Luuk", "Stijn", "Thijs", "Ruben", "Joris", "Timo", "Lars", "Jesse", "Sven", "Koen", "Rik"],
     ["van Dijk", "de Vries", "Jansen", "Bakker", "Visser", "Smit", "Meijer", "de Boer", "Mulder", "Bos", "Hendriks", "Kramer", "van den Berg", "Dekker", "Brouwer", "Kok", "Vermeer", "de Groot"]),
    ("SWE", ["Soren", "Emil", "Oscar", "Viktor", "Filip", "Elias", "Anton", "Axel", "Gustav", "Linus", "Erik", "Albin", "Hampus", "Isak"],
     ["Lindholm", "Bergström", "Ekström", "Holm", "Nyström", "Sjöberg", "Sandberg", "Lundqvist", "Engström", "Forsberg", "Blomqvist", "Lindgren", "Wallin", "Söderberg"]),
    ("CAN", ["Liam", "Nathan", "William", "Félix", "Noah", "Jacob", "Émile", "Ryan", "Zachary", "Aiden", "Owen", "Ethan", "Gabriel", "Samuel", "Olivier", "Antoine", "Logan", "Caleb"],
     ["Bouchard", "Gagnon", "Tremblay", "MacLeod", "Roy", "Côté", "Bélanger", "Pelletier", "Leblanc", "Desjardins", "Lavoie", "Morin", "Fortin", "Gagné", "Ouellet", "Bergeron", "Paquette", "Simard"]),
    ("POL", ["Tomasz", "Jakub", "Kacper", "Michał", "Mateusz", "Bartosz", "Piotr", "Dawid", "Kamil", "Filip", "Szymon", "Maciej"],
     ["Nowak", "Kowalski", "Wiśniewski", "Wójcik", "Kamiński", "Zieliński", "Szymański", "Dąbrowski", "Kozłowski", "Mazur", "Krawczyk", "Jankowski"]),
    ("NZL", ["Marcus", "Callum", "Scott", "Liam", "Shane", "Nick", "Mitch", "Brendon", "Richie", "Hayden", "Ryan", "Jaxon", "Kieran", "Hamish", "Toby"],
     ["McLaren", "Bamber", "Cassidy", "Armstrong", "Lawson", "Dixon", "Stanaway", "Heimgartner", "Paddon", "van Gisbergen", "Evans", "Wood", "Payne", "Hedges", "Sharp"]),
]

LIVERY_PALETTES = [
    "#c8102e,#ffffff,#141921",
    "#1c4f9c,#f5a623,#ffffff",
    "#169c53,#ffffff,#141921",
    "#e8521a,#141921,#ffffff",
    "#f5a623,#141921,#ffffff",
    "#0284c7,#ffffff,#0f172a",
    "#7c3aed,#e2e8f0,#141921",
    "#dc2626,#facc15,#141921",
    "#0f766e,#f8fafc,#141921",
    "#334155,#f97316,#ffffff",
    "#1d4ed8,#ef4444,#ffffff",
    "#15803d,#facc15,#141921",
]

TIER_BASE_SKILL = {
    "R": (36.0, 56.0),
    "D": (48.0, 68.0),
    "C": (58.0, 78.0),
    "B": (68.0, 88.0),
    "A": (78.0, 97.0),
}

TIER_AGE_RANGE = {
    "R": (17, 25),
    "D": (18, 28),
    "C": (19, 32),
    "B": (21, 35),
    "A": (22, 37),
}

POINTS_BY_KEY = {
    "modern_f1": [25, 18, 15, 12, 10, 8, 6, 4, 2, 1],
    "indycar": [50, 40, 35, 32, 30, 28, 26, 24, 22, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10],
    "top20_club": [30, 26, 23, 20, 18, 16, 14, 12, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1],
}


_NAME_POOL_BY_NAT: dict[str, tuple[str, list[str], list[str]]] = {
    nat: (nat, firsts, lasts) for nat, firsts, lasts in NAME_POOLS
}

# Weighted nationality pools for regional authenticity (80% regional bias, 20% international)
SERIES_NATIONALITY_BIAS: dict[str, list[str]] = {
    "caterham_cup_europe": ["FRA", "FRA", "FRA", "FRA", "GBR", "NLD", "DEU", "ESP", "ITA"],
    "caterham_academy_uk": ["GBR", "GBR", "GBR", "GBR", "NLD", "AUS", "NZL", "SWE"],
    "caterham_420r_cup": ["GBR", "GBR", "GBR", "FRA", "NLD", "DEU", "AUS"],
    "caterham_asia_pacific": ["JPN", "JPN", "JPN", "AUS", "AUS", "NZL", "GBR"],
    "japanese_mx5_roadster_cup": ["JPN", "JPN", "JPN", "JPN", "JPN", "AUS", "NZL"],
    "european_mx5_clubsport": ["NLD", "NLD", "DEU", "GBR", "FRA", "ESP", "ITA", "SWE"],
    "f1600_usa": ["USA", "USA", "USA", "USA", "CAN", "CAN", "GBR", "BRA"],
    "f4_united_states": ["USA", "USA", "USA", "USA", "CAN", "CAN", "BRA", "GBR"],
    "australian_formula_ford": ["AUS", "AUS", "AUS", "AUS", "NZL", "NZL", "GBR"],
    "australian_formula_vee": ["AUS", "AUS", "AUS", "AUS", "NZL", "NZL", "GBR"],
    "repco_supercars": ["AUS", "AUS", "AUS", "NZL", "NZL", "GBR"],
    "super_formula": ["JPN", "JPN", "JPN", "NZL", "GBR", "FRA", "DEU"],
    "super_formula_lights": ["JPN", "JPN", "JPN", "NZL", "AUS", "GBR"],
    "british_formula_ford": ["GBR", "GBR", "GBR", "GBR", "AUS", "NZL", "NLD"],
    "renault_clio_cup_europe": ["FRA", "FRA", "GBR", "ESP", "ITA", "DEU", "NLD"],
    "bmw_m2_cup": ["DEU", "DEU", "DEU", "NLD", "GBR", "FRA", "ITA", "POL"],
}

REGION_NATIONALITY_BIAS: dict[str, list[str]] = {
    "uk_europe": ["GBR", "GBR", "DEU", "FRA", "ITA", "ESP", "NLD", "SWE", "POL"],
    "north_america": ["USA", "USA", "USA", "USA", "CAN", "CAN", "BRA", "GBR"],
    "asia_pacific": ["JPN", "JPN", "AUS", "AUS", "NZL", "GBR"],
}


def _pick_regional_pool(rng: random.Random, series_id: str, attempt: int) -> tuple[str, list[str], list[str]]:
    """Pick a nationality pool biased toward the series' region, with international wildcards and fallback."""
    if attempt < 55 and rng.random() < 0.82:
        nats = SERIES_NATIONALITY_BIAS.get(series_id)
        if not nats:
            region = _SERIES_REGION_MAP.get(series_id, "global")
            nats = REGION_NATIONALITY_BIAS.get(region)
        if nats:
            chosen = rng.choice(nats)
            if chosen in _NAME_POOL_BY_NAT:
                return _NAME_POOL_BY_NAT[chosen]
    return rng.choice(NAME_POOLS)


def _gen_unique_driver(
    rng: random.Random,
    used_names: set[str],
    tier: str,
    discipline: str,
    series_id: str,
    debut_year: int,
    rookie: bool = False,
) -> dict[str, Any]:
    for attempt in range(80):
        nat, firsts, lasts = _pick_regional_pool(rng, series_id, attempt)
        fn = rng.choice(firsts)
        ln = rng.choice(lasts)
        ln = ln[0].upper() + ln[1:] if ln else ln
        full = f"{fn} {ln}"
        if full not in used_names:
            used_names.add(full)
            break
    else:
        full = f"Driver {len(used_names) + 1}"
        nat = "GBR"
        used_names.add(full)

    lo_s, hi_s = TIER_BASE_SKILL.get(tier, (45.0, 65.0))
    if rookie:
        age = rng.randint(17, 19)
        skill = round(rng.uniform(35.0, 52.0), 1)
        potential = round(min(99.0, skill + rng.uniform(12.0, 45.0)), 1)
    else:
        lo_a, hi_a = TIER_AGE_RANGE.get(tier, (18, 30))
        age = rng.randint(lo_a, hi_a)
        skill = round(rng.uniform(lo_s, hi_s), 1)
        potential = round(min(99.0, max(skill, skill + rng.uniform(2.0, 22.0))), 1)

    return {
        "full_name": full,
        "nationality": nat,
        "age": age,
        "discipline": discipline,
        "current_tier": tier,
        "assigned_series_id": series_id,
        "car_number": str(rng.randint(2, 99)),
        "skill": skill,
        "potential": potential,
        "aggression": rng.randint(35, 92),
        "livery_hex": rng.choice(LIVERY_PALETTES),
        "debut_year": debut_year,
    }


def ensure_world_seeded(conn: sqlite3.Connection, career_id: int) -> int:
    """Seed the living world (Real Drivers + Regens or Fictional) and backfill any newly added MASTER_SERIES."""
    existing = int(
        conn.execute(
            "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ?", (career_id,)
        ).fetchone()["cnt"]
    )

    prof = conn.execute(
        "SELECT start_year, current_year, driver_world_mode FROM career_profiles WHERE id = ?",
        (career_id,),
    ).fetchone()
    if not prof:
        return 0
    start_year = int(prof["start_year"])
    cur_year = int(prof["current_year"])
    world_mode = (prof["driver_world_mode"] or "real").lower()

    if existing > 0:
        # Backfill any newly added series in MASTER_SERIES that have 0 active drivers in this existing save
        seeded_sids = {
            str(r["assigned_series_id"])
            for r in conn.execute(
                "SELECT DISTINCT assigned_series_id FROM world_drivers WHERE career_id = ? AND status = 'active'",
                (career_id,),
            ).fetchall()
            if r["assigned_series_id"]
        }
        missing_series = [s for s in MASTER_SERIES if s["series_id"] not in seeded_sids]
        if not missing_series:
            return existing

        used_names: set[str] = {
            str(r["full_name"])
            for r in conn.execute(
                "SELECT full_name FROM world_drivers WHERE career_id = ?", (career_id,)
            ).fetchall()
        }
        seed_int = int(hashlib.sha256(f"world-backfill:{career_id}:{cur_year}".encode()).hexdigest()[:8], 16)
        rng = random.Random(seed_int)
        backfilled = 0
        for s in missing_series:
            sid = s["series_id"]
            tier = s["license_tier"]
            disc = s["discipline"]
            grid_n = SERIES_GRID_SIZE.get(sid, 22)
            used_nums: set[str] = set()
            for _ in range(grid_n):
                drv = _gen_unique_driver(rng, used_names, tier, disc, sid, cur_year, rookie=False)
                while drv["car_number"] in used_nums:
                    drv["car_number"] = str(rng.randint(2, 99))
                used_nums.add(drv["car_number"])
                cur = conn.execute(
                    """
                    INSERT INTO world_drivers (
                        career_id, full_name, nationality, age, discipline, current_tier,
                        assigned_series_id, car_number, skill, potential, aggression,
                        livery_hex, status, debut_year, is_real_driver
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, 0)
                    """,
                    (
                        career_id,
                        drv["full_name"],
                        drv["nationality"],
                        drv["age"],
                        drv["discipline"],
                        drv["current_tier"],
                        drv["assigned_series_id"],
                        drv["car_number"],
                        drv["skill"],
                        drv["potential"],
                        drv["aggression"],
                        drv["livery_hex"],
                        drv["debut_year"],
                    ),
                )
                driver_id = int(cur.lastrowid)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO world_series_standings (
                        career_id, season_year, series_id, driver_id,
                        position, points, wins, podiums, rounds_completed
                    ) VALUES (?, ?, ?, ?, 1, 0, 0, 0, 0)
                    """,
                    (career_id, cur_year, sid, driver_id),
                )
                backfilled += 1
            _rerank_series_standings(conn, career_id, cur_year, sid)
        return existing + backfilled

    seed_int = int(hashlib.sha256(f"world:{career_id}:{start_year}".encode()).hexdigest()[:8], 16)
    rng = random.Random(seed_int)
    used_names: set[str] = set()

    # Prepare era-matched real-world drivers placed STRICTLY into their exact historical series for start_year
    # (never steal F1 drivers into Super Formula/IndyCar or vice-versa!)
    real_by_series: dict[str, list[tuple[int, float, dict[str, Any]]]] = {}
    if world_mode == "real" and REAL_DRIVERS_CATALOG:
        for rd in REAL_DRIVERS_CATALOG:
            a_start = int(rd.get("active_start") or 2016)
            a_end = int(rd.get("active_end") or 2026)
            # Strict active window: never leak future rookies or already-retired drivers into start_year
            in_window = (a_start <= start_year <= a_end) or (start_year >= 2026 and a_end >= 2025)
            if not in_window:
                continue
            exact_hist = historical_series_for_year(rd["full_name"], start_year, exact_only=True)
            hist = exact_hist or historical_series_for_year(rd["full_name"], start_year, exact_only=False)
            has_traj = bool(_REAL_TRAJ_BY_NAME.get(rd["full_name"].lower()))
            if has_traj and not hist:
                # Driver has a real-world trajectory that hasn't reached start_year yet — wait for their real debut!
                continue
            eff_sid = hist[0] if hist else rd["primary_series_id"]
            if not eff_sid:
                continue
            exact_flag = 1 if exact_hist else 0
            peak_sk = float(rd.get("peak_skill") or 75.0)
            real_by_series.setdefault(eff_sid, []).append((exact_flag, peak_sk, rd))

        # Prioritize exact-year trajectory matches & highest-rated stars for each series
        for sid_k in real_by_series:
            real_by_series[sid_k].sort(key=lambda x: (-x[0], -x[1], x[2]["full_name"]))

    total_created = 0
    real_placed = 0
    for s in MASTER_SERIES:
        sid = s["series_id"]
        tier = s["license_tier"]
        disc = s["discipline"]
        grid_n = SERIES_GRID_SIZE.get(sid, 22)
        used_nums: set[str] = set()
        series_drivers: list[tuple[dict[str, Any], int]] = []  # (drv_dict, is_real)

        if world_mode == "real":
            candidates = [rd for _ex, _sk, rd in real_by_series.get(sid, [])]
            for rd in candidates:
                if len(series_drivers) >= grid_n:
                    break
                if rd["full_name"] in used_names:
                    continue
                used_names.add(rd["full_name"])
                age = max(17, min(42, start_year - int(rd.get("birth_year") or 1995)))
                pot = float(rd.get("peak_skill") or 75.0)
                sk = _season_form_skill(rd["full_name"], start_year, pot, age, rng)
                cnum = str(rd.get("car_number") or rng.randint(2, 99))
                while cnum in used_nums:
                    cnum = str(rng.randint(2, 99))
                used_nums.add(cnum)
                series_drivers.append(
                    (
                        {
                            "full_name": rd["full_name"],
                            "nationality": rd.get("nationality") or "GBR",
                            "age": age,
                            "discipline": disc,
                            "current_tier": tier,
                            "assigned_series_id": sid,
                            "car_number": cnum,
                            "skill": sk,
                            "potential": pot,
                            "aggression": int(rd.get("aggression") or 62),
                            "livery_hex": rd.get("livery_hex") or "#1c4f9c,#f8fafc,#141921",
                            "debut_year": min(start_year, int(rd.get("active_start") or start_year)),
                        },
                        1,
                    )
                )
                real_placed += 1

        # Backfill remaining seats with procedural fictional drivers
        while len(series_drivers) < grid_n:
            drv = _gen_unique_driver(rng, used_names, tier, disc, sid, start_year, rookie=False)
            while drv["car_number"] in used_nums:
                drv["car_number"] = str(rng.randint(2, 99))
            used_nums.add(drv["car_number"])
            series_drivers.append((drv, 0))

        for drv, is_real in series_drivers:
            cur = conn.execute(
                """
                INSERT INTO world_drivers (
                    career_id, full_name, nationality, age, discipline, current_tier,
                    assigned_series_id, car_number, skill, potential, aggression,
                    livery_hex, status, debut_year, is_real_driver
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    career_id,
                    drv["full_name"],
                    drv["nationality"],
                    drv["age"],
                    drv["discipline"],
                    drv["current_tier"],
                    drv["assigned_series_id"],
                    drv["car_number"],
                    drv["skill"],
                    drv["potential"],
                    drv["aggression"],
                    drv["livery_hex"],
                    drv["debut_year"],
                    is_real,
                ),
            )
            driver_id = int(cur.lastrowid)
            conn.execute(
                """
                INSERT OR IGNORE INTO world_series_standings (
                    career_id, season_year, series_id, driver_id,
                    position, points, wins, podiums, rounds_completed
                ) VALUES (?, ?, ?, ?, 1, 0, 0, 0, 0)
                """,
                (career_id, cur_year, sid, driver_id),
            )
            total_created += 1

    # Rank initial standings by skill order
    for s in MASTER_SERIES:
        _rerank_series_standings(conn, career_id, cur_year, s["series_id"])

    mode_note = f"{real_placed} real-world drivers + {total_created - real_placed} club/regen drivers" if world_mode == "real" else f"{total_created} fictional drivers"
    conn.execute(
        """
        INSERT INTO world_news (career_id, season_year, category, headline, created_at)
        VALUES (?, ?, 'season', ?, ?)
        """,
        (
            career_id,
            cur_year,
            f"{cur_year} Global Motorsport Season launches with {mode_note} across {len(MASTER_SERIES)} championships.",
            utc_now_iso(),
        ),
    )
    return total_created


def _rerank_series_standings(
    conn: sqlite3.Connection, career_id: int, season_year: int, series_id: str
) -> None:
    rows = conn.execute(
        """
        SELECT ws.id, ws.points, ws.wins, ws.podiums, wd.skill, wd.full_name
        FROM world_series_standings ws
        JOIN world_drivers wd ON wd.id = ws.driver_id
        WHERE ws.career_id = ? AND ws.season_year = ? AND ws.series_id = ?
        ORDER BY ws.points DESC, ws.wins DESC, ws.podiums DESC, wd.skill DESC, wd.full_name ASC
        """,
        (career_id, season_year, series_id),
    ).fetchall()
    for pos, r in enumerate(rows, start=1):
        conn.execute(
            "UPDATE world_series_standings SET position = ? WHERE id = ?",
            (pos, r["id"]),
        )


_HISTORICAL_POS_CACHE: dict[tuple[str, int], dict[str, int]] | None = None


def _get_historical_positions_map() -> dict[tuple[str, int], dict[str, int]]:
    """Build cached {(series_id, year): {driver_name_lower: real_finish_pos}} from REAL_DRIVERS_CATALOG."""
    global _HISTORICAL_POS_CACHE
    if _HISTORICAL_POS_CACHE is not None:
        return _HISTORICAL_POS_CACHE
    out: dict[tuple[str, int], dict[str, int]] = {}
    for item in REAL_DRIVERS_CATALOG:
        name = str(item.get("full_name") or "").strip().lower()
        traj = str(item.get("career_trajectory") or "")
        if not name or not traj:
            continue
        default_disc = str(item.get("discipline") or "sports_car")
        series_by_yr = parse_driver_trajectory(traj, default_disc)
        pos_by_yr = _parse_driver_positions(traj)
        for yr, pos in pos_by_yr.items():
            if yr <= 2026 and yr in series_by_yr:
                sid = series_by_yr[yr][0]
                out.setdefault((sid, yr), {})[name] = int(pos)
    _HISTORICAL_POS_CACHE = out
    return out


def simulate_world_rounds(
    conn: sqlite3.Connection,
    career_id: int,
    season_year: int,
    target_fraction: float = 1.0,
    exclude_series_ids: set[str] | None = None,
) -> int:
    """Simulate background championship rounds up to target_fraction (0.0..1.0) of each series' calendar.

    For historical years (<= 2026) in real-world mode, background series the player is NOT racing in
    resolve using authentic historical finishing positions & champions from real_drivers_catalog.json.
    """
    ensure_world_seeded(conn, career_id)
    excluded = exclude_series_ids or set()
    frac = max(0.0, min(1.0, float(target_fraction)))
    rounds_simulated = 0

    prof_row = conn.execute(
        "SELECT driver_world_mode FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    use_historical = (
        int(season_year) <= 2026
        and (not prof_row or (prof_row["driver_world_mode"] or "real") != "fictional")
    )
    hist_map = _get_historical_positions_map() if use_historical else {}

    for s in MASTER_SERIES:
        sid = s["series_id"]
        if sid in excluded:
            continue
        total_rounds = max(1, int(s.get("typical_rounds") or len(s.get("rounds") or []) or 8))
        target_rnd = max(0, int(round(total_rounds * frac)))
        if target_rnd == 0:
            continue

        entries = conn.execute(
            """
            SELECT ws.id, ws.driver_id, ws.points, ws.wins, ws.podiums, ws.rounds_completed,
                   wd.full_name, wd.skill, wd.aggression
            FROM world_series_standings ws
            JOIN world_drivers wd ON wd.id = ws.driver_id
            WHERE ws.career_id = ? AND ws.season_year = ? AND ws.series_id = ?
            """,
            (career_id, season_year, sid),
        ).fetchall()
        if not entries:
            continue

        cur_done = min(int(e["rounds_completed"]) for e in entries)
        if cur_done >= target_rnd:
            continue

        pts_table = POINTS_BY_KEY.get(s.get("points_system_key") or "modern_f1", POINTS_BY_KEY["modern_f1"])
        series_hist = hist_map.get((sid, int(season_year)), {}) if use_historical else {}
        matched_hist = sum(
            1 for e in entries if str(e["full_name"] or "").strip().lower() in series_hist
        )

        # Historical background resolution (<= 2026) when we have authentic historical standings for this series/year
        if use_historical and matched_hist >= 1:
            # Rank entries by authentic historical finishing position first, then skill
            ordered = sorted(
                entries,
                key=lambda e: (
                    series_hist.get(str(e["full_name"] or "").strip().lower(), 999),
                    -float(e["skill"]),
                ),
            )
            p1_pts = float(pts_table[0]) if pts_table else 25.0
            for final_pos, e in enumerate(ordered, start=1):
                # Realistic points curve proportional to rounds completed (target_rnd / total_rounds)
                base_per_rnd = (
                    float(pts_table[final_pos - 1])
                    if final_pos <= len(pts_table)
                    else max(0.0, (float(pts_table[-1]) * 0.5) if pts_table else 0.0)
                )
                # Slightly smooth P1/P2/P3 points so champion earns realistic ~72% of max points
                scale = 0.72 if final_pos == 1 else (0.82 if final_pos <= 3 else 0.88)
                pts = round(base_per_rnd * scale * target_rnd, 0)
                if final_pos == 1:
                    wins = max(1, int(round(target_rnd * 0.35)))
                    podiums = max(wins, int(round(target_rnd * 0.68)))
                elif final_pos == 2:
                    wins = max(0, int(round(target_rnd * 0.20)))
                    podiums = max(wins, int(round(target_rnd * 0.52)))
                elif final_pos == 3:
                    wins = max(0, int(round(target_rnd * 0.12)))
                    podiums = max(wins, int(round(target_rnd * 0.40)))
                elif final_pos <= 6:
                    wins = max(0, int(round(target_rnd * 0.05)))
                    podiums = max(wins, int(round(target_rnd * 0.18)))
                else:
                    wins = 0
                    podiums = 0
                conn.execute(
                    """
                    UPDATE world_series_standings
                    SET points = ?, wins = ?, podiums = ?, rounds_completed = ?
                    WHERE id = ?
                    """,
                    (pts, wins, podiums, target_rnd, int(e["id"])),
                )
            rounds_simulated += max(1, target_rnd - cur_done)
            _rerank_series_standings(conn, career_id, season_year, sid)
            continue

        # Dynamic simulation for 2027+ future years, fictional worlds, or uncataloged club series
        acc = {
            int(e["driver_id"]): {
                "ws_id": int(e["id"]),
                "points": float(e["points"]),
                "wins": int(e["wins"]),
                "podiums": int(e["podiums"]),
                "skill": float(e["skill"]),
                "aggression": int(e["aggression"]),
            }
            for e in entries
        }

        for rnd_num in range(cur_done + 1, target_rnd + 1):
            seed_val = int(
                hashlib.sha256(f"{career_id}:{season_year}:{sid}:{rnd_num}".encode()).hexdigest()[:8],
                16,
            )
            rng = random.Random(seed_val)
            scored = []
            for did, info in acc.items():
                # Small realistic DNF chance slightly higher for very aggressive drivers
                dnf_prob = 0.04 + max(0, info["aggression"] - 70) * 0.0015
                if rng.random() < dnf_prob:
                    perf = -100.0 + rng.random()
                else:
                    perf = info["skill"] + rng.gauss(0.0, 7.5)
                scored.append((perf, did))
            scored.sort(key=lambda x: -x[0])

            for pos, (_perf, did) in enumerate(scored, start=1):
                if pos <= len(pts_table):
                    acc[did]["points"] += float(pts_table[pos - 1])
                if pos == 1:
                    acc[did]["wins"] += 1
                if pos <= 3:
                    acc[did]["podiums"] += 1
            rounds_simulated += 1

        for did, info in acc.items():
            conn.execute(
                """
                UPDATE world_series_standings
                SET points = ?, wins = ?, podiums = ?, rounds_completed = ?
                WHERE id = ?
                """,
                (info["points"], info["wins"], info["podiums"], target_rnd, info["ws_id"]),
            )
        _rerank_series_standings(conn, career_id, season_year, sid)

    return rounds_simulated


def advance_world_year(
    conn: sqlite3.Connection,
    career_id: int,
    finished_year: int,
    next_year: int,
) -> dict[str, Any]:
    """Finish all background championships for finished_year, archive history, promote/relegate, age/retire, and draft rookies."""
    ensure_world_seeded(conn, career_id)
    # 1. Finish all 36 series to 100% for finished_year
    simulate_world_rounds(conn, career_id, finished_year, target_fraction=1.0)

    series_by_id = {s["series_id"]: s for s in MASTER_SERIES}
    series_by_tier_disc: dict[tuple[str, str], list[str]] = {}
    for s in MASTER_SERIES:
        if s.get("is_historic"):
            continue
        if not is_series_active_in_year(s, next_year):
            continue
        series_by_tier_disc.setdefault((s["license_tier"], s["discipline"]), []).append(s["series_id"])

    rng = random.Random(
        int(hashlib.sha256(f"advance:{career_id}:{next_year}".encode()).hexdigest()[:8], 16)
    )
    now = utc_now_iso()

    promotions = 0
    relegations = 0
    retirements = 0
    rookies_added = 0

    # Track per-series champions & top/bottom movers
    promoted_drivers: list[tuple[int, str, str, str]] = []  # (driver_id, old_series, new_tier, discipline)
    relegated_drivers: list[tuple[int, str, str, str]] = []

    # 2. Archive finished_year into world_driver_history & update lifetime career stats
    for s in MASTER_SERIES:
        sid = s["series_id"]
        sname = resolve_series_name_for_year(s, finished_year)
        tier = s["license_tier"]
        disc = s["discipline"]

        st_rows = conn.execute(
            """
            SELECT ws.driver_id, ws.position, ws.points, ws.wins, ws.podiums, ws.rounds_completed,
                   wd.full_name, wd.age, wd.skill
            FROM world_series_standings ws
            JOIN world_drivers wd ON wd.id = ws.driver_id
            WHERE ws.career_id = ? AND ws.season_year = ? AND ws.series_id = ?
            ORDER BY ws.position ASC
            """,
            (career_id, finished_year, sid),
        ).fetchall()

        n_grid = len(st_rows)
        for r in st_rows:
            did = int(r["driver_id"])
            pos = int(r["position"])
            conn.execute(
                """
                INSERT INTO world_driver_history (
                    career_id, driver_id, season_year, series_id, series_name,
                    license_tier, final_position, points, wins, podiums, rounds_raced
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    career_id, did, finished_year, sid, sname, tier,
                    pos, float(r["points"]), int(r["wins"]), int(r["podiums"]), int(r["rounds_completed"]),
                ),
            )
            conn.execute(
                """
                UPDATE world_drivers
                SET career_starts = career_starts + ?,
                    career_wins = career_wins + ?,
                    career_podiums = career_podiums + ?,
                    career_titles = career_titles + ?
                WHERE id = ?
                """,
                (int(r["rounds_completed"]), int(r["wins"]), int(r["podiums"]), 1 if pos == 1 else 0, did),
            )
            if pos == 1 and tier in ("B", "A", "C"):
                conn.execute(
                    """
                    INSERT INTO world_news (career_id, season_year, category, headline, driver_id, created_at)
                    VALUES (?, ?, 'champion', ?, ?, ?)
                    """,
                    (career_id, finished_year, f"{r['full_name']} wins the {finished_year} {sname} title!", did, now),
                )

            # Top 3 promote up if there's a next tier (and driver isn't ancient)
            next_t = TIER_NEXT.get(tier)
            if next_t and pos <= 3 and int(r["age"]) <= 33:
                promoted_drivers.append((did, sid, next_t, disc))
            # Bottom 2 in C/B/A risk relegation/lateral drop
            prev_t = TIER_PREV.get(tier)
            if prev_t and n_grid >= 10 and pos > n_grid - 2 and tier in ("C", "B", "A"):
                relegated_drivers.append((did, sid, prev_t, disc))

    # 3. Age all active drivers, evolve skill toward potential, and handle retirements
    active_rows = conn.execute(
        "SELECT * FROM world_drivers WHERE career_id = ? AND status = 'active'",
        (career_id,),
    ).fetchall()
    used_names = {
        r["full_name"]
        for r in conn.execute("SELECT full_name FROM world_drivers WHERE career_id = ?", (career_id,)).fetchall()
    }

    retired_ids: set[int] = set()
    for d in active_rows:
        did = int(d["id"])
        new_age = int(d["age"]) + 1
        skill = float(d["skill"])
        pot = float(d["potential"])

        # Natural skill development curve
        if new_age <= 25 and skill < pot:
            skill = min(pot, round(skill + rng.uniform(0.8, 3.2), 1))
        elif new_age >= 35:
            skill = max(35.0, round(skill - rng.uniform(0.5, 2.2), 1))

        retire_prob = 0.0
        rd_meta = _REAL_DRIVER_BY_NAME.get(d["full_name"].lower()) if d["is_real_driver"] else None
        if rd_meta and next_year <= 2026:
            real_end = int(rd_meta.get("active_end") or 2026)
            if real_end < 2026 and next_year > real_end:
                retire_prob = 1.0  # Real-world retirement year
            else:
                retire_prob = 0.0  # Still active in real life — never randomly retire early
        else:
            if new_age >= 42:
                retire_prob = 1.0
            elif new_age >= 38:
                retire_prob = 0.45
            elif new_age >= 35 and d["current_tier"] in ("R", "D"):
                retire_prob = 0.25

        if rng.random() < retire_prob:
            retired_ids.add(did)
            retirements += 1
            conn.execute(
                "UPDATE world_drivers SET age = ?, skill = ?, status = 'retired', retired_year = ? WHERE id = ?",
                (new_age, skill, finished_year, did),
            )
            if int(d["career_titles"] or 0) >= 1 or d["current_tier"] == "A":
                conn.execute(
                    """
                    INSERT INTO world_news (career_id, season_year, category, headline, driver_id, created_at)
                    VALUES (?, ?, 'retirement', ?, ?, ?)
                    """,
                    (
                        career_id,
                        next_year,
                        f"{d['full_name']} retires at age {new_age} ({d['career_titles']} titles, {d['career_wins']} wins).",
                        did,
                        now,
                    ),
                )
        else:
            conn.execute(
                "UPDATE world_drivers SET age = ?, skill = ? WHERE id = ?",
                (new_age, skill, did),
            )

    # 3b. Strictly enforce Real-World Historical Progression (2006-2026) so real drivers follow real life!
    historically_moved_ids: set[int] = set()
    if next_year <= 2026:
        for d in active_rows:
            did = int(d["id"])
            if did in retired_ids or not d["is_real_driver"]:
                continue
            hist_move = historical_series_for_year(d["full_name"], next_year, exact_only=False)
            if not hist_move:
                continue
            new_sid, new_tier = hist_move
            # Always lock this real driver during 2006-2026 so dynamic promotion/relegation never overrides real life
            historically_moved_ids.add(did)
            form_sk = _season_form_skill(d["full_name"], next_year, float(d["potential"]), int(d["age"]) + 1, rng)
            if new_sid == d["assigned_series_id"]:
                conn.execute("UPDATE world_drivers SET skill = ? WHERE id = ?", (form_sk, did))
                continue
            new_disc = _SERIES_DISC_MAP.get(new_sid, d["discipline"])
            conn.execute(
                "UPDATE world_drivers SET current_tier = ?, discipline = ?, assigned_series_id = ?, skill = ? WHERE id = ?",
                (new_tier, new_disc, new_sid, form_sk, did),
            )
            promotions += 1
            if promotions <= 16:
                old_s = series_by_id.get(d["assigned_series_id"], {})
                new_s = series_by_id.get(new_sid, {})
                old_name = resolve_series_name_for_year(old_s, finished_year) if old_s else d["assigned_series_id"]
                new_name = resolve_series_name_for_year(new_s, next_year) if new_s else new_sid
                conn.execute(
                    """
                    INSERT INTO world_news (career_id, season_year, category, headline, driver_id, created_at)
                    VALUES (?, ?, 'transfer', ?, ?, ?)
                    """,
                    (career_id, next_year, f"{d['full_name']} moves: {old_name} → {new_name} ({next_year}).", did, now),
                )

    # 4. Apply Dynamic Promotions for drivers without a scripted historical move
    for did, old_sid, new_tier, old_disc in promoted_drivers:
        if did in retired_ids or did in historically_moved_ids:
            continue
        target_disc = old_disc
        if old_disc == "formula" and new_tier in ("C", "B") and rng.random() < 0.25:
            target_disc = "sports_car"
        pool = series_by_tier_disc.get((new_tier, target_disc)) or series_by_tier_disc.get((new_tier, old_disc))
        if not pool:
            continue
        new_sid = rng.choice(pool)
        # Normalize promoted rookie's skill into the lower-mid rookie band of the new tier
        cur_drv = conn.execute(
            "SELECT skill, potential, full_name FROM world_drivers WHERE id = ?", (did,)
        ).fetchone()
        lo_new, _hi_new = TIER_BASE_SKILL.get(new_tier, (58.0, 76.0))
        norm_skill = round(
            min(float(cur_drv["potential"]), rng.uniform(lo_new, lo_new + 8.0)), 1
        )
        conn.execute(
            "UPDATE world_drivers SET current_tier = ?, discipline = ?, assigned_series_id = ?, skill = ? WHERE id = ?",
            (new_tier, target_disc, new_sid, norm_skill, did),
        )
        promotions += 1
        if promotions <= 12:
            dname = cur_drv["full_name"]
            old_name = series_by_id[old_sid]["series_name"]
            new_name = series_by_id[new_sid]["series_name"]
            conn.execute(
                """
                INSERT INTO world_news (career_id, season_year, category, headline, driver_id, created_at)
                VALUES (?, ?, 'promotion', ?, ?, ?)
                """,
                (career_id, next_year, f"{dname} promoted: {old_name} → {new_name} (Class {new_tier}).", did, now),
            )

    # 5. Apply Relegations (skip real drivers with an exact historical move this year)
    for did, _old_sid, prev_tier, old_disc in relegated_drivers:
        if did in retired_ids or did in historically_moved_ids:
            continue
        pool = series_by_tier_disc.get((prev_tier, old_disc))
        if not pool:
            continue
        new_sid = rng.choice(pool)
        conn.execute(
            "UPDATE world_drivers SET current_tier = ?, assigned_series_id = ? WHERE id = ?",
            (prev_tier, new_sid, did),
        )
        relegations += 1

    # 6. Proactively debut real-world drivers for next_year (2006-2026) into their exact real-life debut series!
    prof_mode = conn.execute(
        "SELECT driver_world_mode FROM career_profiles WHERE id = ?", (career_id,)
    ).fetchone()
    world_mode = (prof_mode["driver_world_mode"] or "real").lower() if prof_mode else "real"
    if world_mode == "real" and REAL_DRIVERS_CATALOG and next_year <= 2026:
        for rd in REAL_DRIVERS_CATALOG:
            if rd["full_name"] in used_names:
                continue
            traj = _REAL_TRAJ_BY_NAME.get(rd["full_name"].lower()) or {}
            first_traj_yr = min(traj) if traj else None
            act_start = int(rd.get("active_start") or 0)
            debut_trigger = (first_traj_yr == next_year) or (act_start == next_year)
            if not debut_trigger:
                continue
            hist = historical_series_for_year(rd["full_name"], next_year, exact_only=False)
            if hist:
                target_sid, target_tier = hist
                target_disc = _SERIES_DISC_MAP.get(target_sid, rd.get("discipline") or "formula")
            else:
                target_sid = rd.get("primary_series_id") or "fia_formula_4"
                target_tier = _SERIES_TIER_MAP.get(target_sid, rd.get("peak_tier") or "D")
                target_disc = _SERIES_DISC_MAP.get(target_sid, rd.get("discipline") or "formula")
            if target_sid not in series_by_id:
                continue

            # If target series is already at capacity, replace one fictional regen so the real driver always enters on time
            target_n = SERIES_GRID_SIZE.get(target_sid, 22)
            cur_n = conn.execute(
                "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ? AND status = 'active' AND assigned_series_id = ?",
                (career_id, target_sid),
            ).fetchone()["cnt"]
            if int(cur_n) >= target_n:
                fict = conn.execute(
                    """
                    SELECT id FROM world_drivers
                    WHERE career_id = ? AND status = 'active' AND assigned_series_id = ? AND is_real_driver = 0
                    ORDER BY skill ASC LIMIT 1
                    """,
                    (career_id, target_sid),
                ).fetchone()
                if fict:
                    conn.execute(
                        "UPDATE world_drivers SET status = 'retired', retired_year = ? WHERE id = ?",
                        (finished_year, fict["id"]),
                    )

            used_names.add(rd["full_name"])
            age = max(16, min(35, next_year - int(rd.get("birth_year") or (next_year - 18))))
            pot = float(rd.get("peak_skill") or 78.0)
            sk = round(max(45.0, pot - rng.uniform(6.0, 14.0)), 1)
            conn.execute(
                """
                INSERT INTO world_drivers (
                    career_id, full_name, nationality, age, discipline, current_tier,
                    assigned_series_id, car_number, skill, potential, aggression,
                    livery_hex, status, debut_year, is_real_driver
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, 1)
                """,
                (
                    career_id, rd["full_name"], rd.get("nationality") or "GBR", age,
                    target_disc, target_tier, target_sid, str(rd.get("car_number") or rng.randint(2, 99)),
                    sk, pot, int(rd.get("aggression") or 62),
                    rd.get("livery_hex") or "#1c4f9c,#f8fafc,#141921", next_year,
                ),
            )
            rookies_added += 1

    # 6b. Top up any remaining under-strength series with fictional regens
    for s in MASTER_SERIES:
        sid = s["series_id"]
        target_n = SERIES_GRID_SIZE.get(sid, 22)
        cur_n = conn.execute(
            "SELECT COUNT(*) AS cnt FROM world_drivers WHERE career_id = ? AND status = 'active' AND assigned_series_id = ?",
            (career_id, sid),
        ).fetchone()["cnt"]
        shortfall = max(0, target_n - int(cur_n))
        for _ in range(shortfall):
            drv = _gen_unique_driver(
                rng, used_names, s["license_tier"], s["discipline"], sid, next_year,
                rookie=(s["license_tier"] == "R"),
            )
            conn.execute(
                """
                INSERT INTO world_drivers (
                    career_id, full_name, nationality, age, discipline, current_tier,
                    assigned_series_id, car_number, skill, potential, aggression,
                    livery_hex, status, debut_year, is_real_driver
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, 0)
                """,
                (
                    career_id, drv["full_name"], drv["nationality"], drv["age"],
                    drv["discipline"], drv["current_tier"], drv["assigned_series_id"],
                    drv["car_number"], drv["skill"], drv["potential"], drv["aggression"],
                    drv["livery_hex"], drv["debut_year"],
                ),
            )
            rookies_added += 1

    # 7. Seed next_year world_series_standings for all active drivers
    all_active = conn.execute(
        "SELECT id, assigned_series_id FROM world_drivers WHERE career_id = ? AND status = 'active'",
        (career_id,),
    ).fetchall()
    for d in all_active:
        conn.execute(
            """
            INSERT OR IGNORE INTO world_series_standings (
                career_id, season_year, series_id, driver_id,
                position, points, wins, podiums, rounds_completed
            ) VALUES (?, ?, ?, ?, 1, 0, 0, 0, 0)
            """,
            (career_id, next_year, d["assigned_series_id"], d["id"]),
        )
    for s in MASTER_SERIES:
        _rerank_series_standings(conn, career_id, next_year, s["series_id"])

    return {
        "finished_year": finished_year,
        "next_year": next_year,
        "promotions": promotions,
        "relegations": relegations,
        "retirements": retirements,
        "rookies_added": rookies_added,
    }


def get_series_drivers_for_roster(
    conn: sqlite3.Connection,
    career_id: int,
    series_id: str | None,
    car_id: int,
    car_path: str,
    car_tier: str = "R",
    career_discipline: str = "sports_car",
    multiclass_classes: list[dict[str, Any]] | None = None,
    teammate_driver_id: int | None = None,
) -> list[dict[str, Any]]:
    """Build an iRacing-ready AI roster list directly from living World Pool drivers (single or multiclass)."""
    ensure_world_seeded(conn, career_id)

    def _to_roster_entry(
        r: sqlite3.Row,
        idx: int,
        c_id: int,
        c_path: str,
        c_class_id: int,
        used_nums: set[str],
        override_hex: str | None = None,
    ) -> dict[str, Any]:
        cnum = str(r["car_number"] or idx + 1)
        while cnum in used_nums:
            cnum = str((int(cnum) % 98) + 2) if cnum.isdigit() else str(idx + 10)
        used_nums.add(cnum)
        raw_hex = override_hex or r["livery_hex"] or "e8521a,ffffff,141921"
        hexes = [h.strip().lstrip("#") for h in raw_hex.split(",")]
        while len(hexes) < 3:
            hexes.append("141921")
        return {
            "driverName": r["full_name"],
            "carNumber": cnum,
            "carDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
            "suitDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
            "helmetDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
            "numberDesign": "0,0,ffffff,141921,ffffff",
            "driverSkill": max(1, min(125, int(round(float(r["skill"]))))),
            "driverAggression": max(1, min(100, int(r["aggression"]))),
            "driverOptimism": 55,
            "driverSmoothness": 65,
            "pitCrewSkill": 60,
            "strategyRiskiness": 50,
            "carId": int(c_id),
            "carPath": c_path,
            "carClassId": int(c_class_id),
            "rowIndex": idx - 1,
            "id": 9700 + idx,
        }

    used_nums: set[str] = {"1"}
    used_dids: set[int] = set()
    drivers: list[dict[str, Any]] = []

    # Ensure official Contract Teammate is included in user's class with matching team livery
    if teammate_driver_id is not None:
        tm = conn.execute(
            "SELECT * FROM world_drivers WHERE id = ? AND career_id = ?",
            (teammate_driver_id, career_id),
        ).fetchone()
        if tm:
            used_dids.add(int(tm["id"]))
            u_cls = int(multiclass_classes[0]["class_id"]) if multiclass_classes else 0
            drivers.append(
                _to_roster_entry(
                    tm, 1, car_id, car_path, u_cls, used_nums, override_hex="#2276c3,#ffffff,#e8521a"
                )
            )

    # Multiclass: populate each class from living World Pool drivers
    if multiclass_classes and len(multiclass_classes) > 1:
        per_class = max(6, min(14, 36 // len(multiclass_classes)))
        pool = conn.execute(
            """
            SELECT * FROM world_drivers
            WHERE career_id = ? AND status = 'active'
            ORDER BY
                CASE WHEN assigned_series_id = ? THEN 0
                     WHEN discipline = ? THEN 1
                     ELSE 2 END,
                skill DESC
            """,
            (career_id, series_id or "", career_discipline),
        ).fetchall()
        pool_iter = [r for r in pool if int(r["id"]) not in used_dids]
        cursor = 0
        for cls in multiclass_classes:
            cls_id = int(cls["class_id"])
            c_id = int(cls["car_id"])
            c_path = str(cls["car_path"])
            needed = per_class - (1 if (teammate_driver_id and cls_id == int(multiclass_classes[0]["class_id"])) else 0)
            for _ in range(needed):
                if cursor >= len(pool_iter):
                    break
                r = pool_iter[cursor]
                cursor += 1
                used_dids.add(int(r["id"]))
                drivers.append(
                    _to_roster_entry(r, len(drivers) + 1, c_id, c_path, cls_id, used_nums)
                )
        return drivers

    # Single-class: pull living drivers assigned to this series (or tier+discipline fallback)
    rows = []
    if series_id:
        rows = conn.execute(
            """
            SELECT * FROM world_drivers
            WHERE career_id = ? AND status = 'active' AND assigned_series_id = ?
            ORDER BY skill DESC LIMIT 58
            """,
            (career_id, series_id),
        ).fetchall()
    if not rows:
        rows = conn.execute(
            """
            SELECT * FROM world_drivers
            WHERE career_id = ? AND status = 'active'
              AND current_tier = ? AND discipline = ?
            ORDER BY skill DESC LIMIT 24
            """,
            (career_id, car_tier, career_discipline),
        ).fetchall()
    if not rows:
        rows = conn.execute(
            "SELECT * FROM world_drivers WHERE career_id = ? AND status = 'active' ORDER BY skill DESC LIMIT 20",
            (career_id,),
        ).fetchall()

    for r in rows:
        if int(r["id"]) in used_dids:
            continue
        used_dids.add(int(r["id"]))
        drivers.append(
            _to_roster_entry(r, len(drivers) + 1, car_id, car_path, 0, used_nums)
        )
    return drivers


def build_career_rivalry_map(
    conn: sqlite3.Connection, career_id: int
) -> dict[str, dict[str, int]]:
    """Map lowercase driver_name -> {races_together, player_ahead, driver_ahead} across all Career races."""
    rows = conn.execute(
        """
        SELECT LOWER(ai.driver_name) AS dkey, p.position AS player_pos, ai.position AS driver_pos
        FROM session_results p
        JOIN session_results ai ON ai.session_id = p.session_id
        JOIN sessions s ON s.id = p.session_id
        JOIN championships ch ON ch.id = p.championship_id
        WHERE ch.career_id = ? AND s.session_type = 6
          AND p.is_player = 1 AND ai.is_player = 0
        """,
        (career_id,),
    ).fetchall()
    out: dict[str, dict[str, int]] = {}
    for r in rows:
        k = r["dkey"]
        entry = out.setdefault(k, {"races_together": 0, "player_ahead": 0, "driver_ahead": 0})
        entry["races_together"] += 1
        if int(r["player_pos"]) < int(r["driver_pos"]):
            entry["player_ahead"] += 1
        elif int(r["driver_pos"]) < int(r["player_pos"]):
            entry["driver_ahead"] += 1
    return out


def _parse_historical_season_records(
    full_name: str,
    cutoff_year: int,
    existing_sim_years: set[int],
) -> list[dict[str, Any]]:
    """Parse real-world pre-career season records strictly BEFORE cutoff_year (zero future spoilers)."""
    rd = _REAL_DRIVER_BY_NAME.get(full_name.strip().lower())
    if not rd:
        return []
    traj = str(rd.get("career_trajectory") or "")
    if not traj:
        return []

    records: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, str]] = set()
    for part in traj.split(";"):
        m = re.match(r"\s*(\d{4})(?:\s*[–-]\s*(\d{4}))?\s*:\s*(.+)", part.strip())
        if not m:
            continue
        yr_start = int(m.group(1))
        yr_end = int(m.group(2)) if m.group(2) else yr_start
        rest = m.group(3).strip()

        # Extract optional [P1] / [1st] / [6th] finish position
        pos_val: int | None = None
        pm = re.search(r"\[(?:P)?(\d+)(?:st|nd|rd|th)?\]", rest, re.IGNORECASE)
        if pm:
            pos_val = int(pm.group(1))
            rest = (rest[: pm.start()] + rest[pm.end() :]).strip()
        else:
            rest = re.sub(r"\[[^\]]+\]", "", rest).strip()

        # Extract optional (Team Name)
        team_name = ""
        tm = re.search(r"\(([^)]+)\)", rest)
        if tm:
            team_name = tm.group(1).strip()
            rest = (rest[: tm.start()] + rest[tm.end() :]).strip()

        series_label = rest.strip(" -–,")
        if not series_label:
            continue

        mapped = _map_trajectory_text_to_series(series_label, rd.get("discipline") or "formula")
        tier = mapped[1] if mapped else (rd.get("peak_tier") or "C")

        for yr in range(yr_start, min(yr_end, yr_start + 12) + 1):
            # Strict spoiler-free cutoff: never show current_year or future years from real history
            if yr >= cutoff_year or yr in existing_sim_years:
                continue
            dedup_key = (yr, series_label.lower()[:18])
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            # Deterministic realistic season totals consistent with finishing position
            h = int(hashlib.sha256(f"{full_name}:{yr}:{series_label}".encode()).hexdigest()[:8], 16)
            rounds_raced = 10 + (h % 7)  # 10..16 rounds
            p = pos_val or 8
            if p == 1:
                wins = 4 + (h % 4)
                podiums = min(rounds_raced, wins + 3 + (h % 3))
                pts = float(round(165 + (h % 65)))
            elif p <= 3:
                wins = 2 + (h % 3)
                podiums = min(rounds_raced, wins + 3 + (h % 3))
                pts = float(round(130 + (h % 45)))
            elif p <= 6:
                wins = 1 if (h % 3 != 0) else 2
                podiums = min(rounds_raced, wins + 1 + (h % 3))
                pts = float(round(80 + (h % 45)))
            elif p <= 10:
                wins = 1 if (h % 4 == 0) else 0
                podiums = wins + (h % 2)
                pts = float(round(38 + (h % 38)))
            elif p <= 15:
                wins = 0
                podiums = 1 if (h % 5 == 0) else 0
                pts = float(round(12 + (h % 24)))
            else:
                wins = 0
                podiums = 0
                pts = float(round(h % 10))

            records.append(
                {
                    "id": f"hist-{yr}-{h % 100000}",
                    "season_year": yr,
                    "series_id": mapped[0] if mapped else "historical",
                    "series_name": series_label,
                    "team_name": team_name,
                    "license_tier": tier,
                    "final_position": pos_val,
                    "points": pts,
                    "wins": wins,
                    "podiums": podiums,
                    "rounds_raced": rounds_raced,
                    "is_historical": True,
                }
            )
    return records


def get_driver_profile(
    conn: sqlite3.Connection, career_id: int, driver_id: int
) -> dict[str, Any]:
    """Return full driver bio, season-by-season history (pre-career real history + in-sim), and H2H vs player."""
    drv = conn.execute(
        "SELECT * FROM world_drivers WHERE id = ? AND career_id = ?",
        (driver_id, career_id),
    ).fetchone()
    if not drv:
        raise KeyError(f"World driver {driver_id} not found")

    prof = conn.execute(
        "SELECT start_year, current_year FROM career_profiles WHERE id = ?",
        (career_id,),
    ).fetchone()
    current_year = int(prof["current_year"]) if prof else 2026

    series_by_id = {s["series_id"]: s for s in MASTER_SERIES}
    d = dict(drv)
    cur_s = series_by_id.get(d["assigned_series_id"])
    d["assigned_series_name"] = (
        resolve_series_name_for_year(cur_s, current_year)
        if cur_s
        else d["assigned_series_id"]
    )
    rd_meta = _REAL_DRIVER_BY_NAME.get(d["full_name"].strip().lower())
    d["driving_style"] = rd_meta.get("driving_style") if rd_meta else None

    sim_history = [
        {**dict(r), "is_historical": False, "team_name": ""}
        for r in conn.execute(
            """
            SELECT * FROM world_driver_history
            WHERE career_id = ? AND driver_id = ?
            ORDER BY season_year DESC, id DESC
            """,
            (career_id, driver_id),
        ).fetchall()
    ]
    sim_years = {int(r["season_year"]) for r in sim_history}

    # Add spoiler-free pre-career real-world history (strictly < current_year, not duplicating in-sim years)
    hist_records = _parse_historical_season_records(d["full_name"], current_year, sim_years)
    if hist_records:
        d["career_starts"] = int(d.get("career_starts") or 0) + sum(r["rounds_raced"] for r in hist_records)
        d["career_wins"] = int(d.get("career_wins") or 0) + sum(r["wins"] for r in hist_records)
        d["career_podiums"] = int(d.get("career_podiums") or 0) + sum(r["podiums"] for r in hist_records)
        d["career_titles"] = int(d.get("career_titles") or 0) + sum(
            1 for r in hist_records if r.get("final_position") == 1
        )

    history = sorted(
        sim_history + hist_records,
        key=lambda x: (-int(x["season_year"]), 0 if not x.get("is_historical") else 1),
    )

    # Head-to-head against player in Career Championships
    h2h_rows = conn.execute(
        """
        SELECT p.position AS player_pos, ai.position AS driver_pos
        FROM session_results p
        JOIN session_results ai ON ai.session_id = p.session_id
        JOIN sessions s ON s.id = p.session_id
        JOIN championships ch ON ch.id = p.championship_id
        WHERE ch.career_id = ? AND s.session_type = 6
          AND p.is_player = 1 AND LOWER(ai.driver_name) = LOWER(?)
        """,
        (career_id, d["full_name"]),
    ).fetchall()
    h2h_races = len(h2h_rows)
    player_ahead = sum(1 for r in h2h_rows if int(r["player_pos"]) < int(r["driver_pos"]))
    driver_ahead = sum(1 for r in h2h_rows if int(r["driver_pos"]) < int(r["player_pos"]))

    return {
        "driver": d,
        "history": history,
        "head_to_head": {
            "races_together": h2h_races,
            "player_ahead": player_ahead,
            "driver_ahead": driver_ahead,
        },
    }


def _infer_test_year_from_era(era_years: str | None) -> int:
    """Infer representative real-world year from a car's era_years string (clamped <= 2026)."""
    text = (era_years or "").strip()
    if not text or "present" in text.lower():
        return 2026
    years = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", text)]
    if not years:
        return 2026
    return min(2026, max(years))


def _spread_pick(candidates: list[dict[str, Any]], needed: int) -> list[dict[str, Any]]:
    """Pick `needed` drivers evenly spread across the skill spectrum (top contenders to midfield)."""
    if needed <= 0 or not candidates:
        return []
    ordered = sorted(candidates, key=lambda c: float(c.get("skill") or 70.0), reverse=True)
    if len(ordered) <= needed:
        return ordered
    if needed == 1:
        return [ordered[0]]
    chosen: list[dict[str, Any]] = []
    used_idx: set[int] = set()
    n = len(ordered)
    for i in range(needed):
        idx = int(round(i * (n - 1) / (needed - 1)))
        while idx in used_idx and idx + 1 < n:
            idx += 1
        while idx in used_idx and idx - 1 >= 0:
            idx -= 1
        used_idx.add(idx)
        chosen.append(ordered[idx])
    return chosen


def select_real_drivers_for_test_day(
    conn: sqlite3.Connection,
    *,
    car_id: int,
    car_path: str,
    career_discipline: str = "sports_car",
    era_years: str | None = None,
    career_id: int | None = None,
    count: int = 10,
) -> tuple[list[dict[str, Any]], int]:
    """Select `count` (default 10) real-world drivers who raced this car in `target_year`.

    For Career Eval tests, `target_year` comes from `career_profiles.current_year` and draws
    from active Career World real drivers first. For Standalone Testing, `target_year` is
    inferred from `car['era_years']` (clamped <= 2026) and draws from `REAL_DRIVERS_CATALOG`.
    Returns `(roster_drivers, target_year)`.
    """
    target_year = _infer_test_year_from_era(era_years)
    if career_id is not None:
        ensure_world_seeded(conn, int(career_id))
        prof = conn.execute(
            "SELECT current_year FROM career_profiles WHERE id = ?",
            (int(career_id),),
        ).fetchone()
        if prof and prof["current_year"]:
            target_year = int(prof["current_year"])

    catalog_year = min(2026, target_year)
    rng = random.Random(f"testday:{car_id}:{target_year}:{career_id or 0}")

    # Match MASTER_SERIES entries using this car (prioritize non-multiclass & active era matches)
    exact_series: list[dict[str, Any]] = []
    all_matched_series: list[dict[str, Any]] = []
    cid_int = int(car_id)
    for s in MASTER_SERIES:
        era_hit = False
        any_hit = cid_int in [int(c) for c in (s.get("car_ids") or [])]
        for era in s.get("car_eras") or []:
            era_cids = [int(c) for c in (era.get("car_ids") or [])]
            if cid_int in era_cids:
                any_hit = True
                if int(era.get("start_year", 0)) <= target_year <= int(era.get("end_year", 9999)):
                    era_hit = True
        if era_hit:
            exact_series.append(s)
        if any_hit:
            all_matched_series.append(s)

    exact_series.sort(key=lambda s: (bool(s.get("is_multiclass", False)), s["series_id"]))
    all_matched_series.sort(key=lambda s: (bool(s.get("is_multiclass", False)), s["series_id"]))
    exact_series_ids = {s["series_id"] for s in exact_series}
    all_matched_ids = {s["series_id"] for s in all_matched_series}

    primary_disc = (
        exact_series[0]["discipline"]
        if exact_series
        else (all_matched_series[0]["discipline"] if all_matched_series else (career_discipline or "sports_car"))
    )
    primary_tier = (
        exact_series[0]["license_tier"]
        if exact_series
        else (all_matched_series[0]["license_tier"] if all_matched_series else "D")
    )
    tier_idx = {t: i for i, t in enumerate(TIER_ORDER)}
    target_tier_idx = tier_idx.get(primary_tier, 1)

    picked: list[dict[str, Any]] = []
    picked_names: set[str] = set()

    def _add_bucket(candidates: list[dict[str, Any]]) -> None:
        needed = count - len(picked)
        if needed <= 0 or not candidates:
            return
        fresh = [c for c in candidates if c["full_name"].lower() not in picked_names]
        for item in _spread_pick(fresh, needed):
            picked.append(item)
            picked_names.add(item["full_name"].lower())

    def _row_to_cand(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "full_name": str(r["full_name"]),
            "car_number": str(r["car_number"] or ""),
            "skill": float(r["skill"] or 72.0),
            "aggression": int(r["aggression"] or 60),
            "age": int(r["age"] or 25),
            "livery_hex": str(r["livery_hex"] or "1c4f9c,ffffff,141921"),
            "is_real": bool(r["is_real_driver"]),
        }

    # 1. Gather living career pool (when career_id is supplied) & historical catalog buckets
    active_rows: list[sqlite3.Row] = []
    real_exact_hist: list[dict[str, Any]] = []
    real_exact: list[dict[str, Any]] = []
    real_all: list[dict[str, Any]] = []
    if career_id is not None:
        active_rows = conn.execute(
            "SELECT * FROM world_drivers WHERE career_id = ? AND status = 'active'",
            (int(career_id),),
        ).fetchall()
        for r in active_rows:
            if not r["is_real_driver"]:
                continue
            sid = r["assigned_series_id"]
            if sid in exact_series_ids:
                if target_year <= 2026:
                    hx = historical_series_for_year(r["full_name"], catalog_year, exact_only=True)
                    if hx and hx[0] in exact_series_ids:
                        real_exact_hist.append(_row_to_cand(r))
                        continue
                real_exact.append(_row_to_cand(r))
            elif sid in all_matched_ids:
                real_all.append(_row_to_cand(r))
        _add_bucket(real_exact_hist)
        if target_year > 2026:
            _add_bucket(real_exact)
            _add_bucket(real_all)

    # 2. Historical real-world catalog matching exact year & series
    def _catalog_to_cand(rd: dict[str, Any]) -> dict[str, Any]:
        birth_year = int(rd.get("birth_year") or (catalog_year - 24))
        age = max(17, min(55, catalog_year - birth_year))
        peak = float(rd.get("peak_skill") or 78.0)
        sk = _season_form_skill(rd["full_name"], catalog_year, peak, age, rng)
        return {
            "full_name": str(rd["full_name"]),
            "car_number": str(rd.get("car_number") or ""),
            "skill": sk,
            "aggression": int(rd.get("aggression") or 60),
            "age": age,
            "livery_hex": str(rd.get("livery_hex") or "1c4f9c,ffffff,141921"),
            "is_real": True,
        }

    b1, b2, b3, b4, b_alumni, b5, b6 = [], [], [], [], [], [], []
    if REAL_DRIVERS_CATALOG and len(picked) < count:
        for rd in REAL_DRIVERS_CATALOG:
            name = str(rd.get("full_name") or "").strip()
            if not name or name.lower() in picked_names:
                continue
            act_s = int(rd.get("active_start") or 2006)
            act_e = int(rd.get("active_end") or 2026)
            is_active = act_s <= catalog_year <= act_e
            hist_exact = historical_series_for_year(name, catalog_year, exact_only=True)
            hist_near = historical_series_for_year(name, catalog_year, exact_only=False)
            prim_sid = str(rd.get("primary_series_id") or "")
            disc = str(rd.get("discipline") or "sports_car")
            traj_sids = {sid for sid, _ in (_REAL_TRAJ_BY_NAME.get(name.lower()) or {}).values()}
            if hist_exact and hist_exact[0] in exact_series_ids:
                b1.append(_catalog_to_cand(rd))
            elif hist_exact and hist_exact[0] in all_matched_ids:
                b2.append(_catalog_to_cand(rd))
            elif is_active and hist_near and hist_near[0] in all_matched_ids:
                b3.append(_catalog_to_cand(rd))
            elif is_active and prim_sid in all_matched_ids:
                b4.append(_catalog_to_cand(rd))
            elif (traj_sids & exact_series_ids) or (prim_sid in exact_series_ids):
                cand = _catalog_to_cand(rd)
                cand["_yr_dist"] = min([abs(y - catalog_year) for y, (s, _) in (_REAL_TRAJ_BY_NAME.get(name.lower()) or {}).items() if s in exact_series_ids] or [0])
                b_alumni.append(cand)
            elif (traj_sids & all_matched_ids) or (prim_sid in all_matched_ids):
                cand = _catalog_to_cand(rd)
                cand["_yr_dist"] = min([abs(y - catalog_year) for y, (s, _) in (_REAL_TRAJ_BY_NAME.get(name.lower()) or {}).items() if s in all_matched_ids] or [5]) + 10
                b_alumni.append(cand)
            elif disc == primary_disc and is_active:
                cand = _catalog_to_cand(rd)
                ptier = _SERIES_TIER_MAP.get(hist_near[0] if hist_near else prim_sid, str(rd.get("peak_tier") or "D"))
                cand["_tier_dist"] = abs(tier_idx.get(ptier, 1) - target_tier_idx)
                b5.append(cand)
            elif disc == primary_disc:
                cand = _catalog_to_cand(rd)
                cand["_tier_dist"] = abs(tier_idx.get(str(rd.get("peak_tier") or "D"), 1) - target_tier_idx)
                b6.append(cand)

        if target_year <= 2026:
            _add_bucket(b1)
            if career_id is not None:
                _add_bucket(real_exact)
            _add_bucket(b2)
            if career_id is not None:
                _add_bucket(real_all)
        _add_bucket(b3)
        _add_bucket(b4)
        if b_alumni:
            b_alumni_sorted = sorted(b_alumni, key=lambda c: (c.get("_yr_dist", 99), -c["skill"]))
            _add_bucket(b_alumni_sorted)

    # Prefer active real-world drivers in the same discipline/tier before fictional Career regens
    if REAL_DRIVERS_CATALOG and len(picked) < count:
        b5_sorted = sorted(b5, key=lambda c: (c.get("_tier_dist", 2), -c["skill"]))
        # Take a tier-matched slice before spread-picking so we don't mix A-tier F1 drivers into R-tier Vee unless needed
        _add_bucket(b5_sorted[: max(count * 2, 20)])
        _add_bucket(b5_sorted)
        _add_bucket(sorted(b6, key=lambda c: (c.get("_tier_dist", 2), -c["skill"])))

    # If still short (e.g. niche discipline), draw from living career pool in matched series/discipline
    if career_id is not None and len(picked) < count:
        _add_bucket([_row_to_cand(r) for r in active_rows if r["assigned_series_id"] in all_matched_ids])
        _add_bucket(
            sorted(
                [_row_to_cand(r) for r in active_rows if r["is_real_driver"] and r["discipline"] == primary_disc],
                key=lambda c: -c["skill"],
            )
        )
        _add_bucket([_row_to_cand(r) for r in active_rows if r["discipline"] == primary_disc])

    # 3. Deterministic club test-driver fallback to guarantee exactly `count` drivers
    fallback_idx = 0
    while len(picked) < count:
        pool_nat, firsts, lasts = NAME_POOLS[fallback_idx % len(NAME_POOLS)]
        fname = f"{firsts[(fallback_idx * 3 + cid_int) % len(firsts)]} {lasts[(fallback_idx * 5 + cid_int) % len(lasts)].title()}"
        if fname.lower() in picked_names:
            fname = f"{fname} {fallback_idx + 2}"
        picked_names.add(fname.lower())
        picked.append(
            {
                "full_name": fname,
                "car_number": str(20 + fallback_idx),
                "skill": round(52.0 + (fallback_idx % 10) * 3.5, 1),
                "aggression": 55 + (fallback_idx % 4) * 5,
                "age": 22 + (fallback_idx % 9),
                "livery_hex": LIVERY_PALETTES[fallback_idx % len(LIVERY_PALETTES)],
                "is_real": False,
            }
        )
        fallback_idx += 1

    # Format final iRacing roster entries sorted by skill descending
    picked_sorted = sorted(picked[:count], key=lambda c: float(c.get("skill") or 70.0), reverse=True)
    used_nums: set[str] = {"1"}  # Never duplicate player #1
    roster_drivers: list[dict[str, Any]] = []
    for idx, drv in enumerate(picked_sorted):
        cnum = str(drv.get("car_number") or "").strip()
        if not cnum or cnum in used_nums:
            candidate_n = idx + 2
            while str(candidate_n) in used_nums:
                candidate_n += 1
            cnum = str(candidate_n)
        used_nums.add(cnum)

        hexes = [h.strip().lstrip("#") for h in str(drv.get("livery_hex") or "").split(",") if h.strip()]
        while len(hexes) < 3:
            hexes.append("141921")
        sk_int = int(round(max(25.0, min(100.0, float(drv.get("skill") or 70.0)))))
        aggr = int(max(20, min(95, int(drv.get("aggression") or 60))))
        opt = int(max(25, min(95, aggr - 5 + (idx % 11))))
        smooth = int(max(25, min(95, int(round(sk_int * 0.85)))))

        roster_drivers.append(
            {
                "driverName": drv["full_name"],
                "carNumber": cnum,
                "driverSkill": sk_int,
                "driverAggression": aggr,
                "driverOptimism": opt,
                "driverSmoothness": smooth,
                "driverAge": int(max(16, min(65, int(drv.get("age") or 25)))),
                "id": 9701 + idx,
                "rowIndex": idx,
                "carDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                "suitDesign": f"1,{hexes[0]},{hexes[1]},{hexes[2]}",
                "helmetDesign": f"1,{hexes[1]},{hexes[0]},{hexes[2]}",
                "numberDesign": "0,0,ffffff,141921,ffffff",
                "carId": cid_int,
                "carPath": str(car_path),
                "carClassId": 0,
                "carTgaName": "",
                "pitCrewTgaName": "",
            }
        )

    return roster_drivers, target_year

