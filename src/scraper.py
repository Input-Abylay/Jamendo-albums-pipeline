"""Stage 1 - scrape album data from Jamendo Music with Playwright (Chromium).

Why a browser is needed: the community pages of jamendo.com are a JavaScript
application. The first HTML response contains only an empty list + a loader;
album cards are requested in the background and appended to the page
12 at a time while the user scrolls down (infinite scroll).

What the scraper does for every genre in config.GENRES and every sort order in config.SORT_ORDERS:
  1. opens https://www.jamendo.com/community/<genre>/albums
  2. waits until the JavaScript has rendered the first album cards
  3. picks the sort order in the <select id="select_filter_albums"> (Best Of / Latest)
  4. scrolls down again and again, reading the cards after every scroll,
     until it has ALBUMS_PER_LIST cards or nothing new appears anymore
Then it opens the page of every unique album and reads the extra fields
that are only shown there (listens, favourites, downloads, tags, tracks, ...).

The output is deliberately left RAW (strings like "1,313", dates as text,
duplicates across genres) - cleaning is the job of src/cleaner.py.

Run alone:  python -m src.scraper
"""
import json
import logging
import time
from datetime import datetime, timezone

import pandas as pd
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from src import config

log = logging.getLogger(__name__)

CARD_SELECTOR = "a.link-wrap[href^='/album/']"
SORT_SELECT = "#select_filter_albums"

# JavaScript executed inside the page: returns every album card currently in the DOM
READ_CARDS_JS = """
() => [...document.querySelectorAll("a.link-wrap[href^='/album/']")].map(a => {
    const title = a.querySelector('.entity_information_title');
    return {
        album_url:    a.getAttribute('href'),
        title:        title?.querySelector('span')?.textContent ?? null,
        release_date: title?.querySelector('meta')?.getAttribute('content') ?? null,
        artist:       a.querySelector('.entity_information_secondary span span')?.textContent ?? null,
        cover_url:    a.querySelector('img')?.getAttribute('src') ?? null,
    };
})
"""

# JavaScript executed on an album page: reads the extra details
READ_DETAILS_JS = """
() => {
    const stats = {};
    document.querySelectorAll('.numbers .stats li').forEach(li => {
        const count = li.querySelector('.count')?.textContent ?? '';
        const label = li.textContent.replace(count, '').trim().toLowerCase();
        stats[label] = count.trim();
    });
    const artistLink = document.querySelector('.hero-entity-description a[href^="/artist/"]');
    return {
        detail_title:  document.querySelector('.hero-entity-description h1')?.textContent ?? null,
        artist_url:    artistLink?.getAttribute('href') ?? null,
        detail_artist: artistLink?.textContent ?? null,
        tags:          [...document.querySelectorAll('.hero-entity-description ul.tags li a span')].map(s => s.textContent),
        detail_date:   document.querySelector('.numbers .date meta')?.getAttribute('content') ?? null,
        listens:       stats['listens'] ?? null,
        favourites:    stats['favourites'] ?? null,
        downloads:     stats['downloads'] ?? null,
        track_count:   document.querySelectorAll('li.track.js-trackrow-albumpage').length,
        description:   document.querySelector('.numbers ~ section p')?.textContent ?? null,
    };
}
"""


def open_with_retries(page: Page, url: str, wait_selector: str) -> bool:
    """goto + wait for dynamic content, retried PAGE_RETRIES times."""
    for attempt in range(1, config.PAGE_RETRIES + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=config.PAGE_TIMEOUT_MS)
            page.wait_for_selector(wait_selector, state="attached", timeout=config.PAGE_TIMEOUT_MS)
            return True
        except PlaywrightError as error:
            log.warning("attempt %d/%d failed for %s: %s",
                        attempt, config.PAGE_RETRIES, url, str(error).splitlines()[0])
            page.wait_for_timeout(2_000 * attempt)           # back off a bit more every time
    log.error("giving up on %s", url)
    return False


def wait_until_quiet(page: Page) -> None:
    """Wait until the page has no network requests for 500 ms (max 10 s).
    Analytics scripts can keep the network busy, so a timeout here is not an error."""
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except PlaywrightError:
        pass
    page.wait_for_timeout(1_000)


def choose_sort_order(page: Page, sort_order: str) -> None:
    """Interact with the sort drop-down like a user would.
    Changing it makes the page reload the album list with JavaScript."""
    current = page.eval_on_selector(SORT_SELECT, "s => s.value")
    if current == sort_order:
        log.info("sort order already '%s'", sort_order)
        return
    first_card = page.eval_on_selector(CARD_SELECTOR, "a => a.getAttribute('href')")
    page.select_option(SORT_SELECT, sort_order)
    # wait until the first card is a different album -> the new list is rendered
    page.wait_for_function(
        """([sel, old]) => { const a = document.querySelector(sel);
                             return a && a.getAttribute('href') !== old; }""",
        arg=[CARD_SELECTOR, first_card], timeout=config.PAGE_TIMEOUT_MS)
    wait_until_quiet(page)          # the page re-attaches its scroll listener after re-rendering
    log.info("sort order switched from '%s' to '%s' (url: %s)", current, sort_order, page.url)


