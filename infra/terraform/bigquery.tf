locals {
  # 60 days, the value the Sandbox enforces (docs.cloud.google.com/bigquery/docs/sandbox, 2026-12-14).
  sandbox_expiration_ms = 60 * 24 * 60 * 60 * 1000
}

resource "google_bigquery_dataset" "this" {
  for_each = var.datasets

  dataset_id    = each.key
  friendly_name = each.key
  description   = each.value.description
  location      = var.location

  # Integer-range partitions have no partition expiration, so raw and marts survive this as long as
  # the table itself does; table expiration is handled by `psa bq-rehydrate` (runbook).
  default_table_expiration_ms     = var.sandbox ? local.sandbox_expiration_ms : null
  default_partition_expiration_ms = var.sandbox ? local.sandbox_expiration_ms : null
  delete_contents_on_destroy      = each.value.delete_contents_on_destroy

  labels = {
    project    = "psa"
    layer      = each.key
    managed_by = "terraform"
  }

  depends_on = [google_project_service.this]
}
