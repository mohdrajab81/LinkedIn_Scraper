from __future__ import annotations

import logging
import random
import re
import time
from typing import Any
from urllib.parse import urlsplit

import pandas as pd
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By

try:
    from tqdm import tqdm
except Exception:
    tqdm = None

if __package__:
    from .auth import ensure_logged_in
    from .browser import BrowserSession
    from .constants import ABOUT_JOB_MARKERS, NEXT_BTN_SELECTORS
    from .models import RuntimeSettings
    from .parsers import parse_company_section, parse_main_text, parse_where_section
    from .storage import (
        load_checkpoint,
        merge_with_existing_output,
        save_checkpoint,
        save_output_excel,
    )
    from .text_utils import clean_text, short_error_message
else:
    import sys
    from pathlib import Path

    _SRC_ROOT = Path(__file__).resolve().parents[1]
    if str(_SRC_ROOT) not in sys.path:
        sys.path.insert(0, str(_SRC_ROOT))

    from linkedin_scraper.auth import ensure_logged_in
    from linkedin_scraper.browser import BrowserSession
    from linkedin_scraper.constants import ABOUT_JOB_MARKERS, NEXT_BTN_SELECTORS
    from linkedin_scraper.models import RuntimeSettings
    from linkedin_scraper.parsers import parse_company_section, parse_main_text, parse_where_section
    from linkedin_scraper.storage import (
        load_checkpoint,
        merge_with_existing_output,
        save_checkpoint,
        save_output_excel,
    )
    from linkedin_scraper.text_utils import clean_text, short_error_message

logger = logging.getLogger(__name__)


