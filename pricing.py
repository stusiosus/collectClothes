"""Market price index per search.

A fixed price window can't tell a bargain from a normal price - it only knows
absolute numbers. This module samples the newest listings for a search
*without* the price filter and keeps median/quartiles around, so an item can
be judged relative to what comparable items actually cost right now.
"""

import json
import logging
import os
import statistics
import time

logger = logging.getLogger("pricing")

MIN_SAMPLE = 8  # below that the median is not trustworthy


def item_total_price(item):
    """Price the buyer really pays (incl. buyer protection), as float."""
    for key in ("total_item_price", "price"):
        value = item.get(key)
        if isinstance(value, dict):
            value = value.get("amount")
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


class PriceIndex:
    def __init__(self, client, path="data/price_index.json", ttl=6 * 3600, sample_size=96):
        self.client = client
        self.path = path
        self.ttl = ttl
        self.sample_size = sample_size
        self._data = {}
        self._load()

    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path) as handle:
                self._data = json.load(handle)
            logger.info(f"Loaded price index for {len(self._data)} searches")
        except (OSError, ValueError) as err:
            logger.warning(f"Could not read {self.path}: {err}")

    def _save(self):
        directory = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(directory, exist_ok=True)
        try:
            with open(self.path, "w") as handle:
                json.dump(self._data, handle, indent=1)
        except OSError as err:
            logger.error(f"Could not write {self.path}: {err}")

    def stats_for(self, search):
        """Returns {median, q1, q3, sample, updated} or None if unusable."""
        name = search["name"]
        entry = self._data.get(name)
        if entry and time.time() - entry.get("updated", 0) < self.ttl:
            return entry if entry.get("median") else None

        entry = self._build(search) or entry
        if entry:
            self._data[name] = entry
            self._save()
        return entry if entry and entry.get("median") else None

    def _build(self, search):
        # Deliberately without price_from/price_to - otherwise the sample is
        # biased by exactly the window we want to get rid of.
        sample_search = dict(search)
        sample_search.pop("price_from", None)
        sample_search.pop("price_to", None)

        try:
            items = self.client.search_items(sample_search, per_page=self.sample_size)
        except Exception as err:
            logger.warning(f"[{search['name']}] price index refresh failed: {err}")
            return None

        prices = sorted(p for p in (item_total_price(i) for i in items) if p)
        if len(prices) < MIN_SAMPLE:
            logger.warning(f"[{search['name']}] only {len(prices)} prices - no index")
            return {"median": None, "sample": len(prices), "updated": time.time()}

        quartiles = statistics.quantiles(prices, n=4) if len(prices) >= 4 else [None] * 3
        entry = {
            "median": round(statistics.median(prices), 2),
            "q1": round(quartiles[0], 2) if quartiles[0] else None,
            "q3": round(quartiles[2], 2) if quartiles[2] else None,
            "min": prices[0],
            "max": prices[-1],
            "sample": len(prices),
            "updated": time.time(),
        }
        logger.info(f"[{search['name']}] price index: median {entry['median']} EUR "
                    f"(q1 {entry['q1']} / q3 {entry['q3']}, n={entry['sample']})")
        return entry
