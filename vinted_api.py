"""HTTP client for the public Vinted catalog API.

The bot used to drive a full Chromium via Playwright and scrape the DOM, which
is the main reason it kept dying (browser crashes, navigation timeouts, dead
pages). Everything the bot needs is available from two anonymous JSON
endpoints, so the browser is only kept as a last-resort way to obtain cookies
when plain HTTP gets blocked.
"""

import logging
import random
import time

import requests

logger = logging.getLogger("vinted_api")

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)

BLOCKED_STATUS = (401, 403, 429, 503)


class VintedBlocked(Exception):
    """Raised when Vinted refuses to answer after all retries."""


class VintedApiClient:
    def __init__(self, base_url="https://www.vinted.de", timeout=20,
                 min_interval=1.5, session_ttl=1800, user_cache_ttl=6 * 3600):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.min_interval = min_interval
        self.session_ttl = session_ttl
        self.user_cache_ttl = user_cache_ttl

        self._session = None
        self._session_born = 0.0
        self._last_request = 0.0
        self._blocked_streak = 0
        self._use_cloudscraper = False
        self._user_cache = {}

    # --- session handling ---------------------------------------------------
    def _build_session(self):
        session = None
        if self._use_cloudscraper:
            try:
                import cloudscraper

                session = cloudscraper.create_scraper(
                    browser={"browser": "chrome", "platform": "darwin", "desktop": True}
                )
                logger.info("Using cloudscraper session")
            except Exception as err:  # pragma: no cover - optional dependency
                logger.warning(f"cloudscraper unavailable ({err}), using plain requests")

        if session is None:
            session = requests.Session()

        session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
            "Referer": f"{self.base_url}/",
            "X-Requested-With": "XMLHttpRequest",
        })
        return session

    def _ensure_session(self, force=False):
        expired = time.time() - self._session_born > self.session_ttl
        if self._session is not None and not force and not expired:
            return

        session = self._build_session()
        try:
            response = session.get(f"{self.base_url}/", timeout=self.timeout,
                                   headers={"Accept": "text/html,application/xhtml+xml"})
            logger.info(f"Session bootstrap: HTTP {response.status_code}, "
                        f"{len(session.cookies)} cookies")
            if response.status_code >= 400 or not session.cookies:
                self._inject_browser_cookies(session)
        except requests.RequestException as err:
            logger.warning(f"Session bootstrap failed: {err}")
            self._inject_browser_cookies(session)

        self._session = session
        self._session_born = time.time()

    def _inject_browser_cookies(self, session):
        """Last resort: start a headless browser once just to collect cookies."""
        try:
            from playwright.sync_api import sync_playwright
        except Exception as err:
            logger.warning(f"Playwright fallback unavailable: {err}")
            return

        logger.info("Falling back to headless browser for cookies...")
        pw = browser = None
        try:
            pw = sync_playwright().start()
            browser = pw.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
            )
            context = browser.new_context(user_agent=USER_AGENT, locale="de-DE")
            page = context.new_page()
            page.goto(f"{self.base_url}/", wait_until="domcontentloaded", timeout=45000)
            time.sleep(3)
            for cookie in context.cookies():
                session.cookies.set(cookie["name"], cookie["value"],
                                    domain=cookie.get("domain"), path=cookie.get("path", "/"))
            logger.info(f"Browser handed over {len(session.cookies)} cookies")
        except Exception as err:
            logger.error(f"Browser cookie fallback failed: {err}")
        finally:
            for closer in (getattr(browser, "close", None), getattr(pw, "stop", None)):
                if closer:
                    try:
                        closer()
                    except Exception:
                        pass

    # --- low level ----------------------------------------------------------
    def _throttle(self):
        wait = self.min_interval - (time.time() - self._last_request)
        if wait > 0:
            time.sleep(wait + random.uniform(0, 0.4))
        self._last_request = time.time()

    def _get_json(self, path, params=None, retries=4):
        last_error = "unknown"
        for attempt in range(1, retries + 1):
            self._ensure_session()
            self._throttle()
            try:
                response = self._session.get(f"{self.base_url}{path}", params=params,
                                             timeout=self.timeout)
            except requests.RequestException as err:
                last_error = f"network error: {err}"
                logger.warning(f"{path} attempt {attempt}/{retries}: {last_error}")
                self._backoff(attempt)
                self._ensure_session(force=True)
                continue

            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError:
                    last_error = "non-JSON response (likely a block page)"
                    logger.warning(f"{path} attempt {attempt}/{retries}: {last_error}")
                    self._register_block()
                    self._backoff(attempt)
                    self._ensure_session(force=True)
                    continue
                self._blocked_streak = 0
                return data

            if response.status_code == 404:
                return None

            last_error = f"HTTP {response.status_code}"
            logger.warning(f"{path} attempt {attempt}/{retries}: {last_error}")
            if response.status_code in BLOCKED_STATUS:
                self._register_block()
                self._backoff(attempt)
                self._ensure_session(force=True)
            else:
                self._backoff(attempt)

        raise VintedBlocked(f"{path} failed after {retries} attempts ({last_error})")

    def _register_block(self):
        self._blocked_streak += 1
        if self._blocked_streak >= 3 and not self._use_cloudscraper:
            logger.warning("Repeated blocks - switching to cloudscraper session")
            self._use_cloudscraper = True

    def _backoff(self, attempt):
        time.sleep(min(60, 4 * (2 ** (attempt - 1))) + random.uniform(0, 2))

    # --- public API ---------------------------------------------------------
    def search_items(self, search, per_page=20):
        """Returns the newest items for one search definition."""
        params = {
            "page": 1,
            "per_page": per_page,
            "order": "newest_first",
            "currency": search.get("currency", "EUR"),
        }
        for key, api_key in (("catalog_ids", "catalog_ids"), ("brand_ids", "brand_ids"),
                             ("size_ids", "size_ids"), ("status_ids", "status_ids")):
            values = search.get(key)
            if values:
                params[api_key] = ",".join(str(v) for v in values)
        for key in ("price_from", "price_to"):
            if search.get(key) is not None:
                params[key] = search[key]
        if search.get("search_text"):
            params["search_text"] = search["search_text"]

        data = self._get_json("/api/v2/catalog/items", params) or {}
        return data.get("items", [])

    def get_user(self, user_id):
        """Seller profile incl. feedback stats. Cached, because many items share a seller."""
        user_id = str(user_id)
        cached = self._user_cache.get(user_id)
        if cached and time.time() - cached[0] < self.user_cache_ttl:
            return cached[1]

        data = self._get_json(f"/api/v2/users/{user_id}") or {}
        user = data.get("user") or {}
        if len(self._user_cache) > 500:
            self._user_cache.clear()
        self._user_cache[user_id] = (time.time(), user)
        return user


def seller_stats(user):
    """Normalises a Vinted user payload to (login, stars 0-5, feedback count)."""
    login = (user or {}).get("login")
    try:
        reputation = float((user or {}).get("feedback_reputation") or 0.0)
    except (TypeError, ValueError):
        reputation = 0.0
    try:
        count = int((user or {}).get("feedback_count") or 0)
    except (TypeError, ValueError):
        count = 0
    # feedback_reputation is a 0..1 ratio, the UI shows it as 0..5 stars.
    stars = round(reputation * 5, 2) if reputation <= 1 else round(reputation, 2)
    return login, stars, count
