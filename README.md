# Ultrabook Monitor

Serverless Python monitor that tracks used and refurbished 14" ultrabooks and business laptops on **Subito.it**, **Vinted.it**, and **BackMarket.it**, filters listings against modern hardware and price rules, and sends real-time alerts to **Telegram**.

## Motivation

Hunting for a used or refurbished laptop with specific specs (14", 32GB RAM or socketed RAM, modern CPU, no low-gamut panels) usually means manually refreshing multiple marketplaces several times a day and sifting through irrelevant or outdated listings.  
I built this tool to automate the entire search at **zero cost** using GitHub Actions—no VPS, cron server, or external database required.

## Key Engineering Choices

- **No heavy headless browsers**:
  - **Subito.it** is queried directly through its public JSON search API (`hades.subito.it/v1/search/items`, *Computers / IT* category).
  - **Vinted.it** uses `curl_cffi` with Chrome TLS impersonation (`impersonate="chrome"`), bootstrapping session cookies from the homepage before querying the catalog API.
  - **BackMarket.it** uses `curl_cffi` to parse server-rendered refurbished product cards directly, extracting model specs and keyboard layouts from both card titles and canonical URL slugs.
- **Rate-limit resilience & fault isolation**:
  - Randomized pauses between queries to avoid burst traffic.
  - Because Vinted's catalog search omits full descriptions, detail pages are fetched using a prioritized round-robin queue (titles mentioning the target RAM go first) with a per-run cap. Inspected-and-rejected Vinted IDs are also recorded so they are never fetched again on subsequent runs.
  - Platform scrapers are fully isolated: an `HTTP 403` or `429` on one source never interrupts the others.
- **Modern-hardware & false-positive-safe filtering**:
  - Monitors 22 14" ultrabook and business models (`Zenbook 14`, `Zenbook S 14`, `Vivobook S 14`/`S14`, `IdeaPad Pro 5`, `Yoga Pro 7`, `Yoga Slim 7`, `Swift Go 14`, `OmniBook Ultra`, `Pavilion Plus 14`, `Prestige 14`, `MateBook 14`, `XPS 14`, `Latitude 7440`/`7450`, `EliteBook 845`/`840`, `ZBook Firefly 14`, `ThinkPad P14s`, `ThinkPad T14 AMD`, `ThinkPad T14s`, `ThinkPad X1 Carbon`) within **€500 – €1,050**.
  - RAM rule: requires `32GB`, with an exception for `16GB <= €700` on business models with socketed/upgradable RAM (`EliteBook 845`, `EliteBook 840`, `ZBook Firefly 14`, `ThinkPad P14s`, `ThinkPad T14 AMD`).
  - Rejects legacy hardware via regex and keyword rules: Intel <= 12th gen, AMD Ryzen 2000–5000 series, entry-level U-series CPUs (`125U`/`155U`/`225U`/`255U`/`265U`), older ThinkPad Gen 1–2 and EliteBook/ZBook G5–G8 chassis, broken units, accessories, and `8GB` configs (without rejecting `128GB` SSDs or `recovery`).
  - Highlights non-Italian keyboard layouts (`AZERTY`, `French`, `Portuguese`, `QWERTZ`, `German`, `Spanish`, `US`, `UK`) in Telegram alerts while avoiding false positives on words like `ASUS`, `USB`, or `usato`.
- **Two-layer deduplication without a database**:
  - Stores both platform listing IDs and normalized `platform + title + price` fingerprints in `seen.json` (committed automatically by GitHub Actions), preventing duplicate alerts when sellers delete and repost the same listing at the same price while still alerting on price drops.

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
