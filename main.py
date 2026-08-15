import logging
import logging.handlers
import os
import signal
import sys
import time
from collections import deque

from certilogo import scan_item
from config import (
    CERTILOGO_BONUS,
    CERTILOGO_BRANDS,
    CERTILOGO_ENABLED,
    CERTILOGO_MAX_PHOTOS,
    CERTILOGO_REQUIRED,
    CERTILOGO_TIME_BUDGET,
    ITEMS_PER_SEARCH,
    LOG_FILE,
    MAX_ALERTS_PER_SEARCH,
    MAX_ALERTS_PER_SELLER,
    MAX_QUIET_ALERTS_PER_SEARCH,
    MAX_SEEN_ITEMS,
    POLL_INTERVAL,
    PRICE_INDEX_FILE,
    PRICE_INDEX_SAMPLE,
    PRICE_INDEX_TTL,
    PRIMED_SEARCHES_FILE,
    QUIET_THRESHOLD,
    REQUEST_INTERVAL,
    SEARCHES,
    SEEN_ITEMS_FILE,
    SHADOW_LOG_FILE,
    SILENT_FIRST_ROUND,
    VINTED_BASE_URL,
)
from notifier import send_vinted_alert
from pricing import PriceIndex
from scoring import (
    MAX_SELLER_POINTS,
    QUIET,
    REJECT,
    evaluate_listing,
    evaluate_seller,
    item_age_hours,
    price_delta_pct,
    verdict_for,
)
from shadow_log import ShadowLog
from state import InstanceLock, PrimedSearches, SeenStore
from vinted_api import VintedApiClient, VintedBlocked, seller_stats

logger = logging.getLogger("VintedBot")

_running = True


def setup_logging():
    handlers = [logging.StreamHandler(sys.stdout)]
    try:
        log_dir = os.path.dirname(LOG_FILE)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=5_000_000, backupCount=3))
    except OSError as err:
        print(f"File logging disabled: {err}")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=handlers,
    )


def handle_signal(signum, _frame):
    global _running
    logger.info(f"Received signal {signum}, shutting down after this round...")
    _running = False


def certilogo_relevant(search):
    """Certilogo tags only exist for some brands - don't download photos for the rest."""
    return CERTILOGO_ENABLED and any(brand in search["name"] for brand in CERTILOGO_BRANDS)


def log_decision(log, search, item, assessment, verdict, stats, user=None):
    delta, price = price_delta_pct(item, stats)
    age = item_age_hours(item)
    login, stars, count = seller_stats(user) if user else (None, "", "")
    rejected = [assessment.rejected] if assessment.rejected else []
    reasons = assessment.reasons + rejected
    log.write(
        search=search["name"],
        verdict=verdict,
        score=assessment.points,
        item_id=item.get("id"),
        title=item.get("title"),
        price=price,
        median=(stats or {}).get("median"),
        delta_pct=delta,
        age_h=round(age, 1) if age is not None else "",
        photos=len(item.get("photos") or []),
        favourites=item.get("favourite_count"),
        seller=login or (item.get("user") or {}).get("login"),
        stars=stars,
        feedback=count,
        reasons="; ".join(reasons),
        penalties="; ".join(assessment.penalties + rejected),
        url=item.get("url"),
    )


