# Google Analytics 4 data in BigQuery.
#
# GA4 writes its own dataset (analytics_<property id>) once a GA4 admin links the
# property to this project (README, step 3). This file prepares the project for
# that link and adds a "reporting" dataset with views over the export, so reports
# never have to read the raw tables directly.

terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
  # State lives in a bucket in the same project (README, step 1):
  #   terraform init -backend-config="bucket=<project id>-tfstate"
  backend "gcs" {
    prefix = "analytics"
  }
}

provider "google" {
  project = var.project_id
}

resource "google_project_service" "apis" {
  for_each           = toset(["bigquery.googleapis.com", "bigquerystorage.googleapis.com"])
  service            = each.key
  disable_on_destroy = false
}

# Views and saved summaries live here, next to the GA4 export (same location).
resource "google_bigquery_dataset" "reporting" {
  dataset_id    = var.reporting_dataset
  friendly_name = "GA4 reporting"
  description   = "Views over the GA4 export (analytics_${var.ga4_property_id}). Managed by Terraform in cohan-law/analytics."
  location      = var.location

  delete_contents_on_destroy = false
  labels = {
    app = "analytics"
  }

  depends_on = [google_project_service.apis]
}

# Read access for people who build reports (Looker Studio, Sheets, the platform).
resource "google_bigquery_dataset_iam_member" "readers" {
  for_each   = toset(var.readers)
  dataset_id = google_bigquery_dataset.reporting.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = each.key
}

resource "google_project_iam_member" "readers_jobs" {
  for_each = toset(var.readers)
  project  = var.project_id
  role     = "roles/bigquery.jobUser"
  member   = each.key
}

locals {
  export = "`${var.project_id}.analytics_${var.ga4_property_id}.events_*`"
  leads  = join(", ", [for e in var.lead_events : "'${e}'"])
}

# The views need at least one export table to exist, so they are created only
# after the first daily export has arrived (create_views = true, README step 4).
resource "google_bigquery_table" "daily_traffic" {
  count               = var.create_views ? 1 : 0
  dataset_id          = google_bigquery_dataset.reporting.dataset_id
  table_id            = "daily_traffic"
  deletion_protection = false
  description         = "Sessions, users, page views and leads per day and source / medium / campaign (last click)."

  view {
    use_legacy_sql = false
    query          = <<-SQL
      WITH ev AS (
        SELECT
          PARSE_DATE('%Y%m%d', event_date) AS day,
          user_pseudo_id,
          (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS session_id,
          event_name,
          IFNULL(session_traffic_source_last_click.manual_campaign.source, '(direct)') AS source,
          IFNULL(session_traffic_source_last_click.manual_campaign.medium, '(none)') AS medium,
          IFNULL(session_traffic_source_last_click.manual_campaign.campaign_name, '(not set)') AS campaign
        FROM ${local.export}
      )
      SELECT
        day, source, medium, campaign,
        COUNT(DISTINCT CONCAT(user_pseudo_id, '.', CAST(session_id AS STRING))) AS sessions,
        COUNT(DISTINCT user_pseudo_id) AS users,
        COUNTIF(event_name = 'page_view') AS page_views,
        COUNTIF(event_name IN (${local.leads})) AS leads
      FROM ev
      GROUP BY day, source, medium, campaign
    SQL
  }
}

resource "google_bigquery_table" "landing_pages" {
  count               = var.create_views ? 1 : 0
  dataset_id          = google_bigquery_dataset.reporting.dataset_id
  table_id            = "landing_pages"
  deletion_protection = false
  description         = "Sessions and leads per day by the page the session started on (query string removed)."

  view {
    use_legacy_sql = false
    query          = <<-SQL
      WITH ev AS (
        SELECT
          PARSE_DATE('%Y%m%d', event_date) AS day,
          CONCAT(user_pseudo_id, '.', CAST((SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS STRING)) AS session,
          event_name,
          REGEXP_REPLACE((SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location'), r'[?#].*$', '') AS page
        FROM ${local.export}
      ),
      starts AS (
        SELECT day, session, ANY_VALUE(page) AS landing_page
        FROM ev WHERE event_name = 'session_start'
        GROUP BY day, session
      ),
      lead_sessions AS (
        SELECT DISTINCT session FROM ev WHERE event_name IN (${local.leads})
      )
      SELECT
        s.day, s.landing_page,
        COUNT(*) AS sessions,
        COUNTIF(l.session IS NOT NULL) AS sessions_with_lead
      FROM starts s LEFT JOIN lead_sessions l USING (session)
      GROUP BY s.day, s.landing_page
    SQL
  }
}
