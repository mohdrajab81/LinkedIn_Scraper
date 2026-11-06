# LinkedIn Scraper

Python + Selenium tooling for two workflows:

1. Scrape LinkedIn saved jobs into Excel.
2. Export your own LinkedIn profile into structured JSON, including selected profile sections, posts, and post analytics.

The scraper uses a persistent Chrome user profile so the same logged-in LinkedIn session can be reused across runs.

## Scope

### Jobs export

The jobs scraper can:

- start from saved jobs or another LinkedIn jobs URL
- paginate listing pages
- collect unique job links, with the title, company and location shown on each saved-job card
- open each job and extract structured fields (the card's company and location are the fallback when the job page has none)
- expand only the job description's "show more" text, without following company-post previews on the page
- write results to Excel
- resume from checkpoints
- optionally launch the Streamlit dashboard

### Profile export

The profile scraper can export:

- top card
- contact info
- open to work
- about
- experience
- education
- licenses and certifications
- projects
- courses
- languages
- received recommendations
- posts from `recent-activity/all`
- per-post analytics from LinkedIn post analytics pages

Ignored sections are intentionally not exported when they are not useful for the final JSON, such as:

- analytics
- featured
- activity
- general skills

## Requirements

- Python 3.9+
- Google Chrome installed locally
- a valid LinkedIn session in the Chrome profile used by the scraper

## Installation

### Windows

```powershell
cd C:\Projects\LinkedIn_Scraper
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### macOS / Linux

```bash
cd /path/to/LinkedIn_Scraper
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Project layout

```text
LinkedIn_Scraper/
  .github/                 issue and pull request templates
  app/
    dashboard.py
  data/                    local only, ignored by Git
    checkpoints/
    output/
    profile/
  scripts/
    scrape_jobs.py         entry point that run.ps1 calls
  src/linkedin_scraper/
    auth.py
    browser.py
    cli.py
    constants.py
    dashboard_launcher.py
    logging_utils.py
    models.py
    parsers.py
    profile_scraper.py
    scraper.py
    settings.py
    storage.py
    text_utils.py
  run.ps1
  scrape_jobs.py           root entry point (same CLI)
  scrape_profile.py
  requirements.txt
  CONTRIBUTING.md
  LICENSE
```

## Authentication and session reuse

The scraper uses the Chrome user data directory configured in `data/profile/selenium_chrome_profile`.

That means:

- if you already logged into LinkedIn in the scraper Chrome profile, later runs reuse that session
- if LinkedIn asks for login, 2FA, or CAPTCHA, complete it in the opened browser window
- you can optionally set `LINKEDIN_EMAIL` and `LINKEDIN_PASSWORD` for auto-login attempts

The scraper does not bypass LinkedIn security checks. It depends on your valid session.

## Running the jobs scraper

### Standard runner

```powershell
.\run.ps1 --target jobs --no-headless
```

### Common examples

```powershell
.\run.ps1 --target jobs --no-headless --mode overwrite --dedupe --no-resume
```

```powershell
.\run.ps1 --target jobs --limit 25 --max-pages 3 --open-dashboard
```

### Output

Default jobs output:

```text
data/output/linkedin_saved_jobs.xlsx
```

## Running the profile scraper

### Standard runner

```powershell
.\run.ps1 --target profile --no-headless
```

### Direct wrapper

```powershell
.\.venv\Scripts\python.exe scrape_profile.py --no-headless --profile-output data/output/linkedin_profile.json
```

### Common examples

```powershell
.\run.ps1 --target profile --no-headless --profile-url https://www.linkedin.com/in/me/ --profile-output data/output/linkedin_profile.json
```

```powershell
.\run.ps1 --target profile --no-headless --no-prompt --verbose
```

### Output

Default profile output:

```text
data/output/linkedin_profile.json
```

## Profile JSON shape

The exported JSON is intentionally cleaned so the final payload keeps parsed data instead of duplicated raw dumps.

Current top-level profile shape:

```json
{
  "metadata": {
    "export_type": "linkedin_profile",
    "source_url": "...",
    "resolved_profile_url": "...",
    "scraped_at_local": "...",
    "headless": false
  },
  "profile": {
    "top_card": {},
    "contact_info": {},
    "open_to_work": {},
    "about": {},
    "experience": {},
    "education": {},
    "certifications": {},
    "projects": {},
    "courses": {},
    "languages": {},
    "recommendations_received": {},
    "posts": {}
  }
}
```

## Posts and post analytics

Posts are extracted from:

```text
https://www.linkedin.com/in/<profile>/recent-activity/all/
```

For each post, the scraper captures:

- post URL
- author
- relative post time
- full expanded post text
- reactions count
- comments count
- direct media URLs when LinkedIn exposes them in the DOM
- analytics URL

Per-post analytics are read from:

```text
https://www.linkedin.com/analytics/post-summary/urn:li:activity:<id>/
```

When available, analytics currently include:

- impressions
- members reached
- profile viewers from this post
- followers gained from this post
- social engagements
- reactions
- comments
- reposts
- saves
- sends on LinkedIn

## Command-line options

Main options supported by `run.ps1` / `linkedin_scraper.cli`:

- `--target jobs|profile`
- `--source`
- `--limit`
- `--output`
- `--mode overwrite|append`
- `--dedupe` / `--no-dedupe`
- `--resume` / `--no-resume`
- `--checkpoint-file`
- `--profile-dir`
- `--headless` / `--no-headless`
- `--max-pages`
- `--open-dashboard` / `--no-open-dashboard`
- `--dashboard-file`
- `--dashboard-port`
- `--profile-url`
- `--profile-output`
- `--no-prompt`
- `--verbose`

## Notes

- The scraper is DOM-dependent. LinkedIn UI changes can require selector updates.
- Some values are only available from specific detail or analytics pages, so the scraper intentionally navigates through those pages for cleaner structured output.
- Generated outputs and runtime logs are ignored by Git through `.gitignore`.

## Troubleshooting

- **A job row is all `N/A` although the job is live.** Some job pages show company-post previews whose "… more" control opens the post instead of expanding text. The scraper skips those controls. If a click still leaves the job page, it goes back, opens the job once more and logs `Job <link> ended on <url>; opening it again.` If the second try also lands elsewhere, it logs `...; parsing it anyway.` and that row is likely `N/A`. That usually means LinkedIn changed the job page layout and the selectors in `scraper.py` and `browser.py` need an update.
- **Saved jobs are missing a title, company or location.** The saved-jobs list is read from LinkedIn's jobs tracker cards. If LinkedIn changes that markup, update the card selectors in `scraper.py` and the pagination selectors in `constants.py`.

## Dashboard

If you want the Streamlit dashboard after jobs scraping:

```powershell
.\run.ps1 --target jobs --open-dashboard
```

Default dashboard:

```text
app/dashboard.py
```

Default port:

```text
8501
```
