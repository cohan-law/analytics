# Cohan Law analytics

A daily copy of the cohanlegal.com Google Analytics 4 reports in a free Postgres database, kept by a small Python app on Vercel (Hobby plan, personal use).

- **Source:** GA4 property `382946441` (web stream www.cohanlegal.com), through the GA4 Data API. Free, no Google Cloud billing.
- **Database:** Postgres from Neon (free plan, 0.5 GB), added through the Vercel Marketplace.
- **Sign-in to Google:** no key file. Vercel gives each run a short-lived token (OIDC), Google trades it through a workload identity pool in project `analytics-517312`, and the run acts as the `ga-reader` service account, which is only a Viewer on the GA4 property.

## What is stored

One row per day and dimension values, replaced whole each time a day is fetched:

| Table | Per day, by | Numbers |
|---|---|---|
| `ga_daily_traffic` | source, medium, campaign (session) | sessions, users, new users, page views, engaged sessions, key events |
| `ga_landing_pages` | landing page | sessions, users, engaged sessions, key events |
| `ga_events` | event name | event count, users |
| `ga_devices_geo` | device, country, region, city | sessions, users, key events |
| `sync_runs` | each run | days copied, rows, ok or the error |

**Key events** are the events marked as key events in GA4 (Admin → Events), so leads count once their events are marked there. Users are counted by GA4 per row, so adding them up across rows over-counts people who came more than once.

GA4 adjusts the last ~72 hours, so every run fetches again the last 3 days already stored. The first run starts at `BACKFILL_FROM` (default 2023-01-01) and each run copies at most 120 days, so the history fills over a few runs (or call `/api/sync` by hand a few times).

## Endpoints

- `GET /api/sync`: copies new days. Vercel Cron calls it daily at 10:00 UTC with `Authorization: Bearer $CRON_SECRET`.
- `GET /api/report?days=30`: a JSON summary from the database (by day, top sources, campaigns, landing pages, events, last run). Needs `Authorization: Bearer $READ_TOKEN`.

Any other tool (a notebook, Metabase, Looker Studio's Postgres connector) can read the database with Neon's connection string.

## Setup

### 1. Google Cloud (Cloud Shell, project `analytics-517312`, one command at a time)

Replace `VERCEL_TEAM` with your Vercel team slug (the name in vercel.com/VERCEL_TEAM; on a personal account it is your username) and `VERCEL_PROJECT` with the Vercel project name (step 2).

```
gcloud config set project analytics-517312
gcloud services enable analyticsdata.googleapis.com iamcredentials.googleapis.com sts.googleapis.com iam.googleapis.com
gcloud iam service-accounts create ga-reader --display-name="GA4 reader (Vercel)"
gcloud iam workload-identity-pools create vercel --location=global --display-name="Vercel"
gcloud iam workload-identity-pools providers create-oidc vercel --location=global --workload-identity-pool=vercel --issuer-uri="https://oidc.vercel.com/VERCEL_TEAM" --allowed-audiences="https://vercel.com/VERCEL_TEAM" --attribute-mapping="google.subject=assertion.sub,attribute.project=assertion.project,attribute.environment=assertion.environment" --attribute-condition="assertion.project == 'VERCEL_PROJECT' && assertion.environment == 'production'"
gcloud projects describe analytics-517312 --format="value(projectNumber)"
gcloud iam service-accounts add-iam-policy-binding ga-reader@analytics-517312.iam.gserviceaccount.com --role=roles/iam.workloadIdentityUser --member="principalSet://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/vercel/attribute.project/VERCEL_PROJECT"
```

(`PROJECT_NUMBER` is what the `describe` command printed.) Only production runs of that one Vercel project can act as `ga-reader`.

### 2. GA4

GA4 → Admin → **Property access management** → + → add `ga-reader@analytics-517312.iam.gserviceaccount.com` as **Viewer** (untick "Notify by email").

### 3. Vercel

1. **Add New → Project**, import `cohan-law/analytics`. If the Hobby plan does not offer this organization's private repo, deploy from the local clone instead: `vercel link`, then `vercel deploy --prod` (and again after each change).
2. **Storage → Marketplace → Neon** (free) and connect it to the project; it adds `DATABASE_URL`.
3. **Settings → Security → Secure backend access with OIDC federation**: on (team issuer mode).
4. **Settings → Environment Variables** (Production):

   | Name | Value |
   |---|---|
   | `GA4_PROPERTY_ID` | `382946441` |
   | `GCP_PROJECT_NUMBER` | the number from step 1 |
   | `GCP_SERVICE_ACCOUNT` | `ga-reader@analytics-517312.iam.gserviceaccount.com` |
   | `CRON_SECRET` | a long random string (`openssl rand -hex 32`) |
   | `READ_TOKEN` | another long random string |
   | `BACKFILL_FROM` | optional, e.g. `2023-01-01` |

5. Redeploy, then run the first copy:
   ```
   curl -H "Authorization: Bearer $CRON_SECRET" https://<your app>.vercel.app/api/sync
   ```
   It answers with the days copied; repeat until it says `up to date`. Errors are in the answer, in `sync_runs` and in the Vercel logs.

## Development

```
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt pytest
.venv/Scripts/python -m pytest            # database tests need TEST_DATABASE_URL (a throwaway Postgres)
```

No personal data: GA4 holds no names, phones or emails (Google's terms forbid sending them), and nothing here adds any.
