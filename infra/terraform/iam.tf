# Least privilege: run jobs in the project, edit data only in the pipeline's datasets.
resource "google_service_account" "loader" {
  account_id   = "psa-loader"
  display_name = "Prozorro Spend Analytics loader and dbt runner"
  description  = "Load jobs into raw/ops and dbt builds into staging/intermediate/marts."

  depends_on = [google_project_service.this]
}

resource "google_project_iam_member" "loader_job_user" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.loader.email}"
}

resource "google_bigquery_dataset_iam_member" "loader_data_editor" {
  for_each = google_bigquery_dataset.this

  dataset_id = each.value.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.loader.email}"
}
