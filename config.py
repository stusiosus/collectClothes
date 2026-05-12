import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Vinted Configuration
VINTED_URL = "https://www.vinted.de/catalog?catalog[]=79&brand_ids[]=73306&size_ids[]=208&size_ids[]=209&size_ids[]=210&order=newest_first&status_ids[]=2&status_ids[]=3&price_from=40.00&currency=EUR&price_to=60.00"

# Scraper Settings
POLL_INTERVAL = 30  # Seconds between checks
SEEN_ITEMS_FILE = "seen_items.txt"

# Telegram Configuration
# Get these from @BotFather and @userinfobot or similar
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "YOUR_CHAT_ID_HERE")

# Filter Criteria
MIN_SELLER_RATING = 4.0  # Minimum average rating
MIN_SELLER_RATING_COUNT = 10  # Minimum number of ratings
