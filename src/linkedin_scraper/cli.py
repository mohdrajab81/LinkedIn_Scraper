from __future__ import annotations

from .browser import BrowserSession
from .dashboard_launcher import start_dashboard_and_open_browser
from .logging_utils import setup_logging
from .profile_scraper import LinkedInProfileScraper
from .scraper import LinkedInJobsScraper
from .settings import parse_args, resolve_runtime_settings, validate_args


def main() -> None:
    args = parse_args()
    validate_args(args)
    settings = resolve_runtime_settings(args)

    setup_logging(settings.verbose)
    browser = BrowserSession(profile_dir=settings.profile_dir, headless=settings.headless)
    browser.start()
    try:
        if settings.scrape_target == "profile":
            scraper = LinkedInProfileScraper(browser, settings)
            _, _ = scraper.run()
        else:
            scraper = LinkedInJobsScraper(browser, settings)
            _, _ = scraper.run()
        if settings.scrape_target == "jobs" and settings.open_dashboard:
            start_dashboard_and_open_browser(settings.dashboard_file, settings.dashboard_port)
    finally:
        browser.stop()


if __name__ == "__main__":
    main()