def scroll_and_collect(page: Page, limit: int) -> list[dict]:
    """Infinite scroll: scroll to the bottom, wait, read the cards, repeat."""
    cards: dict[str, dict] = {}                       # album_url -> card (keeps first position)
    idle_scrolls = 0
    scrolls = 0
    while len(cards) < limit and idle_scrolls < config.MAX_IDLE_SCROLLS:
        before = len(cards)
        for card in page.evaluate(READ_CARDS_JS):
            cards.setdefault(card["album_url"], card)
        idle_scrolls = idle_scrolls + 1 if len(cards) == before else 0
        if len(cards) >= limit:
            break
        if idle_scrolls:
            # nothing new arrived: scroll up a little first, so the page sees a fresh
            # "user reached the bottom" scroll event (its loader sometimes misses one)
            page.mouse.wheel(0, -1500)
            page.wait_for_timeout(500)
        # bring the last card into view, then scroll a bit further -> triggers the next batch
        page.locator(CARD_SELECTOR).last.scroll_into_view_if_needed()
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(config.SCROLL_PAUSE_MS)
        scrolls += 1
    log.info("   %d scrolls -> %d cards loaded (stopped: %s)", scrolls, len(cards),
             "limit reached" if len(cards) >= limit else "no new cards")
    return list(cards.values())[:limit]


def scrape_list(page: Page, genre: str, sort_order: str) -> list[dict]:
    """One album list = one genre page with one sort order."""
    url = config.LISTING_URL.format(genre=genre)
    log.info("list genre='%s' sort='%s': opening %s", genre, sort_order, url)
    if not open_with_retries(page, url, CARD_SELECTOR):
        return []
    wait_until_quiet(page)
    choose_sort_order(page, sort_order)
    scraped_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cards = scroll_and_collect(page, config.ALBUMS_PER_LIST)
    for position, card in enumerate(cards, start=1):
        card.update(genre=genre, sort_order=sort_order,
                    list_position=position, scraped_at=scraped_at)
    return cards


def scrape_album_details(page: Page, album_url: str) -> dict:
    if not open_with_retries(page, config.BASE_URL + album_url, ".hero-entity-description h1"):
        return {}
    page.wait_for_timeout(config.DETAIL_DELAY_MS)
    return page.evaluate(READ_DETAILS_JS)


class BrowserSession:
    """One Chromium browser + one tab. If the browser itself dies (for example when the laptop
    goes to sleep in the middle of a run), restart() starts a fresh one so that the albums
    collected so far are not lost and the run can continue."""

    def __init__(self, playwright):
        self.playwright = playwright
        self.restarts = 0
        self.browser = None
        self.page = None
        self._start()

    def _start(self) -> None:
        self.browser = self.playwright.chromium.launch(headless=config.HEADLESS)
        context = self.browser.new_context(user_agent=config.USER_AGENT,
                                           viewport={"width": 1366, "height": 900}, locale="en-US")
        self.page = context.new_page()

    def restart(self, reason: str) -> None:
        self.restarts += 1
        if self.restarts > config.MAX_BROWSER_RESTARTS:
            raise RuntimeError(f"browser crashed {self.restarts} times, giving up: {reason}")
        log.warning("browser crashed (%s) - restart %d/%d", reason, self.restarts, config.MAX_BROWSER_RESTARTS)
        self.close()
        self._start()

    def run(self, function, *args):
        """Call function(page, *args); after a browser crash restart it and try once more."""
        try:
            return function(self.page, *args)
        except PlaywrightError as error:
            self.restart(str(error).splitlines()[0])
            return function(self.page, *args)

    def close(self) -> None:
        try:
            self.browser.close()
        except PlaywrightError:
            pass                                       # already dead


def scrape() -> pd.DataFrame:
    """Full scraping stage. Returns the raw DataFrame and saves JSON + CSV."""
    started = time.time()
    with sync_playwright() as playwright:
        session = BrowserSession(playwright)
        try:
            # ---- part 1: album lists (one per genre and sort order) ----
            listing_rows = []
            for genre in config.GENRES:
                for sort_order in config.SORT_ORDERS:
                    rows = session.run(scrape_list, genre, sort_order)
                    log.info("list genre='%s' sort='%s': %d albums collected", genre, sort_order, len(rows))
                    listing_rows.extend(rows)
            log.info("listing pages done: %d cards in total", len(listing_rows))

            # ---- part 2: album pages (each album only once, even if it is in several genres) ----
            unique_urls = list(dict.fromkeys(r["album_url"] for r in listing_rows))[:config.MAX_DETAIL_PAGES]
            log.info("opening %d unique album pages for details", len(unique_urls))
            details = {}
            for number, album_url in enumerate(unique_urls, start=1):
                details[album_url] = session.run(scrape_album_details, album_url)
                if number % 25 == 0 or number == len(unique_urls):
                    log.info("   album pages: %d/%d", number, len(unique_urls))
        finally:
            session.close()

    raw_records = [{**row, **details.get(row["album_url"], {})} for row in listing_rows]
    if not raw_records:
        raise RuntimeError("scraper collected 0 records - website layout changed or site unreachable")

    config.RAW_JSON_PATH.write_text(json.dumps(raw_records, ensure_ascii=False, indent=1))
    raw_df = pd.DataFrame(raw_records)
    raw_df.to_csv(config.RAW_CSV_PATH, index=False)
    failed = sum(1 for url in unique_urls if not details.get(url))
    log.info("scraping finished in %.0f s: %d raw records, %d unique albums, %d album pages failed",
             time.time() - started, len(raw_df), len(unique_urls), failed)
    log.info("raw data saved to %s and %s", config.RAW_JSON_PATH.name, config.RAW_CSV_PATH.name)
    return raw_df


if __name__ == "__main__":
    config.setup_logging()
    scrape()
