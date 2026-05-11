from __future__ import annotations

import random
import re
import time
from collections import Counter
from typing import Any

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By

if __package__:
    from .auth import ensure_logged_in
    from .browser import BrowserSession
    from .models import RuntimeSettings
    from .storage import save_output_json
    from .text_utils import clean_text, short_error_message
else:
    import sys
    from pathlib import Path

    _SRC_ROOT = Path(__file__).resolve().parents[1]
    if str(_SRC_ROOT) not in sys.path:
        sys.path.insert(0, str(_SRC_ROOT))

    from linkedin_scraper.auth import ensure_logged_in
    from linkedin_scraper.browser import BrowserSession
    from linkedin_scraper.models import RuntimeSettings
    from linkedin_scraper.storage import save_output_json
    from linkedin_scraper.text_utils import clean_text, short_error_message


PROFILE_SECTION_ALIASES = {
    "experience": "experience",
    "education": "education",
    "about": "about",
    "skills": "skills",
    "licenses & certifications": "licenses_and_certifications",
    "certifications": "licenses_and_certifications",
    "projects": "projects",
    "publications": "publications",
    "patents": "patents",
    "courses": "courses",
    "honors & awards": "honors_and_awards",
    "test scores": "test_scores",
    "languages": "languages",
    "organizations": "organizations",
    "volunteer experience": "volunteer_experience",
    "recommendations": "recommendations",
    "interests": "interests",
    "activity": "activity",
    "featured": "featured",
}

EMPLOYMENT_TYPE_MARKERS = {
    "full-time",
    "part-time",
    "contract",
    "self-employed",
    "freelance",
    "internship",
    "temporary",
    "seasonal",
}


