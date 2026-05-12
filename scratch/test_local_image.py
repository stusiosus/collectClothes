import cv2
import numpy as np
import logging
import os
import re
import sys

# Add parent directory to path so we can import authenticity
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from authenticity import extract_clg_code, PYZBAR_AVAILABLE, PYTESSERACT_AVAILABLE

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("LocalTest")

if PYTESSERACT_AVAILABLE:
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = '/opt/homebrew/bin/tesseract'

def test_local_image(file_path):
    logger.info(f"--- TEST START für Datei: {file_path} ---")
    
    if not os.path.exists(file_path):
        logger.error(f"Datei nicht gefunden: {file_path}")
        return

    # 1. Bild laden
    img = cv2.imread(file_path)
    if img is None:
        logger.error("Konnte Bild nicht laden.")
        return

    # 2. UPSCALE (wie im echten Workflow)
    height, width = img.shape[:2]
    img = cv2.resize(img, (width*2, height*2), interpolation=cv2.INTER_CUBIC)
    logger.info(f"Bild vergrößert auf {width*2}x{height*2}")

    # 3. QR Scan
    qr_data = None
    if PYZBAR_AVAILABLE:
        from pyzbar import pyzbar
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        decoded_objects = pyzbar.decode(gray)
        if decoded_objects:
            qr_data = decoded_objects[0].data.decode('utf-8')
            logger.info(f"✅ QR Code gefunden (pyzbar): {qr_data}")
    
    if not qr_data:
        detector = cv2.QRCodeDetector()
        qr_data, _, _ = detector.detectAndDecode(img)
        if qr_data:
            logger.info(f"✅ QR Code gefunden (OpenCV): {qr_data}")

    # 4. OCR Scan (Fallback)
    if not qr_data and PYTESSERACT_AVAILABLE:
        logger.info("Kein QR gefunden, starte OCR...")
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        text = pytesseract.image_to_string(gray)
        logger.info(f"OCR Text erkannt: {text.strip()}")
        code = extract_clg_code(text)
        if code:
            logger.info(f"✅ CLG Code via OCR gefunden: {code}")
            return code

    if qr_data:
        code = extract_clg_code(qr_data)
        if code:
            logger.info(f"✅ Finaler CLG Code: {code}")
            return code
    
    logger.warning("❌ Kein CLG Code gefunden.")
    return None

if __name__ == "__main__":
    file_path = "/Users/paul/Documents/Entwicklung/Business_ideas/collectClothes/scratch/bulk_images/img_4.webp"
    test_local_image(file_path)
