variable "project_id" {
  description = "Google Cloud project that receives the GA4 export."
  type        = string
}

variable "ga4_property_id" {
  description = "GA4 property ID (numbers only; GA4 Admin > Property details). The export dataset is analytics_<this>."
  type        = string
}

variable "location" {
  description = "BigQuery location. Must match the location chosen when linking GA4 (README step 3)."
  type        = string
  default     = "US"
}

variable "reporting_dataset" {
  description = "Dataset for the views."
  type        = string
  default     = "ga4_reporting"
}

variable "lead_events" {
  description = "GA4 event names that count as a lead (form sent, call click...)."
  type        = list(string)
  default     = ["generate_lead", "form_submit"]
}

variable "readers" {
  description = "Who can query the reporting views, e.g. [\"user:someone@cohanlegal.com\", \"group:marketing@cohanlegal.com\"]."
  type        = list(string)
  default     = []
}

variable "create_views" {
  description = "true once the first daily export table (events_YYYYMMDD) exists."
  type        = bool
  default     = false
}
