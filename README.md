# LinkedIn Jobs Scraper

A Python + Selenium project that collects LinkedIn jobs, extracts structured details, saves results to Excel, and optionally launches a Streamlit dashboard.

## What It Does

- Scrapes LinkedIn jobs from a source URL (saved jobs by default).
- Paginates through result pages and captures unique job links.
- Opens each job and extracts structured fields:
  - company, location, work type, employment type, seniority
  - posted date, applicants, industry, company size
  - job description
  - company people signals (`Where_Live`, `Where_Studied`, `Connections_Here`)
- Supports resume/checkpoint mode for interrupted runs.
- Supports append/overwrite output with optional deduplication.
- Can auto-open a local Streamlit dashboard after scraping.

## Project Structure

```text
LinkedIn_Scraper/
  app/
    dashboard.py                     # Streamlit dashboard
  data/
    checkpoints/                     # JSON checkpoint files
    output/                          # Excel outputs
    profile/                         # Selenium Chrome profile (session)
  scripts/
    scrape_jobs.py                   # Script entrypoint wrapper
  src/linkedin_scraper/
    browser.py                       # Selenium lifecycle + browser helpers
    cli.py                           # Main CLI entrypoint
    constants.py                     # Defaults and parser constants
    dashboard_launcher.py            # Optional dashboard launch helper
    models.py                        # Runtime settings dataclass
    parsers.py                       # Text parsing for job/company/people sections
    scraper.py                       # LinkedInJobsScraper workflow
    settings.py                      # CLI args + interactive prompts
    storage.py                       # Checkpoint/output merge/save helpers
    text_utils.py                    # Shared text helpers
  .env.example
  requirements.txt
  run.ps1                            # Windows runner (auto-creates .venv)
  scrape_jobs.py                     # Root compatibility entrypoint
```

## Requirements

- Python 3.9+
- Google Chrome (installed locally)
- Windows/macOS/Linux supported

## Installation

### Windows (recommended)

```powershell
cd C:\Projects\LinkedIn_Scraper
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### macOS/Linux

```bash
cd /path/to/LinkedIn_Scraper
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## First Run

```bash
python scrape_jobs.py
```

You will be prompted for settings if arguments are missing.

Default prompt values:

- Source URL: `https://www.linkedin.com/my-items/saved-jobs/`
- Output file: `data/output/linkedin_saved_jobs.xlsx`
- Checkpoint file: `data/checkpoints/scrape_progress.json`
- Dashboard file: `app/dashboard.py`

## Optional Environment Variables

Create `.env` from `.env.example` if you want auto-login attempts:

```env
LINKEDIN_EMAIL=your_email@example.com
LINKEDIN_PASSWORD=your_password_here
```

Notes:

- Auto-login is best-effort only; LinkedIn may still require CAPTCHA/2FA.
- `.env` is ignored by git.

## Running

### Interactive mode (recommended)

```bash
python scrape_jobs.py
```

### Non-interactive mode (CLI only)

```bash
python scrape_jobs.py --no-prompt --source "https://www.linkedin.com/my-items/saved-jobs/" --output data/output/jobs.xlsx --mode overwrite
```

### Common examples

```bash
python scrape_jobs.py --limit 20
python scrape_jobs.py --max-pages 3
python scrape_jobs.py --mode append --dedupe
python scrape_jobs.py --resume --checkpoint-file data/checkpoints/scrape_progress.json
python scrape_jobs.py --headless
python scrape_jobs.py --open-dashboard
python scrape_jobs.py --no-open-dashboard
python scrape_jobs.py --verbose
```

### Windows convenience runner

```powershell
.\run.ps1
.\run.ps1 --limit 20 --mode append --dedupe
```

`run.ps1` auto-creates `.venv` and installs dependencies if needed.

## CLI Options

Run:

```bash
python scrape_jobs.py --help
```

Main options:

- `--source`: start URL (default: saved jobs page)
- `--limit`: max number of unique jobs to process
- `--max-pages`: max listing pages to scrape
- `--output`: output Excel path
- `--mode`: `overwrite` or `append`
- `--dedupe` / `--no-dedupe`
- `--resume` / `--no-resume`
- `--checkpoint-file`: checkpoint JSON path
- `--profile-dir`: Chrome user data directory
- `--headless` / `--no-headless`
- `--open-dashboard` / `--no-open-dashboard`
- `--dashboard-file`: dashboard script path
- `--dashboard-port`: dashboard port (default: `8501`)
- `--no-prompt`: disable interactive settings prompts
- `--verbose`: debug logs

## Output Columns

The generated Excel file includes:

- `Title`
- `Company`
- `Location`
- `Work_Type`
- `Employment_Type`
- `Seniority_Level`
- `Industry`
- `Company_Size`
- `Applicants`
- `Posted_Date`
- `Connections_Here`
- `Where_Live`
- `Where_Studied`
- `Job_Description`
- `Link`

## Dashboard

Run directly with Streamlit:

```bash
streamlit run app/dashboard.py
```

Or with project venv on Windows:

```powershell
.\.venv\Scripts\streamlit.exe run app\dashboard.py
```

You can also run:

```bash
python app/dashboard.py
```

`app/dashboard.py` auto-relaunches itself with Streamlit.

The dashboard auto-loads `data/output/linkedin_saved_jobs.xlsx` if present, or you can upload another `.xlsx` file.

## Troubleshooting

- `ImportError: attempted relative import with no known parent package`
  - Run `python scrape_jobs.py` (root wrapper), not `python src/linkedin_scraper/scraper.py`.
- Streamlit `missing ScriptRunContext` warnings
  - Start with `streamlit run app/dashboard.py`, or use `python app/dashboard.py` and let it relaunch.
- `no such window: target window already closed`
  - Browser session was closed manually or crashed; rerun with `--resume`.
- Output file save fails (file locked)
  - Close the open Excel file and rerun. The app also writes a timestamped fallback when needed.

## Security and Privacy

- Do not commit `.env`, Chrome profile data, or personal output files.
- Keep credentials local only.
- The Chrome profile under `data/profile/` contains sensitive session data.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening issues or pull requests.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

## Disclaimer

This project is for personal/educational use. You are responsible for complying with LinkedIn Terms of Service and applicable laws in your region.