def process_search(client, search, store, seen_titles, priming, index, log):
    """Handles one search. Returns (loud alerts, quiet alerts)."""
    items = client.search_items(search, per_page=ITEMS_PER_SEARCH)
    logger.info(f"[{search['name']}] {len(items)} items on page 1")

    # API returns newest first - alert in chronological order.
    fresh = [i for i in reversed(items) if str(i.get("id")) not in store]
    for item in fresh:
        store.add(str(item.get("id")))  # mark first, so nothing is ever repeated

    if priming:
        if fresh:
            logger.info(f"[{search['name']}] first round: recorded {len(fresh)} existing items")
        return 0, 0

    stats = index.stats_for(search)
    loud = quiet = 0
    per_seller = {}

    for item in fresh:
        item_id = str(item.get("id"))
        title = (item.get("title") or "").strip()
        item["search_name"] = search["name"]
        title_key = title.lower()

        if title_key and title_key in seen_titles:
            logger.info(f"[{search['name']}] skip {item_id}: duplicate title '{title}'")
            continue

        # A seller listing the same piece in M/L/XL gets past the title filter.
        seller_id = (item.get("user") or {}).get("id")
        if seller_id and per_seller.get(seller_id, 0) >= MAX_ALERTS_PER_SELLER:
            logger.info(f"[{search['name']}] skip {item_id}: seller already alerted this round")
            continue

        assessment = evaluate_listing(item, stats, search.get("min_price_delta"))
        if assessment.rejected:
            logger.info(f"[{search['name']}] reject {item_id}: {assessment.rejected}")
            log_decision(log, search, item, assessment, REJECT, stats)
            continue

        # Skip the seller lookup when even a perfect seller could not lift this
        # item over the quiet threshold.
        if assessment.points + MAX_SELLER_POINTS < QUIET_THRESHOLD:
            logger.info(f"[{search['name']}] skip {item_id}: score {assessment.points} "
                        f"too low before seller check")
            log_decision(log, search, item, assessment, REJECT, stats)
            continue

        try:
            user = client.get_user((item.get("user") or {}).get("id"))
        except VintedBlocked as err:
            logger.warning(f"[{search['name']}] seller lookup failed for {item_id}: {err}")
            continue

        assessment.merge(evaluate_seller(user, search.get("blocked_countries") or []))
        login, stars, count = seller_stats(user)
        item["user"] = dict(item.get("user") or {},
                            login=login or (item.get("user") or {}).get("login"),
                            rating_text=stars, rating_count=count)

        verdict = REJECT if assessment.rejected else verdict_for(assessment.points)

        # Only worth the photo downloads once an item is heading for an alert.
        clg = None
        if verdict != REJECT and certilogo_relevant(search):
            clg = scan_item(item, max_photos=CERTILOGO_MAX_PHOTOS,
                            time_budget=CERTILOGO_TIME_BUDGET)
            if clg:
                assessment.add(CERTILOGO_BONUS, f"Certilogo-Code {clg['code']} in Foto "
                                                f"{clg['photo_index']}")
                verdict = verdict_for(assessment.points)
            elif CERTILOGO_REQUIRED:
                verdict = QUIET  # loud channel reserved for verified pieces

        log_decision(log, search, item, assessment, verdict, stats, user)

        if verdict == REJECT:
            logger.info(f"[{search['name']}] reject {item_id} (score {assessment.points}): "
                        f"{assessment.rejected or 'below threshold'}")
            continue

        is_quiet = verdict == QUIET
        if is_quiet and quiet >= MAX_QUIET_ALERTS_PER_SEARCH:
            continue
        if not is_quiet and loud >= MAX_ALERTS_PER_SEARCH:
            logger.info(f"[{search['name']}] alert cap reached")
            continue

        logger.info(f"[{search['name']}] {verdict.upper()} {item_id} "
                    f"(score {assessment.points}): {title}")
        try:
            sent = send_vinted_alert(item, clg_codes=[clg["code"]] if clg else [],
                                     silent=is_quiet,
                                     score=assessment.points, reasons=assessment.reasons)
        except Exception as err:
            logger.error(f"[{search['name']}] alert failed for {item_id}: {err}")
            sent = False

        if sent:
            quiet += int(is_quiet)
            loud += int(not is_quiet)
            if seller_id:
                per_seller[seller_id] = per_seller.get(seller_id, 0) + 1
            if title_key:
                seen_titles.append(title_key)

    return loud, quiet


def main():
    setup_logging()
    logger.info(f"Starting Vinted Bot with {len(SEARCHES)} searches...")

    lock = InstanceLock()
    try:
        lock.acquire()
    except RuntimeError as err:
        logger.error(str(err))
        return 1

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    store = SeenStore(SEEN_ITEMS_FILE, max_entries=MAX_SEEN_ITEMS)
    client = VintedApiClient(base_url=VINTED_BASE_URL, min_interval=REQUEST_INTERVAL)
    index = PriceIndex(client, path=PRICE_INDEX_FILE, ttl=PRICE_INDEX_TTL,
                       sample_size=PRICE_INDEX_SAMPLE)
    log = ShadowLog(SHADOW_LOG_FILE)
    seen_titles = deque(maxlen=200)
    primed = PrimedSearches(PRIMED_SEARCHES_FILE)
    blocked_rounds = 0

    try:
        while _running:
            round_loud = round_quiet = round_failures = 0

            for search in SEARCHES:
                if not _running:
                    break
                priming = SILENT_FIRST_ROUND and search["name"] not in primed
                try:
                    loud, quiet = process_search(client, search, store, seen_titles,
                                                 priming, index, log)
                    round_loud += loud
                    round_quiet += quiet
                    primed.add(search["name"])
                except VintedBlocked as err:
                    round_failures += 1
                    logger.error(f"[{search['name']}] {err}")
                except Exception as err:
                    round_failures += 1
                    logger.exception(f"[{search['name']}] unexpected error: {err}")

            if round_failures >= len(SEARCHES):
                blocked_rounds += 1
                cooldown = min(900, POLL_INTERVAL * (2 ** blocked_rounds))
                logger.error(f"All searches failed - cooling down for {cooldown}s")
            else:
                blocked_rounds = 0
                cooldown = POLL_INTERVAL
                logger.info(f"Round done: {round_loud} alerts, {round_quiet} silent, "
                            f"{round_failures} failed searches, {len(store)} items seen")

            slept = 0
            while _running and slept < cooldown:
                time.sleep(min(2, cooldown - slept))
                slept += 2
    finally:
        lock.release()
        logger.info("Bot stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
