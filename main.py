import time
import logging
import os
from browser_scraper import VintedPlaywrightScraper
from authenticity import verify_certilogo
from notifier import send_vinted_alert
from config import VINTED_URL, POLL_INTERVAL, SEEN_ITEMS_FILE, MIN_SELLER_RATING, MIN_SELLER_RATING_COUNT

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("VintedBot")

def load_seen_items():
    if os.path.exists(SEEN_ITEMS_FILE):
        with open(SEEN_ITEMS_FILE, 'r') as f:
            return set(line.strip() for line in f if line.strip())
    return set()

def save_seen_item(item_id):
    with open(SEEN_ITEMS_FILE, 'a') as f:
        f.write(f"{item_id}\n")

def main():
    logger.info("Starting Vinted Authenticity Bot (Docker Ready)...")
    seen_items = load_seen_items()
    seen_titles = set() # Secondary filter for duplicate listings
    logger.info(f"Loaded {len(seen_items)} seen items.")
    
    while True:
        scraper = None
        try:
            logger.info("Initializing fresh scraper...")
            scraper = VintedPlaywrightScraper(headless=True)
            
            while True:
                try:
                    logger.info("Checking for new items...")
                    items = scraper.get_new_items(VINTED_URL)
                    
                    new_count = 0
                    for item in items[:5]:
                        item_id = str(item.get("id"))
                        title = item.get("title", "").strip()
                        
                        # Primary ID filter + Secondary Title filter
                        if item_id not in seen_items and title not in seen_titles:
                            logger.info(f"New item found: {title} ({item_id})")
                            
                            # Get full details
                            details = scraper.get_item_details(item_id)
                            
                            # --- Seller Filter ---
                            user = details.get("user", {})
                            login = user.get("login")
                            
                            try:
                                raw_rating = user.get("rating_text")
                                rating = float(raw_rating) if raw_rating is not None else 0.0
                                rating_count = int(user.get("rating_count") or 0)
                            except:
                                rating, rating_count = 0.0, 0
                            
                            # STRICTOR FILTER: Block Unknown or Zero-rated sellers immediately
                            if not login or login == "Unknown" or rating_count < MIN_SELLER_RATING_COUNT:
                                logger.info(f"Skipping item {item_id}: Poor seller reputation ({login}, {rating_count} revs)")
                                seen_items.add(item_id)
                                save_seen_item(item_id)
                                continue
                            
                            if rating < MIN_SELLER_RATING:
                                logger.info(f"Skipping item {item_id}: Rating too low ({rating})")
                                seen_items.add(item_id)
                                save_seen_item(item_id)
                                continue
                            
                            # --- MARK AS SEEN ---
                            seen_items.add(item_id)
                            seen_titles.add(title) # Prevent same title duplicates
                            save_seen_item(item_id)
                            
                            item.update(details)
                            logger.info(f"Sending alert for {title}...")
                            
                            try:
                                send_vinted_alert(item, clg_codes=[])
                            except Exception as alert_err:
                                logger.error(f"Alert failed: {alert_err}")

                            new_count += 1
                            if len(seen_titles) > 100: seen_titles.pop() # Keep memory clean
                            time.sleep(1)
                    
                    if new_count == 0:
                        logger.info("No new items.")
                    
                    time.sleep(POLL_INTERVAL)

                except Exception as loop_err:
                    logger.error(f"Error in processing loop: {loop_err}")
                    if "running event loop" in str(loop_err) or "browser" in str(loop_err).lower():
                        break # Break to re-initialize scraper
                    time.sleep(10)

        except Exception as startup_err:
            logger.error(f"Scraper startup failed: {startup_err}")
            time.sleep(20)
        finally:
            if scraper:
                try: scraper.close()
                except: pass

if __name__ == "__main__":
    main()
