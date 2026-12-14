# Ultrabook Monitor (Subito.it & Vinted.it)

Monitor automatico in Python per individuare nuovi annunci di ultrabook 14" e portatili business usati su **Subito.it** e **Vinted.it**, con filtri su prezzo, RAM e parole chiave e invio di notifiche su **Telegram**.

## Funzionalità principali
- **Fonti monitorate**:
  - **Subito.it**: API JSON pubblica (`hades.subito.it/v1/search/items`), categoria Informatica / NoteBook & Tablet.
  - **Vinted.it**: sessione `curl_cffi` (`impersonate="chrome"`) con bootstrap dei cookie dalla homepage e interrogazione dell'API catalogo.
  - **Isolamento errori**: pausa casuale di 2–4s tra le query e gestione separata degli errori HTTP `403`/`429` per piattaforma.
- **Query e filtri**:
  - 13 modelli monitorati: `Zenbook 14`, `Vivobook S 14`, `Vivobook S14`, `IdeaPad Pro 5`, `Yoga Pro 7`, `Yoga Slim 7`, `Swift Go 14`, `OmniBook Ultra`, `Pavilion Plus 14`, `Prestige 14`, `EliteBook 845`, `ThinkPad P14s`, `ThinkPad T14 AMD`.
  - Prezzo tra **500€ e 1050€**.
  - RAM **32GB** (`32GB`, `32 GB`, `32go`) richiesta su tutti i modelli, con eccezione **16GB <= 700€** per i modelli con RAM espandibile (`EliteBook 845`, `ThinkPad P14s`, `ThinkPad T14 AMD`).
  - Esclusione automatica di annunci guasti, accessori, CPU datate/ARM o pannelli `45% NTSC` e modelli `8GB`.
- **Notifiche e deduplicazione**:
  - Salvataggio degli ID già notificati in `seen.json`.
  - Messaggi Telegram con piattaforma, titolo, prezzo, località, link diretto e avviso visibile per tastiere `AZERTY`, `francese`, `portoghese` o `US`.

## Setup locale

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Compila `.env` con `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`, poi testa senza inviare messaggi:

```bash
python monitor.py --dry-run
```

Per eseguire l'invio reale su Telegram:

```bash
python monitor.py
```

## Automazione Cloud (GitHub Actions)

Il workflow [`.github/workflows/monitor.yml`](.github/workflows/monitor.yml) gira automaticamente ogni 20 minuti (`*/20 * * * *`) e aggiorna `seen.json` tramite commit+push quando vengono inviati nuovi annunci.

Per attivarlo sul repository GitHub:
1. Vai su **Settings → Secrets and variables → Actions**.
2. Aggiungi i due **Repository secrets**:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. (Opzionale) Avvia una prima esecuzione manuale da **Actions → Ultrabook Monitor → Run workflow**.
