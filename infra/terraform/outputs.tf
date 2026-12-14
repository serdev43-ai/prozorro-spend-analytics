output "loader_service_account" {
  description = "Service account email for GitHub Actions (google-github-actions/auth service_account)."
  value       = google_service_account.loader.email
}

output "workload_identity_provider" {
  description = "Full provider name for google-github-actions/auth workload_identity_provider."
  value       = local.wif_enabled ? google_iam_workload_identity_pool_provider.github[0].name : null
}

output "datasets" {
  description = "Dataset ids created."
  value       = sort([for d in google_bigquery_dataset.this : d.dataset_id])
}
