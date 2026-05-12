import logging
import sys
import os

# Add the project directory to sys.path
sys.path.append('/Users/paul/Documents/Entwicklung/Business_ideas/collectClothes')

from authenticity import verify_certilogo, extract_clg_code

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("CertilogoTest")

def run_tests():
    # Test 1: URL in QR code extraction
    qr_url = "https://www.certilogo.com/qr/107RQQ4DUF?s=123"
    extracted = extract_clg_code(qr_url)
    logger.info(f"Extraction test: {qr_url} -> {extracted}")
    if extracted == "107RQQ4DUF":
        logger.info("✅ Extraction test passed!")
    else:
        logger.error(f"❌ Extraction test failed! Got: {extracted}")

    # Test 2: Live Verification with sanitized input
    test_code = "https://www.certilogo.com/code?origin=check&code=360367613108"
    logger.info(f"Starting LIVE verification test with URL input: {test_code}")
    result = verify_certilogo(test_code)
    logger.info(f"FINAL RESULT: {result}")

if __name__ == "__main__":
    run_tests()
