terraform {
  required_version = ">= 1.17, < 2.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }

  # Local state, gitignored. A GCS backend needs billing on the project (Sandbox has none);
  # HCP Terraform's free tier would work but adds an account for a 4-dataset setup (ADR-0003).
  backend "local" {
    path = "terraform.tfstate"
  }
}

provider "google" {
  project = var.project_id
}
