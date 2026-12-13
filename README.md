# Pandit Ji Puja Booking

Book pujas and rituals online: pick a free time slot, choose **Pandit Ji only** or a **full package with all samagri** (flowers, chandan, cotton cloth and so on), pay the advance by UPI, and get confirmation on WhatsApp. Customers can also send enquiries. Everything is stored in databases and backed up automatically for 30 days.

| Part | Technology |
| --- | --- |
| Website | React 18, Vite, Tailwind CSS (`frontend/`) |
| API | Python 3.13, Django 5.2 LTS, Django REST Framework, JWT (`backend/`) |
| Bookings, payments, users | **PostgreSQL**: transactions and a unique constraint make double booking impossible |
| Catalog, history, enquiries, backups | **MongoDB**: flexible puja documents, booking history, enquiries and the 30-day backups |
| Search | **Elasticsearch**: typo-tolerant puja search and admin booking search (optional; the API falls back to the databases) |
| Rate limiting, CI/CD | DRF throttling (works across processes, no Redis), GitHub Actions, Docker |

## Run it on your computer

### Option 1: Docker (easiest)

Install Docker Desktop, then double-click `start.bat` (Windows) or run `./start.sh` (Mac/Linux). Or run it yourself:

```bash
docker compose up --build
```

The first start takes a few minutes. Open the website only after the API is ready (http://localhost:8000/ready shows `ok`); the buttons need the API to respond.

- Website: http://localhost:5173
- API documentation: http://localhost:8000/api/docs/
- Back office for Pandit Ji (verify payments, see bookings): http://localhost:8000/admin/ . Log in with `9000000001` / `ChangeMe#2026` (set `ADMIN_PHONE` and `ADMIN_PASSWORD` to change it).

Data is kept in Docker volumes, so it survives restarts. Elasticsearch needs about 1 GB of RAM; to run without it, remove the `elasticsearch` service and set `ELASTICSEARCH_URL` to empty.

### Option 2: without Docker

Install PostgreSQL 16 and MongoDB 7 (Elasticsearch is optional), then:

```bash
# one time: database and user
psql -U postgres -c "create role pooja login password 'pooja' createdb"
psql -U postgres -c "create database pooja owner pooja"

cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env            # edit: pandit details, UPI id, ELASTICSEARCH_URL (empty = off)
python manage.py bootstrap      # migrate, create tables, load the puja catalog, create the admin
python manage.py runserver      # API on http://127.0.0.1:8000
python manage.py run_worker     # second terminal: retries, reminders, daily backup

cd ../frontend
npm install
cp .env.example .env
npm run dev                     # website on http://127.0.0.1:5173
```

Without `run_worker` everything still works: WhatsApp messages and history are processed right after each request. The worker adds retries when a service is down, 24-hour reminders and the daily backup.

## Pandit Ji dashboard

Log in on the website with the admin phone and password. A **Dashboard** button appears at the top. It shows payments waiting for verification (with Verify and Reject), all bookings with search, enquiries (mark new, contacted or closed), and backups (back up now, download). The Django admin at `/admin/` is still there for anything else.

## How a booking works

1. The customer picks a puja, package and extras. The price and the advance (30%, or 50% for festival dates) are calculated on the server.
2. They choose a date and a free slot. Each booking blocks the puja time plus a 30-minute travel buffer.
3. The slot is held for 30 minutes. They pay by UPI (QR code or UPI link) and enter the UTR reference.
4. Pandit Ji sees the payment (admin API or `/admin/`), checks the bank app and verifies it. The booking becomes **confirmed** and both sides get a WhatsApp message.
5. The balance can be paid after the puja the same way. Bookings can be cancelled online until 24 hours before.

Guests do not need an account (they use a captcha). An account is optional and lets customers see bookings on any device.

## WhatsApp notifications

Messages go through an outbox, so a failed send is retried with backoff and never blocks a booking. Set `WHATSAPP_PROVIDER` in `backend/.env`:

- `console` (default): messages are printed in the server log. Use this to try everything locally.
- `meta`: WhatsApp Cloud API. Set `META_PHONE_NUMBER_ID` and `META_ACCESS_TOKEN`. WhatsApp only allows free text to people who messaged you in the last 24 hours, so for real customers create approved templates and map them in `WA_TEMPLATES`, for example `{"booking_confirmed":{"name":"booking_confirmed","lang":"en"}}`. Template body variables are `[customer name, order id, puja, date and time]`.
- `twilio`: set the `TWILIO_*` variables.

This path has been tested with the console provider and mocked HTTP only; it has not been run against a live WhatsApp account.

## Backups (kept 30 days, stored in MongoDB)

`python manage.py run_worker` takes a full snapshot every 24 hours: all users, bookings, payments, slot locks, the catalog, history and enquiries. Snapshots are stored in MongoDB (`backup_meta`, `backup_chunks`), verified with a checksum, and deleted automatically after 30 days (`BACKUP_RETENTION_DAYS`).

```bash
python manage.py backup                     # take one now (add --to-file copy.json.gz for an off-site copy)
python manage.py list_backups
python manage.py restore <backup_id> --yes  # replaces current data; the current state is saved first
```

The same is available to admins at `GET/POST /api/v1/admin/backups` and `GET /api/v1/admin/backups/<id>/download`. Backups live in the same MongoDB as the live data, so they protect against mistakes and bad deploys but not against losing the whole server. Download a copy now and then, or schedule `pg_dump` and `mongodump` on the host.

## API overview

Interactive docs: `/api/docs/`. Prefix `/api/v1`.

| Area | Endpoints |
| --- | --- |
| Catalog | `GET /pujas?q=&category=` · `GET /pujas/<slug>` · `GET /festivals` · `GET /meta` |
| Availability | `GET /pujas/<slug>/slots?date=YYYY-MM-DD` · `GET /pujas/<slug>/calendar?month=YYYY-MM` |
| Booking | `POST /quote` · `GET /captcha` · `POST /bookings` · `GET /bookings/<id>` · `GET /bookings/<id>/payment-info` · `POST /bookings/<id>/payments` · `POST /bookings/<id>/cancel` · `GET /bookings/<id>/history` · `GET /me/bookings` |
| Enquiry | `POST /enquiries` |
| Auth | `POST /auth/register` · `/auth/login` · `/auth/refresh` · `/auth/logout` · `GET /auth/me` |
| Admin | `/admin/bookings` · `/admin/payments/<id>/verify` and `/reject` · `/admin/enquiries` · `/admin/pujas` · `/admin/blocks` (block leave days) · `/admin/stats` · `/admin/backups` · `/admin/reindex` |

Health checks: `GET /health` and `GET /ready`.

## Customising

- **Pandit details, UPI id, advance percentage, working hours, notice period**: environment variables in `backend/.env` (see `.env.example`).
- **Pujas, prices, packages, extras**: the starting data in `backend/catalog/seed_data.py` is placeholder content taken from the original page. Edit it and run `python manage.py seed --reset`, or manage pujas through the admin API. Review every price, duration and the contents of the full packages before going live.

## Security notes

JWT access tokens last 15 minutes and refresh tokens are rotated and blacklisted. Logins lock for 15 minutes after 5 wrong passwords. Rate limits apply to every endpoint and are stricter on login, captcha, booking, payment and enquiry. Guest bookings are reachable only with a secret booking token. Set a long random `SECRET_KEY`, `DEBUG=false` and your real `CORS_ORIGINS` and `ALLOWED_HOSTS` before putting this on a server, and put it behind HTTPS.

## Load testing (JMeter)

Normal rate limits would answer a load test with `429 Too Many Requests`. For a local test, start with the override that lifts them:

```bash
docker compose -f docker-compose.yml -f docker-compose.loadtest.yml up --build
```

Good endpoints to start with: `GET /api/v1/pujas`, `GET /api/v1/pujas/<slug>/slots?date=...`, `POST /api/v1/quote`, and `GET /ready`. Booking tests need a different date and time per virtual user, because a slot can be booked only once. The running site is the system under test, so keep JMeter off the same machine's CPU if you can.

## Tests and CI

```bash
cd backend && pytest        # 59 tests; 3 more run when TEST_ELASTICSEARCH_URL points at Elasticsearch
```

GitHub Actions runs lint, migration check, the tests against real PostgreSQL, MongoDB and Elasticsearch, a bootstrap and backup run, the frontend build, and the Docker image builds. Images are pushed to GitHub Container Registry on `main`.

## Not included yet

Online payment gateway (payments are verified by hand from UPI), customer reschedule, an admin screen in the website (use `/admin/` or the API), and email notifications.
