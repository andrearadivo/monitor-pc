# Ultrabook Monitor

Script Python serverless per monitorare nuovi annunci di ultrabook 14" e portatili business usati su **Subito.it** e **Vinted.it**, filtrare i risultati in base a criteri tecnici e inviare notifiche in tempo reale su **Telegram**.

## Perché questo progetto

Cercare un portatile usato con specifiche precise (14", 32GB di RAM o RAM espandibile, niente CPU datate o pannelli base) significa controllare manualmente più marketplace più volte al giorno e scartare decine di annunci fuori budget o non pertinenti.  
Ho scritto questo tool per automatizzare l'intero flusso a **costo zero**, girando su GitHub Actions senza bisogno di un server dedicato o di un database esterno.

## Scelte tecniche principali

- **Nessun browser headless pesante**:
  - **Subito.it** viene interrogato tramite la sua API JSON pubblica (`hades.subito.it/v1/search/items`, categoria *Informatica → NoteBook & Tablet*).
  - **Vinted.it** utilizza `curl_cffi` con TLS impersonation (`impersonate="chrome"`), bootstrap automatico dei cookie di sessione dalla homepage e interrogazione dell'API catalogo.
- **Gestione rate-limit e isolamento errori**:
  - Pause casuali tra le query per evitare picchi di traffico.
  - Su Vinted i dettagli HTML vengono scaricati in coda *round-robin* con priorità ai titoli che già citano la RAM richiesta e un limite massimo per esecuzione, memorizzando anche gli annunci già ispezionati e scartati per non riaprirli ai giri successivi.
  - Le due piattaforme sono isolate: un eventuale `HTTP 403`/`429` su una fonte non interrompe l'altra.
- **Filtri con prevenzione falsi positivi**:
  - 13 modelli monitorati (`Zenbook 14`, `Vivobook S 14`/`S14`, `IdeaPad Pro 5`, `Yoga Pro 7`, `Yoga Slim 7`, `Swift Go 14`, `OmniBook Ultra`, `Pavilion Plus 14`, `Prestige 14`, `EliteBook 845`, `ThinkPad P14s`, `ThinkPad T14 AMD`) nella fascia **500€ – 1050€**.
  - Regola RAM: accetta `32GB` (`32GB`, `32 GB`, `32go`) oppure `16GB <= 700€` sui soli modelli business con RAM espandibile (`EliteBook 845`, `ThinkPad P14s`, `ThinkPad T14 AMD`).
  - Esclusione case-insensitive di guasti, accessori, CPU non desiderate e pannelli base tramite regex mirate (es. esclude `8GB` senza scartare SSD da `128GB`, esclude `cover` senza toccare `recovery`).
  - Segnalazione automatica nel messaggio Telegram per tastiere non italiane (`AZERTY`, `francese`, `portoghese`, `US`), evitando falsi positivi su parole come `ASUS`, `USB` o `usato`.
- **Stato leggero senza DB**:
  - Gli ID già processati vengono salvati in `seen.json` e aggiornati automaticamente sul repository dal workflow GitHub Actions.

## Struttura del repository

```text
.
├── .github/workflows/monitor.yml  # Cron ogni 20 min + auto-commit di seen.json
├── monitor.py                     # Scraper, filtri, deduplicazione e invio Telegram
├── requirements.txt               # Dipendenze Python
├── .env.example                   # Template variabili d'ambiente
└── seen.json                      # Stato degli annunci già notificati/ispezionati
```

## Utilizzo in locale

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Inserisci `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` in `.env`.

Test senza invio su Telegram e senza modificare `seen.json`:

```bash
python monitor.py --dry-run
```

Esecuzione reale:

```bash
python monitor.py
```

## Deploy su GitHub Actions

Il workflow [`.github/workflows/monitor.yml`](.github/workflows/monitor.yml) è schedulato ogni 20 minuti su minuti fuori picco (`7,27,47 * * * *`) con supporto anche all'avvio manuale (`workflow_dispatch`).

1. Vai in **Settings → Secrets and variables → Actions**.
2. Aggiungi i due **Repository secrets**:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. (Opzionale) Avvia una prova immediata da **Actions → Ultrabook Monitor → Run workflow**.
