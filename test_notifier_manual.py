import logging
import sys
import os

# Add the project directory to sys.path
sys.path.append('/Users/paul/Documents/Entwicklung/Business_ideas/collectClothes')

from notifier import send_vinted_alert

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("TestNotifier")

def test_manual():
    # Dummy Item Data
    dummy_item = {
        "id": "123456789",
        "title": "Stone Island Jacket Test",
        "price": "250.00",
        "currency": "EUR",
        "url": "/items/123456789-stone-island-jacket",
        "brand_title": "Stone Island",
        "user": {
            "login": "test_seller",
            "rating_count": 15,
            "rating_text": "4.5"
        },
        "photos": [
            {
                "url": "https://images1.vinted.net/t/01_01234_ABCDE/f800/12345.jpeg" # Dummy URL
            }
        ]
    }
    
    clg_codes = ["065GF27P81"]
    
    logger.info("--- TEST 1: Sending with Photo (might fail and trigger fallback) ---")
    success = send_vinted_alert(dummy_item, clg_codes)
    logger.info(f"Test 1 Success: {success}")
    
    print("\n" + "="*30 + "\n")
    
    logger.info("--- TEST 2: Sending WITHOUT Photo (Direct Message) ---")
    dummy_item_no_photo = dummy_item.copy()
    dummy_item_no_photo["photos"] = []
    success = send_vinted_alert(dummy_item_no_photo, clg_codes)
    logger.info(f"Test 2 Success: {success}")

if __name__ == "__main__":
    test_manual()
