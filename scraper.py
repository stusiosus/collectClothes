import cloudscraper
import json
import logging
from urllib.parse import urlparse, parse_qs
from bs4 import BeautifulSoup

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class VintedScraper:
    def __init__(self):
        self.scraper = cloudscraper.create_scraper(
            browser={
                'browser': 'chrome',
                'platform': 'windows',
                'desktop': True
            }
        )
        self.session_cookie = None

    def _get_session_cookie(self):
        """Visits the main page to get session cookies and CSRF token."""
        try:
            url = "https://www.vinted.de/"
            response = self.scraper.get(url)
            
            # Extract CSRF token from meta tags
            soup = BeautifulSoup(response.text, 'html.parser')
            csrf_meta = soup.find('meta', {'name': 'csrf-token'})
            if csrf_meta:
                csrf_token = csrf_meta.get('content')
                self.scraper.headers.update({
                    'X-CSRF-Token': csrf_token,
                    'Accept': 'application/json, text/plain, */*',
                    'X-Requested-With': 'XMLHttpRequest'
                })
                logger.info(f"CSRF token obtained: {csrf_token[:10]}...")
            else:
                logger.warning("CSRF token not found in meta tags.")
            
            self.session_cookie = response.cookies
            logger.info("Session refreshed.")
        except Exception as e:
            logger.error(f"Error getting session cookie: {e}")

    def parse_vinted_url(self, url):
        """Extracts API parameters from a Vinted catalog URL."""
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        
        api_params = {
            "page": params.get("page", [1])[0],
            "per_page": 20,
            "order": params.get("order", ["newest_first"])[0],
        }
        
        # Mapping standard catalog params to API params
        mappings = {
            "catalog[]": "catalog_ids",
            "brand_ids[]": "brand_ids",
            "size_ids[]": "size_ids",
            "status_ids[]": "status_ids",
            "price_from": "price_from",
            "price_to": "price_to",
            "currency": "currency"
        }
        
        for key, api_key in mappings.items():
            if key in params:
                api_params[api_key] = ",".join(params[key])
                
        return api_params

    def get_new_items(self, url):
        """Fetches the latest items from the catalog API."""
        if not self.session_cookie:
            self._get_session_cookie()
            
        api_url = "https://www.vinted.de/api/v2/catalog/items"
        params = self.parse_vinted_url(url)
        
        try:
            # Note: cloudscraper handles cookies internally if we use the same session object
            response = self.scraper.get(api_url, params=params)
            
            if response.status_code in [401, 403]:
                logger.warning(f"Unauthorized ({response.status_code}), refreshing session...")
                self._get_session_cookie()
                response = self.scraper.get(api_url, params=params)
            
            response.raise_for_status()
            data = response.json()
            return data.get("items", [])
        except Exception as e:
            logger.error(f"Error fetching items: {e}")
            if hasattr(e, 'response') and e.response:
                logger.error(f"Response content: {e.response.text[:200]}")
            return []

    def get_item_details(self, item_id):
        """Fetches detailed information for a specific item."""
        api_url = f"https://www.vinted.de/api/v2/items/{item_id}"
        try:
            response = self.scraper.get(api_url)
            response.raise_for_status()
            return response.json().get("item", {})
        except Exception as e:
            logger.error(f"Error fetching item details for {item_id}: {e}")
            return {}
