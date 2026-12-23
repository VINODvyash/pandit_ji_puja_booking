# Pandit Ji Puja Booking

Book pujas and rituals online: choose a Pandit Ji by expertise (or take any available one), pick a free time slot, choose **Pandit Ji only** or a **full package with all samagri** (flowers, chandan, cotton cloth and so on), pay online through Razorpay (UPI, cards, netbanking), and get confirmation on WhatsApp. Customers can also send enquiries. Everything is stored in databases and backed up automatically for 30 days.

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

## Pandit logins, earnings and changes

- **Pandit login:** Dashboard → Pandits → *Give login*. He logs in on the same website with his mobile number, sees his bookings and earnings under **My jobs**, and marks leave.
- **Earnings:** set each Pandit's share (%) before you mark pujas completed (the share is fixed at that moment). *Payments* shows what you owe; record each transfer there. Use a correction to fix a mistake.
- **Cash balance:** on the booking, record who received it (you or the Pandit).
- **Moving a booking:** customers can change date or time twice, up to 24 hours before (not festival bookings). The owner can always move it through `POST /api/v1/bookings/<id>/reschedule`.
- **Ratings:** customers rate completed pujas. Only the average is public; hide unfair ones under **Ratings**.

## Dashboard

Log in on the website with the admin phone and password. A **Dashboard** button appears at the top. It shows manual payments waiting for verification, all bookings with search (change Pandit, cancel and refund), Pandits and their expertise, enquiries (mark new, contacted or closed), and backups (back up now, download). The Django admin at `/admin/` is still there for anything else.

## How a booking works

1. The customer picks a puja, package, extras and optionally a Pandit Ji. Price and advance (30%, or 50% for festival dates) are calculated on the server.
2. They choose a date and free slot. Each booking blocks that Pandit for the puja plus a 30-minute travel buffer. "Any available" goes to the least busy expert.
3. The slot is held for 30 minutes while they pay. With Razorpay the booking is **confirmed automatically**, and the customer, the Pandit and you get a WhatsApp message.
4. The balance can be paid online after the puja.
5. Cancellations are allowed until 24 hours before, with an automatic full refund. When you cancel from the dashboard the customer is refunded even at short notice.

Without Razorpay keys the site falls back to manual UPI: the customer enters the UTR number and you verify it in the dashboard.

## Online payments (Razorpay)

1. Create an account at razorpay.com and copy the **test** API keys into `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`.
2. Dashboard > Webhooks: add `https://YOUR-DOMAIN/api/v1/payments/razorpay/webhook`, set a secret (`RAZORPAY_WEBHOOK_SECRET`) and select `payment.authorized`, `payment.captured`, `order.paid`, `refund.processed`, `refund.failed`.
3. Make a test booking, pay, cancel it, and check the payment and refund in the Razorpay dashboard.
4. Complete account activation (KYC), then switch to live keys and add a live webhook.

A payment is recorded only when Razorpay confirms it. If the browser closes or a webhook is lost, the worker asks Razorpay and finishes the booking, so **the worker must be running**. A payment that arrives after the slot has gone to someone else is refunded automatically. Refunds that fail appear in the dashboard with a Retry button.

The code is tested against a stand-in for Razorpay, not the real service. Do step 3 before taking real money.

## Go live on a server

You need a Linux server (2 GB RAM is enough) with Docker, and a domain whose DNS points to it.

```bash
python3 deploy/make_env.py          # asks a few questions, writes .env.prod with strong passwords
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

HTTPS certificates are automatic, databases are not exposed to the internet, and the API refuses to start while a required value is missing or still an example. Elasticsearch is left out to save memory; search uses the database.

Full order for a new server:

1. Point your domain's `A` record at the server and open ports 80 and 443.
2. Install Docker (Engine with the Compose plugin), `git` and `python3`.
3. `git clone` this repository and `cd` into it.
4. Run the two commands above, then open `https://your-domain/`.
5. In Razorpay, add the webhook URL and secret that the setup printed. Pay once with test keys, then put live keys in `.env.prod` and run the `up` command again.

To update later: `git pull`, then the same `up` command. If something is wrong: `docker compose -f docker-compose.prod.yml --env-file .env.prod logs api worker`.
`ADMIN_PASSWORD` is only used to create the account the first time.

Before the first customer:

- Edit the six policy pages in `frontend/public/` and replace every `[bracketed]` value. Have someone qualified check the terms, privacy and refund wording.
- Review every price, duration and package (`backend/catalog/seed_data.py`, or the admin API).
- In the dashboard, open **Pandits** and add your Pandits with their expertise. Edit or deactivate the first one, created from `PANDIT_NAME`.
- Set up WhatsApp (below), otherwise messages are only written to the server log.
- Copy backups off the server regularly.

## WhatsApp notifications

Messages go through an outbox, so a failed send is retried with backoff and never blocks a booking. Set `WHATSAPP_PROVIDER` in `backend/.env`:

- `console` (default): messages are printed in the server log. Use this to try everything locally.
- `meta`: WhatsApp Cloud API. Set `META_PHONE_NUMBER_ID` and `META_ACCESS_TOKEN`. WhatsApp only allows free text to people who messaged you in the last 24 hours, so for real customers create approved templates and map them in `WA_TEMPLATES`, for example `{"booking_confirmed":{"name":"booking_confirmed","lang":"en"}}`. Pandits receive `job_confirmed` and `job_removed` (variables: order id, puja, time); `pandit_changed`, `late_payment`, `check_manual_payment` and `refund_failed` also need templates. Customer template body variables are `[customer name, order id, puja, date and time]`.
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
| Pandits | `GET /pandits?puja=<slug>` · admin: `GET/POST /admin/pandits`, `PATCH /admin/pandits/<id>` |
| Payments | `POST /bookings/<id>/checkout` · `/checkout/verify` · `POST /payments/razorpay/webhook` · admin: `/admin/payments/<id>/refund`, `/admin/bookings/<id>/assign` |
| Booking | `POST /quote` · `GET /captcha` · `POST /bookings` · `GET /bookings/<id>` · `GET /bookings/<id>/payment-info` · `POST /bookings/<id>/payments` · `POST /bookings/<id>/cancel` · `GET /bookings/<id>/history` · `GET /me/bookings` |
| Pandit login | `GET /pandit/me` · `POST/DELETE /pandit/leave` · admin: `/admin/pandits/<id>/login` and `/payouts` |
| Changes | `POST /bookings/<id>/reschedule` · `/review` · admin: `/admin/bookings/<id>/cash` · `/admin/reviews` |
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
cd backend && pytest        # 84 tests; 3 more run when TEST_ELASTICSEARCH_URL points at Elasticsearch
```

GitHub Actions runs lint, migration check, the tests against real PostgreSQL, MongoDB and Elasticsearch, a bootstrap and backup run, the frontend build, and the Docker image builds. Images are pushed to GitHub Container Registry on `main`.

## Not included yet

Different prices per Pandit, automatic bank transfers to Pandits (payouts are recorded, you send the money), OTP phone verification, password reset by the user, and email notifications.
