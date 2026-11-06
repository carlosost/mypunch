###############################################################################
# Remote state. The bucket is created by ../bootstrap (run that first).
#
# `use_lockfile = true` uses S3 conditional writes for state locking — since
# Terraform 1.10 this replaces the old DynamoDB lock table, which is one less
# resource to pay for and maintain (and DynamoDB is SCP-denied on this account
# anyway — see README).
#
# Bucket name is hardcoded here because backend blocks cannot use variables.
###############################################################################

terraform {
  backend "s3" {
    bucket       = "mypunch-tfstate-118167167817"
    key          = "mypunch/prod/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}
