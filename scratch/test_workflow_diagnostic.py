import logging
import sys
import os

# Ensure we can import from the main directory
sys.path.append('/Users/paul/Documents/Entwicklung/Business_ideas/collectClothes')

from browser_scraper import VintedPlaywrightScraper

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("Diagnose")

def run_test():
    test_url = "https://www.vinted.de/items/8819308351-maglione-stone-island-azzurra-in-lana-vintage-80s-90s-sci-oldschool-y2k-originale?referrer=catalog"
    item_id = "8854733817"
    
    logger.info("--- DIAGNOSE START ---")
    logger.info(f"Teste URL: {test_url}")
    
    scraper = VintedPlaywrightScraper(headless=True)
    try:
        details = scraper.get_item_details(item_id)
        photos = details.get("photos", [])
        
        logger.info(f"Ergebnis: {len(photos)} Bilder gefunden.")
        
        if photos:
            for i, p in enumerate(photos):
                url = p.get("full_size_url")
                logger.info(f"Bild {i+1}: {url}")
                
                # Optional: Hier könnten wir jetzt auch die authenticity.scan_image_for_clg(url) testen
                from authenticity import scan_image_for_clg
                res = scan_image_for_clg(url)
                if res:
                    logger.info(f"✅ TREFFER in Bild {i+1}: {res}")
                else:
                    logger.info(f"❌ Nichts gefunden in Bild {i+1}")
        else:   
            logger.warning("Keine Bilder gefunden!")
            
    finally:
        scraper.close()
        logger.info("--- DIAGNOSE ENDE ---")

if __name__ == "__main__":
    run_test()
