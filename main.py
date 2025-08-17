import argparse
import ctypes
from pathlib import Path
import threading
import time
import queue
import sys
import keyboard
from datetime import datetime
from typing import List, Tuple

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

STRATEGY_OPP = "opposite"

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
        unit=2,
        even_threshold=10,
        dozen_threshold=17,
        automate=False,
        wait_time=5,
        debug=False,
        silent=False,
    ):
        self.boxes = boxes
        self.scale = scale
        self.unit = unit
        self.even_threshold = even_threshold
        self.dozen_threshold = dozen_threshold
        self.ocr_url = ocr_url
        self.orig_debug = debug
        self.debug = debug
        self.silent = silent

        self.automate = automate
        self.wait_time = wait_time
        self.paused_automation = threading.Event()
        self._stop_event = threading.Event()
        self.refresh_count = 0
        self.automate_lock = threading.Lock()

        self._recs_queue = queue.Queue()
        self.last_ocr_success = -1
        self.last_play_alert = -1

        curr_time = datetime.now().timestamp()
        self.last_ocr_request = curr_time
        self.last_refresh_time = curr_time

        self.latest_nums = ""

        self.dozen_progression = [self._compute_bet(i) for i in range(15)]

        self.strategy = STRATEGY_OPP
        self.wait_timer_box = {"name": "Timer", "dims": (1090, 610, 60, 60)}
        self.can_place_bets = False
        self.last_bet_place_time = curr_time - 20

        self.disable_refresh = False
        self.need_refresh_tab = False
        self.manual_pause_automation = False

        # map bet names to screen-coordinates
        self.bet_coords = {
            "Red":   (1080, 869),
            "Black": (1160, 869),
            "Even":  (1005, 869),
            "Odd":   (1240, 869),
            "1-18":  (926,  869),
            "19-36": (1314, 869),
        }

        # map chip values to the screen-coordinates of each chip icon
        self.chip_coords = {
            100: (1165, 915),
            20:  (1120, 915),
            5:   (1075, 915),
            1:   (1030, 915),
            0.5: (990, 915),
            0.1: (945, 915),
        }

        # highest-to-lowest chip ordering
        self.chip_values = sorted(self.chip_coords.keys(), reverse=True)

        self.chip_units = {
            chip: int(round(chip * 10))
            for chip in self.chip_values
        }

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

    def get_ocr_from_region(self, region, box_name, validate_len=True):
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

        if validate_len and len(valid) < 10:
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

    def recommend_sequence_bets(
        self,
        spins: List[int],
        x: int = 11,
        y: int = 6
    ) -> bool:
        # define your conditions and opposites
        conditions = {
            "Red":   lambda n: n in self.RED_NUMBERS or n == 0,
            "Black": lambda n: n != 0 and n not in self.RED_NUMBERS  or n == 0,
            "Even": lambda n: n % 2 == 0 or n == 0,
            "Odd":   lambda n: n % 2 == 1 or n == 0,
            "1-18":  lambda n: 1 <= n <= 18 or n == 0,
            "19-36": lambda n: 19 <= n <= 36 or n == 0,
        }
        opposites = {
            "Odd":   "Even",
            "Even":  "Odd",
            "Red":   "Black",
            "Black": "Red",
            "1-18":  "19-36",
            "19-36": "1-18",
        }

        bets: List[Tuple[str,int]] = []
        # look at the “head” of spins[]
        for name, cond in conditions.items():
            run = 0
            for n in spins:
                if cond(n):
                    run += 1
                else:
                    break

            if x <= run < x + y:
                opp = opposites[name]
                units = (2 ** (run - x)) * self.unit
                bets.append((opp, units))
                print(f"Run={run}×{name} → betting {units} unit(s) on {opp}")
        
        return bets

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

    def process_timer_box(self, full_image):
        name = self.wait_timer_box.get("name", "Unknown")
        x, y, w, h = self.wait_timer_box.get("dims")
        region = full_image[y : y + h, x : x + w] 
        nums = self.get_ocr_from_region(region, name, validate_len=False)
        if len(nums) == 1 and nums[0] > 3:
            self.can_place_bets = True
            return
        self.can_place_bets = False

    def need_refresh(self, lst):
        if not lst:
            return False
        
        count = 1  # Track consecutive repeats
        
        for i in range(1, len(lst)):
            if lst[i] == lst[i - 1]:
                count += 1
                if count > 2:
                    print("Returned true", lst, i, lst[i])
                    return True
            else:
                count = 1  # Reset if sequence breaks
        
        return False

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
                    if self.silent:
                        playsound("resources/message-alert.wav")
                    else:
                        playsound("resources/ocr_exit.wav")
                    time.sleep(5)
                    
            return False


        print("=" * 60)
        print(f"[Box: {name}] Latest Spins: {spins}")

        if self.strategy == STRATEGY_OPP:
            bets = self.recommend_sequence_bets(spins)
            any_bet = len(bets) > 0
        else:
            turns_since, total = self.analyze_spins(spins)
            print(f"[Box: {name}] Turns since conditions:")
            any_non_existent = False
            for k, v in turns_since.items():
                status = f"> {total}" if v is None else str(v)
                print(f"   {k}: {status}")

                if v is None:
                    any_non_existent = True
            any_bet = self.recommend_bets(turns_since) or any_non_existent

            if any_non_existent:
                print("Dozen progression: ", self.dozen_progression)
        
        if any_bet:
            need_refresh_tab = self.need_refresh(spins)
            print("Putting need refresh value=========", need_refresh_tab)
            self._recs_queue.put({ "bets": bets, "need_refresh_tab": need_refresh_tab })
            self.latest_nums = spins
        else:
            print("\n[Betting] No good bets right now!")

        self.last_ocr_success = datetime.now().timestamp()
        self.debug = self.orig_debug
        return any_bet

    def _process_recs(self):
        has_bet = False
        bets = []
        need_refresh_tab = False
        while not self._recs_queue.empty():
            recs = self._recs_queue.get()
            bets = recs["bets"]
            need_refresh_tab = recs["need_refresh_tab"]
            print("Getting need refresh==========", need_refresh_tab)
            has_bet = True
            if need_refresh_tab:
                bets = []
                continue

            if datetime.now().timestamp() - self.last_play_alert < 30:
                continue
            try:
                if self.strategy == STRATEGY_OPP:
                    continue
                if self.silent:
                    playsound("resources/message-alert.wav")
                else:
                    playsound("resources/action.wav")
                self.last_play_alert = datetime.now().timestamp()
            except Exception as e:
                if self.debug:
                    print(f"[Warning] Sound playback failed: {e}")
        
        if bets:
            self.automate_bets(bets)

        return has_bet, need_refresh_tab, bets

    def _on_key_event(self, event: keyboard.KeyboardEvent):
        name = event.name
        if name == "`":
            self._handle_automation_flow()
        elif name in ("]"):  # on some layouts it's called '`'
            self.handle_play_numbers()
        elif name == "r":
            self.handle_refresh()
    
    def handle_refresh(self):
        if not self.can_automate() or self.disable_refresh:
            return
        
        with self.automate_lock:
            # self.paused_automation.set()
            
            # # refresh 7mojo
            # pyautogui.moveTo(1400, 20, duration=0.1)
            # pyautogui.click()
            # time.sleep(0.01)

            # self.automate_mojo_refresh()
            # self.automate_switch_tab()
            # self.automate_mojo_refresh()

            self.refresh_count = 7

            # refresh first tab``
            pyautogui.moveTo(135, 22, duration=0.1)
            pyautogui.click()
            time.sleep(0.01)

            for _ in range (5):
                pyautogui.moveTo(23, 66, duration=0.1)
                pyautogui.click()
                time.sleep(0.01)

            pyautogui.press("f5")
            self.last_refresh_time = datetime.now().timestamp()
            # time.sleep(5)

            # self.automate_clicks()


            # self.paused_automation.clear()

    def automate_mojo_refresh(self):
        pyautogui.press("f5")
        time.sleep(6)
        
        pyautogui.moveTo(1230, 620, duration=0.1)
        pyautogui.click()
        time.sleep(30)

        pyautogui.moveTo(1742, 952, duration=0.1)
        pyautogui.click()
        time.sleep(0.5)

        pyautogui.moveTo(1747, 898, duration=0.1)
        pyautogui.click()
        time.sleep(0.5)

    def handle_play_numbers(self):
        if self.latest_nums is None:
            print("No numbers to speak!")
            return
        speak_numbers(self.latest_nums)

    def _handle_automation_flow(self):
        # toggle pause/resume
        self.manual_pause_automation = not self.manual_pause_automation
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
            time.sleep(0.1)
            return False
        return True
        
    def automate_clicks(self):
        if not self.can_automate():
            return
        
        pyautogui.moveTo(1075, 645, duration=0.1)
        pyautogui.click()
        time.sleep(0.01)

        pyautogui.moveTo(1230, 620, duration=0.1)
        pyautogui.click()
        time.sleep(0.01)


    def automate_switch_tab(self):
        if not self.can_automate():
            return
        pyautogui.keyDown("ctrl")
        pyautogui.press("tab")
        pyautogui.keyUp("ctrl")

    def automate_bets(self, bets: list[tuple[str, float]]):
        now = datetime.now().timestamp()
        if (
            not self.can_place_bets or
            now - self.last_bet_place_time < 17
        ):
            return

        print("Placing bets: ", bets)
        with self.automate_lock:
            for bet_name, amount in bets:
                # convert the desired stake into “tenths”
                remaining_units = int(round(amount * 10))  
                if remaining_units == 0:
                    continue

                for chip in self.chip_values:
                    units = self.chip_units[chip]
                    count = remaining_units // units
                    if count == 0:
                        continue

                    # 1) select the chip
                    cx, cy = self.chip_coords[chip]
                    pyautogui.moveTo(cx, cy, duration=0.05)
                    pyautogui.click()
                    time.sleep(0.05)

                    # 2) place it count times
                    bx, by = self.bet_coords[bet_name]
                    pyautogui.moveTo(bx, by, duration=0.05)
                    for _ in range(count):
                        pyautogui.click()
                        time.sleep(0.002)

                    remaining_units -= count * units

                    if remaining_units == 0:
                        break

                if remaining_units > 0:
                    print(f"[WARN] Couldn’t place {remaining_units/10:.2f} on {bet_name}")

        self.last_bet_place_time = now
        time.sleep(0.2)

    def _old_automate_bets(self, bets):
        curr_time = datetime.now().timestamp()
        if (
            not self.can_automate() or
            not self.can_place_bets or
            curr_time - self.last_bet_place_time < 20
        ):
            return
        
        bet_coords = {
            "Red": (1080, 869),
            "Black": (1160, 869),
            "Even": (1005, 869),
            "Odd": (1240, 869),
            "1-18": (926, 869),
            "19-36": (1314, 869)
        }

        with self.automate_lock:
            for bet in bets:
                bet_x, bet_y = bet_coords[bet]
                pyautogui.moveTo(bet_x, bet_y, duration=0.1)
                pyautogui.click()
                time.sleep(0.01)
        
        self.last_bet_place_time = curr_time
        time.sleep(0.2)


    def run(self):
        if not self.ocr_url:
            print("No OCR client configured. Exiting.")
            return

        try:
            while True:
                if self.automate:
                    with self.automate_lock:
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
                
                t = threading.Thread(
                    target=self.process_timer_box, args=(full_image.copy(),)
                )
                t.start()
                threads.append(t)

                for t in threads:
                    while t.is_alive():
                        t.join(timeout=0.1)
                
                has_bet, need_refresh_tab, bets = self._process_recs()

                curr_time = datetime.now().timestamp()
                if self.automate:
                    if has_bet:
                        if need_refresh_tab:
                            print("Sus results, refreshing...", has_bet, need_refresh_tab, bets)
                            pyautogui.press("f5")
                            self.last_refresh_time = curr_time
                            time.sleep(5)
                            self.automate_clicks()
                        elif bets:
                            self.automate_bets(bets)

                        self.paused_automation.set()
                    else:
                        if not self.manual_pause_automation:
                            self.paused_automation.clear()

                        with self.automate_lock:
                            self.automate_switch_tab()

                            # refresh if necessary 
                            if self.refresh_count > 0:
                                for _ in range (5):
                                    pyautogui.moveTo(23, 66, duration=0.1)
                                    pyautogui.click()
                                    time.sleep(0.01)
                                pyautogui.press("f5")
                                self.refresh_count -= 1
                                self.last_refresh_time = curr_time
                                time.sleep(1)
                            
                        if curr_time - self.last_refresh_time > 600:
                            self.handle_refresh()
        except KeyboardInterrupt:
            print("\n[Info] Interrupted by user. Exiting gracefully.")
            self._stop_event.set()


