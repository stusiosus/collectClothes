import logging
import sys
import os
from authenticity import scan_image_for_clg

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("ManualTest")

def run_test():
    url = "https://images1.vinted.net/t/05_008cc_8dY4xo1aD6Y91ZcEFik4GbM9/f800/1778432072.webp?s=048c4e0d3e41254cbbc0919fa50a0304a595b673"
    logger.info(f"--- Manueller Test für QR-Bild ---")
    logger.info(f"URL: {url}")
    
    # Der Scan nutzt jetzt die neuen Browser-Header
    clg = scan_image_for_clg(url)
    
    if clg:
        logger.info(f"🎯 VOLTREFFER! Code erkannt: {clg}")
    else:
        logger.warning("❌ Auch in diesem Bild wurde nichts erkannt. Prüfe Log oben.")

if __name__ == "__main__":
    run_test()
