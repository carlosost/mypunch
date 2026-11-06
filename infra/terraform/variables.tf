variable "region" {
  type        = string
  default     = "us-east-1"
  description = "CloudFront certs must be in us-east-1; keeping everything there avoids a second provider alias."
}

variable "account_id" {
  type        = string
  description = "AWS account ID — used to make S3 bucket names globally unique."
}

variable "project" {
  type        = string
  default     = "mypunch"
  description = "Name prefix and tag applied to every resource."
}

variable "environment" {
  type        = string
  default     = "prod"
  description = "Single environment for now; the value is in the state key so a second one is additive."
}

variable "budget_alert_email" {
  type        = string
  description = "Where cost alerts go. Set in terraform.tfvars (gitignored) — never commit a real address."
}

variable "monthly_budget_usd" {
  type        = number
  default     = 15
  description = <<-EOT
    Hard-stop signal, not a target. The plan models ~$2-5/month, so $15 means
    something is wrong — most likely one of the documented traps: a NAT Gateway
    (~$32/mo), an idle RDS instance, RDS Proxy, or log retention left unbounded.
  EOT
}
