import time
import logging
import os
from browser_scraper import VintedPlaywrightScraper
from authenticity import verify_certilogo, scan_image_for_clg, extract_clg_code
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
    logger.info(f"Loaded {len(seen_items)} seen items.")
    
    scraper = VintedPlaywrightScraper(headless=True)
    
    try:
        while True:
            try:
                logger.info("Checking for new items...")
                items = scraper.get_new_items(VINTED_URL)
                
                new_count = 0
                for item in items[:3]:
                    item_id = str(item.get("id"))
                    
                    if item_id not in seen_items:
                        logger.info(f"New item found: {item.get('title')} ({item_id})")
                        
                        # Get full details (including seller info)
                        details = scraper.get_item_details(item_id)
                        
                        # --- Seller Filter ---
                        user = details.get("user", {})
                        rating = float(user.get("rating_text", 0.0))
                        rating_count = int(user.get("rating_count", 0))
                        
                        if rating < MIN_SELLER_RATING or rating_count < MIN_SELLER_RATING_COUNT:
                            logger.info(f"Skipping item {item_id}: Seller rating too low ({rating} stars, {rating_count} reviews)")
                            seen_items.add(item_id)
                            save_seen_item(item_id)
                            continue
                        
                        logger.info(f"✅ Seller filter passed: {user.get('login')} ({rating} stars, {rating_count} reviews)")
                        
                        # Scan for CLG codes in description
                        description = details.get("description", "")
                        clg_codes = []
                        
                        desc_code = extract_clg_code(description)
                        if desc_code:
                            logger.info(f"Found CLG code in description: {desc_code}")
                            clg_codes.append(desc_code)
                            
                        # Scan photos if no code found in description
                        photos = details.get("photos", [])
                        if not clg_codes and photos:
                            to_scan = photos[:15]
                            logger.info(f"Scanning up to {len(to_scan)} images for CLG/QR...")
                            
                            for i, p in enumerate(to_scan):
                                url = p.get("full_size_url") or p.get("url")
                                if not url: continue
                                
                                logger.info(f"Scanning image {i+1}/{len(to_scan)}...")
                                found_code = scan_image_for_clg(url)
                                if found_code:
                                    clg_codes.append(found_code)
                                    break
                                    
                        # Send alert if CLG codes were found
                        if clg_codes:
                            logger.info(f"✅ SUCCESS: Found CLG codes {clg_codes}. Sending alert...")
                            item.update(details)
                        
                        send_vinted_alert(item, clg_codes=list(set(clg_codes)))
                        
                        seen_items.add(item_id)
                        save_seen_item(item_id)
                        new_count += 1
                        time.sleep(1)
                
                if new_count == 0:
                    logger.info("No new items found.")
                else:
                    logger.info(f"Processed {new_count} new items.")

            except Exception as e:
                logger.error(f"Error in main loop: {e}", exc_info=True)
                
            time.sleep(POLL_INTERVAL)
    finally:
        scraper.close()

if __name__ == "__main__":
    main()
