import argparse
from datetime import datetime
import re
from pathlib import Path
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright

BASE_URL = "https://www.fia.com"
START_URL = "https://www.fia.com/documents/championships/fia-formula-one-world-championship-14"

# Save files one level up from 'Scripts' -> <repo>/Data/UpdateData
SCRIPT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = SCRIPT_DIR.parent.parent / "Data" / "UpdateData"

# Strict keywords for 2024+ seasons (consistent "Car Presentation Submissions" naming)
MODERN_DOC_KEYWORDS = (
    "car presentation",
    "car_presentation",
    "presentation submission",
    "presentation_submission",
)

# Broader keywords for 2022-2023 seasons (early FIA naming variations)
LEGACY_DOC_KEYWORDS = (
    "car presentation",
    "car_presentation",
    "presentation submission",
    "presentation_submission",
    "car display",
    "car_display",
    "show and tell",
)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Download FIA F1 Car Presentation Submissions PDFs."
    )
    parser.add_argument(
        "-l",
        "--latest",
        action="store_true",
        help="Scan backwards from the latest race and stop as soon as an existing file is found.",
    )
    return parser.parse_args()


def sanitize_filename(name: str) -> str:
    """Remove invalid Windows characters and collapse newlines/tabs into single spaces."""
    cleaned = re.sub(r'[\\/*?:"<>|\x00-\x1f]', " ", name)
    return re.sub(r"\s+", " ", cleaned).strip()


def extract_season_year(label: str, url: str = "") -> str | None:
    """Extract a 4-digit year (e.g. '2026') from the season label or URL."""
    match = re.search(r"\b(20\d{2})\b", label) or re.search(r"(20\d{2})", url)
    return match.group(1) if match else None


def is_target_document(text: str, href: str, season_year: int) -> bool:
    """Apply season-specific nomenclature rules while excluding 'Car Display Procedure'."""
    combined = f"{text} {href}".lower()

    # Always exclude pit-lane schedule/procedure notices
    if "procedure" in combined:
        return False

    keywords = LEGACY_DOC_KEYWORDS if season_year in (2022, 2023) else MODERN_DOC_KEYWORDS
    return any(keyword in combined for keyword in keywords)


def download_pdfs_from_page(
    page, season_folder: Path, season_year: int, event_prefix: str = ""
) -> tuple[int, int]:
    """
    Find and download all matching PDFs currently visible on the page.
    Returns a tuple: (newly_downloaded_count, already_existing_count).
    """
    downloaded_count = 0
    matched_existing = 0
    candidate_docs: list[str] = []
    links = page.locator("a").all()

    for link in links:
        try:
            text = (link.inner_text() or "").strip()
            href = link.get_attribute("href") or ""
        except Exception:
            continue

        if not href:
            continue

        clean_text = sanitize_filename(text)
        if clean_text.lower().startswith("doc "):
            candidate_docs.append(clean_text)

        if not is_target_document(text, href, season_year):
            continue

        full_url = urljoin(BASE_URL, href)
        clean_title = clean_text if clean_text else "Car_Presentation_Submissions"

        if event_prefix:
            filename = f"{event_prefix} - {clean_title}.pdf"
        else:
            filename = f"{clean_title}.pdf"

        dest_path = season_folder / filename
        if dest_path.exists():
            print(f"    [SKIP] Already exists: {filename}")
            matched_existing += 1
            continue

        response = page.request.get(full_url)
        if response.ok:
            dest_path.write_bytes(response.body())
            print(f"    [OK] Downloaded: {filename}")
            downloaded_count += 1
        else:
            print(f"    [ERROR] HTTP {response.status} for {full_url}")

    # Helpful debug log for 2022-2023 if no matching file was found on an event page
    if season_year in (2022, 2023) and downloaded_count == 0 and matched_existing == 0:
        sample = ", ".join(candidate_docs[:8]) if candidate_docs else "No 'Doc' links visible"
        print(f"    [DEBUG {season_year}] 0 matches found. Sample docs on page: {sample}")

    return downloaded_count, matched_existing


def find_event_dropdown(page):
    """Locate the Grand Prix dropdown even if option values are IDs instead of '/event/' URLs."""
    for select in page.locator("select").all():
        options_text = " ".join(select.locator("option").all_inner_texts()).lower()
        if "grand prix" in options_text and "season" not in options_text:
            return select
    return None