class LinkedInProfileScraper:
    def __init__(self, browser: BrowserSession, settings: RuntimeSettings):
        self.browser = browser
        self.settings = settings

    @property
    def driver(self):
        driver, _ = self.browser.ensure_ready()
        return driver

    def _safe_text(self, selector: str) -> str:
        try:
            return clean_text(self.driver.find_element(By.CSS_SELECTOR, selector).text)
        except Exception:
            return ""

    def _dedupe_lines(self, lines: list[str]) -> list[str]:
        cleaned = [clean_text(line) for line in lines if clean_text(line)]
        deduped: list[str] = []
        for line in cleaned:
            if deduped and deduped[-1] == line:
                continue
            deduped.append(line)
        return deduped

    def _find_best_profile_link(self) -> str:
        candidates: list[str] = []
        try:
            anchors = self.driver.find_elements(By.CSS_SELECTOR, "a[href*='/in/']")
        except Exception:
            anchors = []

        for anchor in anchors:
            try:
                href = (anchor.get_attribute("href") or "").strip()
            except Exception:
                continue
            if not href:
                continue
            if "/overlay/" in href or "/detail/" in href or "single-media-viewer" in href:
                continue
            if "/in/" not in href:
                continue
            href = href.split("?")[0].split("#")[0].rstrip("/") + "/"
            candidates.append(href)

        if not candidates:
            return ""

        preferred = [href for href in candidates if href.lower().startswith("https://www.linkedin.com/in/")]
        if preferred:
            return preferred[0]
        return candidates[0]

    def _ensure_profile_page(self) -> str:
        current = self.driver.current_url
        if "/in/" in current and "/overlay/" not in current:
            return current

        candidate = self._find_best_profile_link()
        if candidate:
            self.browser.open(candidate)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.0, 2.0))
            return self.driver.current_url

        return current

    def _section_heading(self, section: Any) -> str:
        for selector in ["h2", "h3", "[aria-level='2']", "[aria-level='3']"]:
            try:
                heading = self._normalize_heading(clean_text(section.find_element(By.CSS_SELECTOR, selector).text))
                if heading:
                    return heading
            except Exception:
                continue
        return ""

    def _normalize_heading(self, value: str) -> str:
        text = clean_text(value)
        if not text:
            return ""
        words = text.split()
        if len(words) % 2 == 0:
            half = len(words) // 2
            if words[:half] == words[half:]:
                return " ".join(words[:half])
        return text

    def _collect_edit_urls(self, scope: Any, fragment: str) -> list[str]:
        urls: list[str] = []
        try:
            anchors = scope.find_elements(By.CSS_SELECTOR, "a[href]")
        except Exception:
            anchors = []

        for anchor in anchors:
            try:
                href = (anchor.get_attribute("href") or "").strip()
            except Exception:
                continue
            if href and fragment in href and href not in urls:
                urls.append(href)
        return urls

    def _parse_compact_count(self, value: str) -> int | None:
        text = clean_text(value).lower().replace(",", "")
        match = re.fullmatch(r"(\d+(?:\.\d+)?)([km]?)", text)
        if not match:
            return None
        number = float(match.group(1))
        suffix = match.group(2)
        if suffix == "k":
            number *= 1000
        elif suffix == "m":
            number *= 1000000
        return int(number)

    def _extract_post_analytics(self, post_url: str) -> dict[str, Any]:
        analytics = {
            "analytics_url": "N/A",
            "impressions": None,
            "members_reached": None,
            "profile_viewers_from_post": None,
            "followers_gained_from_post": None,
            "social_engagements": None,
            "reactions": None,
            "comments": None,
            "reposts": None,
            "saves": None,
            "sends_on_linkedin": None,
        }

        urn_match = re.search(r"(urn:li:activity:\d+)", post_url)
        if not urn_match:
            return analytics

        analytics_url = f"https://www.linkedin.com/analytics/post-summary/{urn_match.group(1)}/"
        analytics["analytics_url"] = analytics_url

        try:
            self.browser.open(analytics_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))
            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            text = self.browser.inner_text(main)
            lines = self._dedupe_lines(text.splitlines())

            def value_before(label: str) -> int | None:
                target = label.lower()
                for idx, line in enumerate(lines):
                    if line.lower() != target:
                        continue
                    for back in range(idx - 1, max(-1, idx - 4), -1):
                        parsed = self._parse_compact_count(lines[back])
                        if parsed is not None:
                            return parsed
                blob_match = re.search(rf"(\d[\d,\.kKmM]*)\s+{re.escape(label)}", text, re.IGNORECASE)
                if blob_match:
                    return self._parse_compact_count(blob_match.group(1))
                return None

            def value_after(label: str) -> int | None:
                target = label.lower()
                for idx, line in enumerate(lines):
                    if line.lower() != target:
                        continue
                    for forward in range(idx + 1, min(len(lines), idx + 4)):
                        parsed = self._parse_compact_count(lines[forward])
                        if parsed is not None:
                            return parsed
                blob_match = re.search(rf"{re.escape(label)}\s+(\d[\d,\.kKmM]*)", text, re.IGNORECASE)
                if blob_match:
                    return self._parse_compact_count(blob_match.group(1))
                return None

            analytics["impressions"] = value_before("Impressions")
            analytics["members_reached"] = value_before("Members reached")
            analytics["profile_viewers_from_post"] = value_before("Profile viewers from this post")
            analytics["followers_gained_from_post"] = value_before("Followers gained from this post")
            analytics["social_engagements"] = value_before("Social engagements")
            analytics["reactions"] = value_after("Reactions")
            analytics["comments"] = value_after("Comments")
            analytics["reposts"] = value_after("Reposts")
            analytics["saves"] = value_after("Saves")
            analytics["sends_on_linkedin"] = value_after("Sends on LinkedIn")
        except Exception:
            pass

        return analytics

    def _click_text_controls(self, scope_selector: str = "main", phrases: tuple[str, ...] = ("see more",)) -> None:
        try:
            scope = self.driver.find_element(By.CSS_SELECTOR, scope_selector)
        except Exception:
            return

        xpath = ".//*[self::button or self::a][@aria-label or normalize-space(text())]"
        try:
            controls = scope.find_elements(By.XPATH, xpath)
        except Exception:
            return

        for control in controls:
            try:
                label = clean_text(control.text or control.get_attribute("aria-label"))
                lower = label.lower()
                if not lower or not any(phrase in lower for phrase in phrases):
                    continue
                self.browser.execute_script("arguments[0].click();", control)
                time.sleep(random.uniform(0.15, 0.35))
            except Exception:
                continue

    def _expand_profile_content(self) -> None:
        profile_url = self.driver.current_url
        for y in range(0, 7000, 700):
            if "/in/" not in self.driver.current_url:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            self.browser.execute_script(f"window.scrollTo(0, {y});")
            time.sleep(random.uniform(0.25, 0.6))
        if "/in/" not in self.driver.current_url:
            self.browser.open(profile_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(0.8, 1.5))
        self.browser.execute_script("window.scrollTo(0, 0);")

    def _extract_intro_details(self, profile_url: str) -> dict[str, Any]:
        clean_url = profile_url.split("?")[0].rstrip("/")
        intro_url = clean_url + "/edit/forms/intro/new/?profileFormEntryPoint=PROFILE_SECTION"
        details: dict[str, Any] = {
            "source_url": intro_url,
            "name": "N/A",
            "headline": "N/A",
            "location": "N/A",
            "industry": "N/A",
            "education_hint": "N/A",
            "country_region": "N/A",
            "city": "N/A",
            "raw_lines": [],
        }
        try:
            self.browser.open(intro_url)
            time.sleep(random.uniform(1.5, 2.5))
            try:
                container = self.driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
            except Exception:
                self.browser.wait_for_main()
                container = self.driver.find_element(By.CSS_SELECTOR, "main")

            lines = self._dedupe_lines(self.browser.inner_text(container).splitlines())
            details["raw_lines"] = lines
            details["source_url"] = self.driver.current_url

            field_map = self.browser.execute_script(
                """
                const root = arguments[0];
                const result = {};
                const clean = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                const put = (label, value) => {
                  const key = clean(label).replace(/\\*+$/, '').trim();
                  const normalized = key.toLowerCase();
                  const cleanedValue = clean(value);
                  if (!normalized || !cleanedValue || cleanedValue.toLowerCase() === 'please select') return;
                  result[normalized] = cleanedValue;
                };
                const readControl = (el) => {
                  if (!el) return '';
                  if (el.tagName === 'SELECT') {
                    const selected = el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex] : null;
                    return selected ? selected.textContent : el.value;
                  }
                  return el.value || el.textContent || '';
                };

                for (const label of root.querySelectorAll('label[for]')) {
                  const id = label.getAttribute('for');
                  const target = id ? root.querySelector(`#${CSS.escape(id)}`) : null;
                  put(label.textContent, readControl(target));
                }

                for (const field of root.querySelectorAll('input, textarea, select')) {
                  if (field.offsetParent === null) continue;
                  const name = clean(field.getAttribute('aria-label') || field.getAttribute('name') || field.getAttribute('placeholder'));
                  if (name) put(name, readControl(field));
                }

                return result;
                """,
                container,
            ) or {}

            first_name = clean_text(field_map.get("first name", "")).strip()
            last_name = clean_text(field_map.get("last name", "")).strip()
            if first_name or last_name:
                details["name"] = clean_text(f"{first_name} {last_name}") or "N/A"
            headline = clean_text(field_map.get("headline", "")).strip()
            if headline:
                details["headline"] = headline
            industry = clean_text(field_map.get("industry", "")).strip()
            if industry:
                details["industry"] = industry
            education_hint = clean_text(field_map.get("school", "")).strip()
            if education_hint:
                details["education_hint"] = education_hint
            city = clean_text(field_map.get("city", "")).strip()
            country = clean_text(field_map.get("country/region", "")).strip()
            if city:
                details["city"] = city
            if country:
                details["country_region"] = country
            location_parts = [part for part in [city, country] if part]
            if location_parts:
                details["location"] = ", ".join(location_parts)
            elif country:
                details["location"] = country
        except Exception as exc:
            print(f"  Intro details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_top_card(self, profile_url: str) -> dict[str, Any]:
        container = None
        for selector in ["main section", ".pv-top-card", ".ph5"]:
            try:
                container = self.driver.find_element(By.CSS_SELECTOR, selector)
                text = self.browser.inner_text(container)
                if text:
                    break
            except Exception:
                container = None

        lines = []
        if container is not None:
            lines = self._dedupe_lines(self.browser.inner_text(container).splitlines())

        intro_details = self._extract_intro_details(profile_url)
        page_name = self._safe_text("main h1")
        name = page_name
        headline = ""
        location = intro_details["location"] if intro_details["location"] != "N/A" else ""
        current_company = ""
        education = intro_details["education_hint"] if intro_details["education_hint"] != "N/A" else ""
        connections = ""

        if lines:
            if not name:
                for line in lines:
                    if "account" in line.lower():
                        continue
                    name = line
                    break
            remaining = [line for line in lines if line != name]
            for line in remaining:
                lower = line.lower()
                if headline == "" and not any(token in lower for token in ("account", "contact info", "connections", "open to", "resources", "show details")):
                    headline = line
                    continue
            for line in remaining:
                lower = line.lower()
                if not location and "contact info" in lower:
                    location = clean_text(line.replace("Contact info", "").replace("contact info", ""))
                    continue
                if not current_company and (" at " in lower or lower.startswith("company") or "works at" in lower):
                    current_company = line
                    continue
                if not education and any(token in lower for token in ("university", "college", "school", "institute")):
                    education = line
                    continue
                if not connections and "connection" in lower:
                    connections = line

        def looks_valid_name(value: str) -> bool:
            cleaned = clean_text(value)
            return bool(cleaned) and cleaned != "N/A" and "|" not in cleaned and len(cleaned) <= 60

        def looks_valid_headline(value: str) -> bool:
            cleaned = clean_text(value)
            if not cleaned or cleaned == "N/A":
                return False
            banned = {
                "write with ai",
                "information technology & services",
                "industry",
                "headline",
            }
            return cleaned.lower() not in banned

        if looks_valid_name(intro_details["name"]):
            name = intro_details["name"]

        profile_image_url = ""
        for selector in ["main img.pv-top-card-profile-picture__image", "main img"]:
            try:
                profile_image_url = self.driver.find_element(By.CSS_SELECTOR, selector).get_attribute("src") or ""
                if profile_image_url:
                    break
            except Exception:
                continue

        return {
            "source_url": profile_url,
            "intro_source_url": intro_details["source_url"],
            "name": name or "N/A",
            "headline": intro_details["headline"] if looks_valid_headline(intro_details["headline"]) else (headline or "N/A"),
            "location": location or "N/A",
            "connections": connections or "N/A",
            "industry": intro_details["industry"],
            "current_company_hint": current_company or "N/A",
            "education_hint": education or "N/A",
            "country_region": intro_details["country_region"],
            "city": intro_details["city"],
            "profile_image_url": profile_image_url or "N/A",
            "raw_lines": lines,
            "intro_raw_lines": intro_details["raw_lines"],
        }

    def _extract_about_details(self, profile_url: str) -> dict[str, Any]:
        result = {
            "source_url": "N/A",
            "summary": "N/A",
            "full_text": "N/A",
            "paragraphs": [],
            "raw_lines": [],
        }
        try:
            about_url = profile_url.split("?")[0].rstrip("/") + "/?trk=opento_sprofile_details"
            self.browser.open(about_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.0, 1.8))
            result["source_url"] = self.driver.current_url

            for sec in self.driver.find_elements(By.CSS_SELECTOR, "main section"):
                lines = self._dedupe_lines(self.browser.inner_text(sec).splitlines())
                if not lines:
                    continue
                heading = self._normalize_heading(lines[0]).lower()
                if heading != "about":
                    continue
                body_lines = [line for line in lines if self._normalize_heading(line).lower() != "about"]
                body_lines = self._dedupe_lines(body_lines)
                body_lines = [
                    line for line in body_lines
                    if "see more" not in line.lower() and line not in {"…", "..."}
                ]
                if not body_lines:
                    return result
                if len(body_lines) > 1:
                    combined = " ".join(body_lines[:-1])
                    if body_lines[-1] == combined:
                        body_lines = body_lines[:-1]
                result["summary"] = body_lines[0] or "N/A"
                result["full_text"] = "\n\n".join(body_lines) or "N/A"
                result["paragraphs"] = body_lines
                result["raw_lines"] = body_lines
                return result
        except Exception:
            return result
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return result

    def _extract_contact_info(self, profile_url: str) -> dict[str, Any]:
        clean_url = profile_url.split("?")[0].rstrip("/")
        contact_url = clean_url + "/overlay/contact-info/"
        contact: dict[str, Any] = {
            "url": contact_url,
            "profile_handle": "N/A",
            "phones": [],
            "emails": [],
            "birthday": "N/A",
            "sections": [],
            "websites": [],
            "raw_text": "N/A",
        }

        try:
            self.browser.open(contact_url)
            time.sleep(random.uniform(1.5, 2.5))
            try:
                container = self.driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
            except Exception:
                self.browser.wait_for_main()
                container = self.driver.find_element(By.CSS_SELECTOR, "main")
            raw_text = self.browser.inner_text(container)
            lines = self._dedupe_lines(raw_text.splitlines())
            contact["raw_text"] = raw_text or "N/A"

            normalized_lines = [
                line for line in lines
                if line not in {"Dialog content start.", "Dialog content end.", "Contact Info", "Your Profile"}
            ]
            sections = []
            known_labels = {"Phone", "Email", "Birthday", "Address", "Website", "Websites", "Twitter", "IM"}
            i = 0
            while i < len(normalized_lines):
                line = normalized_lines[i]
                if line == "Mohammad Rajab":
                    i += 1
                    continue
                if line.lower().startswith("linkedin.com/in/"):
                    contact["profile_handle"] = line
                    i += 1
                    continue
                if line in known_labels:
                    value = normalized_lines[i + 1] if i + 1 < len(normalized_lines) else ""
                    sections.append({"title": line, "value": value})
                    if line == "Phone" and value:
                        contact["phones"].append(value)
                    elif line == "Email" and value:
                        contact["emails"].append(value)
                    elif line == "Birthday" and value:
                        contact["birthday"] = value
                    elif line in {"Website", "Websites"} and value:
                        contact["websites"].append({"text": value, "href": value})
                    i += 2
                    continue
                i += 1

            contact["sections"] = sections
        except Exception as exc:
            print(f"  Contact info could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.6))
            except Exception:
                pass

        return contact

    def _extract_open_to_work_details(self, profile_url: str) -> dict[str, Any]:
        clean_url = profile_url.split("?")[0].rstrip("/")
        details: dict[str, Any] = {
            "enabled": False,
            "headline": "N/A",
            "job_titles": [],
            "location_types": [],
            "locations_on_site": [],
            "locations_remote": [],
            "start_date": "N/A",
            "employment_types": [],
            "visibility": "N/A",
            "raw_lines": [],
            "source_url": "N/A",
        }
        try:
            self.browser.open(profile_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.0, 1.8))

            detail_href = clean_url + "/opportunities/job-opportunities/edit/?jobOpportunitiesOrigin=PROFILE_TOP_CARD"
            for anchor in self.driver.find_elements(By.CSS_SELECTOR, "main a[href]"):
                href = (anchor.get_attribute("href") or "").strip()
                if "/opportunities/job-opportunities/edit/" in href:
                    detail_href = href
                    break
                if "/opportunities/job-opportunities/details" in href:
                    detail_href = href
                    break
            if not detail_href:
                return details

            self.browser.open(detail_href)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.2, 2.0))
            details["enabled"] = True
            details["source_url"] = self.driver.current_url

            dialog = self.driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
            lines = self._dedupe_lines(self.browser.inner_text(dialog).splitlines())
            details["raw_lines"] = lines

            details["headline"] = "is open to work"
            labels = [
                "Job titles",
                "Location types",
                "Locations (on-site)",
                "Locations (remote)",
                "Start date",
                "Employment types",
            ]
            values: dict[str, str] = {}
            for idx, line in enumerate(lines):
                if line in labels and idx + 1 < len(lines):
                    values[line] = lines[idx + 1]

            def split_bullets(value: str) -> list[str]:
                return [clean_text(part) for part in value.split("·") if clean_text(part)]

            details["job_titles"] = split_bullets(values.get("Job titles", ""))
            details["location_types"] = split_bullets(values.get("Location types", ""))
            details["locations_on_site"] = split_bullets(values.get("Locations (on-site)", ""))
            details["locations_remote"] = split_bullets(values.get("Locations (remote)", ""))
            details["start_date"] = values.get("Start date", "N/A") or "N/A"
            details["employment_types"] = split_bullets(values.get("Employment types", ""))

            if "Visible to Recruiters only" in lines:
                details["visibility"] = "Recruiters only"
            elif "Visible to all LinkedIn members" in lines:
                details["visibility"] = "All LinkedIn members"
        except Exception as exc:
            print(f"  Open to work details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _is_date_line(self, value: str) -> bool:
        cleaned = clean_text(value)
        lower = cleaned.lower()
        if not cleaned or "skills:" in lower or len(cleaned) > 120:
            return False

        month = (
            r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
            r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        )
        date_part = rf"(?:{month}\s+\d{{4}}|\d{{4}}|present)"
        duration = r"(?:\s*·\s*\d+\s*(?:yr|yrs|mo|mos)(?:\s+\d+\s*(?:yr|yrs|mo|mos))?)?"
        return bool(re.fullmatch(rf"{date_part}(?:\s*(?:-|to)\s*{date_part})?{duration}", lower))

    def _is_employment_type_line(self, value: str) -> bool:
        return clean_text(value).lower() in EMPLOYMENT_TYPE_MARKERS

    def _is_location_line(self, value: str) -> bool:
        cleaned = clean_text(value)
        lower = value.lower()
        if "skills:" in lower:
            return False
        if "·" in value and any(token in lower for token in ("on-site", "remote", "hybrid")):
            return True
        known_location_token = any(token in lower for token in (
            "amman", "jordan", "saudi", "arabia", "emirates", "qatar", "kuwait",
            "egypt", "morocco", "dubai", "riyadh", "jeddah", "doha", "abu dhabi",
        ))
        return known_location_token and bool(re.fullmatch(r"[A-Z][A-Za-z .'-]+,\s*[A-Z][A-Za-z .'-]+", cleaned))

    def _is_skills_line(self, value: str) -> bool:
        return clean_text(value).lower().startswith("skills:")

    def _split_skills(self, value: str) -> list[str]:
        if not self._is_skills_line(value):
            return []
        raw = value.split(":", 1)[1].strip()
        return [clean_text(part) for part in raw.split("·") if clean_text(part)]

    def _extract_form_field_map(self, container: Any) -> dict[str, Any]:
        data = self.browser.execute_script(
            """
            const root = arguments[0];
            const result = {};
            const clean = (value) => (value || '').replace(/\\s+/g, ' ').trim();
            const keyOf = (value) => clean(value).replace(/\\*+$/, '').trim().toLowerCase();
            const put = (label, value) => {
              const key = keyOf(label);
              const cleanedValue = clean(value);
              if (!key || !cleanedValue || cleanedValue.toLowerCase() === 'please select') return;
              result[key] = cleanedValue;
            };
            const readControl = (el) => {
              if (!el) return '';
              if (el.tagName === 'SELECT') {
                const selected = el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex] : null;
                return selected ? selected.textContent : el.value;
              }
              if (el.type === 'checkbox') {
                return el.checked ? 'true' : 'false';
              }
              return el.value || el.textContent || '';
            };

            for (const label of root.querySelectorAll('label[for]')) {
              const id = label.getAttribute('for');
              const target = id ? root.querySelector(`#${CSS.escape(id)}`) : null;
              put(label.textContent, readControl(target));
            }

            for (const checkbox of root.querySelectorAll('input[type="checkbox"]')) {
              const wrapper = checkbox.closest('label, div');
              const text = wrapper ? wrapper.textContent : checkbox.getAttribute('aria-label');
              put(text || checkbox.getAttribute('name') || checkbox.getAttribute('id') || 'checkbox', readControl(checkbox));
            }

            for (const field of root.querySelectorAll('input, textarea, select')) {
              if (field.offsetParent === null) continue;
              const name = clean(field.getAttribute('aria-label') || field.getAttribute('name') || field.getAttribute('placeholder'));
              if (name) put(name, readControl(field));
            }
            return result;
            """,
            container,
        )
        return data or {}

    def _extract_experience_role_from_edit_form(self, edit_url: str) -> dict[str, Any]:
        role = {
            "title": "N/A",
            "company": "N/A",
            "employment_type": "N/A",
            "date_range": "N/A",
            "location": "N/A",
            "location_type": "N/A",
            "description": "N/A",
            "description_lines": [],
            "edit_url": edit_url,
        }
        try:
            self.browser.open(edit_url)
            time.sleep(random.uniform(1.2, 2.0))
            try:
                container = self.driver.find_element(By.CSS_SELECTOR, "[role='dialog']")
            except Exception:
                self.browser.wait_for_main()
                container = self.driver.find_element(By.CSS_SELECTOR, "main")

            field_map = self._extract_form_field_map(container)

            role["title"] = clean_text(field_map.get("title", "")) or "N/A"
            role["company"] = clean_text(field_map.get("company or organization", "")) or "N/A"
            role["employment_type"] = clean_text(field_map.get("employment type", "")) or "N/A"

            start_month = clean_text(field_map.get("start month", ""))
            start_year = clean_text(field_map.get("start year", ""))
            end_month = clean_text(field_map.get("end month", ""))
            end_year = clean_text(field_map.get("end year", ""))
            current_role = clean_text(field_map.get("i am currently working in this role", "")).lower() == "true"

            start_parts = [part for part in [start_month, start_year] if part]
            end_parts = [part for part in [end_month, end_year] if part]
            if start_parts:
                if current_role:
                    role["date_range"] = f"{' '.join(start_parts)} - Present"
                elif end_parts:
                    role["date_range"] = f"{' '.join(start_parts)} - {' '.join(end_parts)}"
                else:
                    role["date_range"] = " ".join(start_parts)

            location = clean_text(field_map.get("location", ""))
            location_type = clean_text(field_map.get("location type", ""))
            if location:
                role["location"] = location
            if location_type:
                role["location_type"] = location_type
                if role["location"] != "N/A":
                    role["location"] = f"{role['location']} · {location_type}"

            description = clean_text(field_map.get("description", ""))
            if description:
                role["description"] = description
                role["description_lines"] = [line.strip() for line in re.split(r"\s*\n+\s*", description) if line.strip()]
        except Exception as exc:
            print(f"  Experience edit form could not be fully extracted: {short_error_message(exc)}")
        return role

    def _skip_alt_date_and_location_lines(
        self,
        lines: list[str],
        index: int,
        role: dict[str, Any],
    ) -> int:
        while index < len(lines) and self._is_date_line(lines[index]):
            index += 1
        while index < len(lines) and self._is_location_line(lines[index]):
            if role["location"] == "N/A":
                role["location"] = lines[index]
            index += 1
        return index

    def _parse_experience_lines(self, lines: list[str]) -> list[dict[str, Any]]:
        companies: list[dict[str, Any]] = []
        current_company: dict[str, Any] | None = None
        i = 0

        while i < len(lines):
            line = lines[i]
            next_line = lines[i + 1] if i + 1 < len(lines) else ""
            next2_line = lines[i + 2] if i + 2 < len(lines) else ""

            if not line or self._is_skills_line(line) or line.lower().startswith("show all "):
                i += 1
                continue

            is_company_block = (
                line
                and next_line
                and re.search(r"\d+\s+yr|\d+\s+mo", next_line.lower())
                and next2_line
                and not self._is_date_line(line)
                and not self._is_employment_type_line(line)
                and not self._is_location_line(next2_line)
                and not self._is_date_line(next2_line)
            )
            if is_company_block:
                current_company = {
                    "company": line,
                    "company_duration": next_line,
                    "roles": [],
                }
                companies.append(current_company)
                i += 2
                continue

            starts_standalone_role = (
                line
                and next_line
                and next2_line
                and not self._is_date_line(line)
                and not self._is_employment_type_line(line)
                and not self._is_location_line(line)
                and not self._is_date_line(next_line)
                and not self._is_employment_type_line(next_line)
                and self._is_date_line(next2_line)
            )

            role = {
                "title": line,
                "company": current_company["company"] if current_company is not None and not starts_standalone_role else "N/A",
                "employment_type": "N/A",
                "date_range": "N/A",
                "location": "N/A",
                "location_type": "N/A",
                "description": "N/A",
                "description_lines": [],
                "edit_url": "N/A",
            }

            j = i + 1
            if starts_standalone_role:
                role["company"] = next_line
                j += 1

            if j < len(lines) and self._is_employment_type_line(lines[j]):
                role["employment_type"] = lines[j]
                j += 1

            if j < len(lines) and self._is_date_line(lines[j]):
                role["date_range"] = lines[j]
                j += 1

            if j < len(lines) and self._is_location_line(lines[j]):
                role["location"] = lines[j]
                location_parts = [clean_text(part) for part in lines[j].split("·") if clean_text(part)]
                if len(location_parts) >= 2:
                    role["location"] = location_parts[0]
                    role["location_type"] = location_parts[-1]
                j += 1

            description_lines: list[str] = []
            while j < len(lines):
                probe = lines[j]
                probe_next = lines[j + 1] if j + 1 < len(lines) else ""
                probe_next2 = lines[j + 2] if j + 2 < len(lines) else ""

                if self._is_skills_line(probe):
                    j += 1
                    break

                next_company = (
                    probe
                    and probe_next
                    and re.search(r"\d+\s+yr|\d+\s+mo", probe_next.lower())
                    and probe_next2
                    and not self._is_date_line(probe)
                    and not self._is_date_line(probe_next2)
                    and not self._is_location_line(probe_next2)
                )
                next_grouped_role = (
                    current_company is not None
                    and probe
                    and probe_next
                    and not self._is_employment_type_line(probe)
                    and not self._is_date_line(probe)
                    and not self._is_location_line(probe)
                    and (self._is_employment_type_line(probe_next) or self._is_date_line(probe_next))
                )
                next_standalone = (
                    probe
                    and probe_next
                    and probe_next2
                    and not self._is_date_line(probe)
                    and not self._is_employment_type_line(probe)
                    and not self._is_date_line(probe_next)
                    and self._is_date_line(probe_next2)
                )
                if next_company or next_grouped_role or next_standalone:
                    break
                if not probe.lower().endswith(".pdf"):
                    description_lines.append(probe)
                j += 1

            if description_lines:
                role["description_lines"] = description_lines
                role["description"] = "\n".join(description_lines)

            company_name = role["company"] if role["company"] != "N/A" else "Independent"
            company_entry = next((c for c in companies if c["company"] == company_name), None)
            if company_entry is None:
                company_entry = {"company": company_name, "company_duration": "N/A", "roles": []}
                companies.append(company_entry)
            company_entry["roles"].append(role)
            i = j

        return [company for company in companies if company["roles"]]

    def _cleanup_experience_companies(self, companies: list[dict[str, Any]]) -> list[dict[str, Any]]:
        cleaned_companies: list[dict[str, Any]] = []
        last_valid_role: dict[str, Any] | None = None

        for company in companies:
            company_name = clean_text(company.get("company", ""))
            roles = company.get("roles", [])
            is_noise_company = len(company_name) > 120 or company_name.endswith(".pdf")

            if is_noise_company:
                for role in roles:
                    noise_parts = [
                        clean_text(role.get("title", "")),
                        clean_text(role.get("company", "")),
                        clean_text(role.get("date_range", "")),
                        clean_text(role.get("description", "")),
                    ]
                    noise_parts = [part for part in noise_parts if part and part != "N/A" and not part.endswith(".pdf")]
                    if last_valid_role is not None:
                        for part in noise_parts:
                            if part not in last_valid_role["description_lines"]:
                                last_valid_role["description_lines"].append(part)
                        if last_valid_role["description_lines"]:
                            last_valid_role["description"] = "\n".join(last_valid_role["description_lines"])
                continue

            cleaned_roles: list[dict[str, Any]] = []
            for role in roles:
                title = clean_text(role.get("title", ""))
                if not title or title == "N/A" or title.endswith(".pdf"):
                    continue

                description_lines = [clean_text(line) for line in role.get("description_lines", []) if clean_text(line)]
                filtered_lines: list[str] = []
                for line in description_lines:
                    normalized_line = line.replace(" to ", " - ")
                    if role.get("date_range") != "N/A" and self._is_date_line(line):
                        continue
                    if self._is_location_line(line):
                        if role.get("location") == "N/A":
                            location_parts = [clean_text(part) for part in line.split("·") if clean_text(part)]
                            if location_parts:
                                role["location"] = location_parts[0]
                            if len(location_parts) >= 2:
                                role["location_type"] = location_parts[-1]
                        continue
                    if normalized_line == role.get("date_range"):
                        continue
                    filtered_lines.append(line)

                if len(filtered_lines) > 1:
                    combined = " ".join(filtered_lines[:-1])
                    if filtered_lines[-1] == combined:
                        filtered_lines = filtered_lines[:-1]
                    elif len(filtered_lines[-1]) > 200 and all(part in filtered_lines[-1] for part in filtered_lines[:-1][:2]):
                        filtered_lines = filtered_lines[:-1]

                role["description_lines"] = filtered_lines
                role["description"] = "\n".join(filtered_lines) if filtered_lines else "N/A"
                cleaned_roles.append(role)
                last_valid_role = role

            if cleaned_roles:
                company["roles"] = cleaned_roles
                cleaned_companies.append(company)

        return cleaned_companies

    def _cleanup_project_entries(self, projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
        cleaned_projects: list[dict[str, Any]] = []

        for project in projects:
            title = clean_text(project.get("title", ""))
            date_range = clean_text(project.get("date_range", ""))
            if not title or title == "N/A":
                continue
            if title.endswith(".pdf"):
                continue
            if date_range == "N/A" or not self._is_date_line(date_range):
                continue
            if title.endswith("."):
                continue

            description_lines = [clean_text(line) for line in project.get("description_lines", []) if clean_text(line)]
            filtered_lines: list[str] = []
            for line in description_lines:
                if line == "Show more results":
                    continue
                if re.fullmatch(r"\d+", line):
                    continue
                filtered_lines.append(line)

            if len(filtered_lines) > 1:
                combined = " ".join(filtered_lines[:-1])
                if filtered_lines[-1] == combined:
                    filtered_lines = filtered_lines[:-1]

            project["description_lines"] = filtered_lines
            project["description"] = "\n".join(filtered_lines) if filtered_lines else "N/A"
            cleaned_projects.append(project)

        return cleaned_projects

    def _extract_course_details(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "edit_urls": [],
            "courses": [],
        }
        try:
            details_url = profile_url.rstrip("/") + "/details/courses/"
            self.browser.open(details_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))
            details["source_url"] = self.driver.current_url

            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            details["edit_urls"] = self._collect_edit_urls(main, "/details/courses/edit/forms/")
            items = main.find_elements(By.XPATH, ".//li[not(ancestor::li)]")
            courses: list[dict[str, Any]] = []
            seen: set[tuple[str, str]] = set()

            for item in items:
                lines = self._dedupe_lines(self.browser.inner_text(item).splitlines())
                if not lines:
                    continue
                if self._normalize_heading(lines[0]).lower() == "courses":
                    continue

                title = lines[0]
                associated_with = "N/A"
                for line in lines[1:]:
                    if line.startswith("Associated with "):
                        associated_with = line.replace("Associated with ", "", 1).strip() or "N/A"
                        break

                key = (title, associated_with)
                if key in seen:
                    continue
                seen.add(key)
                courses.append({
                    "title": title,
                    "associated_with": associated_with,
                    "lines": [line for line in lines[1:] if line != f"Associated with {associated_with}"],
                })

            details["courses"] = courses
        except Exception as exc:
            print(f"  Course details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_language_details(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "edit_urls": [],
            "languages": [],
        }
        try:
            details_url = profile_url.rstrip("/") + "/details/languages/"
            self.browser.open(details_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))
            details["source_url"] = self.driver.current_url

            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            details["edit_urls"] = self._collect_edit_urls(main, "/details/languages/edit/forms/")
            items = main.find_elements(By.XPATH, ".//li[not(ancestor::li)]")
            languages: list[dict[str, Any]] = []
            seen: set[tuple[str, str]] = set()

            for item in items:
                lines = self._dedupe_lines(self.browser.inner_text(item).splitlines())
                if not lines:
                    continue
                if self._normalize_heading(lines[0]).lower() == "languages":
                    continue

                name = lines[0]
                proficiency = lines[1] if len(lines) > 1 else "N/A"
                key = (name, proficiency)
                if key in seen:
                    continue
                seen.add(key)
                languages.append({
                    "language": name,
                    "proficiency": proficiency,
                    "lines": lines[1:],
                })

            details["languages"] = languages
        except Exception as exc:
            print(f"  Language details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_post_details(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "items": [],
        }
        clean_url = profile_url.split("?")[0].rstrip("/")
        candidates = [
            clean_url + "/recent-activity/all/",
            clean_url + "/recent-activity/shares/",
        ]

        try:
            self.browser.open(profile_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.0, 1.8))
            try:
                main = self.driver.find_element(By.CSS_SELECTOR, "main")
                for anchor in main.find_elements(By.CSS_SELECTOR, "a[href]"):
                    href = (anchor.get_attribute("href") or "").strip()
                    text = clean_text(anchor.text)
                    if text.lower() == "show all posts" and href:
                        candidates.insert(0, href)
                        break
            except Exception:
                pass

            selected_url = "N/A"
            for candidate in candidates:
                if not candidate:
                    continue
                self.browser.open(candidate)
                self.browser.wait_for_main()
                time.sleep(random.uniform(1.5, 2.5))
                try:
                    main = self.driver.find_element(By.CSS_SELECTOR, "main")
                    page_text = self.browser.inner_text(main)
                except Exception:
                    continue
                current_url = self.driver.current_url.lower()
                if (
                    "Create a post" in page_text
                    or "Show all posts" in page_text
                    or "/recent-activity/" in current_url
                    or "all activity" in page_text
                ):
                    selected_url = self.driver.current_url
                    break

            if selected_url == "N/A":
                return details

            details["source_url"] = selected_url
            try:
                for control in self.driver.find_elements(By.CSS_SELECTOR, "main button, main a"):
                    label = clean_text(control.text or control.get_attribute("aria-label"))
                    if label.lower() == "posts":
                        self.browser.execute_script("arguments[0].click();", control)
                        time.sleep(random.uniform(0.8, 1.2))
                        break
            except Exception:
                pass

            for _ in range(6):
                self.browser.execute_script("window.scrollBy(0, 1200);")
                time.sleep(random.uniform(0.4, 0.8))

            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            try:
                self.browser.click_more_inside(main)
            except Exception:
                pass

            cards: list[Any] = []
            seen_card_ids: set[str] = set()

            for selector in (
                "main div.feed-shared-update-v2[data-urn]",
                "main article[data-urn]",
                "main [role='article'][data-urn]",
                "main li.occludable-update",
                "main article",
            ):
                try:
                    for card in self.driver.find_elements(By.CSS_SELECTOR, selector):
                        try:
                            card_id = card.id
                        except Exception:
                            card_id = ""
                        if card_id and card_id in seen_card_ids:
                            continue
                        card_text = self.browser.inner_text(card)
                        card_urn = (card.get_attribute("data-urn") or "").strip()
                        if not card_urn and "mohammad rajab" not in card_text.lower():
                            continue
                        if card_id:
                            seen_card_ids.add(card_id)
                        cards.append(card)
                except Exception:
                    continue
                if cards:
                    break

            posts: list[dict[str, Any]] = []
            seen_urls: set[str] = set()

            for card in cards:
                try:
                    self.browser.click_more_inside(card)
                except Exception:
                    pass

                lines = self._dedupe_lines(self.browser.inner_text(card).splitlines())
                if not lines:
                    continue

                anchors = []
                try:
                    anchors = card.find_elements(By.CSS_SELECTOR, "a[href]")
                except Exception:
                    anchors = []

                post_url = "N/A"
                media_urls: list[str] = []
                card_urn = (card.get_attribute("data-urn") or "").strip()
                if card_urn.startswith("urn:li:activity:"):
                    post_url = f"https://www.linkedin.com/feed/update/{card_urn}/"
                for anchor in anchors:
                    href = (anchor.get_attribute("href") or "").strip()
                    if not href:
                        continue
                    if "/analytics/post-summary/" in href and post_url == "N/A":
                        urn_match = re.search(r"(urn:li:activity:\d+)", href)
                        if urn_match:
                            post_url = f"https://www.linkedin.com/feed/update/{urn_match.group(1)}/"
                    if ("/feed/update/" in href or "/posts/" in href) and post_url == "N/A":
                        post_url = href
                    if any(token in href for token in ("single-media-viewer", "/image/", "/video/", "/document/", "/feed/update/")):
                        if href not in media_urls:
                            media_urls.append(href)
                try:
                    for media_node in card.find_elements(By.CSS_SELECTOR, "img[src], video[src], video[poster], source[src]"):
                        for attr in ("src", "poster"):
                            media_href = (media_node.get_attribute(attr) or "").strip()
                            if not media_href or media_href.startswith("data:"):
                                continue
                            if "static.licdn.com" in media_href or "profile-displayphoto" in media_href:
                                continue
                            if media_href not in media_urls:
                                media_urls.append(media_href)
                except Exception:
                    pass

                if post_url == "N/A" or post_url in seen_urls:
                    continue
                seen_urls.add(post_url)

                body_lines: list[str] = []
                reaction_count: int | None = None
                comment_count: int | None = None
                impression_count: int | None = None
                post_time = "N/A"
                author = "N/A"
                headline_hint = ""

                engagement_texts: list[str] = []
                try:
                    for node in card.find_elements(By.CSS_SELECTOR, "button, a, span"):
                        for raw in (node.text, node.get_attribute("aria-label")):
                            text = clean_text(raw)
                            if not text:
                                continue
                            lower = text.lower()
                            if any(token in lower for token in ("comment", "reaction", "like", "impression", "view")):
                                engagement_texts.append(text)
                except Exception:
                    pass
                engagement_blob = "\n".join(lines + engagement_texts)
                comment_match = re.search(r"(\d+(?:\.\d+)?[km]?)\s+comment", engagement_blob, re.IGNORECASE)
                if comment_match:
                    comment_count = self._parse_compact_count(comment_match.group(1))
                reaction_match = re.search(r"(\d+(?:\.\d+)?[km]?)\s+(?:reactions?|likes?)", engagement_blob, re.IGNORECASE)
                if reaction_match:
                    reaction_count = self._parse_compact_count(reaction_match.group(1))
                impression_match = re.search(r"(\d+(?:\.\d+)?[km]?)\s+(?:impressions?|views?)", engagement_blob, re.IGNORECASE)
                if impression_match:
                    impression_count = self._parse_compact_count(impression_match.group(1))
                if impression_count is None:
                    analytics_lines = [line for line in lines if "impression" in line.lower() or "view analytics" in line.lower()]
                    for analytics_line in analytics_lines:
                        nums = re.findall(r"\d+(?:\.\d+)?[km]?", analytics_line.lower())
                        if nums:
                            impression_count = self._parse_compact_count(nums[0])
                            break
                if reaction_count is None:
                    compact_numeric_lines = [
                        line for line in lines
                        if re.fullmatch(r"\d+(?:\.\d+)?[km]?", line.lower())
                    ]
                    if compact_numeric_lines:
                        reaction_count = self._parse_compact_count(compact_numeric_lines[-1])

                for idx, line in enumerate(lines):
                    lower = line.lower()
                    normalized_lower = lower.replace("•", "").strip()
                    if lower.startswith("feed post number"):
                        continue
                    if author == "N/A" and normalized_lower not in {"you", "premium  you", "premium you"} and "visible to anyone" not in lower:
                        if not re.fullmatch(r"\d+\s*(?:s|m|h|d|w|mo|yr|y)(?:\s+edited)?", lower):
                            author = line
                            continue
                    if author != "N/A" and line == author:
                        continue
                    time_match = re.match(r"(\d+\s*(?:s|m|h|d|w|mo|yr|y))(?:\s+edited)?", lower)
                    if post_time == "N/A" and time_match:
                        post_time = time_match.group(1)
                        continue
                    if normalized_lower in {"you", "premium  you", "premium you"}:
                        continue
                    if "visible to anyone" in lower:
                        continue
                    if lower.count("|") >= 2 and len(lower) > 40:
                        headline_hint = line
                        continue
                    if line == headline_hint:
                        continue
                    if "comment" in lower and reaction_count is None:
                        nums = re.findall(r"\d+(?:\.\d+)?[km]?", lower)
                        if nums:
                            reaction_count = self._parse_compact_count(nums[0])
                        if len(nums) > 1:
                            comment_count = self._parse_compact_count(nums[1])
                        continue
                    if lower in {"like", "comment", "repost", "send"}:
                        continue
                    if lower.startswith("show all posts"):
                        continue
                    if lower.startswith("loaded ") and "posts posts" in lower:
                        continue
                    if lower == "posts":
                        continue
                    if lower == "more":
                        continue
                    if lower.startswith("view analytics"):
                        continue
                    if lower == "see content credentials":
                        continue
                    if lower.startswith("play"):
                        continue
                    if lower.startswith("remaining time"):
                        continue
                    if lower == "playback speed":
                        continue
                    if lower.startswith("turn closed captions"):
                        continue
                    if lower.startswith("turn fullscreen"):
                        continue
                    if lower == "unmute":
                        continue
                    if lower.startswith("auto captions have been added"):
                        continue
                    if lower == "edit captions":
                        continue
                    if "impression" in lower or "view " in lower:
                        if impression_count is None:
                            nums = re.findall(r"\d+(?:\.\d+)?[km]?", lower)
                            if nums:
                                impression_count = self._parse_compact_count(nums[0])
                        continue
                    if lower == "hashtag":
                        continue
                    if re.fullmatch(r"\d+:\d+", lower):
                        continue
                    if re.fullmatch(r"\d+(?:\.\d+)?x", lower):
                        continue
                    if re.fullmatch(r"\d+\s+comments?", lower):
                        continue
                    if " and " in lower and (" others" in lower or " other" in lower):
                        continue
                    if re.fullmatch(r"\d+\s+reposts?", lower):
                        continue
                    if author != "N/A" and author.lower() in lower:
                        continue
                    if headline_hint and headline_hint.lower() in lower:
                        continue
                    body_lines.append(line)

                filtered_body: list[str] = []
                for line in body_lines:
                    lower = line.lower()
                    if lower in {"like", "comment", "repost", "send"}:
                        continue
                    if re.fullmatch(r"\d+(?:\.\d+)?[km]?", lower):
                        continue
                    filtered_body.append(line)
                body_lines = filtered_body

                if not body_lines:
                    continue

                if len(body_lines) > 1:
                    combined = " ".join(body_lines[:-1])
                    if body_lines[-1] == combined:
                        body_lines = body_lines[:-1]

                posts.append({
                    "post_url": post_url,
                    "author": author,
                    "posted_at": post_time,
                    "text": "\n\n".join(body_lines),
                    "text_lines": body_lines,
                    "impression_count": impression_count,
                    "reaction_count": reaction_count,
                    "comment_count": comment_count,
                    "media_urls": media_urls,
                    "analytics": {},
                })

            for post in posts:
                analytics = self._extract_post_analytics(post["post_url"])
                post["analytics"] = analytics
                if analytics.get("reactions") is not None:
                    post["reaction_count"] = analytics.get("reactions")
                if analytics.get("comments") is not None:
                    post["comment_count"] = analytics.get("comments")
                if analytics.get("impressions") is not None:
                    post["impression_count"] = analytics.get("impressions")

            details["items"] = posts
        except Exception as exc:
            print(f"  Post details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_experience_details(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "edit_urls": [],
            "companies": [],
        }
        try:
            details_url = profile_url.rstrip("/") + "/details/experience/"
            self.browser.open(details_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))
            self._click_text_controls("main", ("see more",))
            details["source_url"] = self.driver.current_url

            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            details["edit_urls"] = self._collect_edit_urls(main, "/details/experience/edit/forms/")
            cards = main.find_elements(By.XPATH, ".//li[not(ancestor::li)]")
            visible_companies: list[dict[str, Any]] = []
            company_durations: dict[str, str] = {}
            company_order: list[str] = []
            grouped_links: dict[str, list[str]] = {}
            standalone_roles: list[dict[str, Any]] = []
            seen_edit_urls: set[str] = set()

            def merge_companies(target: list[dict[str, Any]], source: list[dict[str, Any]]) -> None:
                for source_company in source:
                    source_name = source_company.get("company", "N/A")
                    target_company = next((company for company in target if company.get("company") == source_name), None)
                    if target_company is None:
                        target.append(source_company)
                        continue
                    if target_company.get("company_duration") == "N/A" and source_company.get("company_duration") != "N/A":
                        target_company["company_duration"] = source_company.get("company_duration", "N/A")
                    target_company.setdefault("roles", []).extend(source_company.get("roles", []))

            for card in cards:
                lines = self._dedupe_lines(self.browser.inner_text(card).splitlines())
                if not lines:
                    continue
                if self._normalize_heading(lines[0]).lower() == "experience":
                    continue
                merge_companies(visible_companies, self._parse_experience_lines(lines))

                edit_urls: list[str] = []
                try:
                    for anchor in card.find_elements(By.CSS_SELECTOR, "a[href]"):
                        href = (anchor.get_attribute("href") or "").strip()
                        if "/details/experience/edit/forms/" in href and href not in edit_urls:
                            edit_urls.append(href)
                except Exception:
                    pass
                if not edit_urls:
                    continue

                company_name = "N/A"
                company_duration = "N/A"
                if len(edit_urls) > 1 and len(lines) >= 2 and re.search(r"\d+\s+yr|\d+\s+mo", lines[1].lower()):
                    company_name = lines[0]
                    company_duration = lines[1]
                    company_durations[company_name] = company_duration
                    if company_name not in company_order:
                        company_order.append(company_name)
                    grouped_links.setdefault(company_name, [])
                    for edit_url in edit_urls:
                        if edit_url not in grouped_links[company_name]:
                            grouped_links[company_name].append(edit_url)
                    continue

                role = self._extract_experience_role_from_edit_form(edit_urls[0])
                if role["edit_url"] in seen_edit_urls:
                    continue
                seen_edit_urls.add(role["edit_url"])

                if role["description"] == "N/A":
                    body_lines = [
                        line for line in lines
                        if line not in {role["title"], role["company"], role["employment_type"], role["date_range"], role["location"]}
                        and not self._is_skills_line(line)
                        and not line.lower().startswith("skills:")
                        and not line.lower().endswith(".pdf")
                    ]
                    body_lines = [line for line in body_lines if not line.lower().startswith("show all ")]
                    if body_lines:
                        role["description_lines"] = body_lines
                        role["description"] = "\n".join(body_lines)

                standalone_roles.append(role)
                if role["company"] != "N/A" and role["company"] not in company_order:
                    company_order.append(role["company"])

            if visible_companies:
                details["companies"] = self._cleanup_experience_companies(visible_companies)
                return details

            companies_by_name: dict[str, dict[str, Any]] = {}

            for company_name in company_order:
                companies_by_name[company_name] = {
                    "company": company_name,
                    "company_duration": company_durations.get(company_name, "N/A"),
                    "roles": [],
                }

            for company_name, edit_urls in grouped_links.items():
                company_entry = companies_by_name.setdefault(
                    company_name,
                    {"company": company_name, "company_duration": company_durations.get(company_name, "N/A"), "roles": []},
                )
                for edit_url in edit_urls:
                    if edit_url in seen_edit_urls:
                        continue
                    role = self._extract_experience_role_from_edit_form(edit_url)
                    seen_edit_urls.add(edit_url)
                    if role["company"] == "N/A":
                        role["company"] = company_name
                    company_entry["roles"].append(role)

            for role in standalone_roles:
                company_name = role["company"] if role["company"] != "N/A" else "Independent"
                company_entry = companies_by_name.setdefault(
                    company_name,
                    {"company": company_name, "company_duration": company_durations.get(company_name, "N/A"), "roles": []},
                )
                company_entry["roles"].append(role)

            parsed_companies = [company for company in companies_by_name.values() if company["roles"]]
            if not parsed_companies:
                lines = self._dedupe_lines(self.browser.inner_text(main).splitlines())
                if lines and self._normalize_heading(lines[0]).lower() == "experience":
                    lines = lines[1:]
                parsed_companies = self._parse_experience_lines(lines)

            details["companies"] = self._cleanup_experience_companies(parsed_companies)
        except Exception as exc:
            print(f"  Experience details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_project_details(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "edit_urls": [],
            "projects": [],
        }
        try:
            details_url = profile_url.rstrip("/") + "/details/projects/"
            self.browser.open(details_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))
            details["source_url"] = self.driver.current_url

            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            details["edit_urls"] = self._collect_edit_urls(main, "/details/projects/edit/forms/")
            projects: list[dict[str, Any]] = []
            cards = main.find_elements(By.XPATH, ".//li[not(ancestor::li)]")
            for card in cards:
                lines = self._dedupe_lines(self.browser.inner_text(card).splitlines())
                if not lines:
                    continue
                if self._normalize_heading(lines[0]).lower() == "projects":
                    continue
                line = lines[0]
                next_line = lines[1] if len(lines) > 1 else ""
                if not line or self._is_date_line(line) or self._is_skills_line(line) or line == "Other contributors":
                    continue
                if not self._is_date_line(next_line):
                    continue

                project = {
                    "title": line,
                    "date_range": next_line,
                    "associated_with": "N/A",
                    "description": "N/A",
                    "description_lines": [],
                    "skills": [],
                    "has_other_contributors": False,
                }
                j = 2
                if j < len(lines) and lines[j].startswith("Associated with "):
                    project["associated_with"] = lines[j].replace("Associated with ", "", 1).strip() or "N/A"
                    j += 1

                description_lines: list[str] = []
                while j < len(lines):
                    probe = lines[j]
                    probe_next = lines[j + 1] if j + 1 < len(lines) else ""
                    if self._is_skills_line(probe):
                        project["skills"] = self._split_skills(probe)
                        j += 1
                        continue
                    if probe == "Other contributors":
                        project["has_other_contributors"] = True
                        j += 1
                        continue
                    if probe and not self._is_date_line(probe) and self._is_date_line(probe_next):
                        break
                    description_lines.append(probe)
                    j += 1

                if len(description_lines) > 1:
                    combined = " ".join(description_lines[:-1])
                    if description_lines[-1] == combined:
                        description_lines = description_lines[:-1]
                project["description_lines"] = description_lines
                project["description"] = "\n".join(description_lines) if description_lines else "N/A"
                projects.append(project)

            if not projects:
                lines = self._dedupe_lines(self.browser.inner_text(main).splitlines())
                if lines and self._normalize_heading(lines[0]).lower() == "projects":
                    lines = lines[1:]

                i = 0
                while i < len(lines):
                    line = lines[i]
                    next_line = lines[i + 1] if i + 1 < len(lines) else ""
                    if not line or self._is_date_line(line) or self._is_skills_line(line) or line == "Other contributors":
                        i += 1
                        continue
                    if not self._is_date_line(next_line):
                        i += 1
                        continue

                    project = {
                        "title": line,
                        "date_range": next_line,
                        "associated_with": "N/A",
                        "description": "N/A",
                        "description_lines": [],
                        "skills": [],
                        "has_other_contributors": False,
                    }
                    j = i + 2
                    if j < len(lines) and lines[j].startswith("Associated with "):
                        project["associated_with"] = lines[j].replace("Associated with ", "", 1).strip() or "N/A"
                        j += 1

                    description_lines = []
                    while j < len(lines):
                        probe = lines[j]
                        probe_next = lines[j + 1] if j + 1 < len(lines) else ""
                        if self._is_skills_line(probe):
                            project["skills"] = self._split_skills(probe)
                            j += 1
                            continue
                        if probe == "Other contributors":
                            project["has_other_contributors"] = True
                            j += 1
                            continue
                        if probe and not self._is_date_line(probe) and self._is_date_line(probe_next):
                            break
                        description_lines.append(probe)
                        j += 1

                    if len(description_lines) > 1:
                        combined = " ".join(description_lines[:-1])
                        if description_lines[-1] == combined:
                            description_lines = description_lines[:-1]
                    project["description_lines"] = description_lines
                    project["description"] = "\n".join(description_lines) if description_lines else "N/A"
                    projects.append(project)
                    i = j

            details["projects"] = self._cleanup_project_entries(projects)
        except Exception as exc:
            print(f"  Project details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_education_details(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "edit_urls": [],
            "schools": [],
        }
        try:
            details_url = profile_url.rstrip("/") + "/details/education/"
            self.browser.open(details_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))
            details["source_url"] = self.driver.current_url

            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            details["edit_urls"] = self._collect_edit_urls(main, "/details/education/edit/forms/")
            lines = self._dedupe_lines(self.browser.inner_text(main).splitlines())
            if lines and self._normalize_heading(lines[0]).lower() == "education":
                lines = lines[1:]

            schools: list[dict[str, Any]] = []
            i = 0
            while i < len(lines):
                line = lines[i]
                next_line = lines[i + 1] if i + 1 < len(lines) else ""
                if not line or self._is_date_line(line) or line.lower().startswith("grade:"):
                    i += 1
                    continue
                if not next_line or self._is_date_line(next_line) or next_line.lower().startswith("grade:"):
                    i += 1
                    continue

                school = {
                    "school": line,
                    "degree": next_line,
                    "date_range": "N/A",
                    "grade": "N/A",
                    "details": [],
                }
                j = i + 2
                if j < len(lines) and self._is_date_line(lines[j]):
                    school["date_range"] = lines[j]
                    j += 1
                detail_lines: list[str] = []
                while j < len(lines):
                    probe = lines[j]
                    probe_next = lines[j + 1] if j + 1 < len(lines) else ""
                    if probe.lower().startswith("grade:"):
                        school["grade"] = probe.replace("Grade:", "", 1).strip() or "N/A"
                        j += 1
                        continue
                    if probe and probe_next and not self._is_date_line(probe) and not probe.lower().startswith("grade:") and not self._is_date_line(probe_next) and not probe_next.lower().startswith("grade:"):
                        break
                    detail_lines.append(probe)
                    j += 1
                school["details"] = [line for line in detail_lines if line != school["date_range"]]
                schools.append(school)
                i = j

            details["schools"] = schools
        except Exception as exc:
            print(f"  Education details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_certification_details(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "edit_urls": [],
            "certifications": [],
        }
        try:
            details_url = profile_url.rstrip("/") + "/details/certifications/"
            self.browser.open(details_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))
            self._click_text_controls("main", ("see more",))
            details["source_url"] = self.driver.current_url

            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            details["edit_urls"] = self._collect_edit_urls(main, "/details/certifications/edit/forms/")
            items = main.find_elements(By.CSS_SELECTOR, "li")
            certifications: list[dict[str, Any]] = []
            seen_keys: set[tuple[str, str, str]] = set()

            for item in items:
                lines = self._dedupe_lines(self.browser.inner_text(item).splitlines())
                if not lines:
                    continue
                first_line = self._normalize_heading(lines[0]).lower()
                if first_line in {"licenses & certifications", "certifications"}:
                    continue
                if lines[0] == "Show credential" or self._is_skills_line(lines[0]) or re.search(r"\+\d+\s+skills?$", first_line):
                    continue

                name = lines[0]
                issuer = "N/A"
                issued = "N/A"
                expires = "N/A"
                credential_id = "N/A"
                detail_lines: list[str] = []

                i = 1
                if i < len(lines):
                    probe = lines[i]
                    lower = probe.lower()
                    if not lower.startswith("issued ") and not lower.startswith("credential id") and probe != "Show credential":
                        issuer = probe
                        i += 1

                while i < len(lines):
                    line = lines[i]
                    lower = line.lower()
                    if line == "Show credential":
                        i += 1
                        continue
                    if self._is_skills_line(line) or re.search(r"\+\d+\s+skills?$", lower):
                        i += 1
                        continue
                    if lower.startswith("issued "):
                        parts = [clean_text(part) for part in line.split("·") if clean_text(part)]
                        if parts:
                            issued = parts[0].replace("Issued ", "", 1).strip() or "N/A"
                        for part in parts[1:]:
                            if part.lower().startswith("expires "):
                                expires = part.replace("Expires ", "", 1).strip() or "N/A"
                            elif part.lower().startswith("expired "):
                                expires = part.replace("Expired ", "", 1).strip() or "N/A"
                        detail_lines.append(line)
                        i += 1
                        continue
                    if lower.startswith("credential id"):
                        credential_id = line.replace("Credential ID", "", 1).strip() or "N/A"
                        detail_lines.append(line)
                        i += 1
                        continue
                    detail_lines.append(line)
                    i += 1

                credential_url = "N/A"
                try:
                    for anchor in item.find_elements(By.CSS_SELECTOR, "a[href]"):
                        href = (anchor.get_attribute("href") or "").strip()
                        text = clean_text(anchor.text)
                        if not href:
                            continue
                        if text == "Show credential" or "linkedin.com" not in href.lower():
                            credential_url = href
                            break
                except Exception:
                    pass

                key = (name, issuer, credential_id)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                certifications.append({
                    "name": name,
                    "issuer": issuer,
                    "issued": issued,
                    "expires": expires,
                    "credential_id": credential_id,
                    "credential_url": credential_url,
                    "details": detail_lines,
                })

            details["certifications"] = certifications
        except Exception as exc:
            print(f"  Certification details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _extract_received_recommendations(self, profile_url: str) -> dict[str, Any]:
        details: dict[str, Any] = {
            "source_url": "N/A",
            "tab": "Received",
            "recommendations": [],
        }
        try:
            details_url = profile_url.rstrip("/") + "/details/recommendations/"
            self.browser.open(details_url)
            self.browser.wait_for_main()
            time.sleep(random.uniform(1.5, 2.5))

            try:
                for control in self.driver.find_elements(By.CSS_SELECTOR, "main button, main a"):
                    label = clean_text(control.text or control.get_attribute("aria-label"))
                    if label.lower() != "received":
                        continue
                    self.browser.execute_script("arguments[0].click();", control)
                    time.sleep(random.uniform(0.6, 1.0))
                    break
            except Exception:
                pass

            details["source_url"] = self.driver.current_url
            self._click_text_controls("main", ("see more",))
            panel = None
            try:
                for candidate in self.driver.find_elements(By.CSS_SELECTOR, "[role='tabpanel']"):
                    try:
                        if candidate.is_displayed():
                            panel = candidate
                            break
                    except Exception:
                        continue
            except Exception:
                panel = None
            if panel is None:
                panel = self.driver.find_element(By.CSS_SELECTOR, "main")

            try:
                items = panel.find_elements(By.XPATH, ".//li[not(ancestor::li)]")
            except Exception:
                items = panel.find_elements(By.CSS_SELECTOR, "li")
            recommendations: list[dict[str, Any]] = []
            seen_keys: set[tuple[str, str, str]] = set()

            for item in items:
                lines = self._dedupe_lines(self.browser.inner_text(item).splitlines())
                if not lines:
                    continue
                first_line = self._normalize_heading(lines[0]).lower()
                if first_line in {"recommendations", "received", "given", "pending"}:
                    continue

                name = lines[0]
                if re.fullmatch(r"show all \d+ received", first_line):
                    continue
                if name in {"Received", "Given", "Pending"}:
                    continue
                if name == "All LinkedIn members" or name.startswith("Show ") or name.startswith("Write "):
                    continue
                if name.lower().startswith("hi ") or name.lower().startswith("view message"):
                    continue

                headline = "N/A"
                relationship = "N/A"
                visibility = "N/A"
                body_lines: list[str] = []

                i = 1
                while i < len(lines):
                    line = lines[i]
                    lower = line.lower()
                    if lower in {"· 1st", "1st", "first degree connection"}:
                        i += 1
                        continue
                    if lower.startswith("show ") and " recommendation to " in lower:
                        i += 1
                        continue
                    if line == "All LinkedIn members":
                        visibility = line
                        i += 1
                        continue
                    if line in {"On", "Off"}:
                        i += 1
                        continue
                    if headline == "N/A" and not self._is_date_line(line):
                        headline = line
                        i += 1
                        continue
                    if relationship == "N/A" and (self._is_date_line(line) or re.search(r"\b(reported|worked|senior|managed|didn't manage)\b", lower)):
                        relationship = line
                        i += 1
                        continue
                    body_lines.append(line)
                    i += 1

                filtered_body: list[str] = []
                for line in body_lines:
                    lower = line.lower()
                    if lower in {"· 1st", "1st", "first degree connection"}:
                        continue
                    if line in {"All LinkedIn members", "On", "Off"}:
                        continue
                    if lower.startswith("show ") and " recommendation to " in lower:
                        continue
                    filtered_body.append(line)
                body_lines = filtered_body
                if headline == "N/A" or not body_lines:
                    continue
                if len(body_lines) > 1:
                    combined = " ".join(body_lines[:-1])
                    if body_lines[-1] == combined:
                        body_lines = body_lines[:-1]

                key = (name, headline, relationship)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                recommendations.append({
                    "name": name,
                    "headline": headline,
                    "relationship": relationship,
                    "visibility": visibility,
                    "text": "\n\n".join(body_lines) if body_lines else "N/A",
                    "paragraphs": body_lines,
                })

            details["recommendations"] = recommendations
        except Exception as exc:
            print(f"  Recommendation details could not be fully extracted: {short_error_message(exc)}")
        finally:
            try:
                self.browser.open(profile_url)
                self.browser.wait_for_main()
                time.sleep(random.uniform(0.8, 1.5))
            except Exception:
                pass
        return details

    def _clean_top_card(self, top_card: dict[str, Any]) -> dict[str, Any]:
        return {
            "source_url": top_card.get("source_url", "N/A"),
            "intro_edit_url": top_card.get("intro_source_url", "N/A"),
            "name": top_card.get("name", "N/A"),
            "headline": top_card.get("headline", "N/A"),
            "location": top_card.get("location", "N/A"),
            "connections": top_card.get("connections", "N/A"),
            "industry": top_card.get("industry", "N/A"),
            "education_hint": top_card.get("education_hint", "N/A"),
            "country_region": top_card.get("country_region", "N/A"),
            "city": top_card.get("city", "N/A"),
            "profile_image_url": top_card.get("profile_image_url", "N/A"),
        }

    def _clean_contact_info(self, contact_info: dict[str, Any]) -> dict[str, Any]:
        websites = contact_info.get("websites", [])
        return {
            "detail_url": contact_info.get("url", "N/A"),
            "profile_handle": contact_info.get("profile_handle", "N/A"),
            "phones": contact_info.get("phones", []),
            "emails": contact_info.get("emails", []),
            "birthday": contact_info.get("birthday", "N/A"),
            "websites": websites,
        }

    def _clean_open_to_work(self, open_to_work: dict[str, Any], profile_url: str) -> dict[str, Any]:
        clean_url = profile_url.split("?")[0].rstrip("/")
        edit_url = clean_url + "/opportunities/job-opportunities/edit/?jobOpportunitiesOrigin=PROFILE_TOP_CARD"
        return {
            "enabled": open_to_work.get("enabled", False),
            "detail_url": open_to_work.get("source_url", "N/A"),
            "edit_url": edit_url,
            "job_titles": open_to_work.get("job_titles", []),
            "location_types": open_to_work.get("location_types", []),
            "locations_on_site": open_to_work.get("locations_on_site", []),
            "locations_remote": open_to_work.get("locations_remote", []),
            "start_date": open_to_work.get("start_date", "N/A"),
            "employment_types": open_to_work.get("employment_types", []),
            "visibility": open_to_work.get("visibility", "N/A"),
        }

    def _clean_about(self, about_details: dict[str, Any]) -> dict[str, Any]:
        return {
            "detail_url": about_details.get("source_url", "N/A"),
            "summary": about_details.get("summary", "N/A"),
            "full_text": about_details.get("full_text", "N/A"),
            "paragraphs": about_details.get("paragraphs", []),
        }

    def _clean_education(self, education_details: dict[str, Any]) -> dict[str, Any]:
        schools = []
        for school in education_details.get("schools", []):
            schools.append({
                "school": school.get("school", "N/A"),
                "degree": school.get("degree", "N/A"),
                "date_range": school.get("date_range", "N/A"),
                "grade": school.get("grade", "N/A"),
            })
        return {
            "detail_url": education_details.get("source_url", "N/A"),
            "edit_urls": education_details.get("edit_urls", []),
            "schools": schools,
        }

    def _clean_certifications(self, certification_details: dict[str, Any]) -> dict[str, Any]:
        certifications = []
        for cert in certification_details.get("certifications", []):
            certifications.append({
                "name": cert.get("name", "N/A"),
                "issuer": cert.get("issuer", "N/A"),
                "issued": cert.get("issued", "N/A"),
                "expires": cert.get("expires", "N/A"),
                "credential_id": cert.get("credential_id", "N/A"),
                "credential_url": cert.get("credential_url", "N/A"),
            })
        return {
            "detail_url": certification_details.get("source_url", "N/A"),
            "edit_urls": certification_details.get("edit_urls", []),
            "items": certifications,
        }

    def _clean_experience(self, experience_details: dict[str, Any]) -> dict[str, Any]:
        companies: list[dict[str, Any]] = []
        for company in experience_details.get("companies", []):
            roles = []
            for role in company.get("roles", []):
                description_lines = [clean_text(line) for line in role.get("description_lines", []) if clean_text(line)]
                if len(description_lines) > 1:
                    combined = " ".join(description_lines[:-1])
                    if description_lines[-1] == combined:
                        description_lines = description_lines[:-1]
                    elif len(description_lines[-1]) > 200 and sum(1 for part in description_lines[:-1] if part in description_lines[-1]) >= 3:
                        description_lines = description_lines[:-1]
                roles.append({
                    "title": role.get("title", "N/A"),
                    "employment_type": role.get("employment_type", "N/A"),
                    "date_range": role.get("date_range", "N/A"),
                    "location": role.get("location", "N/A"),
                    "location_type": role.get("location_type", "N/A"),
                    "description": "\n".join(description_lines) if description_lines else role.get("description", "N/A"),
                    "description_lines": description_lines,
                    "edit_url": role.get("edit_url", "N/A"),
                })
            companies.append({
                "company": company.get("company", "N/A"),
                "company_duration": company.get("company_duration", "N/A"),
                "roles": roles,
            })
        return {
            "detail_url": experience_details.get("source_url", "N/A"),
            "edit_urls": experience_details.get("edit_urls", []),
            "items": companies,
        }

    def _clean_projects(self, project_details: dict[str, Any]) -> dict[str, Any]:
        projects = []
        for project in project_details.get("projects", []):
            projects.append({
                "title": project.get("title", "N/A"),
                "date_range": project.get("date_range", "N/A"),
                "associated_with": project.get("associated_with", "N/A"),
                "description": project.get("description", "N/A"),
                "description_lines": project.get("description_lines", []),
                "skills": project.get("skills", []),
                "has_other_contributors": project.get("has_other_contributors", False),
            })
        return {
            "detail_url": project_details.get("source_url", "N/A"),
            "edit_urls": project_details.get("edit_urls", []),
            "items": projects,
        }

    def _clean_courses(self, course_details: dict[str, Any]) -> dict[str, Any]:
        courses = []
        for course in course_details.get("courses", []):
            courses.append({
                "title": course.get("title", "N/A"),
                "associated_with": course.get("associated_with", "N/A"),
            })
        return {
            "detail_url": course_details.get("source_url", "N/A"),
            "edit_urls": course_details.get("edit_urls", []),
            "items": courses,
        }

    def _clean_languages(self, language_details: dict[str, Any]) -> dict[str, Any]:
        languages = []
        for language in language_details.get("languages", []):
            languages.append({
                "language": language.get("language", "N/A"),
                "proficiency": language.get("proficiency", "N/A"),
            })
        return {
            "detail_url": language_details.get("source_url", "N/A"),
            "edit_urls": language_details.get("edit_urls", []),
            "items": languages,
        }

    def _clean_recommendations(self, recommendation_details: dict[str, Any]) -> dict[str, Any]:
        cleaned_items = []
        for item in recommendation_details.get("recommendations", []):
            headline = item.get("headline", "N/A")
            relationship = item.get("relationship", "N/A")
            paragraphs = list(item.get("paragraphs", []))

            if len(paragraphs) > 1:
                combined = " ".join(paragraphs[:-1])
                if paragraphs[-1] == combined:
                    paragraphs = paragraphs[:-1]
                elif len(paragraphs[-1]) > 200 and sum(1 for part in paragraphs[:-1] if part in paragraphs[-1]) >= 3:
                    paragraphs = paragraphs[:-1]

            if paragraphs and re.search(r"\b(19|20)\d{2}\b", paragraphs[0]) and "." in headline:
                if not re.search(r"\b(19|20)\d{2}\b", relationship):
                    relationship = paragraphs[0]
                    paragraphs = paragraphs[1:]
                    headline = item.get("relationship", "N/A")

            cleaned_items.append({
                "name": item.get("name", "N/A"),
                "headline": headline,
                "relationship": relationship,
                "visibility": item.get("visibility", "N/A"),
                "text": "\n\n".join(paragraphs) if paragraphs else item.get("text", "N/A"),
                "paragraphs": paragraphs,
            })

        return {
            "detail_url": recommendation_details.get("source_url", "N/A"),
            "tab": "Received",
            "items": cleaned_items,
        }

    def _clean_posts(self, post_details: dict[str, Any]) -> dict[str, Any]:
        items = []
        for item in post_details.get("items", []):
            items.append({
                "post_url": item.get("post_url", "N/A"),
                "author": item.get("author", "N/A"),
                "posted_at": item.get("posted_at", "N/A"),
                "text": item.get("text", "N/A"),
                "reaction_count": item.get("reaction_count"),
                "comment_count": item.get("comment_count"),
                "media_urls": item.get("media_urls", []),
                "analytics": item.get("analytics", {}),
            })
        return {
            "detail_url": post_details.get("source_url", "N/A"),
            "items": items,
        }

    def _extract_sections(self) -> list[dict[str, Any]]:
        sections: list[dict[str, Any]] = []
        seen = Counter()

        try:
            main = self.driver.find_element(By.CSS_SELECTOR, "main")
            section_elements = main.find_elements(By.CSS_SELECTOR, "section")
        except Exception:
            section_elements = []

        for section in section_elements:
            heading = self._section_heading(section)
            raw_text = self.browser.inner_text(section)
            lines = self._dedupe_lines(raw_text.splitlines())
            if not heading and not lines:
                continue

            title = heading or self._normalize_heading(lines[0] if lines else "section")
            normalized = re.sub(r"\s+", " ", title).strip()
            seen[normalized] += 1
            section_id = normalized.lower().replace("&", "and")
            section_id = re.sub(r"[^a-z0-9]+", "_", section_id).strip("_") or "section"
            if seen[normalized] > 1:
                section_id = f"{section_id}_{seen[normalized]}"

            items = []
            try:
                list_items = section.find_elements(By.CSS_SELECTOR, "li")
            except Exception:
                list_items = []

            for item in list_items:
                item_text = self.browser.inner_text(item)
                item_lines = self._dedupe_lines(item_text.splitlines())
                if not item_lines:
                    continue
                item_links = []
                try:
                    for anchor in item.find_elements(By.CSS_SELECTOR, "a[href]"):
                        href = (anchor.get_attribute("href") or "").strip()
                        text = clean_text(anchor.text)
                        if href:
                            item_links.append({"text": text or href, "href": href})
                except Exception:
                    pass
                items.append({
                    "title": item_lines[0],
                    "lines": item_lines,
                    "links": item_links,
                    "raw_text": item_text,
                })

            links = []
            try:
                for anchor in section.find_elements(By.CSS_SELECTOR, "a[href]"):
                    href = (anchor.get_attribute("href") or "").strip()
                    text = clean_text(anchor.text)
                    if href:
                        links.append({"text": text or href, "href": href})
            except Exception:
                pass

            sections.append({
                "id": section_id,
                "title": title,
                "lines": lines,
                "items": items,
                "links": links,
                "raw_text": raw_text,
            })

        return sections

    def _build_section_index(self, sections: list[dict[str, Any]]) -> dict[str, Any]:
        index: dict[str, Any] = {}
        for section in sections:
            normalized_title = section["title"].strip().lower()
            key = PROFILE_SECTION_ALIASES.get(normalized_title)
            if not key:
                continue

            payload: Any
            if key == "about":
                payload_lines = [line for line in section["lines"] if self._normalize_heading(line).lower() != normalized_title]
                payload = "\n".join(payload_lines).strip() or "N/A"
            elif section["items"]:
                payload = section["items"]
            else:
                payload = section["lines"]
            index[key] = payload
        return index

    def run(self) -> tuple[dict[str, Any], str]:
        self.browser.open(self.settings.profile_url)
        ensure_logged_in(self.browser)
        self.browser.wait_for_main()
        time.sleep(random.uniform(1.5, 2.5))

        try:
            resolved_profile_url = self._ensure_profile_page()
            self._expand_profile_content()
            profile_url = resolved_profile_url
            top_card = self._extract_top_card(profile_url)
            about_details = self._extract_about_details(profile_url)
            open_to_work = self._extract_open_to_work_details(profile_url)
            experience_details = self._extract_experience_details(profile_url)
            project_details = self._extract_project_details(profile_url)
            education_details = self._extract_education_details(profile_url)
            certification_details = self._extract_certification_details(profile_url)
            recommendation_details = self._extract_received_recommendations(profile_url)
            course_details = self._extract_course_details(profile_url)
            language_details = self._extract_language_details(profile_url)
            post_details = self._extract_post_details(profile_url)
            contact_info = self._extract_contact_info(profile_url)

            payload = {
                "metadata": {
                    "export_type": "linkedin_profile",
                    "source_url": self.settings.profile_url,
                    "resolved_profile_url": profile_url,
                    "initial_resolved_url": resolved_profile_url,
                    "scraped_at_local": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "headless": self.settings.headless,
                },
                "profile": {
                    "top_card": self._clean_top_card(top_card),
                    "contact_info": self._clean_contact_info(contact_info),
                    "open_to_work": self._clean_open_to_work(open_to_work, profile_url),
                    "about": self._clean_about(about_details),
                    "experience": self._clean_experience(experience_details),
                    "education": self._clean_education(education_details),
                    "certifications": self._clean_certifications(certification_details),
                    "projects": self._clean_projects(project_details),
                    "courses": self._clean_courses(course_details),
                    "languages": self._clean_languages(language_details),
                    "recommendations_received": self._clean_recommendations(recommendation_details),
                    "posts": self._clean_posts(post_details),
                },
            }
            written_file = save_output_json(payload, self.settings.profile_output_file)
            print(f"\nDone! Saved LinkedIn profile export to {written_file}.")
            return payload, written_file
        except WebDriverException as exc:
            raise RuntimeError(f"Profile export failed: {short_error_message(exc)}") from exc
