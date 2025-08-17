import argparse
import ctypes
from pathlib import Path
import threading
import time
import queue
from datetime import datetime
import sys
import keyboard
import json

import cv2
import numpy as np
import mss
import re
import requests
import math

import pyautogui
from screeninfo import get_monitors
from playsound import playsound

pyautogui.PAUSE = 0.5
pyautogui.FAILSAFE = False

from utils import check_ocr_service, speak_numbers


class RouletteAnalyzer:
    RED_NUMBERS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
    ROWS = {
        "Row1": {n for n in range(1, 37) if (n - 1) % 3 == 0},
        "Row2": {n for n in range(1, 37) if (n - 2) % 3 == 0},
        "Row3": {n for n in range(1, 37) if (n - 3) % 3 == 0},
    }

    def __init__(
        self,
        boxes,
        ocr_url,
        scale=4,
        unit=0.5,
        even_threshold=7,
        dozen_threshold=12,
        automate=False,
        wait_time=5,
        debug=False,
    ):
        self.boxes = boxes
        self.scale = scale
        self.unit = unit
        self.even_threshold = even_threshold
        self.dozen_threshold = dozen_threshold
        self.ocr_url = ocr_url
        self.orig_debug = debug
        self.debug = debug

        self.automate = automate
        self.wait_time = wait_time
        self.paused_automation = threading.Event()
        self._stop_event = threading.Event()
        self.automate_lock = threading.Lock()

        self._sound_queue = queue.Queue()
        self.last_ocr_success = -1
        self.last_play_alert = -1
        self.last_ocr_request = datetime.now().timestamp()

        self.latest_nums = ""

        self.dozen_progression = [self._compute_bet(i) for i in range(15)]
        print("self.dozen_progression==============", self.dozen_progression)

        keyboard.on_press(self._on_key_event)
        if self.automate:
            try:
                # Windows DPI awareness for correct pyautogui mapping
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

    def grab_screenshot(self):
        with mss.mss() as sct:
            monitor = sct.monitors[0]
            img = np.array(sct.grab(monitor))
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

    def ocr_image(self, image, box_name):
        tmp_path = Path(f"resources/{box_name}.png") 
        cv2.imwrite(tmp_path, image)
        with open(tmp_path, "rb") as f:
            files = {"file": ("image.png", f, "image/png")}
            try:
                curr_time = datetime.now().timestamp()
                time_since_last_request = curr_time - self.last_ocr_request
                if time_since_last_request < 1:
                    time.sleep(time_since_last_request)
                self.last_ocr_request = curr_time

                response = requests.post(self.ocr_url, files=files, timeout=30)
                data = response.json()
                if self.debug:
                    print(f"[{box_name} OCR] {data}")
                return data.get("res", [])
            except Exception as e:
                if self.debug:
                    print(f"[Warning] OCR error for '{box_name}': {e}")
                return []

    def get_ocr_from_region(self, region, box_name):
        image = region.copy()
        if self.scale > 1:
            h, w = image.shape[:2]
            image = cv2.resize(
                image, (w * self.scale, h * self.scale), interpolation=cv2.INTER_CUBIC
            )

        texts = self.ocr_image(image, box_name)

        expanded = []
        for t in texts:
            if " " in t:
                parts = t.split()
                expanded.extend(parts)
            else:
                expanded.append(t)

        valid = [
            t for i, t in enumerate(expanded) if i < 25 and re.fullmatch(r"\d{1,2}", t)
        ]

        if len(valid) < 10:
            if self.debug:
                print(f"[Warning] No valid spins for '{box_name}': {texts}")
            return []

        return [int(t) for t in valid]

    def analyze_spins(self, spins):
        conditions = {
            "Red": lambda n: n in self.RED_NUMBERS,
            "Black": lambda n: n != 0 and n not in self.RED_NUMBERS,
            "Even": lambda n: n % 2 == 0,
            "Odd": lambda n: n % 2 == 1,
            "1-18": lambda n: 1 <= n <= 18,
            "19-36": lambda n: 19 <= n <= 36,
            "1st 12": lambda n: 1 <= n <= 12,
            "2nd 12": lambda n: 13 <= n <= 24,
            "3rd 12": lambda n: 25 <= n <= 36,
            "Row1": lambda n: n in self.ROWS["Row1"],
            "Row2": lambda n: n in self.ROWS["Row2"],
            "Row3": lambda n: n in self.ROWS["Row3"],
        }

        turns_since = {}
        total = len(spins)
        for name, cond in conditions.items():
            idx = next((i for i, val in enumerate(spins) if cond(val)), None)
            turns_since[name] = idx
        return turns_since, total

    def _compute_bet(self, rounds):
        prev_loss = 0.0
        bet = self.unit
        for _ in range(rounds):
            prev_loss += bet
            required = (self.unit + prev_loss) / 2
            bet = math.ceil(required / 0.5) * 0.5
        return bet

    def recommend_bets(self, turns_since):
        even_keys = ["Red", "Black", "Even", "Odd", "1-18", "19-36"]
        dozen_keys = ["1st 12", "2nd 12", "3rd 12"]
        row_keys = ["Row1", "Row2", "Row3"]
        any_bet = False

        for key in even_keys:
            t = turns_since.get(key)
            if t is not None and t >= self.even_threshold:
                bet = min(self.unit * (2 ** (t - self.even_threshold)), 512)
                if not any_bet:
                    print("\n[Betting] Possible Even-Prob Bets:")
                print(f" - After {t} turns without {key}, bet {bet} units on {key}.")
                any_bet = True

        for key in dozen_keys:
            t = turns_since.get(key)
            if t is not None and t >= self.dozen_threshold:
                rounds = t - self.dozen_threshold
                bet = self._compute_bet(rounds)
                if not any_bet:
                    print("\n[Betting] Possible Dozen Bets:")
                print(f" - After {t} turns without {key}, bet {bet} units on {key}.")
                any_bet = True

        for key in row_keys:
            t = turns_since.get(key)
            if t is not None and t >= self.dozen_threshold:
                rounds = t - self.dozen_threshold
                bet = self._compute_bet(rounds)
                if not any_bet:
                    print("\n[Betting] Possible Row Bets:")
                print(f" - After {t} turns without {key}, bet {bet} units on {key}.")
                any_bet = True

        return any_bet

    def collect_box_data(self, box, full_image):
        name = box.get("name", "Unknown")
        x, y, w, h = box.get("dims")
        region = full_image[y : y + h, x : x + w]
        spins = self.get_ocr_from_region(region, name)
        curr_time = datetime.now().timestamp()
        if not spins:
            if (
                self.last_ocr_success
                and curr_time - self.last_ocr_success > 10
            ):
                print("OCR SERVICE NOT WORKING".center(100, "!"))
                self.debug = True

                if curr_time - self.last_ocr_success > 45:
                    playsound("resources/ocr_exit.wav")
                    time.sleep(5)
                    
            return False
        
        data_dir = Path(f"resources/training_data/{name}")
        Path(data_dir).mkdir(exist_ok=True)
        filename = f"{(data_dir / str(int(curr_time)))}"
        img_name = f"{filename}.png"
        txt_name = f"{filename}.json"
        cv2.imwrite(img_name, region)
        with open(txt_name, "w") as f:
            json.dump(spins, f, indent=4)
        


    def process_box(self, box, full_image):
        name = box.get("name", "Unknown")
        x, y, w, h = box.get("dims")
        region = full_image[y : y + h, x : x + w]
        spins = self.get_ocr_from_region(region, name)
        if not spins:
            curr_time = datetime.now().timestamp()
            if (
                self.last_ocr_success
                and curr_time - self.last_ocr_success > 10
            ):
                print("OCR SERVICE NOT WORKING".center(100, "!"))
                self.debug = True

                if curr_time - self.last_ocr_success > 45:
                    playsound("resources/ocr_exit.wav")
                    time.sleep(5)
                    
            return False

        print("=" * 60)
        print(f"[Box: {name}] Latest Spins: {spins}")
        turns_since, total = self.analyze_spins(spins)
        print(f"[Box: {name}] Turns since conditions:")
        any_non_existent = False
        for k, v in turns_since.items():
            status = f"> {total}" if v is None else str(v)
            print(f"   {k}: {status}")

            if v is None:
                any_non_existent = True

        any_bet = self.recommend_bets(turns_since) or any_non_existent

        if any_bet:
            self._sound_queue.put(True)
            self.latest_nums = spins
        else:
            print("\n[Betting] No good bets right now!")

        if any_non_existent:
            print("Dozen progression: ", self.dozen_progression)

        self.last_ocr_success = datetime.now().timestamp()
        self.debug = self.orig_debug
        return any_bet

    def _process_sounds(self):
        has_bet = False
        while not self._sound_queue.empty() and self._sound_queue.get():
            has_bet = True
            if datetime.now().timestamp() - self.last_play_alert < 30:
                continue
            try:
                # playsound("resources/message-alert.wav")
                playsound("resources/action.wav")
                self.last_play_alert = datetime.now().timestamp()
            except Exception as e:
                if self.debug:
                    print(f"[Warning] Sound playback failed: {e}")
        return has_bet

    def _on_key_event(self, event: keyboard.KeyboardEvent):
        name = event.name
        if name == "`":
            self._handle_automation_flow()
        elif name in ("]"):  # on some layouts it's called '`'
            self.handle_play_numbers()
        elif name == "t":
            print("Collecting training data....")
            full_image = self.grab_screenshot()
            self.collect_box_data(self.boxes[0], full_image)
            

    def handle_play_numbers(self):
        if self.latest_nums is None:
            print("No numbers to speak!")
            return
        speak_numbers(self.latest_nums)

    def _handle_automation_flow(self):
        # toggle pause/resume
        if self.paused_automation.is_set():
            self.paused_automation.clear()
            print("[Automation] Resuming automation flow.")
        else:
            self.paused_automation.set()
            print("[Automation] Pausing automation flow.")

        while keyboard.is_pressed("`"):
            time.sleep(0.1)

    def can_automate(self):
        if self.paused_automation.is_set():
            print("Automation loop called during pause. Press ` to resume....")
            time.sleep(0.1)
            return False
        return True
        
    def automate_clicks(self):
        if not self.can_automate():
            return
        
        with self.automate_lock:
            pyautogui.moveTo(1075, 645, duration=0.1)
            pyautogui.click()
            time.sleep(0.01)

            pyautogui.moveTo(1230, 620, duration=0.1)
            pyautogui.click()
            time.sleep(0.01)


    def automate_switch_tab(self):
        if not self.can_automate():
            return
        
        with self.automate_lock:
            pyautogui.keyDown("ctrl")
            pyautogui.press("tab")
            pyautogui.keyUp("ctrl")

    def run(self):
        if not self.ocr_url:
            print("No OCR client configured. Exiting.")
            return

        try:
            while True:
                if self.automate:
                    self.automate_clicks()
                    time.sleep(1)

                full_image = self.grab_screenshot()
                threads = []
                for box in self.boxes:
                    t = threading.Thread(
                        target=self.process_box, args=(box, full_image.copy())
                    )
                    t.start()
                    threads.append(t)
                for t in threads:
                    while t.is_alive():
                        t.join(timeout=0.1)
                has_bet = self._process_sounds()

                if self.automate:
                    if has_bet and self.automate and not self.paused_automation.is_set():
                        self.paused_automation.set()
                    else:
                        self.automate_switch_tab()
        except KeyboardInterrupt:
            print("\n[Info] Interrupted by user. Exiting gracefully.")
            self._stop_event.set()


