###############################################################################
# BOOTSTRAP — creates the S3 bucket that stores the MAIN config's remote state.
#
# The chicken-and-egg: Terraform can't keep its state in a bucket that doesn't
# exist yet. So this tiny config runs FIRST with LOCAL state (state file lives
# next to it on disk), creates the bucket, and is then never touched again.
#
# Run once:
#   cd infra/terraform/bootstrap && terraform init && terraform apply
#
# Commit bootstrap/terraform.tfstate? No — it's gitignored. If you lose it, the
# bucket still exists; re-import with `terraform import` or just leave it be.
###############################################################################

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = "mypunch"
      ManagedBy = "terraform-bootstrap"
    }
  }
}

variable "region" {
  type        = string
  default     = "us-east-1"
  description = "CloudFront certificates must live in us-east-1, so the whole stack stays there for simplicity."
}

variable "account_id" {
  type        = string
  description = "AWS account ID — suffixed onto the bucket name because S3 names are globally unique."
}

resource "aws_s3_bucket" "tfstate" {
  bucket = "mypunch-tfstate-${var.account_id}"

  # Protects you from `terraform destroy` nuking your own state store.
  lifecycle {
    prevent_destroy = true
  }
}

# State history is the recovery path when an apply corrupts state.
resource "aws_s3_bucket_versioning" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  versioning_configuration {
    status = "Enabled"
  }
}

# State files contain resource metadata and occasionally secrets.
resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  bucket                  = aws_s3_bucket.tfstate.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Old state versions accumulate forever otherwise.
resource "aws_s3_bucket_lifecycle_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    id     = "expire-noncurrent-state"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

output "state_bucket" {
  value       = aws_s3_bucket.tfstate.id
  description = "Put this in ../backend.tf"
}
