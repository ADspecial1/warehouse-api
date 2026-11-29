# CLAUDE.md — Warehouse API (Django REST Framework)

This repo is the API half of a take-home assessment. An automated evaluator will run it, so the
"Evaluator contract" section is NON-NEGOTIABLE. Build in the phases listed at the bottom, one phase
at a time, and stop after each phase so the human can verify and commit.

## Stack
- Python 3.12, Django 5.x, djangorestframework, django-cors-headers, dj-database-url,
  psycopg[binary], gunicorn, whitenoise. Pin exact versions in requirements.txt.
- Project package name: `config`. App names: `accounts`, `warehouse`.
- TIME_ZONE = "Asia/Kolkata", USE_TZ = True.

## Evaluator contract (must all work on a fresh clone)
- `manage.py`, `requirements.txt`, committed migrations, README.md stating Python 3.12.
- Database: if `DATABASE_URL` is set, use it (hosted Postgres). Otherwise SQLite at the path in
  `SQLITE_PATH` (default `db.sqlite3` in the repo root).
- `python manage.py migrate --noinput` and `python manage.py runserver 127.0.0.1:<port> --noreload` work.
- `python manage.py seed_demo` is idempotent (details below).
- `GET /health/` returns 200 `{"status": "ok"}` with no auth, after a trivial DB query.
- Settings read from env: `DJANGO_SECRET_KEY` (insecure dev default allowed only when DEBUG),
  `DJANGO_DEBUG` ("1"/"0"), `DJANGO_ALLOWED_HOSTS` (comma-separated),
  `CORS_ALLOWED_ORIGINS` (comma-separated), `CSRF_TRUSTED_ORIGINS` (comma-separated, optional).
  Strip whitespace and empty entries when splitting.
- `evaluation.json` at repo root:
  ```json
  {
    "env": {
      "DJANGO_DEBUG": "1",
      "DJANGO_ALLOWED_HOSTS": "127.0.0.1,localhost",
      "CORS_ALLOWED_ORIGINS": "{ui_url}"
    },
    "setup_commands": ["python manage.py seed_demo"],
    "ready_path": "/health/"
  }
  ```
- `.env.example` with placeholders only. Never commit real passwords.

## Domain model
- Custom user model `accounts.User(AbstractUser)` with `role` in {ADMIN, AUDITOR, TECHNICIAN}.
  Must exist in the FIRST migration. `AUTH_USER_MODEL = "accounts.User"`.
- `warehouse.Location`: `code` (unique, e.g. "B2"), `column` (A–E), `row` (1–5),
  `is_transfer_point` (True only for A1). 25 rows total, created by seed.
- `warehouse.Pallet`: `pallet_number`, `barcode`, `item_name`, `quantity` (PositiveInteger),
  `location` (FK Location, PROTECT; keeps the last storage location after unload),
  `status` in {IN_STOCK, UNLOADED}, `loaded_at` (default=timezone.now, NOT auto_now_add, so
  seed can backdate), `unloaded_at` (nullable), `loaded_by`, `unloaded_by` (FK User, nullable, SET_NULL).
  Partial unique constraints (condition status=IN_STOCK):
  - one in-stock pallet per location
  - unique pallet_number among in-stock pallets
  - unique barcode among in-stock pallets
  A pallet number may be reused after its pallet has been unloaded (documented assumption).
- `warehouse.StockEvent`: `event_type` {LOAD, UNLOAD}, `pallet` FK, `location` FK, `user` FK
  (SET_NULL), `created_at` (default=timezone.now). Append-only audit log.
- `warehouse.Shuttle`: `identifier` (unique), `status` {IDLE, BUSY, CHARGING, OFFLINE},
  `battery_percent` (0–100 validators), `updated_at`. One row "SH-01" from seed.

## Auth
- DRF TokenAuthentication (`rest_framework.authtoken`). Default permission: IsAuthenticated.
- `POST /api/auth/login/` {username, password} → 200 {token, user:{id, username, role}};
  401 on bad credentials or inactive user (same generic message for both).
  Throttle login with a scoped throttle of 60/min.
- `POST /api/auth/logout/` deletes the token. `GET /api/auth/me/` returns the current user.
- Permission classes: `IsAdmin`, `IsAuditorOrAdmin`, `IsTechnicianOrAdmin`.

