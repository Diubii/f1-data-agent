import argparse
import re
from pathlib import Path
from urllib.parse import unquote, urljoin
from playwright.sync_api import sync_playwright

BASE_URL = "https://www.fia.com"
START_URL = "https://www.fia.com/documents/championships/fia-formula-one-world-championship-14"
MIN_SEASON_YEAR = 2024

# Save files one level up from 'Scripts' -> <repo>/Data/UpdateData
SCRIPT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = SCRIPT_DIR.parent.parent / "Data" / "UpdateData"

# Keywords targeting official structured Car Presentation Submissions (2024+)
DOC_KEYWORDS = (
    "car presentation",
    "car_presentation",
    "presentation submission",
    "presentation_submission",
)

# The one and only exception to the "procedure" exclusion: for the 2024 Bahrain GP
# the FIA published the team submissions under the title "Car Display Procedure".
EXTRA_DOCUMENT_URL = (
    "https://www.fia.com/sites/default/files/decision-document/"
    "2024 Bahrain Grand Prix - Car Display Procedure.pdf"
)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Download FIA F1 Car Presentation Submissions PDFs (2024+)."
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


def extract_iso_date(doc_text: str, fallback_year: int) -> str:
    """
    Extract publication date from FIA link text (e.g., 'Published on 06.03.26')
    and format it as 'YYYY-MM-DD'. Falls back to 'YYYY-00-00' if absent.
    """
    match = re.search(r"Published on\s+(\d{2})\.(\d{2})\.(\d{2,4})", doc_text, re.IGNORECASE)
    if match:
        day, month, year = match.groups()
        if len(year) == 2:
            year = f"20{year}"
        return f"{year}-{month}-{day}"
    return f"{fallback_year}-00-00"


def is_target_document(text: str, href: str) -> bool:
    """Match Car Presentation Submissions while excluding 'Car Display Procedure'
    (except the single document in EXTRA_DOCUMENT_URL)."""
    if unquote(urljoin(BASE_URL, href)) == EXTRA_DOCUMENT_URL:
        return True

    combined = f"{text} {href}".lower()

    if "procedure" in combined:
        return False

    return any(keyword in combined for keyword in DOC_KEYWORDS)


def download_pdfs_from_page(
    page,
    season_folder: Path,
    season_year: int,
    race_num: int | None = None,
    event_name: str = "",
) -> tuple[int, int]:
    """
    Find and download all matching PDFs currently visible on the page.
    Prefixes filenames with 'YYYY-MM-DD-RR - Event Name - ...'.
    Returns a tuple: (newly_downloaded_count, already_existing_count).
    """
    downloaded_count = 0
    matched_existing = 0
    links = page.locator("a").all()

    for link in links:
        try:
            text = (link.inner_text() or "").strip()
            href = link.get_attribute("href") or ""
        except Exception:
            continue

        if not href or not is_target_document(text, href):
            continue

        full_url = urljoin(BASE_URL, href)
        clean_title = sanitize_filename(text) if text else "Car_Presentation_Submissions"
        iso_date = extract_iso_date(clean_title, season_year)

        if race_num is not None and event_name:
            prefix = f"{iso_date}-{race_num:02d} - {event_name}"
        elif event_name:
            prefix = f"{iso_date} - {event_name}"
        else:
            prefix = iso_date

        filename = f"{prefix} - {clean_title}.pdf"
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

    return downloaded_count, matched_existing


def main() -> None:
    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    total_downloaded = 0
    total_skipped = 0

    mode_str = "INCREMENTAL BACKWARD (--latest)" if args.latest else "FULL VERIFIED SYNC"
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

        # Method A: Extract seasons from <select> dropdown options
        for option in page.locator("select option").all():
            val = option.get_attribute("value") or ""
            label = (option.inner_text() or "").strip()
            if "/season/" in val:
                year = extract_season_year(label, val)
                if year:
                    seasons[year] = urljoin(BASE_URL, val)

        # Method B: Fallback to <a> links containing '/season/'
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

            # Skip seasons prior to 2024 (structured upgrade PDFs start in 2024)
            if season_year < MIN_SEASON_YEAR:
                continue

            season_folder = OUTPUT_DIR / season_year_str
            print(f"\n--- Processing Season: {season_year_str} ---")
            season_folder.mkdir(parents=True, exist_ok=True)

            if page.url != season_url:
                page.goto(season_url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(2500)

            # Original reliable selector for the Event <select> dropdown
            event_select = page.locator("select").filter(
                has=page.locator("option[value*='/event/']")
            ).first

            if event_select.count() > 0:
                invalid_labels = {"event", "all", "all events", "select", "select event"}
                options = event_select.locator("option").all()
                events = []

                for opt in options:
                    val = opt.get_attribute("value") or ""
                    lbl = sanitize_filename(opt.inner_text() or "")
                    if (
                        "/event/" in val
                        and lbl.lower() not in invalid_labels
                        and "testing" not in lbl.lower()
                    ):
                        events.append((lbl, urljoin(BASE_URL, val)))

                # Assign chronological race numbers BEFORE reversing the order
                numbered_events = list(enumerate(events, start=1))
                if args.latest:
                    numbered_events.reverse()

                print(f"  Found {len(numbered_events)} races in dropdown.")
                for race_num, (event_name, event_url) in numbered_events:
                    print(f"  Checking [{race_num:02d} - {event_name}]")
                    page.goto(event_url, wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_timeout(1500)

                    downloaded, existing = download_pdfs_from_page(
                        page,
                        season_folder,
                        season_year,
                        race_num=race_num,
                        event_name=event_name,
                    )
                    total_downloaded += downloaded
                    total_skipped += existing

                    # Stop immediately once we reach a race whose document is already saved locally
                    if args.latest and existing > 0:
                        print(
                            f"\n[STOP] Reached already-downloaded race. Summary: {total_downloaded} downloaded, {total_skipped} verified."
                        )
                        browser.close()
                        return
            else:
                # Original fallback if events are listed inline without a dropdown
                toggles = page.locator(
                    ".event-title, .views-row .field-content, button[aria-expanded='false']"
                ).all()
                for toggle in toggles:
                    try:
                        toggle.click(timeout=1000)
                    except Exception:
                        pass

                page.wait_for_timeout(1500)
                downloaded, existing = download_pdfs_from_page(page, season_folder, season_year)
                total_downloaded += downloaded
                total_skipped += existing

                if args.latest and existing > 0:
                    print(
                        f"\n[STOP] Reached already-downloaded files. Summary: {total_downloaded} downloaded, {total_skipped} verified."
                    )
                    browser.close()
                    return

        browser.close()
        print(
            f"\nDone! Sync complete: {total_downloaded} new files downloaded, {total_skipped} existing files verified."
        )


if __name__ == "__main__":
    main()