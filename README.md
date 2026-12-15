# Ultrabook Monitor

Serverless Python monitor that tracks used 14" ultrabooks and business laptops on **Subito.it** and **Vinted.it**, filters listings against hardware and price rules, and sends real-time alerts to **Telegram**.

## Motivation

Hunting for a used laptop with specific specs (14", 32GB RAM or socketed RAM, no outdated CPUs or entry-level panels) usually means manually refreshing multiple marketplaces several times a day and sifting through irrelevant listings.  
I built this tool to automate the entire search at **zero cost** using GitHub Actions—no VPS, cron server, or external database required.

## Key Engineering Choices

- **No heavy headless browsers**:
  - **Subito.it** is queried directly through its public JSON search API (`hades.subito.it/v1/search/items`, *Computers → Notebooks & Tablets* category).
  - **Vinted.it** uses `curl_cffi` with Chrome TLS impersonation (`impersonate="chrome"`), bootstrapping session cookies from the homepage before querying the catalog API.
- **Rate-limit resilience & fault isolation**:
  - Randomized pauses between queries to avoid burst traffic.
  - Because Vinted's catalog search omits full descriptions, detail pages are fetched using a prioritized round-robin queue (titles mentioning the target RAM go first) with a per-run cap. Inspected-and-rejected Vinted IDs are also recorded so they are never fetched again on subsequent runs.
  - Platform scrapers are isolated: an `HTTP 403` or `429` on one source never interrupts the other.
- **False-positive-safe filtering**:
  - Monitors 13 models (`Zenbook 14`, `Vivobook S 14`/`S14`, `IdeaPad Pro 5`, `Yoga Pro 7`, `Yoga Slim 7`, `Swift Go 14`, `OmniBook Ultra`, `Pavilion Plus 14`, `Prestige 14`, `EliteBook 845`, `ThinkPad P14s`, `ThinkPad T14 AMD`) within **€500 – €1,050**.
  - RAM rule: requires `32GB` (`32GB`, `32 GB`, `32go`), with an exception for `16GB <= €700` on business models with upgradable RAM (`EliteBook 845`, `ThinkPad P14s`, `ThinkPad T14 AMD`).
  - Case-insensitive exclusion of broken units, accessories, unwanted CPUs, and low-gamut panels using boundary-aware regexes (e.g., excludes `8GB` without rejecting `128GB` SSDs; excludes `cover` without matching `recovery`).
  - Highlights non-Italian keyboard layouts (`AZERTY`, `French`, `Portuguese`, `US`) in Telegram alerts while avoiding false positives on words like `ASUS`, `USB`, or `usato`.
- **Lightweight Git-backed state**:
  - Processed listing IDs are stored in `seen.json` and automatically committed back to the repository by GitHub Actions to prevent duplicate alerts.

## Project Structure

```text
.
├── .github/workflows/monitor.yml  # Runs every 20 min + auto-commits seen.json
├── monitor.py                     # API clients, filtering, deduplication, Telegram alerts
├── requirements.txt               # Python dependencies
├── .env.example                   # Environment variable template
└── seen.json                      # Deduplication state of notified/inspected listings
```

## Local Setup

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Fill in `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` inside `.env`.

Run a dry-run test (no Telegram messages sent, `seen.json` untouched):

```bash
python monitor.py --dry-run
```

Run live:

```bash
python monitor.py
```

## Deployment on GitHub Actions

The workflow [`.github/workflows/monitor.yml`](.github/workflows/monitor.yml) runs every 20 minutes on off-peak minutes (`7,27,47 * * * *`) and also supports manual runs via `workflow_dispatch`.

1. Go to **Settings → Secrets and variables → Actions**.
2. Add two **Repository secrets**:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. *(Optional)* Trigger an immediate test run from **Actions → Ultrabook Monitor → Run workflow**.
