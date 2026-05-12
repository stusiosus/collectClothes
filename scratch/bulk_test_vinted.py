import os
import requests
import cv2
import numpy as np
import logging
import sys
from browser_scraper import VintedPlaywrightScraper

# Add root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from authenticity import scan_image_for_clg

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("BulkTest")

def run_bulk_test(item_id):
    logger.info(f"--- BULK TEST START für Item {item_id} ---")
    
    # Ensure scratch directory exists
    os.makedirs("scratch/bulk_images", exist_ok=True)
    
    scraper = VintedPlaywrightScraper(headless=True)
    try:
        details = scraper.get_item_details(item_id)
        if not details or "photos" not in details:
            logger.error("Keine Fotos gefunden.")
            return

        photos = details["photos"]
        logger.info(f"Gefundene Fotos: {len(photos)}")
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://www.vinted.de/'
        }

        for i, photo in enumerate(photos):
            url = photo if isinstance(photo, str) else photo.get('full_size_url')
            local_path = f"scratch/bulk_images/img_{i+1}.webp"
            
            # Download
            logger.info(f"Downloade Bild {i+1}: {url[:60]}...")
            res = requests.get(url, headers=headers, timeout=10)
            if res.status_code == 200:
                with open(local_path, "wb") as f:
                    f.write(res.content)
                
                # Scan
                logger.info(f"Scanne Bild {i+1}...")
                clg = scan_image_for_clg(url) # Hier nutzen wir die echte Funktion mit Browser-Headern
                if clg:
                    logger.info(f"🎯 TREFFER in Bild {i+1}: {clg}")
                else:
                    logger.info(f"❌ Nichts gefunden in Bild {i+1}")
            else:
                logger.error(f"Download fehlgeschlagen für Bild {i+1}: {res.status_code}")

    finally:
        scraper.close()
        logger.info("--- BULK TEST ENDE ---")

if __name__ == "__main__":
    run_bulk_test("8864003161")
