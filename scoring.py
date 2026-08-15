"""Bargain scoring.

Instead of one hard threshold that has to be both precise and complete, every
listing gets a score and lands in one of three buckets:

    LOUD   - strong bargain, low risk        -> normal Telegram alert
    QUIET  - interesting but questionable    -> silent Telegram alert
    REJECT - junk or obvious fake            -> shadow log only

Only genuinely unambiguous things cause a hard reject, everything else just
costs points. That keeps recall high without flooding the loud channel.
"""

import logging
import time

from config import (
    BLOCK_KEYWORDS,
    GOOD_KEYWORDS,
    LOUD_THRESHOLD,
    MIN_SELLER_RATING,
    MIN_PRICE_DELTA_PCT,
    MIN_SELLER_RATING_COUNT,
    QUIET_THRESHOLD,
    REJECT_SELLERS_WITHOUT_RATINGS,
    TOO_CHEAP_RATIO,
)
from pricing import item_total_price

logger = logging.getLogger("scoring")

LOUD, QUIET, REJECT = "loud", "quiet", "reject"

# Best case a seller can contribute - used to skip the seller lookup for
# listings that cannot reach the quiet threshold anyway.
MAX_SELLER_POINTS = 25

# Sentinel so a search can pass min_price_delta=None to switch the rule off.
_UNSET = object()


class Assessment:
    def __init__(self):
        self.points = 0
        self.reasons = []       # shown in the alert
        self.details = []       # (points, reason) - so the log can tell plus from minus
        self.rejected = None    # reason string if hard rejected

    def add(self, points, reason=None):
        self.points += points
        if reason:
            self.reasons.append(reason)
            self.details.append((points, reason))

    def reject(self, reason):
        self.rejected = reason

    @property
    def penalties(self):
        """Only the reasons that cost points - the interesting part for tuning."""
        return [reason for points, reason in self.details if points < 0]

    def merge(self, other):
        self.points += other.points
        self.reasons.extend(other.reasons)
        self.details.extend(other.details)
        self.rejected = self.rejected or other.rejected
        return self


def item_age_hours(item):
    """Age of the listing, derived from the upload timestamp of its photos."""
    timestamps = []
    for photo in (item.get("photos") or []):
        stamp = (photo.get("high_resolution") or {}).get("timestamp")
        if stamp:
            timestamps.append(stamp)
    main_photo = (item.get("photo") or {}).get("high_resolution") or {}
    if main_photo.get("timestamp"):
        timestamps.append(main_photo["timestamp"])
    if not timestamps:
        return None
    return max(0.0, (time.time() - max(timestamps)) / 3600)


def price_delta_pct(item, stats):
    """How far below the market median this item is, in percent."""
    price = item_total_price(item)
    median = (stats or {}).get("median")
    if not price or not median:
        return None, price
    return round((1 - price / median) * 100, 1), price


def evaluate_listing(item, stats, min_price_delta=_UNSET):
    """Everything that can be judged without an extra API call.

    min_price_delta comes from the search (brands differ - see config), and
    falls back to the global default when not given.
    """
    if min_price_delta is _UNSET:
        min_price_delta = MIN_PRICE_DELTA_PCT
    result = Assessment()
    title = (item.get("title") or "").lower()

    for word in BLOCK_KEYWORDS:
        if word in title:
            result.reject(f"Titel enthält '{word}'")
            return result

    # --- price vs market ---------------------------------------------------
    delta, price = price_delta_pct(item, stats)
    if delta is None:
        # Without a market median the rule cannot be applied - let the score
        # decide instead of rejecting on a missing comparison.
        result.add(0, "kein Marktpreis-Vergleich verfügbar")
    else:
        median = stats["median"]
        if min_price_delta is not None and delta < min_price_delta:
            result.reject(f"nur {delta:.0f}% unter Median ({median:.0f} €), "
                          f"gefordert sind {min_price_delta}%")
            return result

        if delta >= 50:
            points = 45
        elif delta >= 35:
            points = 35
        elif delta >= 25:
            points = 25
        elif delta >= 15:
            points = 12
        elif delta >= 5:
            points = 3
        elif delta >= -5:
            points = -10
        elif delta >= -20:
            points = -25
        else:
            points = -40

        # A price that is too good is a fake signal, not a buy signal: cap the
        # bargain bonus instead of rewarding it, and note the risk.
        too_cheap = price and price < median * TOO_CHEAP_RATIO
        if too_cheap:
            points = min(points, 10)

        sign = "−" if delta >= 0 else "+"
        result.add(points, f"{sign}{abs(delta):.0f}% zum Median ({median:.0f} €)")
        if too_cheap:
            result.add(-20, "verdächtig billig - Fake-Risiko")

    # --- age ---------------------------------------------------------------
    age = item_age_hours(item)
    if age is None:
        pass
    elif age < 1:
        result.add(15, f"{age * 60:.0f} min alt")
    elif age < 3:
        result.add(10, f"{age:.1f} h alt")
    elif age < 12:
        result.add(5, f"{age:.0f} h alt")
    elif age > 48:
        result.add(-10, f"{age / 24:.0f} Tage alt")

    # --- photos ------------------------------------------------------------
    photos = item.get("photos") or []
    if any(p.get("is_suspicious") for p in photos):
        result.add(-30, "Vinted markiert Fotos als verdächtig")
    if len(photos) >= 8:
        result.add(10, f"{len(photos)} Fotos")
    elif len(photos) >= 5:
        result.add(6, f"{len(photos)} Fotos")
    elif len(photos) >= 3:
        result.add(2, f"{len(photos)} Fotos")
    else:
        result.add(-12, f"nur {len(photos)} Fotos")

    # --- demand ------------------------------------------------------------
    favourites = item.get("favourite_count") or 0
    if age and age > 0.25 and favourites:
        per_hour = favourites / age
        if per_hour >= 2:
            result.add(10, f"{favourites} Favoriten in {age:.1f} h")
        elif per_hour >= 0.5:
            result.add(5, f"{favourites} Favoriten")

    # --- title hints -------------------------------------------------------
    hits = [w for w in GOOD_KEYWORDS if w in title]
    if hits:
        result.add(5, f"Titel nennt {', '.join(hits[:2])}")

    return result


