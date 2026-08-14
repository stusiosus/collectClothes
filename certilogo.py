"""Finds Certilogo codes in listing photos.

Stone Island and C.P. Company ship with a Certilogo tag carrying a QR code and
a 12 digit CLG number. If a seller photographed it, that is a strong hint the
piece is the real thing - and it lets you run the official check with one tap
instead of typing a code off a photo.

Deliberately local only: the codes are read from the images, the verification
itself stays a link you follow yourself (see CHECK_URL and the note in
alert_badge).
"""

import io
import logging
import time

import requests

from authenticity import extract_clg_code

logger = logging.getLogger("certilogo")

CHECK_URL = "https://www.certilogo.com/qr/{code}"
HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.vinted.de/"}

try:
    import cv2
    import numpy as np
    from PIL import Image
    from pyzbar import pyzbar
    SCANNER_AVAILABLE = True
except ImportError as err:  # pragma: no cover - optional dependencies
    logger.warning(f"Certilogo scanner disabled, missing dependency: {err}")
    SCANNER_AVAILABLE = False


def _decode_qr(image_bytes):
    """Reads QR/barcodes from one image and returns the first Certilogo code."""
    image = cv2.cvtColor(np.array(Image.open(io.BytesIO(image_bytes)).convert("RGB")),
                         cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape[:2]

    # Cheap variants first - the plain image decodes in ~30ms when the tag is
    # photographed properly, the rest only matters for bad lighting.
    variants = [
        gray,
        cv2.convertScaleAbs(gray, alpha=1.6, beta=0),
        cv2.bitwise_not(gray),
        cv2.resize(gray, (width * 2, height * 2), interpolation=cv2.INTER_CUBIC),
    ]
    for variant in variants:
        for obj in pyzbar.decode(variant):
            payload = obj.data.decode("utf-8", "replace")
            code = extract_clg_code(payload, is_qr=True)
            if code:
                return code, payload
    return None, None


def scan_item(item, max_photos=8, time_budget=12.0):
    """Scans an item's photos for a Certilogo code.

    Returns {"code", "source", "photo_index"} or None. The time budget keeps a
    slow item from delaying the alert - speed is the whole point of the bot.
    """
    if not SCANNER_AVAILABLE:
        return None

    photos = (item.get("photos") or [])[:max_photos]
    deadline = time.time() + time_budget

    for index, photo in enumerate(photos):
        if time.time() > deadline:
            logger.info(f"Certilogo scan for {item.get('id')}: time budget reached "
                        f"after {index} photos")
            break
        url = photo.get("full_size_url") or photo.get("url")
        if not url:
            continue
        try:
            response = requests.get(url, headers=HEADERS, timeout=10)
            response.raise_for_status()
            code, payload = _decode_qr(response.content)
        except Exception as err:
            logger.debug(f"Photo {index} of {item.get('id')} not scannable: {err}")
            continue

        if code:
            logger.info(f"Certilogo code {code} found in photo {index + 1} "
                        f"of item {item.get('id')}")
            return {"code": code, "source": payload, "photo_index": index + 1}

    return None


def check_url(code):
    return CHECK_URL.format(code=code)
