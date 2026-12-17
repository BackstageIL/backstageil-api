# Deployment runbook (Vercel)

The API runs on **Vercel (Hobby)** as a Python function in region `fra1` (Frankfurt), next to the
Neon production database. Docker stays for local runs and as a portable fallback.

> **Ads caveat:** Vercel Hobby is non-commercial and treats ads (AdSense) as commercial use.
> Before AdSense goes live (BSIL-30): upgrade to Pro, move the Docker image elsewhere, or accept
> the risk of the account being suspended.

## Environments

| | Production | Preview (each PR) | Local |
|---|---|---|---|
| URL | `PRODUCTION_URL` (repo variable) | automatic per-PR URL (Vercel-protected) | `localhost:8000` |
| Database | Neon **BackstageIL_PROD**, pooled endpoint | Neon **BackstageIL_DEV** `dev`, pooled endpoint | Neon DEV `dev`, direct |
| Admin key | production key (its own hash) | dev key hash | dev key hash |

Vercel environment variables (Project → Settings → Environment Variables):

| Variable | Production | Preview |
|---|---|---|
| `DATABASE_URL` | PROD **pooled** connection string | DEV `dev` **pooled** connection string |
| `DB_POOLED` | `true` | `true` |
| `ENVIRONMENT` | `production` | `ci` |
| `ADMIN_API_KEY_HASH` | hash of the production admin key | hash of the dev admin key |
| `CORS_ORIGINS` | `["https://www.backstageil.com"]` (the contribution form posts from the browser) | — |
| `SENTRY_DSN` | Sentry project DSN (see [monitoring.md](monitoring.md)) | — |
| `BLOB_READ_WRITE_TOKEN` (sensitive) | read-write token of store `backstageil-pictures` | read-write token of store `backstageil-pictures-dev` |
| `SITE_DEPLOY_HOOK_URL` (sensitive) | deploy hook of the `backstageil-web` project (main) | — (previews never rebuild the site) |
| `SUBMISSIONS_BLOB_TOKEN` (sensitive) | read-write token of the **private** store `backstageil-submissions` | — (text-only submissions) |
| `RESEND_API_KEY` (sensitive) | Resend API key (emails about new submissions) | — |
| `SUBMISSIONS_NOTIFY_EMAIL` | the Resend account's own address (Resend's shared sender only delivers there) | — |

GitHub (`BackstageIL/backstageil-api`):

| Kind | Name | Value |
|---|---|---|
| secret | `VERCEL_TOKEN` | Vercel access token |
| secret | `VERCEL_AUTOMATION_BYPASS_SECRET` | Vercel → Settings → Deployment Protection → Protection Bypass for Automation |
| secret | `PROD_DATABASE_URL` | PROD **direct** connection string (migrations) |
| variable | `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | Vercel project settings |
| variable | `PRODUCTION_URL` | e.g. `https://<project>.vercel.app` |

Secrets are set by the owner only (`gh secret set NAME -R BackstageIL/backstageil-api`), never
committed or pasted into chats.

## Picture storage (Vercel Blob)

Hall pictures (BSIL-24) are files in a **public Vercel Blob store**; the API stores only their
keys. Hobby includes Blob for free (1 GB storage, 10 GB transfer, 2,000 uploads and 10,000
uncached reads a month) and never bills: past a limit Blob stops for 30 days, so watch Vercel's
usage emails. Two stores keep dev/preview uploads out of production:

1. Vercel → Storage → Create → Blob: `backstageil-pictures` and `backstageil-pictures-dev`,
   access **public**, region Frankfurt (`fra1`, next to the API).
2. Copy each store's **read-write token** (`vercel_blob_rw_...`, in the store's `.env.local` /
   Quickstart snippet) into project Settings → Environment Variables as `BLOB_READ_WRITE_TOKEN`,
   marked Sensitive: the `backstageil-pictures` token for **Production**, the
   `backstageil-pictures-dev` token for **Preview**. The API derives the public file URL from it.
   Connecting a store to the project is optional: Vercel then only adds `BLOB_STORE_ID` and an
   OIDC login used by its own SDK, which this API doesn't use (possible later improvement: OIDC
   instead of the long-lived token).
3. Local: the dev store's token goes into `.env` as `BLOB_READ_WRITE_TOKEN`.

Files are WebP, immutable (the key contains a content hash) and stored with a one-year cache
lifetime, so most views are CDN cache hits that don't count as Blob reads. Uploads go through the
API, so a file can be at most 4 MB (Vercel's 4.5 MB request limit). Set `PICTURES_BASE_URL` only
to serve files from another domain later; rows store keys, never full URLs.

## Website rebuilds

The website (`backstageil-web`) is built from this API at build time. After every successful
admin write (POST/PATCH/DELETE under `/api/v1/admin`, except import dry runs and submissions) the API calls the
website's Vercel deploy hook (`SITE_DEPLOY_HOOK_URL`), best effort: a failed call is logged and
the admin change is still saved. `POST /api/v1/admin/site/rebuild` forces a rebuild.
Bulk scripts send `X-Site-Rebuild: skip` on each write and call the manual rebuild once at the
end, instead of starting one build per request.

- Hook: Vercel → project `backstageil-web` → Settings → Git → Deploy Hooks, branch `main`.
  Anyone with the URL can start builds: keep it in Vercel env vars only, never in files or logs
  (the API never logs it; HTTP client request logs are turned off for this reason).
- Vercel cancels superseded hook builds, so quick successive edits end in one live build.
  Hobby limits: 60 hook triggers per hour, 100 deployments per day for the whole account.

## Release flow (blue-green)

Merging to `main` runs CI. When CI succeeds, `.github/workflows/deploy.yml`:

1. runs `alembic upgrade head` on **PROD** (migrations must be backward-compatible: expand → migrate → contract);
2. deploys the new version with `vercel deploy --prod --skip-domain` → **live, but no traffic**;
3. smoke-tests the new deployment URL (`scripts/smoke_test.py`: health, readiness, venues, cities);
4. `scripts/promote.py` (Vercel REST API, waits until done) → **traffic switches** to the new version;
5. smoke-tests the production URL.

The workflow is skipped until the `VERCEL_PROJECT_ID` variable exists, so `main` stays green before
Vercel is set up.

If a step fails, the previous deployment keeps serving. Pushes to `main` do not deploy by themselves
(`git.deploymentEnabled.main = false` in `vercel.json`); pull requests get automatic previews.

Drill (proves nothing is promoted when a check fails): Actions → Deploy → Run workflow →
`simulate_smoke_failure = true`.

## Rollback

- Vercel dashboard → Deployments → previous production deployment → **⋯ → Promote** (instant), or
- `uv run python -m scripts.promote <previous deployment URL>` with `VERCEL_TOKEN`, `VERCEL_ORG_ID`
  and `VERCEL_PROJECT_ID` set (promote is the same traffic switch in either direction).

A rollback doesn't undo migrations; that's why migrations are backward-compatible.

## Seeding production (one-off)

Run locally by the owner; the URL is read without echo, so it isn't stored in shell history:

```bash
read -s PROD_DB                    # paste the PROD *direct* connection string
DATABASE_URL="$PROD_DB" uv run alembic upgrade head
DATABASE_URL="$PROD_DB" uv run python -m scripts.seed_cities
DATABASE_URL="$PROD_DB" uv run python -m scripts.load_venues ../private/tour_venues_en.json --publish
unset PROD_DB
```