def evaluate_seller(user, blocked_countries=()):
    """Judges the seller payload from /api/v2/users/<id>."""
    result = Assessment()
    if not user:
        result.reject("Verkäufer nicht abrufbar")
        return result

    # account_status is a numeric code (0 = normal), so only the explicit ban
    # flags are reliable here.
    if user.get("is_account_banned") or user.get("account_ban_date"):
        result.reject("Account gesperrt")
        return result

    country = (user.get("country_code") or user.get("country_iso_code") or "").upper()
    if country and country in {c.upper() for c in blocked_countries}:
        result.reject(f"Verkäuferland {user.get('country_title_local') or country} gesperrt")
        return result

    try:
        reputation = float(user.get("feedback_reputation") or 0.0)
    except (TypeError, ValueError):
        reputation = 0.0
    stars = round(reputation * 5, 2) if reputation <= 1 else round(reputation, 2)
    count = int(user.get("feedback_count") or 0)
    negative = int(user.get("negative_feedback_count") or 0)

    if count == 0 and REJECT_SELLERS_WITHOUT_RATINGS:
        result.reject("Verkäufer ohne jede Bewertung")
        return result

    if count >= MIN_SELLER_RATING_COUNT and stars < MIN_SELLER_RATING:
        result.reject(f"Bewertung {stars}★ bei {count} Bewertungen")
        return result

    # Ratio of negative feedback says more than the average alone.
    if count >= 5:
        negative_ratio = negative / count
        if negative_ratio > 0.15:
            result.add(-30, f"{negative_ratio:.0%} negative Bewertungen")
        elif negative_ratio > 0.08:
            result.add(-12, f"{negative_ratio:.0%} negative Bewertungen")

    if count >= 50:
        result.add(8, f"{stars}★ / {count} Bew.")
    elif count >= 20:
        result.add(5, f"{stars}★ / {count} Bew.")
    elif count >= 5:
        result.add(2, f"{stars}★ / {count} Bew.")
    elif count == 0:
        # Only reached when REJECT_SELLERS_WITHOUT_RATINGS is switched off.
        result.add(-18, "Verkäufer ohne Bewertungen")
    else:
        result.add(-12, f"nur {count} Bewertungen")

    if stars >= 4.8 and count >= 5:
        result.add(4)
    elif stars < 4.0 and count >= 5:
        result.add(-15, f"Schnitt nur {stars}★")

    verification = user.get("verification") or {}
    verified = sum(1 for key in ("email", "google", "facebook")
                   if (verification.get(key) or {}).get("valid"))
    if verified >= 2:
        result.add(4)
    elif verified == 0:
        result.add(-6, "unverifizierter Account")

    if user.get("is_on_holiday"):
        result.add(-25, "Urlaubsmodus - kein Kauf möglich")

    last_login = user.get("last_loged_on_ts")
    if isinstance(last_login, str) and len(last_login) >= 10:
        try:
            from datetime import datetime, timezone
            seen = datetime.fromisoformat(last_login.replace("Z", "+00:00"))
            days = (datetime.now(timezone.utc) - seen).days
            if days > 14:
                result.add(-12, f"seit {days} Tagen offline")
        except ValueError:
            pass

    # Lots of stock, almost nothing sold, is a fake-shop pattern.
    listed = int(user.get("item_count") or 0)
    sold = int(user.get("given_item_count") or 0)
    if listed >= 50 and sold <= listed * 0.05:
        result.add(-20, f"{listed} Artikel, kaum Verkäufe")

    if user.get("business_account"):
        result.add(-3, "gewerblich")

    return result


def verdict_for(points):
    if points >= LOUD_THRESHOLD:
        return LOUD
    if points >= QUIET_THRESHOLD:
        return QUIET
    return REJECT
