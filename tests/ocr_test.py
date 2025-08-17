import cv2.img_hash
import requests
from pathlib import Path
import time

import cv2
import numpy as np

file_path = Path(__file__).parents[1] / "resources" / "bet_games.png"
file_path = file_path.as_posix()

with open(file_path, "rb") as f:
    files = { "file": ( "image.png", f, "image/png" ) }
    OCR_URL = 'https://4544bb630169.ngrok-free.app/predict'
            
    t0 = time.time()
    resp = requests.post(OCR_URL, files=files, timeout=30)
    print("Time taken for request:", time.time() - t0)

print("Status:", resp.status_code)
print("Response:", resp.json())
