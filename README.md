# BackstageIL API

Backend for BackstageIL: technical information about performance venues and halls in Israel
(stage size, rigging, power, FOH, backstage) for technicians, stage managers and production crews.

## Stack

- Python 3.14, FastAPI, SQLAlchemy 2 (async) + asyncpg, managed with [uv](https://docs.astral.sh/uv/)
- PostgreSQL on Neon
- Vercel (Python functions, blue-green releases); Docker for local runs and portability

## Setup

```bash
uv sync                 # creates .venv with Python 3.14 and all dependencies
cp .env.example .env    # then fill in DATABASE_URL (your Neon dev branch)
uv run pre-commit install   # gitleaks, ruff, mypy and file checks on every commit
uv run alembic upgrade head # create/update the schema on the database in DATABASE_URL
```

## Database migrations

The schema is managed only through Alembic migrations in `migrations/versions/`
(the URL comes from `DATABASE_URL`, never from `alembic.ini`).

```bash
uv run alembic revision --autogenerate -m "add venues"   # after changing models in app/db/models/
uv run alembic upgrade head                             # apply
uv run alembic check                                    # fails if models and migrations differ
```

Migrations must stay backward-compatible for blue-green deploys (expand, migrate, then contract).

## Seed data

Cities come from the official CBS localities file (open data on data.gov.il, dataset
`localities-in-israel`): cities, local councils, kibbutzim and moshavim, upserted by official code.

```bash
uv run python -m scripts.seed_cities --dry-run        # summary only
uv run python -m scripts.seed_cities                  # write to DATABASE_URL (idempotent)
uv run python -m scripts.seed_cities --code 74        # also add one specific locality
```

Verified venue data (a local JSON file of `{venue, hall}` items, never committed) is loaded with:

```bash
uv run python -m scripts.load_venues PATH --dry-run   # validate only
uv run python -m scripts.load_venues PATH             # upsert by slug, one transaction (unpublished)
uv run python -m scripts.load_venues PATH --publish   # upsert and publish
```

Text that looks like a phone number or email is rejected: personal contact details are never stored.

## Run

```bash
uv run uvicorn app.main:app --reload
```

- API docs: http://127.0.0.1:8000/docs
- Liveness: `GET /health`
- Readiness (checks the database): `GET /health/ready`

## Public API (published data only)

| Endpoint | Returns |
|---|---|
| `GET /api/v1/venues?q=&city=&district=&type=&limit=20&offset=0` | Paged venue list (name search, filters), sorted by name |
| `GET /api/v1/venues/{venue_slug}` | Venue with its halls |
| `GET /api/v1/venues/{venue_slug}/halls/{hall_slug}` | Hall technical document (fields, `field_notes`, `extras`) |
| `GET /api/v1/venues/{venue_slug}/halls/{hall_slug}/pictures` | Hall pictures: photos, stage plans, seat maps |
| `GET /api/v1/venues/{venue_slug}/pictures` | Photos of the venue's building, with their credit |
| `GET /api/v1/venues/{venue_slug}/recommendations` | Places near the venue (equipment, food, lodging) |
| `GET /api/v1/cities` | Cities that have venues, with counts |
| `GET /api/v1/vendors`, `/vendors/{vendor_slug}` | Vendors directory: sound, lighting, DJ and effects... with logo and photos |
| `GET /api/v1/site/snapshot` | Everything published in one response; the website build reads only this |
| `POST /api/v1/submissions` | The website's contribution form (multipart): never published, reviewed by the admin |

Successful responses may be kept by browsers for a minute (`Cache-Control: private, max-age=60`); the CDN never stores them, so the website rebuild after an admin write always reads fresh data.

## Submissions from the website (BSIL-58)

Anyone can send information and files (photos, PDF, Word, Excel; at most 5 files and 4 MB in
total). Nothing is published from a submission: the admin reviews each one
(`uv run python -m scripts.review_submissions list|show|done|reject|delete`) and turns what's
useful into venue data. Files go to a **private** Vercel Blob store; photos are re-encoded without
metadata (EXIF, GPS). Spam is handled without third parties: a hidden trap field and a minimum fill
time drop bots quietly, and each connection may send 5 submissions an hour (counted by an anonymous
keyed hash that changes daily; addresses are never stored). The admin gets an email per submission
(Resend, at most 30 a day). Contact details are optional and cleared when a submission is handled.

## Admin access

Write endpoints require the single admin API key in the `X-API-Key` header. Only its salted scrypt
hash is configured (`ADMIN_API_KEY_HASH`); without it, admin endpoints answer 503. Repeated wrong keys
from one address get 429 for a while.

```bash
uv run python -m scripts.new_admin_key   # prints a new key (save it) and its hash (configure it)
curl -H "X-API-Key: $KEY" localhost:8000/api/v1/admin/ping   # {"status":"ok"} when the key works
```

Rotate: generate a new key, replace `ADMIN_API_KEY_HASH` (local `.env` / hosting secret), redeploy.

Admin endpoints (all need `X-API-Key`, responses are `no-store`):

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/admin/venues/import?publish=true\|false&dry_run=` | Bulk upload (loader JSON format, max 200 items, all-or-nothing; `publish` required) |
| `GET /api/v1/admin/venues[?published=]`, `/venues/{venue}`, `/venues/{venue}/halls/{hall}` | Read, including unpublished |
| `PATCH /api/v1/admin/venues/{venue}`, `/venues/{venue}/halls/{hall}` | Edit only the fields sent (`null` clears; `field_notes`/`extras` replace the map). A hall's `slug` changes its URL: add a redirect on the website |
| `POST .../publish`, `.../unpublish` (venue or hall) | Show / hide on the public API |
| `DELETE /api/v1/admin/venues/{venue}?confirm={venue}`, `.../halls/{hall}?confirm={hall}` | Permanent delete (venue cascades) |
| `GET/POST .../venues/{venue}/pictures`, `.../halls/{hall}/pictures`; `PATCH/DELETE .../pictures/{id}` | Venue and hall pictures (JPEG, PNG or WebP, 4 MB and 50 megapixels at most) |
| `GET/POST .../venues/{venue}/recommendations`; `PATCH/DELETE .../recommendations/{id}` | Places near a venue |
| `GET/POST /api/v1/admin/vendors`; `GET/PATCH/DELETE .../vendors/{vendor}`; `.../publish`, `.../unpublish`, `.../pictures` | Vendors, their logo and photos |
| `GET /api/v1/admin/submissions`; `GET/PATCH/DELETE .../submissions/{id}`; `.../files/{n}` | Review what visitors sent (use `scripts.review_submissions`) |
| `POST /api/v1/admin/site/rebuild` | Rebuild the website now. Other admin writes (except submissions) do it by themselves, unless sent with `X-Site-Rebuild: skip` |

```bash
curl -X POST -H "X-API-Key: $ADMIN_KEY" -H 'Content-Type: application/json' \
     --data @venues.json 'localhost:8000/api/v1/admin/venues/import?publish=true&dry_run=true'
```

## Deployment

Production runs on Vercel (region `fra1`) with controlled blue-green releases from GitHub
Actions; previews per pull request. See [docs/deploy.md](docs/deploy.md).
Monitoring (uptime checks, Sentry error tracking): [docs/monitoring.md](docs/monitoring.md).
Keeping it running (checks, updates, merging, incidents), also for Claude agents:
[docs/maintenance.md](docs/maintenance.md).

## Docker

The image listens on `$PORT` (default 8080) as a non-root user; it's the portable fallback to Vercel.

```bash
docker compose up --build     # uses your local .env if present
curl localhost:8080/health
```

## Test and lint

```bash
uv run pytest           # with coverage (min 85%); the real-DB test runs only when DATABASE_URL is set
uv run pre-commit run --all-files   # gitleaks, ruff, ruff format, mypy (strict), file checks
```

## Layout

```
app/
  core/       config, logging, exceptions
  db/         engine/session, ORM base, dependencies, models/ (cities, venues, halls, vendors, ...)
  routes/     HTTP endpoints (health, /api/v1/...)
  schemas/    Pydantic request/response models
  services/   business logic
migrations/   Alembic
scripts/      seeding, loading venues, reviewing submissions, smoke test, promote
tests/
```

## Configuration

All configuration comes from environment variables (see `.env.example`). Secrets are never committed:
use a local `.env` file (git-ignored) for development and the hosting platform's secret store in production.
