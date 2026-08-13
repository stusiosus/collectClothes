"""CSV log of every scoring decision - including the rejected ones.

This is what makes the precision/recall trade-off measurable: after a week the
file shows which rule discards how much, and a spot check tells you whether it
did so rightfully.
"""

import csv
import logging
import os
from datetime import datetime

logger = logging.getLogger("shadow_log")

FIELDS = [
    "timestamp", "search", "verdict", "score", "item_id", "title", "price",
    "median", "delta_pct", "age_h", "photos", "favourites", "seller",
    "stars", "feedback", "reasons", "penalties", "url",
]


class ShadowLog:
    def __init__(self, path="data/shadow_log.csv"):
        self.path = path
        directory = os.path.dirname(os.path.abspath(path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        if not os.path.exists(path):
            try:
                with open(path, "w", newline="") as handle:
                    csv.writer(handle).writerow(FIELDS)
            except OSError as err:
                logger.error(f"Could not create {path}: {err}")

    def write(self, **row):
        row.setdefault("timestamp", datetime.now().isoformat(timespec="seconds"))
        try:
            with open(self.path, "a", newline="") as handle:
                csv.writer(handle).writerow([row.get(field, "") for field in FIELDS])
        except OSError as err:
            logger.error(f"Could not append to {self.path}: {err}")
