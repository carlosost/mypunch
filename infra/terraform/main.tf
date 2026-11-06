###############################################################################
# mypunch — Phase 1: cost guardrail + storage.
#
# Deliberately small. Phases 2-5 (CloudFront/MediaConvert, Lambda/API Gateway,
# Aurora, Cognito) are added as modules here once their spikes pass — see
# docs/AWS_MIGRATION_PLAN.md §3.
###############################################################################

provider "aws" {
  region = var.region

  # Every resource gets these automatically — no per-resource tag blocks, and
  # cost reports can be filtered by Project.
  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

# Applied first: the alarm should exist before anything can generate a bill.
module "observability" {
  source             = "./modules/observability"
  project            = var.project
  alert_email        = var.budget_alert_email
  monthly_budget_usd = var.monthly_budget_usd
}

module "storage" {
  source     = "./modules/storage"
  project    = var.project
  account_id = var.account_id
}