## Endpoints (all JSON; errors are `{"detail": str, "code": str, "errors"?: {field: [msgs]}}`)
| Method & path | Roles | Notes |
|---|---|---|
| GET /api/locations/ | all | 25 locations, each with `is_occupied` and nested in-stock pallet or null |
| GET /api/pallets/?status=&search= | all | search on pallet_number, barcode, item_name |
| POST /api/operations/load/ | tech, admin | body: pallet_number, barcode, item_name, quantity, location_code |
| POST /api/operations/unload/ | tech, admin | body: location_code |
| GET /api/shuttle/ | all | single shuttle object |
| GET /api/dashboard/ | auditor, admin | see Dashboard |
| GET /api/events/?limit= | auditor, admin | recent StockEvents, newest first, default 20, max 100 |
| GET/POST /api/users/ | admin | list / create |
| PATCH /api/users/{id}/ | admin | change role or is_active |
| POST /api/users/{id}/set-password/ | admin | body: password |

## Validation and workflow rules
- Trim strings. pallet_number: `^[A-Za-z0-9-]{1,32}$`. barcode: `^[A-Za-z0-9-]{4,64}$`.
  item_name: 1–120 chars. quantity: integer 1–100000.
- location_code must exist; loading into A1 → 400 code `transfer_point`.
- Load/unload run inside `transaction.atomic()` with `select_for_update()` on the Location.
  Also catch `IntegrityError` from the partial unique constraints (covers SQLite, which ignores
  select_for_update) and map to 409.
- 409 codes: `location_occupied`, `duplicate_pallet_number`, `duplicate_barcode`, `location_empty`.
- Load creates Pallet + LOAD StockEvent (+ sets shuttle updated_at; shuttle status stays IDLE since
  operations are instantaneous). Unload sets status UNLOADED, unloaded_at/by, and writes UNLOAD event.
- Users: admins may create only AUDITOR or TECHNICIAN users and may assign only those roles.
  Admins cannot modify or deactivate themselves or other admins (prevents lockout).
  "Remove access" = `is_active=False` + delete the user's tokens (soft delete keeps audit history).
  Passwords: Django password validators, minimum length 12, no whitespace.

## Dashboard (`GET /api/dashboard/`)
Returns: `capacity` (24), `occupied`, `free`, `occupancy_percent`, `total_quantity_in_stock`,
`history` (7 entries, oldest first: {date, occupied, free}), `oldest_pallets` (5 in-stock, by loaded_at),
`occupancy_by_row` (rows 1–5), `recent_events` (10).
Daily value definition: for each of the last 6 calendar days (Asia/Kolkata), the number of pallets
in stock at 23:59:59 that day = loaded_at <= t AND (unloaded_at IS NULL OR unloaded_at > t).
For today, t = now, so today's value always equals the live map. History is DERIVED from pallet
records, never stored separately, so it cannot drift from current state.

## seed_demo (management command)
1. get_or_create the 25 locations and shuttle SH-01 (battery 87, IDLE).
2. For each of admin/auditor/technician: if `EVAL_<ROLE>_USERNAME` and `EVAL_<ROLE>_PASSWORD` are set,
   create or update that user (set_password, role, is_active=True). If missing, print a warning and
   skip. Never touch other users.
3. Only if NO Pallet rows exist: generate deterministic history with `random.Random(42)` relative to
   today: loads and unloads spread over the past 7 days, ending with ~12 of 24 locations occupied,
   with matching StockEvents and backdated timestamps. Demo pallets use the prefix `DEMO-`.
   If pallets already exist, print "stock exists, skipping" and leave it alone.
4. Print a short summary. Running it twice must change nothing the second time.
No destructive reset command (documented as deferred).

## Tests
Django tests in each app (`python manage.py test`) for: permissions per role (403s), load into
occupied/A1/duplicate, unload empty, seed idempotency, dashboard history math, admin restrictions.

## Deployment (free tier)
- Render web service. Build: `pip install -r requirements.txt && python manage.py collectstatic --noinput
  && python manage.py migrate --noinput && python manage.py seed_demo`. Start: `gunicorn config.wsgi`.
- Postgres on Neon (free) via `DATABASE_URL`. Hosted EVAL_* passwords are set only in Render's env vars.
- Document free-tier cold starts in README.

## Build phases (stop after each)
1. Project skeleton, settings/env handling, custom user model, health endpoint, evaluation.json.
2. Models + migrations + seed_demo. Verify by running seed twice.
3. Auth endpoints + permission classes.
4. Locations, pallets, load/unload, shuttle endpoints.
5. Dashboard + events + user admin endpoints.
6. Django tests, README.md, .env.example.
