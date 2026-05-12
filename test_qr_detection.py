import logging
import sys
import os

# Add the project directory to sys.path to import our module
sys.path.append('/Users/paul/Documents/Entwicklung/Business_ideas/collectClothes')

from authenticity import process_item_images

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TestQR")

# High-res URLs from the subagent
test_photos = [
    {"url": "https://images1.vinted.net/t/05_01385_6fFgncwH8yu4fBr6axXEu8g3/f800/1778227865.webp?s=b17c3f9d1c3479bdb52723e3f1a125b48e839580"},
    {"url": "https://images1.vinted.net/t/05_01011_5FrpRP4bhRVV1n2C3KcAihAi/f800/1778227865.webp?s=a9d419363403315bdac6ec88cbfbd5e7d33d79a4"},
    {"url": "https://images1.vinted.net/t/06_01c75_LzCqVQEBEWfPq6fDAKTnTa2b/f800/1778227865.webp?s=d18f29827263a104871c756c171bf642bba28302"},
    {"url": "https://images1.vinted.net/t/05_00947_tS3nT3txwbeQNmpCo63GpYah/f800/1778227865.webp?s=037cc913062a0a26ab4ef92f485cd2da0b579fd3"},
    {"url": "https://images1.vinted.net/t/06_01f38_Rb87dJzPMhSCHAeCH29gLknv/f800/1778227865.webp?s=06c820bb1a8357c945d2061def36f08d5dbfbb43"},
    {"url": "https://images1.vinted.net/t/03_00e1c_rV9ox9y8aH88TiXVumr6z8f9/f800/1737469190.webp?s=97fadebd58af171ab8ee4b8bb53dfd15a1c75ef4"}
]

logger.info("Starting test scan for Stone Island Hoodie...")
codes = process_item_images(test_photos)

if codes:
    logger.info(f"SUCCESS! Found CLG codes: {codes}")
else:
    logger.info("FAILED: No CLG codes found in the high-res images.")
