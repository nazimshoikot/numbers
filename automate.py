import ctypes

# Windows 8.1+ per-monitor DPI awareness
ctypes.windll.shcore.SetProcessDpiAwareness(2)  
# and also legacy DPI awareness
ctypes.windll.user32.SetProcessDPIAware()


import time
import pyautogui
from screeninfo import get_monitors

# DEBUG: print out your true virtual desktop size
print("Virtual screen:", pyautogui.size())

# DEBUG: print each monitor's offset
for m in get_monitors():
    print(f"{m.name}: {m.width}×{m.height} @ ({m.x},{m.y})")

pyautogui.PAUSE = 0.5
pyautogui.FAILSAFE = False

time.sleep(10)
while True:
    # 3) Move to the center (or adjust by an offset) and click
    pyautogui.moveTo(1075, 645, duration=0.3)
    pyautogui.click()  # defaults to left-click

    time.sleep(1)

    pyautogui.moveTo(1120, 647, duration=0.1)
    pyautogui.click()  # defaults to left-click

    time.sleep(4)

    # 5) You can also hold modifier keys:
    pyautogui.keyDown('ctrl')
    pyautogui.press('tab')
    pyautogui.keyUp('ctrl')

    time.sleep(1)