# FIA F1 Car Presentation Submissions Downloader

Automated scraper built with **Python** and **Playwright** to download official FIA Formula 1 **Car Presentation Submissions** PDFs (introduced in the 2022 technical regulations to declare aerodynamic and bodywork upgrades at each Grand Prix).

---

## How It Works

Because the FIA documents portal dynamically populates season and Grand Prix dropdowns via JavaScript/AJAX and blocks standard HTTP clients, this script uses a headless Chromium browser to navigate the archive:

1. **Season & Event Discovery:** Extracts all available championship seasons from 2022 onward and iterates through each Grand Prix in official calendar order (excluding pre-season testing and placeholder options).
2. **Chronological Race Prefixing:** Prefixes every downloaded file with its zero-padded round number (`01`, `02`, `03`, ...) so files sort chronologically in your file explorer.
3. **Season-Specific Nomenclature Filtering:**
   - **2024+ Seasons (`MODERN`):** Targets `"Car Presentation Submissions"` while explicitly excluding `"Car Display Procedure"` notices.
   - **2022–2023 Seasons (`LEGACY`):** Uses broader matching rules (`"Car Presentation"`, `"Car Display"`, `"Presentation Submissions"`) to account for inconsistent FIA document titles during the first two years of the regulation.
4. **Smart Caching & Incremental Updates:**
   - Skips any PDF that already exists locally.
   - In standard mode, automatically skips completed past seasons (`< current year`) once their local folder is populated.
   - Supports an incremental backward scan (`--latest`) for fast race-weekend updates.

### Output Directory Structure

Files are saved relative to the script's location at `../Data/UpdateData/`:

```text
f1-data-agent/
├── Data/
│   └── UpdateData/
│       ├── 2022/
│       ├── 2023/
│       ├── 2024/
│       ├── 2025/
│       └── 2026/
│           ├── 01 - Australian Grand Prix - Doc 9 - Car Presentation Submissions.pdf
│           └── 02 - Chinese Grand Prix - Doc 11 - Car Presentation Submissions.pdf
└── Scripts/
    ├── DownloadCarPresentationSubmissions.py
```

---

## Environment & Dependencies

### Prerequisites
- **Python 3.10+**
- **Playwright** (`playwright`) + **Chromium browser binary**

### Option A: Standard Python (`pip`)

1. Install the Python package:
   ```bash
   # Windows
   py -m pip install playwright

   # macOS / Linux
   pip install playwright
   ```

2. Download the headless Chromium browser required by Playwright:
   ```bash
   # Windows
   py -m playwright install chromium

   # macOS / Linux
   playwright install chromium
   ```

### Option B: Conda

```bash
conda create -n f1-fia-scraper python=3.11 -y
conda activate f1-fia-scraper
pip install playwright
playwright install chromium
```

---

## Usage & CLI Parameters

Run the script from the root of the `f1-data-agent` repository:

### 1. Full Sync (Default)
Scans the current season from Round 1 onward, plus any historical seasons (2022+) whose folders are still empty. Already-populated past seasons are skipped automatically.

```bash
# Windows
py Scripts/DownloadCarPresentationSubmissions.py

# macOS / Linux
python Scripts/DownloadCarPresentationSubmissions.py
```

### 2. Incremental Update (`--latest` / `-l`)
Recommended for routine race-weekend updates. Scans the current season **backward** starting from the last race on the calendar, downloads any newly published submissions, and **stops immediately** as soon as it encounters a race already saved locally.

```bash
# Windows
py Scripts/DownloadCarPresentationSubmissions.py --latest

# macOS / Linux (short flag)
python Scripts/DownloadCarPresentationSubmissions.py -l
```

### Parameter Summary

| Flag | Short | Description |
| :--- | :--- | :--- |
| *(none)* | — | **Full sync:** Checks all races in the active season and any empty historical season folders (2022+). |
| `--latest` | `-l` | **Incremental backward mode:** Walks backward from the end of the current season and exits immediately upon hitting the first already-downloaded race. |
| `--help` | `-h` | Displays the built-in CLI help message and exits. |