def main() -> None:
    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    current_year = datetime.now().year

    mode_str = "INCREMENTAL BACKWARD (--latest)" if args.latest else "FULL SYNC"
    print(f"Output directory: {OUTPUT_DIR}")
    print(f"Run mode: {mode_str}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        print(f"Opening {START_URL}...")
        page.goto(START_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        seasons: dict[str, str] = {}

        # Extract seasons from <select> dropdown options
        for option in page.locator("select option").all():
            val = option.get_attribute("value") or ""
            label = (option.inner_text() or "").strip()
            if "/season/" in val:
                year = extract_season_year(label, val)
                if year:
                    seasons[year] = urljoin(BASE_URL, val)

        # Fallback to <a> links containing '/season/'
        if not seasons:
            for anchor in page.locator("a[href*='/season/']").all():
                href = anchor.get_attribute("href") or ""
                label = (anchor.inner_text() or "").strip()
                year = extract_season_year(label, href)
                if href and year:
                    seasons[year] = urljoin(BASE_URL, href)

        print(f"Found {len(seasons)} seasons: {', '.join(sorted(seasons.keys(), reverse=True))}")

        for season_year_str, season_url in sorted(seasons.items(), reverse=True):
            season_year = int(season_year_str)

            # Car Presentation Submissions were introduced in 2022
            if season_year < 2022:
                continue

            season_folder = OUTPUT_DIR / season_year_str

            # In full mode, skip past seasons if their folder already exists and contains files
            if (
                not args.latest
                and season_year < current_year
                and season_folder.exists()
                and any(season_folder.iterdir())
            ):
                print(f"\n--- Skipping Completed Season: {season_year_str} (already populated) ---")
                continue

            mode_label = "LEGACY 2022-2023" if season_year in (2022, 2023) else "MODERN 2024+"
            print(f"\n--- Processing Season: {season_year_str} [{mode_label}] ---")
            season_folder.mkdir(parents=True, exist_ok=True)

            if page.url != season_url:
                page.goto(season_url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)

            event_select = find_event_dropdown(page)

            if event_select is not None:
                invalid_labels = {"event", "all", "all events", "select", "select event"}
                events = []
                for opt in event_select.locator("option").all():
                    val = (opt.get_attribute("value") or "").strip()
                    lbl = sanitize_filename(opt.inner_text() or "")
                    full_opt_url = urljoin(BASE_URL, val).rstrip("/")

                    if (
                        not val
                        or lbl.lower() in invalid_labels
                        or "testing" in lbl.lower()
                        or full_opt_url == season_url.rstrip("/")
                    ):
                        continue
                    events.append((lbl, val))

                # Assign chronological race numbers BEFORE reversing the order
                numbered_events = list(enumerate(events, start=1))
                if args.latest:
                    numbered_events.reverse()

                print(f"  Found {len(numbered_events)} races in dropdown.")
                for race_num, (event_name, opt_val) in numbered_events:
                    numbered_prefix = f"{race_num:02d} - {event_name}"
                    print(f"  Checking [{numbered_prefix}]")

                    if opt_val.startswith("/") or opt_val.startswith("http"):
                        page.goto(urljoin(BASE_URL, opt_val), wait_until="domcontentloaded", timeout=60000)
                    else:
                        current_select = find_event_dropdown(page)
                        if current_select:
                            current_select.select_option(value=opt_val)

                    page.wait_for_timeout(2000)
                    _, existing = download_pdfs_from_page(
                        page, season_folder, season_year, event_prefix=numbered_prefix
                    )

                    # Stop immediately once we reach a race whose document is already saved locally
                    if args.latest and existing > 0:
                        print("\n[STOP] Reached already-downloaded race. Up to date!")
                        browser.close()
                        return
            else:
                # Fallback: expand collapsible event blocks on legacy pages
                print("  No event dropdown found; expanding inline event accordions...")
                accordion_headers = page.locator(
                    ".event-wrapper .event-title, .views-row .field-content, .accordion-toggle"
                ).all()
                for header in accordion_headers:
                    try:
                        header.click(timeout=1500)
                        page.wait_for_timeout(400)
                    except Exception:
                        pass

                page.wait_for_timeout(2000)
                found, existing = download_pdfs_from_page(page, season_folder, season_year)
                if found == 0 and existing == 0:
                    print(f"  [INFO] 0 matching PDFs found on {season_year_str} page.")

                if args.latest and existing > 0:
                    print("\n[STOP] Reached already-downloaded files. Up to date!")
                    browser.close()
                    return

        browser.close()
        print("\nDone!")


if __name__ == "__main__":
    main()