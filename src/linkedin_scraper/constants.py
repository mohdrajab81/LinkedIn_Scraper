from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = DATA_DIR / "output"
CHECKPOINT_DIR = DATA_DIR / "checkpoints"
PROFILE_DIR = DATA_DIR / "profile"

CHROME_PROFILE_DIR = str(PROFILE_DIR / "selenium_chrome_profile")
DEFAULT_SOURCE_URL = "https://www.linkedin.com/my-items/saved-jobs/"
DEFAULT_OUTPUT_FILE = "data/output/linkedin_saved_jobs.xlsx"
DEFAULT_CHECKPOINT_FILE = "data/checkpoints/scrape_progress.json"
DEFAULT_WRITE_MODE = "overwrite"
DEFAULT_DASHBOARD_FILE = "app/dashboard.py"
DEFAULT_DASHBOARD_PORT = 8501
DEFAULT_PROFILE_URL = "https://www.linkedin.com/in/me/"
DEFAULT_PROFILE_OUTPUT_FILE = "data/output/linkedin_profile.json"

EMPLOYMENT_TYPES = frozenset(
    {
        "full-time",
        "part-time",
        "contract",
        "temporary",
        "internship",
        "volunteer",
        "other",
    }
)

SENIORITY_LEVELS = frozenset(
    {
        "internship",
        "entry level",
        "associate",
        "mid-senior level",
        "director",
        "executive",
        "not applicable",
    }
)

WORK_TYPES = frozenset({"on-site", "remote", "hybrid"})

TITLE_SENIORITY = [
    (["chief ", "c-level", " cto", " ceo", " coo", " ciso", " cpo"], "Executive"),
    (["vp ", "vice president"], "Executive"),
    (["director"], "Director"),
    (["principal", "staff ", "distinguished"], "Mid-Senior level"),
    (["senior ", "sr.", " sr "], "Senior level"),
    (["lead ", " lead"], "Mid-Senior level"),
    (["manager", "head of"], "Mid-Senior level"),
    (["associate ", "junior ", "jr.", " jr "], "Entry level"),
    (["intern"], "Internship"),
]

TIME_KW = ["ago", "just now", "today", "yesterday", "hour", "day", "week", "month", "reposted"]
APPLY_KW = ["applicant", "clicked apply", "people clicked", "applied"]

NOISE_AFTER_PRIMARY = {
    "promoted by hirer",
    "responses managed off linkedin",
    "apply",
    "saved",
    "easy apply",
}

ABOUT_JOB_MARKERS = {"about the job", "about this job", "about the role"}
DESC_END_MARKERS = {
    "set alert for similar jobs",
    "see how you compare",
    "about the company",
    "show premium insights",
    "exclusive job seeker insights",
    "hiring & headcount",
    "the latest hiring trend",
}

NEXT_BTN_SELECTORS = [
    "button[data-testid='pagination-controls-next-button-visible']",
    "button[aria-label='Next']",
    "button[aria-label='Next page']",
    "a[aria-label='Next']",
    ".artdeco-pagination__button--next",
    "button.artdeco-pagination__button--next",
]
