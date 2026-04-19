from __future__ import annotations

import os
import random
import time

from selenium.webdriver.common.by import By

if __package__:
    from .browser import BrowserSession
else:
    import sys
    from pathlib import Path

    _SRC_ROOT = Path(__file__).resolve().parents[1]
    if str(_SRC_ROOT) not in sys.path:
        sys.path.insert(0, str(_SRC_ROOT))

    from linkedin_scraper.browser import BrowserSession


def is_login_page(browser: BrowserSession) -> bool:
    driver, _ = browser.ensure_ready()
    try:
        driver.find_element(By.CSS_SELECTOR, "#username, input[name='session_key']")
        return True
    except Exception:
        return False


def try_auto_login(browser: BrowserSession) -> bool:
    driver, _ = browser.ensure_ready()

    email = (os.getenv("LINKEDIN_EMAIL") or "").strip()
    password = (os.getenv("LINKEDIN_PASSWORD") or "").strip()
    if not email or not password:
        return False

    try:
        email_input = driver.find_element(By.CSS_SELECTOR, "#username, input[name='session_key']")
        pass_input = driver.find_element(By.CSS_SELECTOR, "#password, input[name='session_password']")
        email_input.clear()
        email_input.send_keys(email)
        pass_input.clear()
        pass_input.send_keys(password)
        browser.click_if_present(["button[type='submit']", "button[data-id='sign-in-form__submit-btn']"], timeout=5)
        time.sleep(random.uniform(2.0, 4.0))
        return True
    except Exception:
        return False


def ensure_logged_in(browser: BrowserSession) -> None:
    if not is_login_page(browser):
        return

    if try_auto_login(browser):
        print("\nAuto-login attempted using LINKEDIN_EMAIL / LINKEDIN_PASSWORD.")
    else:
        print("\n--- ACTION REQUIRED ---")
        print("Set LINKEDIN_EMAIL and LINKEDIN_PASSWORD to auto-login next time.")

    if is_login_page(browser):
        input(">>> Complete LinkedIn login (and any 2FA/CAPTCHA), then press ENTER...")
