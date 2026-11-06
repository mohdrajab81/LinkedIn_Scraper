# Contributing

Thanks for contributing.

## Scope

This repository is a personal-use LinkedIn saved-jobs scraper, own-profile exporter, and dashboard. Contributions are welcome for reliability, maintainability, documentation quality, and safe defaults.

## Before You Start

- Open an issue first for non-trivial changes.
- Keep changes focused and small.
- Preserve existing behavior unless the issue explicitly requests a behavior change.

## Local Setup

```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
```

## Development Rules

- Use Python 3.9+ compatible syntax.
- Keep code modular under `src/linkedin_scraper/`.
- Avoid hardcoded absolute paths.
- Do not commit personal data, browser profiles, or output datasets.
- Do not add features that require bypassing platform security challenges.

## Run and Verify

```bash
python scrape_jobs.py --help
streamlit run app/dashboard.py
python -m compileall -q src app scripts scrape_jobs.py
```

## Pull Request Guidelines

- Include a clear problem statement and solution summary.
- Reference related issues (for example: `Closes #12`).
- Include screenshots for dashboard/UI changes.
- Include manual validation steps and expected output.
- Keep PRs reviewable; split large work into smaller PRs.

## Commit Message Style

Prefer concise, imperative messages:

- `Add append-mode dedupe fallback`
- `Fix dashboard auto-relaunch flow`
- `Update README quickstart and troubleshooting`

## Security

If you discover a sensitive issue, avoid posting secrets/logs publicly in issues. Open a minimal issue and request private contact.
