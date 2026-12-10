# Cohan Law analytics

Google Analytics 4 data for cohanlegal.com, stored in BigQuery.

GA4 exports its raw events to BigQuery by itself once the property is linked to a Google Cloud project. This repository sets that project up with Terraform and adds a `ga4_reporting` dataset with views for reports:

| View | What it shows |
|---|---|
| `daily_traffic` | Sessions, users, page views and leads per day, by source, medium and campaign (last click) |
| `landing_pages` | Sessions, and sessions with a lead, per day by the page the visit started on |

A lead is any event named in `lead_events` (default `generate_lead`, `form_submit`). Match it to the events the website sends.

No client data belongs here. The website must never send names, phone numbers or emails to GA4 (Google's terms forbid it too).

## Setup

Run in Cloud Shell, one command at a time, with the project ID in place of `PROJECT`.

1. **State bucket** (once):
   ```
   gcloud storage buckets create gs://PROJECT-tfstate --project=PROJECT --location=US --uniform-bucket-level-access --public-access-prevention
   ```
2. **Terraform:**
   ```
   cd infra
   cp analytics.tfvars.example analytics.tfvars   # fill in project_id and ga4_property_id
   terraform init -backend-config="bucket=PROJECT-tfstate"
   terraform apply -var-file=analytics.tfvars
   ```
   This turns on the BigQuery API and creates the `ga4_reporting` dataset.
3. **Link GA4** (someone who is a GA4 admin on the property and Editor or Owner on the project): GA4 → Admin → Product links → **BigQuery links** → Link. Pick the project, the data location (the same as `location`, default US), **Daily** export (add **Streaming** only if same-day data is needed; it costs a little per GB). GA4 creates the dataset `analytics_<property id>` itself and fills it from the next day. Only new data is exported; GA4 does not backfill earlier days.
4. **Views:** when a table `events_YYYYMMDD` shows in `analytics_<property id>` (about 24 hours), set `create_views = true` and apply again.

## Costs

Storage and queries are billed to the project. A site this size stays far inside BigQuery's free tier (10 GB storage and 1 TB of queries a month). The views read every daily table; filter on `day` in reports, and use the raw `events_*` tables with a `_TABLE_SUFFIX` filter for heavy queries.
