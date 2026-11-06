from __future__ import annotations

import logging
import random
import time
from typing import Any
from pathlib import Path
from urllib.parse import urlsplit

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

logger = logging.getLogger(__name__)

# XPath tests for a feed post or a post preview. Its "... more" control may
# open the post (/feed/update/...) instead of expanding text in place.
POST_CONTAINER_XPATH = (
    "contains(@class,'feed-shared') or contains(@class,'update-components')"
    " or contains(@data-urn,'urn:li:activity')"
)
# A root that is (or sits in) one of profile_scraper's post cards: expanding
# that post is the point, so its buttons are not skipped as previews.
POST_CARD_XPATH = (
    f"{POST_CONTAINER_XPATH} or self::article or @role='article'"
    " or contains(@class,'occludable-update')"
)


def _url_path(url: str) -> str:
    return urlsplit(url or "").path.rstrip("/")


class BrowserSession:
    def __init__(self, profile_dir: str, headless: bool = False, timeout: int = 10):
        self.profile_dir = profile_dir
        self.headless = headless
        self.timeout = timeout
        self.driver: webdriver.Chrome | None = None
        self.wait: WebDriverWait | None = None

    def start(self) -> None:
        Path(self.profile_dir).mkdir(parents=True, exist_ok=True)
        options = Options()
        options.add_argument(f"--user-data-dir={self.profile_dir}")
        options.add_argument("--profile-directory=Default")
        if self.headless:
            options.add_argument("--headless=new")
            options.add_argument("--window-size=1920,1080")
        self.driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=options,
        )
        self.wait = WebDriverWait(self.driver, self.timeout)

    def stop(self) -> None:
        if self.driver is None:
            return
        try:
            self.driver.quit()
        except Exception:
            pass
        finally:
            self.driver = None
            self.wait = None

    @property
    def alive(self) -> bool:
        if self.driver is None:
            return False
        try:
            return bool(self.driver.window_handles)
        except Exception:
            return False

    def ensure_ready(self) -> tuple[webdriver.Chrome, WebDriverWait]:
        if self.driver is None or self.wait is None:
            raise RuntimeError("BrowserSession not started.")
        return self.driver, self.wait

    def open(self, url: str) -> None:
        driver, _ = self.ensure_ready()
        driver.get(url)

    def wait_for_main(self) -> None:
        _, wait = self.ensure_ready()
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "main")))

    def wait_for_job_links(self, timeout: int = 10) -> None:
        driver, _ = self.ensure_ready()
        try:
            WebDriverWait(driver, timeout).until(
                EC.presence_of_all_elements_located((By.CSS_SELECTOR, "a[href*='/jobs/view/']"))
            )
        except Exception:
            pass

    def execute_script(self, script: str, *args: Any) -> Any:
        driver, _ = self.ensure_ready()
        return driver.execute_script(script, *args)

    def inner_text(self, element: Any) -> str:
        try:
            return self.execute_script("return arguments[0].innerText || '';", element) or ""
        except Exception:
            return ""

    def click_if_present(self, selectors: list[str], timeout: int = 2) -> bool:
        driver, _ = self.ensure_ready()
        for selector in selectors:
            try:
                btn = WebDriverWait(driver, timeout).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
                )
                self.execute_script("arguments[0].click();", btn)
                time.sleep(random.uniform(0.5, 1.0))
                return True
            except Exception:
                continue
        return False

    def return_if_left(self, start_url: str) -> bool:
        """Go back to start_url if the URL path changed; True if it had to."""
        driver, _ = self.ensure_ready()
        if _url_path(driver.current_url) == _url_path(start_url):
            return False
        logger.warning("A 'more' click left %s for %s; going back.", start_url, driver.current_url)
        try:
            driver.back()
        except WebDriverException:
            pass
        if _url_path(driver.current_url) != _url_path(start_url):
            driver.get(start_url)
        self.wait_for_main()
        return True

    def click_more_inside(self, element: Any) -> None:
        """Click the "show more" buttons inside element without leaving the page.

        Buttons inside a link, or inside a post preview (unless element is
        itself a post card), are skipped. If a click still changes the URL
        path, the browser returns to the start page and clicking stops.
        """
        driver, _ = self.ensure_ready()
        start_url = driver.current_url
        guard = "[not(ancestor::a)]"
        try:
            in_post = bool(element.find_elements(By.XPATH, f"ancestor-or-self::*[{POST_CARD_XPATH}]"))
        except Exception:
            in_post = False
        if not in_post:
            guard += f"[not(ancestor-or-self::*[{POST_CONTAINER_XPATH}])]"
        xpaths = [
            ".//button[contains(@class,'show-more-less-html__button')]",
            ".//button[contains(@class,'inline-show-more-text__button')]",
            ".//button[contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'more')]",
            ".//button[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'more')]",
        ]
        for xp in xpaths:
            try:
                buttons = element.find_elements(By.XPATH, xp + guard)
            except Exception:
                continue
            for btn in buttons:
                try:
                    self.execute_script("arguments[0].click();", btn)
                    time.sleep(random.uniform(0.2, 0.5))
                except Exception:
                    pass
                if self.return_if_left(start_url):
                    return
        self.return_if_left(start_url)

    def safe_quick_sleep(self, low: float = 0.2, high: float = 0.5) -> None:
        time.sleep(random.uniform(low, high))
