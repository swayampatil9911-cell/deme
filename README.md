# DEME — Data-Driven Expiry Management Engine (Multi-Tenant Voice-First Full-Stack Edition)

**AI-Powered Voice-First Smart Inventory, Expiry Prediction & WhatsApp Business Intelligence System** designed for Indian Kirana Stores, Supermarkets, Dairy/Bakery Outlets, Pharmacies, and Commercial Kitchens.

## Key Capabilities
1. **Strict Per-User / Per-Gmail Store Isolation**:
   - Every registered Gmail/user receives an isolated store workspace (`user_id` scoped across `products`, `batches`, `sales`, `recommendations`, `recommendation_events`, `whatsapp_logs`, `voice_audit_logs`, and `settings`).
   - Creating a new account starts with a clean bazar inventory (or optional 1-click sample data loader), saving all bazar entries exclusively to that store owner's account.
2. **Native Language Selection at Registration, Login & Dashboard**:
   - Select **Marathi (`mr`)**, **Hindi (`hi`)**, or **English (`en`)** during account creation or sign-in, and switch anytime from the top bar or Settings.
3. **Multilingual Voice-First AI & Business Assistant**:
   - Understands natural questions and commands in Marathi, Hindi, English, and mixed Hinglish/Minglish (inventory status, remaining stock, expiring tomorrow, today's sales/profit, discount recommendations, adding batches, recording FEFO sales, generating Excel reports, sending WhatsApp summaries).
4. **Deterministic Engines**:
   - 30-day sales velocity forecasting & 0–100% risk scoring, Margin-Guarded Discount Engine (`Selling Price >= Unit Cost Price`), POS Counter with FEFO allocation & expired-stock lockout (`<= 0 days`), automated 8:00 AM WhatsApp scheduler, and multi-tab `.xlsx` / `.csv` exports.

## Quick Start (Docker — recommended)

**Prerequisite:** [Docker](https://docs.docker.com/get-docker/) with Compose v2 (Docker Desktop includes both).

```bash
git clone <your-repo-url> deme && cd deme
docker compose up --build
```

Open **http://localhost:5000** and sign in with the demo account:

| Email | Password |
|-------|----------|
| `swayampatil9911@gmail.com` | `deme1234` |

…or register any new email to get a fresh, isolated store. No `.env` file is required: a strong session secret is generated automatically on first start and stored in the data volume.

> The UI loads Font Awesome and Chart.js from public CDNs, so the *browser* needs internet access for icons and charts. The server itself does not.

### Useful commands

```bash
docker compose up --build -d      # run in the background
docker compose logs -f deme       # follow logs
docker compose ps                 # status (shows healthy / unhealthy)
docker compose down               # stop (data is kept)
docker compose down -v            # stop AND delete all data (fresh demo DB next start)
docker build --target test .      # run the unit tests inside Docker
```

### Configuration

All settings are optional. To change any, copy the template and edit it:

```bash
cp .env.example .env
```

| Variable | Default | Purpose |
|----------|---------|---------|
| `DEME_PORT` | `5000` | Host port the app is published on |
| `DEME_SECRET_KEY` | *(auto-generated)* | Flask session-signing key. Leave empty to auto-generate and persist one |
| `TZ` | `Asia/Kolkata` | Timezone for the 08:00 daily WhatsApp job and expiry-date calculations |
| `WHATSAPP_CLOUD_TOKEN` | *(empty)* | Meta WhatsApp Cloud API token. Set together with the next variable to send real messages |
| `WHATSAPP_PHONE_NUMBER_ID` | *(empty)* | Meta WhatsApp sender phone-number ID. If either is empty, reports are only logged in-app (sandbox) |
| `GUNICORN_THREADS` | `4` | Request threads in the single gunicorn worker |
| `GUNICORN_TIMEOUT` | `120` | Worker timeout in seconds |
| `LOG_LEVEL` | `info` | gunicorn log level |

### How the Docker setup works

- **One service (`deme`).** The app uses an embedded SQLite database, so no separate database container is needed.
- **Data persistence.** The database (`/data/deme.db`) lives in the named volume `deme-data`, so it survives `docker compose up --build` and image rebuilds.
- **gunicorn, one worker.** The app starts an in-process scheduler (daily 08:00 WhatsApp report) and uses SQLite, so it must run as a single process; concurrency comes from threads. Do not raise the worker count.
- **Hardened container.** Multi-stage build, non-root user (uid 10001), read-only root filesystem (only `/data` is writable), all Linux capabilities dropped, and a built-in healthcheck on `/login`.
- **Bind-mounting `/data` from the host?** The folder must be writable by uid `10001`. The default named volume needs no setup.

### Backing up the database

```bash
docker compose exec deme python -c "import sqlite3; s=sqlite3.connect('/data/deme.db'); d=sqlite3.connect('/data/backup.db'); s.backup(d); d.close()"
docker compose cp deme:/data/backup.db ./deme-backup.db
docker compose exec deme rm /data/backup.db
```

### Security notes for real deployments

- The demo account above is seeded automatically on an empty database. For a real deployment, sign in with the demo account and set a new password under **Settings → New Password**.
- Put the app behind an HTTPS reverse proxy (Caddy, Nginx, Traefik) before exposing it to the internet.
- To publish on localhost only, change the port mapping in `docker-compose.yml` to `"127.0.0.1:${DEME_PORT:-5000}:5000"`.

### Troubleshooting

| Symptom | Fix |
|---------|-----|
| `port is already allocated` | Set `DEME_PORT=8080` (or any free port) in `.env` |
| Container restarts with "data directory ... not writable" | You bind-mounted a host folder; `chown 10001:10001` it, or use the default named volume |
| Everything looks unstyled / no charts | The browser can't reach the CDNs (offline or blocked network) |
| Want a clean slate | `docker compose down -v && docker compose up --build` |

## Run without Docker
```bash
pip install -r requirements.txt
python app.py
```
Open `http://127.0.0.1:5000` in Chrome/Edge.
Demo Account: `swayampatil9911@gmail.com` / `deme1234` (or register any new Gmail account to get a fresh isolated bazar profile).
