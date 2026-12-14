variable "project_id" {
  description = "GCP project with the BigQuery Sandbox (no billing account)."
  type        = string
}

variable "location" {
  description = "BigQuery location for all datasets."
  type        = string
  default     = "EU"
}

variable "datasets" {
  description = "Datasets and their purpose. Names match the dbt schemas (dbt/macros/generate_schema_name.sql)."
  type = map(object({
    description                = string
    delete_contents_on_destroy = bool
  }))
  default = {
    raw = {
      description                = "Bronze partitions loaded by load jobs (psa load bigquery). Rebuildable only from local bronze."
      delete_contents_on_destroy = false
    }
    staging = {
      description                = "dbt staging views over raw."
      delete_contents_on_destroy = true
    }
    intermediate = {
      description                = "dbt intermediate views (SCD2 versions, FX joins)."
      delete_contents_on_destroy = true
    }
    marts = {
      description                = "dbt Kimball marts (tables, integer-range partitioned and clustered)."
      delete_contents_on_destroy = true
    }
    ops = {
      description                = "Pipeline run metadata (ingest runs) loaded by load jobs."
      delete_contents_on_destroy = false
    }
  }
}

variable "sandbox" {
  description = <<-EOT
    True while the project has no billing account. BigQuery then forces a 60-day default table and
    partition expiration on every dataset; declaring it keeps `terraform plan` clean. Set false after
    upgrading to remove the expiration.
  EOT
  type        = bool
  default     = true
}

variable "github_repository" {
  description = "owner/repo allowed to impersonate the loader through Workload Identity Federation. Null disables WIF."
  type        = string
  default     = null

  validation {
    condition     = var.github_repository == null || can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "github_repository must look like owner/repo."
  }
}
