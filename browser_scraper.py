import logging
import json
import time
import re
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth

logger = logging.getLogger(__name__)

class VintedPlaywrightScraper:
    def __init__(self, headless=True):
        self.headless = headless
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=self.headless)
        self.context = self.browser.new_context(
            viewport={'width': 1280, 'height': 800}
        )
        self.page = self.context.new_page()
        
        stealth_config = Stealth(
            iframe_content_window=False,
            chrome_app=False,
            chrome_csi=False,
            chrome_load_times=False,
            chrome_runtime=False
        )
        stealth_config.apply_stealth_sync(self.page)
        
        self._last_items = []
        self._last_item_details = {}

    def _handle_cookie_banner(self):
        try:
            selectors = ["#onetrust-accept-btn-handler", "button:has-text('OK')", "button:has-text('Alle akzeptieren')"]
            for selector in selectors:
                btn = self.page.query_selector(selector)
                if btn and btn.is_visible():
                    btn.click(timeout=3000)
                    time.sleep(1)
                    break
        except: pass

    def _intercept_response(self, response):
        try:
            if "api/v2/items/" in response.url and response.status == 200:
                data = response.json()
                item = data.get("item")
                if item:
                    item_id = str(item.get("id"))
                    if item_id not in self._last_item_details:
                        self._last_item_details[item_id] = {"id": item_id, "photos": [], "user": {}}
                    
                    photos = item.get("photos", [])
                    new_photos = []
                    for p in photos:
                        url = p.get("url")
                        if url:
                            high_res = url.replace('/thumb/', '/f800/').replace('/310x430/', '/f800/').replace('/f400/', '/f800/')
                            new_photos.append({"url": url, "full_size_url": high_res})
                    
                    self._last_item_details[item_id]["photos"] = new_photos
                    
                    user_data = item.get("user")
                    if user_data:
                        self._last_item_details[item_id]["user"].update({
                            "login": user_data.get("login"),
                            "rating_count": user_data.get("feedback_count") or 0,
                            "rating_text": user_data.get("feedback_reputation") or 0.0
                        })
            elif "catalog/items" in response.url and response.status == 200:
                data = response.json()
                self._last_items = data.get("items", [])
        except: pass

    def get_new_items(self, url):
        self._last_items = []
        self.page.on("response", self._intercept_response)
        try:
            logger.info(f"Navigating to {url}")
            self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
            self._handle_cookie_banner()
            time.sleep(3)
            
            if not self._last_items:
                self._last_items = self.page.evaluate("""() => {
                    const items = [];
                    document.querySelectorAll('[data-testid^="grid-item"], .feed-grid__item, .item-card').forEach(el => {
                        const link = el.querySelector('a[href*="/items/"]');
                        if (link) {
                            const idMatch = link.href.match(/items\/(\d+)/);
                            if (idMatch) {
                                items.push({
                                    id: idMatch[1],
                                    title: el.querySelector('img')?.alt || 'Stone Island Item',
                                    url: link.href
                                });
                            }
                        }
                    });
                    return items;
                }""")
            return self._last_items
        except Exception as e:
            logger.error(f"Error fetching items: {e}")
            return []
        finally:
            self.page.remove_listener("response", self._intercept_response)

    def get_item_details(self, item_id):
        url = f"https://www.vinted.de/items/{item_id}"
        self.page.on("response", self._intercept_response)
        try:
            logger.info(f"Navigating to item page: {url}")
            self.page.goto(url, wait_until="domcontentloaded", timeout=40000)
            self._handle_cookie_banner()
            time.sleep(3)

            details = self._last_item_details.get(str(item_id), {"id": item_id, "photos": [], "user": {}})
            
            if not details.get("photos"):
                details["photos"] = self.page.evaluate("""() => {
                    const results = [];
                    document.querySelectorAll('.item-photos img, [data-testid="item-photo"] img').forEach(img => {
                        if (img.src && img.src.includes('vinted.net')) {
                            results.push({ url: img.src, full_size_url: img.src.replace('/thumb/', '/f800/').replace('/f400/', '/f800/') });
                        }
                    });
                    return results;
                }""")

            if not details.get("user") or not details["user"].get("login"):
                details["user"] = self.page.evaluate("""() => {
                    const info = {};
                    const nameEl = document.querySelector('.web_ui__Cell__title span, [data-testid="seller-info-title"]');
                    if (nameEl) info.login = nameEl.innerText.trim();
                    
                    const ratingContainer = document.querySelector('.web_ui__Rating__rating');
                    if (ratingContainer) {
                        const ariaLabel = ratingContainer.getAttribute('aria-label');
                        if (ariaLabel) {
                            // Format is usually "4.5 out of 5 stars" or similar
                            const ratingMatch = ariaLabel.match(/([\\d[\\.,]+)\\s*(?:out of|von|von)\\s*5/i);
                            if (ratingMatch) info.rating_text = parseFloat(ratingMatch[1].replace(',', '.'));
                            
                            // Count match for reviews
                            const countMatch = ariaLabel.match(/(\\d+)\\s*(?:ratings|reviews|Bewertungen)/i);
                            if (countMatch) info.rating_count = parseInt(countMatch[1]);
                        }
                        
                        // Fallback 1: Count stars manually if rating_text is missing
                        if (!info.rating_text) {
                            info.rating_text = ratingContainer.querySelectorAll('.web_ui__Star__filled, [class*="Star__filled"]').length;
                        }
                        
                        // Fallback 2: Find the count span
                        if (!info.rating_count) {
                            const spans = ratingContainer.querySelectorAll('span');
                            for (let i = spans.length - 1; i >= 0; i--) {
                                const text = spans[i].innerText.trim();
                                const m = text.match(/(\\d+)/);
                                if (m) {
                                    info.rating_count = parseInt(m[1]);
                                    break;
                                }
                            }
                        }
                    } else {
                        // No rating container means 0 ratings
                        info.rating_text = 0.0;
                        info.rating_count = 0;
                    }
                    return info;
                }""")

            details["description"] = self.page.evaluate("() => document.querySelector('.item-description, [data-testid=\"item-description\"]')?.innerText || ''")
            
            return details
        except Exception as e:
            logger.error(f"Error fetching item details: {e}")
            return {}
        finally:
            self.page.remove_listener("response", self._intercept_response)

    def close(self):
        try:
            self.browser.close()
            self.pw.stop()
        except: pass