def main():
    OCR_URL = 'https://2898ae7de4ff.ngrok-free.app/predict'

    parser = argparse.ArgumentParser(
        description="Roulette analyzer and optional desktop automation"
    )
    parser.add_argument(
        "--automate",
        type=bool,
        default=False,
        help="Enable desktop automation flow",
    )
    parser.add_argument(
        "--wait-time",
        type=int,
        default=3,
        help="Seconds to wait before starting automation",
    )
    parser.add_argument("--scale", type=int, default=1, help="OCR image scaling factor")
    parser.add_argument("--unit", type=float, default=0.5, help="Base betting unit")
    parser.add_argument(
        "--even-threshold",
        type=int,
        default=8,
        help="Turns threshold for even-prob bets",
    )
    parser.add_argument(
        "--dozen-threshold",
        type=int,
        default=14,
        help="Turns threshold for dozen/row bets",
    )
    parser.add_argument(
        "--ocr-url", type=str, default=OCR_URL, help="URL of OCR prediction endpoint"
    )
    parser.add_argument(
        "--debug", action="store_true", default=False, help="Enable debug logging"
    )
    args = parser.parse_args()

    if not check_ocr_service(args.ocr_url):
        print("OCR not available")
        sys.exit(1)

    boxes = [
        # {"name": "Pragmatic", "dims": (680, 953, 650, 30)},f
        {"name": "Evolution", "dims": (1405, 325, 350, 57)}, # evolution stat
        # {"name": "7mojo", "dims": (1385, 675, 370, 60)}, # evolution stat
        # {"name": "Evolution", "dims": (1405, 325, 350, 27)}, # evolution normal
    ]

    analyzer = RouletteAnalyzer(
        boxes=boxes,
        ocr_url=args.ocr_url,
        scale=args.scale,
        unit=args.unit,
        even_threshold=args.even_threshold,
        dozen_threshold=args.dozen_threshold,
        automate=args.automate,
        wait_time=args.wait_time,
        debug=args.debug,
    )
    analyzer.run()


if __name__ == "__main__":
    main()
