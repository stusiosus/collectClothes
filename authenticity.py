import cv2
import numpy as np
import requests
import io
import re
import time
import logging
import os
from PIL import Image
from playwright.sync_api import sync_playwright

try:
    from pyzbar import pyzbar
    PYZBAR_AVAILABLE = True
except ImportError:
    PYZBAR_AVAILABLE = False

try:
    import pytesseract
    # Dynamic Tesseract path detection
    if os.path.exists('/opt/homebrew/bin/tesseract'):
        pytesseract.pytesseract.tesseract_cmd = '/opt/homebrew/bin/tesseract'
    elif os.path.exists('/usr/bin/tesseract'):
        pytesseract.pytesseract.tesseract_cmd = '/usr/bin/tesseract'
    PYTESSERACT_AVAILABLE = True
except ImportError:
    PYTESSERACT_AVAILABLE = False

logger = logging.getLogger(__name__)

def verify_certilogo(clg_code):
    """
    Placeholder for the actual Certilogo verification process.
    In a full production environment, this would use Playwright to 
    submit the code and handle the PIN from a temporary email.
    """
    if not clg_code:
        return False
    logger.info(f"Verifying CLG Code: {clg_code} via Certilogo (Placeholder)...")
    # For now, we assume if we found a valid-looking 12-digit code, it's worth alerting.
    return True

def extract_clg_code(text, is_qr=False):
    """
    Extracts a 12-digit CLG code.
    If is_qr=True, we are more lenient.
    If is_qr=False (OCR), we use strict proximity matching.
    """
    if not text:
        return None
        
    upper_text = text.upper()
    
    # 1. Check for Certilogo URLs (Always High Priority)
    url_patterns = [
        r'certilogo\.com/(?:qr|code)/([A-Z0-9]{10,12})',
        r'clg\.it/([A-Z0-9]{10,12})',
        r'certilogo\.com/.*[?&]code=([A-Z0-9]{10,12})'
    ]
    
    for pattern in url_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            code = match.group(1).upper()
            return code

    # 2. QR LENIENCY: If it's a QR code, accept 12 digits or 10-char alpha-numeric immediately
    if is_qr:
        # Check for 12 digits
        clean_numeric = re.sub(r'[^0-9]', '', text)
        if len(clean_numeric) == 12:
            return clean_numeric
        # Check for 10-char alphanumeric (Certilogo fallback)
        match_10 = re.search(r'\b([A-Z0-9]{10,12})\b', upper_text)
        if match_10:
            return match_10.group(1)

    # 3. STRICT OCR CONTEXT MATCHING
    keywords = ["CLG", "CERTILOGO", "CODE"]
    for kw in keywords:
        kw_indices = [m.start() for m in re.finditer(kw, upper_text)]
        for idx in kw_indices:
            window = upper_text[max(0, idx-25) : min(len(upper_text), idx+65)]
            match = re.search(r'(\d{3}[\s\.]?\d{3}[\s\.]?\d{3}[\s\.]?\d{3})', window)
            if match:
                code = re.sub(r'[^0-9]', '', match.group(1))
                if len(code) == 12:
                    logger.debug(f"OCR: Code '{code}' found near keyword '{kw}'")
                    return code

    # 4. SPACING PATTERN (High confidence even for OCR)
    spacing_match = re.search(r'\b(\d{3}[\s\.]\d{3}[\s\.]\d{3}[\s\.]\d{3})\b', upper_text)
    if spacing_match:
        code = re.sub(r'[^0-9]', '', spacing_match.group(1))
        if len(code) == 12:
            logger.debug(f"OCR: Code '{code}' found via spacing pattern")
            return code
            
    return None

def scan_image_for_clg(image_url):
    """Full scan of an image for CLG codes using OCR and QR with aggressive preprocessing."""
    try:
        headers = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.vinted.de/'}
        response = requests.get(image_url, headers=headers, timeout=15)
        response.raise_for_status()
        
        # Robust loading using Pillow
        pil_img = Image.open(io.BytesIO(response.content)).convert('RGB')
        img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        
        if img is None: return None

        # 1. QR Scan (The "Ultimate Scan")
        if PYZBAR_AVAILABLE:
            for scale in [1, 2]:
                proc_img = img
                if scale > 1:
                    h, w = img.shape[:2]
                    proc_img = cv2.resize(img, (w*scale, h*scale), interpolation=cv2.INTER_CUBIC)
                
                gray = cv2.cvtColor(proc_img, cv2.COLOR_BGR2GRAY)
                variants = [
                    ("Original", gray),
                    ("HighContrast", cv2.convertScaleAbs(gray, alpha=1.5, beta=0)),
                    ("Inverted", cv2.bitwise_not(gray)),
                    ("Sharpened", np.clip(cv2.GaussianBlur(gray, (0,0), 3).astype(np.int16) * -1 + gray.astype(np.int16) * 2, 0, 255).astype(np.uint8))
                ]
                
                for name, variant in variants:
                    decoded = pyzbar.decode(variant)
                    if decoded:
                        for obj in decoded:
                            data = obj.data.decode('utf-8')
                            logger.info(f"QR/Barcode found ({name}, scale {scale}): {data}")
                            code = extract_clg_code(data, is_qr=True)
                            if code: 
                                logger.info(f"✅ Valid CLG from QR: {code}")
                                return code

        # 2. OCR Scan (Strict)
        if PYTESSERACT_AVAILABLE:
            h, w = img.shape[:2]
            img_ocr = cv2.resize(img, (w*2, h*2), interpolation=cv2.INTER_CUBIC)
            gray = cv2.cvtColor(img_ocr, cv2.COLOR_BGR2GRAY)
            
            kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
            sharpened = cv2.filter2D(gray, -1, kernel)
            adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
            
            variants = [
                ("Otsu", cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]),
                ("Sharpened", cv2.threshold(sharpened, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]),
                ("Adaptive", adaptive)
            ]
            
            for name, proc in variants:
                text = pytesseract.image_to_string(proc, config='--psm 6')
                if text.strip():
                    logger.debug(f"OCR Raw Text ({name}): {text.strip()[:100]}...")
                code = extract_clg_code(text, is_qr=False)
                if code:
                    logger.info(f"✅ Found code via OCR ({name}): {code}")
                    return code
            
        return None
    except Exception as e:
        logger.error(f"Error scanning image: {e}")
        return None