class LinkedInJobsScraper:
    def __init__(self, browser: BrowserSession, settings: RuntimeSettings):
        self.browser = browser
        self.settings = settings

    @property
    def driver(self):
        driver, _ = self.browser.ensure_ready()
        return driver

    def get_about_company_text(self) -> str:
        xpaths = [
            "//section[contains(@class,'jobs-company')]",
            "//div[contains(@class,'jobs-company')]",
            "//*[self::section or self::div]"
            "[.//*[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'about the company')]][1]",
        ]
        for xp in xpaths:
            try:
                return self.browser.inner_text(self.driver.find_element(By.XPATH, xp))
            except Exception:
                continue
        return ""

    def get_company_url(self) -> str:
        xpaths = [
            "//div[contains(@class,'job-details-jobs-unified-top-card')]//a[contains(@href,'/company/')]",
            "//div[contains(@class,'jobs-unified-top-card')]//a[contains(@href,'/company/')]",
            "(//a[contains(@href,'/company/')])[1]",
        ]
        for xp in xpaths:
            try:
                href = self.driver.find_element(By.XPATH, xp).get_attribute("href") or ""
                if "/company/" in href:
                    match = re.match(r"(https?://[^/]+/company/[^/?#]+)", href)
                    if match:
                        return match.group(1).rstrip("/") + "/"
            except Exception:
                continue
        return ""

    def extract_people_page(self, company_url: str) -> tuple[str, str, str]:
        if not company_url:
            return "N/A", "N/A", "N/A"

        people_url = company_url.rstrip("/") + "/people/"
        try:
            self.browser.open(people_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(2.0, 4.0))
            for y in (0, 500, 1000, 1500):
                self.browser.execute_script(f"window.scrollTo(0, {y});")
                time.sleep(random.uniform(0.3, 0.6))

            raw = self.driver.find_element(By.CSS_SELECTOR, "main").text
            lines = [clean_text(ln) for ln in raw.splitlines() if clean_text(ln)]

            live_items = parse_where_section(lines, "where they live")
            studied_items = parse_where_section(lines, "where they studied")

            connections = "N/A"
            for line in lines:
                ll = line.lower()
                if "connection" in ll and "work here" in ll:
                    connections = line
                    break

            def fmt(items: list[str]) -> str:
                return "\n".join(items) if items else "N/A"

            return fmt(live_items), fmt(studied_items), connections
        except Exception as exc:
            print(f"  Error getting people data: {short_error_message(exc)}")
            return "N/A", "N/A", "N/A"

    def get_description_container(self) -> Any | None:
        text = "translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')"
        label = "translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')"
        heading = " or ".join(f"{text}='{m}'" for m in sorted(ABOUT_JOB_MARKERS))
        more_button = f".//button[contains({text},'more') or contains({label},'more')]"
        xpaths = [
            "//main//*[contains(@class,'jobs-description')]",
            # Nearest box inside <main> around the "About the job" heading that
            # holds a "more" button.
            f"//main//*[self::h1 or self::h2 or self::h3][{heading}]"
            f"/ancestor::*[self::section or self::article or self::div][ancestor::main][{more_button}][1]",
        ]
        for xp in xpaths:
            try:
                return self.driver.find_element(By.XPATH, xp)
            except Exception:
                continue
        return None

    def open_job_page(self, link: str) -> None:
        self.browser.open(link)
        self.browser.wait_for_main()
        time.sleep(random.uniform(1.5, 3.0))

        for y in (0, 500, 1000, 1500, 2200):
            self.browser.execute_script(f"window.scrollTo(0, {y});")
            time.sleep(random.uniform(0.2, 0.5))

        try:
            # Expand the job description only; the whole <main> is the fallback.
            container = self.get_description_container()
            if container is None:
                container = self.driver.find_element(By.CSS_SELECTOR, "main")
            self.browser.click_more_inside(container)
        except Exception:
            pass
        time.sleep(random.uniform(0.4, 0.8))

    def extract_job_details(self, link: str, title: str = "") -> dict[str, str]:
        empty = {
            "Company": "N/A",
            "Location": "N/A",
            "Work_Type": "N/A",
            "Employment_Type": "N/A",
            "Seniority_Level": "N/A",
            "Industry": "N/A",
            "Company_Size": "N/A",
            "Applicants": "N/A",
            "Posted_Date": "N/A",
            "Job_Description": "N/A",
            "Where_Live": "N/A",
            "Where_Studied": "N/A",
            "Connections_Here": "N/A",
        }
        try:
            for attempt in (1, 2):
                self.open_job_page(link)
                if "/jobs/view/" in urlsplit(self.driver.current_url).path:
                    break
                logger.warning(
                    "Job %s ended on %s; %s.",
                    link,
                    self.driver.current_url,
                    "opening it again" if attempt == 1 else "parsing it anyway",
                )

            main_text = self.driver.find_element(By.CSS_SELECTOR, "main").text
            parsed = parse_main_text(title, main_text)

            company_url = self.get_company_url()
            about_company = self.get_about_company_text()
            industry, company_size = parse_company_section(about_company) if about_company else ("N/A", "N/A")
            where_live, where_studied, connections_here = self.extract_people_page(company_url)

            return {
                "Company": parsed.get("company", "N/A"),
                "Location": parsed.get("location", "N/A"),
                "Work_Type": parsed.get("work_type", "N/A"),
                "Employment_Type": parsed.get("employment_type", "N/A"),
                "Seniority_Level": parsed.get("seniority", "N/A"),
                "Industry": industry,
                "Company_Size": company_size,
                "Applicants": parsed.get("applicants", "N/A"),
                "Posted_Date": parsed.get("posted_date", "N/A"),
                "Job_Description": parsed.get("job_description", "N/A"),
                "Where_Live": where_live,
                "Where_Studied": where_studied,
                "Connections_Here": connections_here,
            }
        except WebDriverException as exc:
            msg = short_error_message(exc)
            ml = msg.lower()
            if "no such window" in ml or "target window already closed" in ml or "web view not found" in ml:
                print("  Browser window/session was closed. Stopping detail extraction.")
                raise RuntimeError("BROWSER_CLOSED")
            print(f"  Error extracting details: {msg}")
            return empty
        except Exception as exc:
            print(f"  Error extracting details: {short_error_message(exc)}")
            return empty

    def extract_page_jobs(self) -> list[dict[str, str]]:
        jobs: list[dict[str, str]] = []
        seen_links: set[str] = set()
        time.sleep(random.uniform(2.0, 4.0))

        anchors = self.driver.find_elements(By.CSS_SELECTOR, "a[href*='/jobs/view/']")
        print(f"  -> Raw job links found in DOM: {len(anchors)}")

        for anchor in anchors:
            try:
                raw_href = anchor.get_attribute("href") or ""
                if "/jobs/view/" not in raw_href:
                    continue
                link = raw_href.split("?")[0]
                if not link or link in seen_links:
                    continue
                seen_links.add(link)

                try:
                    card = anchor.find_element(By.XPATH, "./ancestor::li[1]")
                except Exception:
                    try:
                        card = anchor.find_element(By.XPATH, "./ancestor::div[1]")
                    except Exception:
                        card = anchor

                title = ""
                for selector in [
                    "[class*='job-card-list__title']",
                    "[class*='job-card-container__link'] span[aria-hidden='true']",
                    "a[href*='/jobs/view/'] span[aria-hidden='true']",
                    "h3",
                    "strong",
                    # LinkedIn's jobs tracker currently renders each saved-job
                    # field as a <p> with generated class names.  The first
                    # paragraph in the job anchor is the title; using the
                    # anchor's full text also includes company and posted date.
                    "p",
                ]:
                    try:
                        title_element = card.find_element(By.CSS_SELECTOR, selector)
                        # Selenium's .text is empty for some visible tracker
                        # fields; innerText still contains the rendered value.
                        title = clean_text(self.browser.inner_text(title_element))
                        if title:
                            break
                    except Exception:
                        continue
                if not title:
                    title = clean_text(anchor.get_attribute("aria-label"))
                if not title:
                    title = clean_text(self.browser.inner_text(anchor))
                if not title:
                    lines = [clean_text(x) for x in self.browser.inner_text(card).splitlines() if clean_text(x)]
                    if lines:
                        title = lines[0]

                if title:
                    company = "N/A"
                    location = "N/A"
                    try:
                        for paragraph in card.find_elements(By.CSS_SELECTOR, "p"):
                            metadata = clean_text(self.browser.inner_text(paragraph))
                            if "·" not in metadata:
                                continue
                            company_part, location_part = metadata.split("·", 1)
                            company = clean_text(company_part) or "N/A"
                            location = re.sub(
                                r"\s*\((?:on-site|remote|hybrid)\)\s*$",
                                "",
                                clean_text(location_part),
                                flags=re.IGNORECASE,
                            ) or "N/A"
                            break
                    except Exception:
                        pass

                    jobs.append(
                        {"Title": title, "Company": company, "Location": location, "Link": link}
                    )
            except Exception:
                continue
        return jobs

    def run(self) -> tuple[pd.DataFrame | None, str | None]:
        self.browser.open(self.settings.source_url)
        ensure_logged_in(self.browser)
        self.browser.wait_for_main()
        self.browser.wait_for_job_links()

        all_jobs: list[dict[str, str]] = []
        page_num = 1
        while True:
            print(f"\nScraping page {page_num}...")
            self.browser.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(random.uniform(2.0, 4.0))
            self.browser.wait_for_job_links()

            page_jobs = self.extract_page_jobs()
            print(f"  [OK] {len(page_jobs)} jobs on page {page_num}.")
            all_jobs.extend(page_jobs)

            if self.settings.limit and len(all_jobs) >= self.settings.limit:
                break
            if self.settings.max_pages and page_num >= self.settings.max_pages:
                break

            if self.browser.click_if_present(NEXT_BTN_SELECTORS, timeout=3):
                page_num += 1
                self.browser.wait_for_main()
                self.browser.wait_for_job_links()
                time.sleep(random.uniform(1.5, 3.0))
            else:
                print("No more pages.")
                break

        if not all_jobs:
            print("Zero jobs extracted. Check the browser and try again.")
            return None, None

        df = pd.DataFrame(all_jobs)
        df.drop_duplicates(subset=["Link"], inplace=True)
        if self.settings.limit:
            df = df.head(self.settings.limit).copy()
        df.reset_index(drop=True, inplace=True)
        total = len(df)

        mode_label = f"limit={self.settings.limit}" if self.settings.limit else "all jobs"
        print(f"\nExtracting details for {total} jobs ({mode_label}, {page_num} page(s) scraped)...")

        progress = load_checkpoint(self.settings.checkpoint_file) if self.settings.resume else {}
        if self.settings.resume and progress:
            print(f"Loaded checkpoint with {len(progress)} completed job(s).")

        details_list: list[dict[str, str]] = []
        iterator = list(df.iterrows())
        if tqdm is not None:
            iterator = tqdm(iterator, total=total, desc="Extracting details", unit="job")

        for i, row in iterator:
            if not self.browser.alive:
                print("Browser session is no longer alive. Stopping detail extraction.")
                break

            link = row["Link"]
            if isinstance(iterator, list):
                print(f"  [{i + 1}/{total}] {row['Title']}")

            if self.settings.resume and link in progress:
                details = progress[link]
            else:
                try:
                    details = self.extract_job_details(link, title=row["Title"])
                except RuntimeError as exc:
                    if str(exc) == "BROWSER_CLOSED":
                        print("Stopping details loop because browser window was closed.")
                        break
                    raise
                if self.settings.resume:
                    progress[link] = details
                    save_checkpoint(self.settings.checkpoint_file, progress)
            details_list.append(details)

        if len(details_list) < len(df):
            df = df.iloc[: len(details_list)].copy()
            total = len(df)
            print(f"Processed {total} jobs before interruption.")
        if total == 0:
            print("No job details were processed. Nothing to save.")
            return None, None

        details_df = pd.DataFrame(details_list)
        for col in ["Company", "Location"]:
            if col in details_df.columns:
                parsed = details_df[col].fillna("").astype(str).str.strip()
                missing = parsed.eq("") | parsed.str.upper().eq("N/A")
                fallback = df[col] if col in df.columns else "N/A"
                df[col] = parsed.where(~missing, fallback)
        details_df.drop(columns=["Company", "Location"], inplace=True, errors="ignore")
        df = pd.concat([df, details_df], axis=1)

        col_order = [
            "Title",
            "Company",
            "Location",
            "Work_Type",
            "Employment_Type",
            "Seniority_Level",
            "Industry",
            "Company_Size",
            "Applicants",
            "Posted_Date",
            "Connections_Here",
            "Where_Live",
            "Where_Studied",
            "Job_Description",
            "Link",
        ]
        df = df[[c for c in col_order if c in df.columns]]

        final_df, before_count = merge_with_existing_output(
            df, self.settings.output_file, write_mode=self.settings.write_mode, dedupe=self.settings.dedupe
        )
        written_file = save_output_excel(final_df, self.settings.output_file)
        added = len(final_df) - before_count if self.settings.write_mode == "append" else len(final_df)
        if written_file != self.settings.output_file:
            print(f"\nOutput file is open/locked. Saved to fallback file: {written_file}")
        print(f"\nDone! Saved {len(final_df)} total jobs to {written_file} (added {added}).")
        return final_df, written_file


if __name__ == "__main__":
    from linkedin_scraper.cli import main
    main()
