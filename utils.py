import pyttsx3
from num2words import num2words
import requests

def check_ocr_service(ocr_url):
    with open("resources/prag_box_sample.png", "rb") as f:
        files = { "file": ("image.png", f, "image/png") }
        resp = requests.post(ocr_url, files=files, timeout=30)
    return resp.status_code == 200

def speak_numbers(numbers):
    engine = pyttsx3.init()
    # (you can tweak rate/volume/voice here if you like)
    engine.setProperty('rate', 200)      # speaking speed (words per minute)
    engine.setProperty('volume', 1.0)    # volume 0.0 to 1.0

    full_text = ""
    for n in numbers:
        text = num2words(n)
        full_text += f" {text}," 
    print(f"Speaking: {full_text}")
    engine.say(full_text)

    engine.runAndWait()
    engine.stop()