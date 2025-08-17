from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By

# Initialize Selenium (Chrome in headless mode)
opts = Options()
opts.headless = True
driver = webdriver.Chrome(options=opts)  # Make sure chromedriver is installed

driver.get("https://casinoscores.com/immersive-roulette/")

# Adjust the sleep duration as needed
import time; time.sleep(5)

# Inspect in browser dev tools: find the exact element containing the number
element = driver.find_element(By.CSS_SELECTOR, ".your-target-element")
numbers = element.text
print("Live roulette number(s):", numbers)

driver.quit()
