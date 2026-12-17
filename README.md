# iRacing Career HQ

A local-first Pit-Wall **career, championship, and marquee-event manager** for **iRacing AI Racing** — featuring a living 2006–2026+ motorsport universe, authentic multi-day weekend formats, real historical weather, manufacturer-accurate grids, and local telemetry & pace tracking.

> **A quick note on testing:** Testing has been limited so far, so some bits and pieces may not be properly working yet and will need further testing. I'm just sharing this in case it's useful to anyone who wants to try it — feedback and issues are very welcome.

---

## Table of Contents
1. [Game Modes Overview](#game-modes-overview)
2. [How Career Mode Works](#how-career-mode-works)
3. [How Career HQ Interfaces With iRacing](#how-career-hq-interfaces-with-iracing)
4. [Authentic Practice, Qualifying & Race Formats](#authentic-practice-qualifying--race-formats)
5. [Quick Start — Windows & macOS](#quick-start--windows--macos)
6. [Disclaimer & License](#disclaimer--license)

---

## Game Modes Overview

When you open **Career HQ**, the **Home Command Center** shows your next upcoming race, your last 5 race results, and 1-click resume links across all active programs. From the top bar, you can jump into any mode:

- **Career Mode:** Start at the bottom of the motorsport ladder (or any era from 2006 to 2026+), manage your finances, buy cars, pass evaluation tests, enter wildcards or full championships, earn sponsors, and climb into factory contracts and Crown Jewel invitationals.
- **Championships (Custom Championships):** Build standalone custom seasons with any car, calendar (50 real-world series templates or custom track picks), points system, multiclass grids, and Paint Vault AI rosters.
- **Marquee Events:** Jump straight into standalone one-off classics (**24 Hours of Le Mans**, **Indianapolis 500**, **Rolex 24 at Daytona**, **24 Hours of Spa**, **Repco Bathurst 1000**, **Nürburgring 24 Hours**, and **Goodwood Revival**) with themed event pages, selectable race lengths (e.g., `1h–24h` or `100–500 mi`), era selection, and **manufacturer-accurate real-world AI grids** (Porsche, Ferrari, BMW, Cadillac, Acura, Audi, Aston Martin, Corvette, Mercedes-AMG, Ford, McLaren, etc.).
- **Testing:** Run standalone **120-minute Practice sessions** for any car and track to calibrate your AI Pace Rating before starting a season.
- **Driver Stats:** Browse your calibrated AI Pace Ratings across every car and track, personal track records, and AI Skill % vs. Lap Time curves.

---

## How Career Mode Works

### 1. Creating Your Driver & The Living World (Fictional vs. Real Drivers)
- Choose your driver name, starting year (**2006–2026+**), starting discipline, and **1 free Rookie or Class D starter car** (you begin with a `$25,000` Day-1 grant and Family Backing).
- **Club Level vs. Higher Tiers:**
  - At **Club / Rookie / Class D** level (e.g., *Caterham Academy, Formula Vee, MX-5 Cup, FF1600*), grids are populated largely with **procedural regional club drivers** (biased toward local nationalities such as British/European for UK/EU series, Japanese/Australian/NZ for Asia-Pacific, and US/Canadian for North America).
  - As you climb into **Class C, B, and A** championships (*F4, F3, F2, Formula 1, IndyCar, Super Formula, FIA WEC, IMSA WeatherTech, GT World Challenge Europe, Repco Supercars*), grids are populated with **real-world drivers** matched to their authentic historical series and season form for that year — aging, winning titles, moving between series, and retiring dynamically over time. *(You can also choose a 100% fictional driver world at career creation.)*

### 2. Buying Cars & The 50% Evaluation Gate
- Use prize money and sponsor payouts to buy customer cars from the **Showroom** across any discipline (you can sell cars back later at `70%` resale value).
- Before entering a newly bought car in a championship or wildcard, you must pass a **50% Evaluation Test** — schedule a mid-week eval test on the Calendar, run the 120-minute session in iRacing, and sync your pace rating (`>= 50%`) to clear the chassis for racing.

### 3. Monthly Calendar, Wildcards & Mid-Season Joins
- Your **Career Overview** shows your **Next Scheduled Event** and a chronological **Upcoming Race Entries** list.
- Your **Monthly Career Calendar** lets you:
  - Click **Advance to Next Event** to move the career clock forward — it automatically pauses for race weekends, scheduled mid-week tests, and contract offer deadlines.
  - Toggle calendar overlays (*Cars I Own*, *Cars I Can Afford*, *All Series*, plus **Class** and **Region** filters) to browse other running championships.
  - Click any open race pill to **Enter as a One-Off Wildcard** or **Join Mid-Season** (for remaining rounds), subject to geographic date-clash rules (same-venue double-duty is allowed; different tracks within `±2` days are blocked). Future signups stay on your schedule without pulling you out of your current timeline.

### 4. Mid-Week Track Days, Private Tests & Arrive & Drive Rentals
- Toggle **Show Track / Test Days** on the Monthly Calendar to view 3–5 curated mid-week (**Tue–Thu**) sessions per month per region (including winter months for wet-weather practice):
  - **Track Days** (club circuits, `$125–$200`): Strictly for the 10 road-derived club cars (*Caterham Academy, Caterham 420R, MX-5 Cup, GR86, Clio, BMW M2 CS/G87, Jetta TDI, Kia Optima, Mustang FR500S*), running as mixed-club grids.
  - **Private Tests** (GP circuits, `$500–$650`): Strictly for purpose-built race cars (*Formula, Prototypes, GT4/GT3/GTE, Cup, TCR, Supercars, Stock Cars*), running as same-class test grids.
- **Own Car vs. Arrive & Drive:** Bring a car from your Career Garage (track fee only) or rent any AI-enabled car you own in iRacing via **Arrive & Drive** (track fee + tier rental fee: `+$2,000` Class R up to `+$120,000` Class A). Rented cars are **not** added to your garage, but posting a strong pace rating calibrates your Driver Pace and boosts your likelihood of receiving a team/Junior Academy contract offer on offer refresh.

### 5. Contracts, Sponsors, Economy & Crown Jewel Invites
- **Economy & Damage:** Championships charge entry fees; races pay podium/finish prize money, fastest-lap/pole bonuses, and sponsor retainers. **4x+ incidents** incur crash repair bills (with a `1.5×` heavy-damage multiplier at **8x+**). If you hit `$0`, an automatic bailout loan keeps your career from soft-locking.
- **Team Tests & Contracts:** Strong pace and results unlock **Factory / Team Test Invitations** on mid-week dates and formal **Contract Offers** (with assigned AI teammates and Championship target positions) for higher classes (`C / B / A`).
- **Crown Jewel Guest Drives:** At Class B/A, factory and privateer teams can invite you to one-off **Crown Jewel** events (*Le Mans 24h, Indy 500, Daytona 24h, Spa 24h, Bathurst 1000, Nürburgring 24h, Goodwood Revival*) in a loaned car (`$0` entry fee), complete with a pre-event test day and appearance/podium/win bonuses.

---

## How Career HQ Interfaces With iRacing

Career HQ acts as your **local-first pit-wall and season generator**. It runs on your own machine and writes only its own managed AI season and roster files (below); `skilldata.ini` is strictly read-only and it does not modify iRacing game files. An internet connection is needed for historical weather (via Open-Meteo) and for hot-linked car, track and driver images; the career itself is stored locally:

1. **Read-Only Calibration (`skilldata.ini`):** Career HQ reads your `Documents\iRacing\skilldata.ini` strictly **read-only** to measure your pace per car and track and compute realistic AI skill spreads (`minSkill` / `maxSkill`) tailored to your speed.
2. **Managed AI Season & Roster Generation:** When you click **Launch** on a Practice, Qualifying, Race, or Test session in Career HQ, it writes:
   - A verified AI Season JSON into `Documents\iRacing\aiseasons\` (with `max_drivers`, weather keyframes, session lengths, and multiclass `carSettings` configured automatically).
   - A managed AI Roster folder into `Documents\iRacing\airosters\` (preserving Paint Vault liveries and driver skills).
3. **Running the Session in iRacing:**
   - Open **iRacing → AI Racing → User Seasons**, select the generated `CareerHQ ...` event, and drive the session normally.
   - *(Tip: On your first launch of a newly generated roster, if iRacing shows a brief roster notice, close and re-open the season or select the matching `CareerHQ_...` roster.)*
4. **Auto-Sync & Commit-on-Confirm:**
   - Career HQ passively monitors iRacing while the session runs (capturing lap-by-lap telemetry and incident counts). When you exit iRacing, results sync back automatically (or you can click **Sync** manually).
   - Review the **Pending Results** table, Lap Charts, and Incident Breakdown, then click **Confirm Results** to award points, prize money, and track records — or **Discard** to re-run the session.

---

## Authentic Practice, Qualifying & Race Formats

Each championship and marquee event mirrors its real-world weekend format and historical weather:

- **Multi-Session Weekends:**
  - **Club & Feeder Series:** Practice + Qualifying + Single, Doubleheader, or Tripleheader sprints.
  - **Grand Prix & Formula Series:** Multiple Practice sessions (`FP1 / FP2 / FP3`), **F1-style knockout qualifying (`Q1 / Q2 / Q3`)**, and Grand Prix distance races.
  - **Endurance & Iconic Events:** *Le Mans 24h* features Wednesday/Thursday Night Practices + Sunset Hyperpole; *Bathurst 1000* features Practice + Qualifying + Top 10 Shootout; *Indy 500* features Fast Friday, 4-Lap Qualifying, and Carb Day.
- **Combined vs. Split Sittings:** Practice runs separately (calibrating AI pace for the weekend). For Qualifying and Race, you can choose **Combined (Q + Race in one sitting)** or **Split (Quali now → Race later)** so you can qualify in one sitting and return another day to race with the exact grid preserved.
- **Reverse-Grid Races:** Where a series uses a reverse grid, qualifying is run as a separate session from the race. Career HQ then sets up a separate race session, takes the qualifying results, and orders the grid according to the reverse-grid setup for that series.
- **Real Historical Weather:** Every session across multi-day weekends pulls real historical weather matching that round's exact calendar date, circuit coordinates, and time of day (morning, afternoon, sunset, or night).

---

## Quick Start — Windows & macOS

### Windows (Full iRacing Integration)
- **Prerequisites:** Python **3.11+**, Node.js **18+**, and **iRacing** installed locally.
1. Double-click **`start.bat`** (or run `.\start.bat` in PowerShell).
2. On first run, `start.bat` automatically creates `.venv`, installs `requirements.txt`, installs & builds `frontend/`, and opens **Career HQ** in a standalone Edge/Chrome app window at `http://127.0.0.1:8000`.

> **First-run troubleshooting:** You need Python **3.11+** and Node.js **18+** actually installed and on your PATH — check with `python --version` and `node --version`. Beware the Microsoft Store Python stub: `python` can appear to exist but fail when creating the virtual environment; install Python from python.org and tick "Add python.exe to PATH" if that happens. If a first install was interrupted, or things break after an update, delete the `.venv` folder and `frontend\dist`, then run `start.bat` again to do a clean setup.

### macOS (Development / UI & Career Management)
> `pyirsdk` is Windows-only and automatically skipped on macOS via `requirements.txt`. All backend APIs, career simulation, calendar, marquee events, and UI features run natively on macOS.

1. Create a Python virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Start the FastAPI backend (Terminal 1):
   ```bash
   uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
   ```
3. Start the Vite frontend dev server (Terminal 2):
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open the local Vite URL printed in the terminal (default `http://localhost:5173`).

### Running Tests
```bash
# Windows
.\.venv\Scripts\python.exe -m pytest -q

# macOS / Linux
.venv/bin/pytest -q
```

---

## Disclaimer & License

- **Unofficial Community Tool:** iRacing Career HQ is an independent open-source project and is not affiliated with, endorsed by, or connected to iRacing.com Motorsport Simulations.
- **License:** Released under the [GNU General Public License v3.0 (GPL-3.0)](LICENSE).
- **Image credits:** Driver headshots are sourced from Wikimedia Commons and remain under their respective licences; car and track imagery is hot-linked from iRacing sources and remains the property of its respective owners. No affiliation or endorsement is implied.
