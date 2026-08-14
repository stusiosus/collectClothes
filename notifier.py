import requests
import logging
import html
import os
import re
from certilogo import check_url as certilogo_check_url
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

logger = logging.getLogger("notifier")

def format_price(item):
    """Handles both the API shape ({'amount': ..., 'currency_code': ...}) and plain values."""
    price = item.get("price")
    if isinstance(price, dict):
        amount = price.get("amount")
        currency = price.get("currency_code") or item.get("currency") or "EUR"
    else:
        amount = price
        currency = item.get("currency") or "EUR"
    if amount is None:
        return "Preis unbekannt"
    try:
        return f"{float(amount):.2f} {currency}"
    except (TypeError, ValueError):
        return f"{amount} {currency}"


def send_vinted_alert(item, clg_codes=None, silent=False, score=None, reasons=None):
    """silent=True sends without a notification sound - the 'check this' channel."""
    clg_codes = clg_codes or []
    reasons = reasons or []
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.error("Telegram credentials missing in .env")
        return False

    raw_url = item.get("url")
    if not raw_url:
        return False

    # Standardize URL
    full_url = f"https://www.vinted.de{raw_url}" if not raw_url.startswith("http") else raw_url

    url_esc = html.escape(full_url)
    title_esc = html.escape(item.get("title") or "No Title")
    price_esc = html.escape(format_price(item))
    brand_esc = html.escape(item.get("brand_title") or "Unknown Brand")
    search_esc = html.escape(item.get("search_name") or "")

    details = " | ".join(filter(None, [
        html.escape(str(item.get("size_title") or "")),
        html.escape(str(item.get("status") or "")),
    ]))

    user = item.get("user", {})
    seller_esc = html.escape(user.get("login") or "Unknown")
    reviews_esc = html.escape(str(user.get("rating_count") or "0"))
    rating_esc = html.escape(str(user.get("rating_text") or "No rating"))

    headline = "🤔 <b>Prüfen</b>" if silent else "🔥 <b>Schnäppchen</b>"
    score_esc = f" · Score {int(score)}" if score is not None else ""

    caption = f"{headline}{score_esc}\n"
    caption += f"🏷 {brand_esc}"
    caption += f" · {search_esc}\n" if search_esc else "\n"
    caption += f"📦 {title_esc}\n"
    if details:
        caption += f"📏 {details}\n"
    caption += f"💰 <b>{price_esc}</b>\n\n"
    caption += f"👤 Seller: {seller_esc} ({rating_esc} ⭐, {reviews_esc} revs)\n"

    if reasons:
        caption += "\n" + "\n".join(f"• {html.escape(str(r))}" for r in reasons[:6]) + "\n"
    caption += "\n"

    if clg_codes:
        caption += "✅ <b>Certilogo-Code gefunden:</b>\n"
        for code in clg_codes:
            code_esc = html.escape(code)
            verify_url = html.escape(certilogo_check_url(code))
            caption += f"🔖 <code>{code_esc}</code>: <a href='{verify_url}'>👉 JETZT PRÜFEN</a>\n"

    caption += f"\n<a href='{url_esc}'>🔗 View on Vinted</a>"

    photos = item.get("photos", [])
    photo_url = None
    if photos:
        p = photos[0]
        photo_url = p.get("full_size_url") or p.get("url")
    
    if len(caption) > 1000:
        caption = caption[:950] + "...\n(Truncated)"

    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/"
    
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "caption": caption,
        "parse_mode": "HTML",
        "disable_notification": bool(silent),
        "reply_markup": {
            "inline_keyboard": [[
                {"text": "View on Vinted", "url": full_url}
            ]]
        }
    }
    
    try:
        if photo_url:
            try:
                # 1. Try sending with photo and HTML
                response = requests.post(f"{api_url}sendPhoto", json={**payload, "photo": photo_url}, timeout=10)
                response.raise_for_status()
            except Exception as photo_err:
                logger.warning(f"Failed to send photo alert, falling back to text-only: {photo_err}")
                # 2. FALLBACK: Send as plain text message
                plain_text = f"{'🤔 Prüfen' if silent else '🔥 Schnäppchen'}: {brand_esc}\n{price_esc}\nURL: {full_url}"
                response = requests.post(f"{api_url}sendMessage", json={"chat_id": TELEGRAM_CHAT_ID, "text": plain_text, "disable_notification": bool(silent)}, timeout=10)
                response.raise_for_status()
        else:
            try:
                # 1. Try sending as message with HTML
                response = requests.post(f"{api_url}sendMessage", json={**payload, "text": caption}, timeout=10)
                response.raise_for_status()
            except Exception as msg_err:
                logger.warning(f"Failed to send message with HTML, trying plain text: {msg_err}")
                # 2. FALLBACK: Send as plain text message
                plain_text = f"{'🤔 Prüfen' if silent else '🔥 Schnäppchen'}: {brand_esc}\n{price_esc}\nURL: {full_url}"
                response = requests.post(f"{api_url}sendMessage", json={"chat_id": TELEGRAM_CHAT_ID, "text": plain_text, "disable_notification": bool(silent)}, timeout=10)
                response.raise_for_status()
            
        logger.info(f"Alert sent for item {item.get('id')}")
        return True
    except Exception as e:
        logger.error(f"FATAL: Could not send any alert: {e}")
        return False
