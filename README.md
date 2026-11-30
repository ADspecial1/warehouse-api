# Warehouse API

Django REST Framework backend for the Warehouse take-home assessment. It manages a
5×5 grid of storage locations (A1 is a non-storable transfer point), pallet
load/unload operations with an append-only audit log, a shuttle status record, a
derived analytics dashboard, and token-based auth with three roles
(ADMIN, AUDITOR, TECHNICIAN).

- **UI repo:** `../warehouse-ui` (React + TypeScript). See its README for the frontend.
- **Hosted API:** https://warehouse-api-gajl.onrender.com
- **Hosted UI:** https://warehouse-ui-8hch.vercel.app
  (login: https://warehouse-ui-8hch.vercel.app/login)

## Runtime

- **Python 3.12** (developed and verified on 3.12.16; also runs on 3.13).
- Django 5.1, djangorestframework, django-cors-headers, dj-database-url,
  psycopg (Postgres), gunicorn, whitenoise. Exact versions in `requirements.txt`.

## Quick start (local, SQLite)

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows Git Bash; use .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
cp .env.example .env                  # then edit values

export DJANGO_DEBUG=1                 # or set in .env and load it
python manage.py migrate --noinput
python manage.py seed_demo            # idempotent; needs EVAL_* vars for demo users
python manage.py runserver 127.0.0.1:8000 --noreload
```

Health check: `GET http://127.0.0.1:8000/health/` → `200 {"status": "ok"}`.

## Environment variables

| Variable | Purpose | Default |
|---|---|---|
| `DJANGO_SECRET_KEY` | Secret key. An insecure dev default is used only when `DJANGO_DEBUG=1`; **required** otherwise. | — |
| `DJANGO_DEBUG` | `"1"` / `"0"`. | `0` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts. | `127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated UI origins. | _(empty)_ |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated, optional. | _(empty)_ |
| `DATABASE_URL` | If set, used (hosted Postgres). | — |
| `SQLITE_PATH` | SQLite file path when `DATABASE_URL` is unset. | `db.sqlite3` |
| `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD` | Demo admin account for `seed_demo`. | — |
| `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD` | Demo auditor account. | — |
| `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD` | Demo technician account. | — |

Comma-separated values are split with whitespace and empty entries dropped. See
`.env.example` for a template (placeholders only — never commit real secrets).

## Database

- With `DATABASE_URL` set, that database is used (hosted Postgres).
- Otherwise SQLite at `SQLITE_PATH` (default `db.sqlite3` in the repo root).

The custom user model (`accounts.User`) ships in the **first** migration, so a fresh
`migrate` works on an empty database.

## Seeding

`python manage.py seed_demo` is **idempotent**:

1. Creates the 25 locations (A1 = transfer point) and shuttle `SH-01` via get-or-create.
2. Upserts the three `EVAL_*` accounts. If a role's `EVAL_*` vars are missing, it prints
   a warning and skips that user (no crash).
3. Generates a deterministic 7-day stock history (`random.Random(42)`) **only when no
   pallets exist yet** — ending with ~12 of 24 locations occupied. If pallets already
   exist it prints `Stock exists, skipping`.

Running it twice changes nothing the second time.

## API surface

All responses are JSON. Errors use `{"detail": str, "code": str, "errors"?: {field: [msgs]}}`.
Auth is `Authorization: Token <token>`.

| Method & path | Roles |
|---|---|
| `GET /health/` | public |
| `POST /api/auth/login/` | public (throttled 60/min) |
| `POST /api/auth/logout/` · `GET /api/auth/me/` | authenticated |
| `GET /api/locations/` · `GET /api/pallets/` · `GET /api/shuttle/` | all roles |
| `POST /api/operations/load/` · `POST /api/operations/unload/` | technician, admin |
| `GET /api/dashboard/` · `GET /api/events/` | auditor, admin |
| `GET/POST /api/users/` · `PATCH /api/users/{id}/` · `POST /api/users/{id}/set-password/` | admin |

Load/unload run in a single `transaction.atomic()` and lock the target location with
`select_for_update()`; the partial unique constraints (one in-stock pallet per location,
unique in-stock pallet_number, unique in-stock barcode) are the authoritative guard and
map to `409` codes `location_occupied` / `duplicate_pallet_number` / `duplicate_barcode` /
`location_empty`. Loading A1 returns `400 transfer_point`.

Dashboard history is **derived** from pallet records (never stored), so it cannot drift
from the live map: today's value always equals current occupancy.

## Tests

```bash
DJANGO_DEBUG=1 python manage.py test
```

Covers role permissions (403s), load into occupied/A1/duplicate, unload empty, seed
idempotency, dashboard history math, and admin self/other-admin restrictions.
**34 tests, all passing** (Python 3.12.16).

## Demo accounts

Demo usernames: `demo_admin`, `demo_auditor`, `demo_technician`. **Passwords are never
committed** — they come from the `EVAL_*` env vars, set locally and in the host's
dashboard for the deployed instance.

## Deployment (free tier)

- **Render** web service.
  - Build: `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput && python manage.py seed_demo`
  - Start: `gunicorn config.wsgi`
  - Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`,
    `DATABASE_URL`, and the `EVAL_*` credentials in Render's environment.
- **Postgres** on Neon (free) via `DATABASE_URL`.
- Free-tier services cold-start after idle: the first request can take ~30–60 s to wake
  before responses are fast again.

## Known limitations / deferred

- **Render free tier sleeps after idle**, so the first request can take ~50 s to wake;
  subsequent requests are fast.
- **Linux fresh-clone check not done** — developed and verified on Windows; a clean
  `clone → install → migrate → seed → test` on Linux (Codespaces/CI) is still to be run.
- No destructive reset command for stock (seed only adds on an empty database).
- Tokens are long-lived (no rotation/expiry); logout deletes the token.
- A pallet number / barcode may be reused after its pallet is unloaded (documented assumption).
