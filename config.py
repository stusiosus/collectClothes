import os

from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

VINTED_BASE_URL = "https://www.vinted.de"

# --- Vinted IDs (verified against vinted.de) ---------------------------------
BRANDS = {
    "Stone Island": 73306,
    "Fred Perry": 2929,
    "C.P. Company": 73952,
}

# Herren > Kleidung
CATALOGS = {
    "Pullover": 79,     # Pullover & Sweater
    "T-Shirts": 76,     # Tops & T-Shirts (inkl. Polohemden)
    "Jacken": 1206,     # Jacken & Mäntel
}

SIZE_IDS = [209, 210]  # L, XL (208 waere M)
STATUS_IDS = [2, 3]         # Sehr gut / Gut
CURRENCY = "EUR"


# Per brand blocked seller countries (ISO code, e.g. "FR").
# Bei Stone Island und C.P. Company haeufen sich Faelschungen aus Frankreich,
# darum dort hart gesperrt. Fred Perry ist unauffaellig und bleibt offen.
BLOCKED_COUNTRIES = {
    "Stone Island": ["FR"],
    "C.P. Company": ["FR"],
    "Fred Perry": [],
}

# Wie weit ein Angebot mindestens unter dem Marktpreis liegen muss.
# Fred Perry ist deutlich enger bepreist als die Hype-Marken: bei -40% blieben
# dort ueber alle drei Kategorien null Treffer uebrig, bei -25% sind es ein
# paar echte. None schaltet die Regel fuer eine Marke ganz ab.
MIN_PRICE_DELTA_PCT = 40  # Standard fuer alle Marken
MIN_PRICE_DELTA_BY_BRAND = {
    "Fred Perry": 25,
}


def _search(brand, category, price_from, price_to):
    """Builds one search definition (brand x category x price range)."""
    return {
        "name": f"{brand} {category}",
        "brand_ids": [BRANDS[brand]],
        "catalog_ids": [CATALOGS[category]],
        "size_ids": SIZE_IDS,
        "status_ids": STATUS_IDS,
        "price_from": price_from,
        "price_to": price_to,
        "currency": CURRENCY,
        "blocked_countries": BLOCKED_COUNTRIES.get(brand, []),
        "min_price_delta": MIN_PRICE_DELTA_BY_BRAND.get(brand, MIN_PRICE_DELTA_PCT),
    }


# --- Searches ---------------------------------------------------------------
# Preisspannen pro Marke/Kategorie - hier anpassen.
# Die Obergrenzen sind bewusst weit: ob etwas ein Schnäppchen ist, entscheidet
# der Vergleich mit dem Marktpreis (siehe pricing.py), nicht die absolute Zahl.
# Eine 600-Euro-Jacke fuer 260 ist ein Treffer, ein enges Fenster wuerde sie
# nie zeigen. Die Untergrenze haelt Zubehoer und offensichtlichen Ramsch raus.
SEARCHES = [
    _search("Stone Island", "Pullover", 40, 200),
    _search("Stone Island", "T-Shirts", 20, 120),
    _search("Stone Island", "Jacken", 80, 500),
    _search("C.P. Company", "Pullover", 40, 200),
    _search("C.P. Company", "T-Shirts", 20, 120),
    _search("C.P. Company", "Jacken", 80, 500),
    _search("Fred Perry", "Pullover", 30, 150),
    _search("Fred Perry", "T-Shirts", 15, 90),
    _search("Fred Perry", "Jacken", 50, 250),
]

# --- Scraper Settings -------------------------------------------------------
POLL_INTERVAL = 90            # Seconds between full rounds over all searches
REQUEST_INTERVAL = 1.5        # Minimum seconds between two Vinted requests
ITEMS_PER_SEARCH = 20         # How many newest items to pull per search
MAX_ALERTS_PER_SEARCH = 5     # Safety cap so one search can't flood Telegram
MAX_QUIET_ALERTS_PER_SEARCH = 5   # Same cap for the silent channel
SEEN_ITEMS_FILE = os.environ.get("SEEN_ITEMS_FILE", "data/seen_items.txt")
MAX_SEEN_ITEMS = 5000         # Older IDs are pruned from the file
LOG_FILE = os.environ.get("LOG_FILE", "logs/bot.log")
PRIMED_SEARCHES_FILE = os.environ.get("PRIMED_SEARCHES_FILE", "data/primed_searches.txt")

# The very first round of a *new* search only records what is already online
# instead of alerting for it. Prevents a flood of ~180 messages when adding
# searches. Which searches are already primed is remembered across restarts.
SILENT_FIRST_ROUND = True

# --- Telegram Configuration -------------------------------------------------
# Get these from @BotFather and @userinfobot or similar
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "YOUR_CHAT_ID_HERE")

# --- Filter Criteria --------------------------------------------------------
# Hard knock-outs only. Everything else is handled by the score below, so a
# borderline listing lands in the silent channel instead of being thrown away.
MIN_SELLER_RATING = 4.0       # Rejected only if the seller has enough ratings
MIN_SELLER_RATING_COUNT = 10  # ...this many. Fewer ratings only cost points.
REJECT_SELLERS_WITHOUT_RATINGS = True  # 0 Bewertungen = raus, kein Alert

# --- Bargain scoring --------------------------------------------------------
LOUD_THRESHOLD = 50     # >= this: normal alert with notification
QUIET_THRESHOLD = 25    # >= this: silent alert; below: shadow log only
MAX_ALERTS_PER_SELLER = 1   # Per round - stops fake shops from flooding you
TOO_CHEAP_RATIO = 0.40  # Below 40% of the median a price is a fake signal

# Die harte Preis-Untergrenze (MIN_PRICE_DELTA_PCT und die Ausnahmen pro Marke)
# steht oben bei den Suchen, weil sie dort in jede Suche eingebaut wird.

PRICE_INDEX_FILE = os.environ.get("PRICE_INDEX_FILE", "data/price_index.json")
PRICE_INDEX_TTL = 6 * 3600    # Refresh the market median every 6h
PRICE_INDEX_SAMPLE = 96       # Listings sampled per search for the median

# Every decision (also the rejections) is logged here, so thresholds can be
# tuned on data instead of on gut feeling.
SHADOW_LOG_FILE = os.environ.get("SHADOW_LOG_FILE", "data/shadow_log.csv")

# --- Certilogo ---------------------------------------------------------------
# Scannt die Fotos eines Treffers nach dem Certilogo-QR-Code. Laeuft nur fuer
# Artikel, die es ohnehin in einen der beiden Alert-Kanaele geschafft haben.
CERTILOGO_ENABLED = True
CERTILOGO_BRANDS = ["Stone Island", "C.P. Company"]  # Fred Perry nutzt kein Certilogo
CERTILOGO_BONUS = 15          # Punkte, wenn ein Code gefunden wurde
CERTILOGO_MAX_PHOTOS = 8      # Wie viele Fotos pro Artikel geprueft werden
CERTILOGO_TIME_BUDGET = 12.0  # Sekunden, danach Abbruch - Tempo geht vor
CERTILOGO_REQUIRED = False    # True: nur noch Artikel MIT Code laut melden

BLOCK_KEYWORDS = [
    "replica", "replika", "1:1", "aaa+", "batch", " reps", "reps ", "repbox",
    "dhgate", "aliexpress", "pandabuy", "dupe", "inspired by", "fake",
    "nicht original", "no original", "unauthorized",
]

GOOD_KEYWORDS = [
    "rechnung", "quittung", "beleg", "etikett", "certilogo", "ovp",
    "originalverpackung", "neu mit etikett", "nwt", "invoice",
]