def main():
    OCR_URL = 'https://4544bb630169.ngrok-free.app/predict'

    parser = argparse.ArgumentParser(
        description="Roulette analyzer and optional desktop automation"
    )
    parser.add_argument(
        "--automate",
        type=bool,
        default=True,
        help="Enable desktop automation flow",
    )
    parser.add_argument(
        "--wait-time",
        type=int,
        default=3,
        help="Seconds to wait before starting automation",
    )
    parser.add_argument("--scale", type=int, default=1, help="OCR image scaling factor")
    parser.add_argument("--unit", type=float, default=0.2, help="Base betting unit")
    parser.add_argument(
        "--even-threshold",
        type=int,
        default=9,
        help="Turns threshold for even-prob bets",
    )
    parser.add_argument(
        "--dozen-threshold",
        type=int,
        default=20,
        help="Turns threshold for dozen/row bets",
    )
    parser.add_argument(
        "--ocr-url", type=str, default=OCR_URL, help="URL of OCR prediction endpoint"
    )
    parser.add_argument(
        "--silent", default=False, help="Enable low-key sounds"
    )
    parser.add_argument(
        "--debug", action="store_true", default=False, help="Enable debug logging"
    )
    args = parser.parse_args()

    if not check_ocr_service(args.ocr_url):
        print("OCR not available")
        sys.exit(1)

    boxes = [
        {"name": "Pragmatic", "dims": (680, 953, 650, 30)},
        # {"name": "Evolution", "dims": (1405, 325, 350, 57)}, # evolution stat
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
        silent=args.silent,
    )
    analyzer.run()


if __name__ == "__main__":
    main()
