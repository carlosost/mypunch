# mypunch — Infrastructure (Terraform)

Implements `docs/AWS_MIGRATION_PLAN.md`. Decisions live in `docs/PROJECT_MEMORY.md`
(ADR-011 … ADR-016). **Console changes are drift, never a deployment method** (ADR-016).

---

## ⚠️ Blocker on account 118167167817 (verified 2026-09-08)

The connected account is inside AWS Organization `o-vf4k6i8kwy` (management account
`360289919973`), and Service Control Policy **`p-df5yhmjp`** explicitly denies most of
what this plan needs. An SCP overrides identity permissions — the role is called
`AccountFullAccessRole`, and it still can't create an S3 bucket.

Verified by probing each service directly:

| Service | Status |
|---|---|
| S3 `CreateBucket` | ❌ SCP deny (read/list is allowed) |
| RDS / Aurora | ❌ SCP deny |
| Lambda | ❌ SCP deny |
| API Gateway | ❌ SCP deny |
| Cognito | ❌ SCP deny |
| MediaConvert | ❌ SCP deny |
| DynamoDB | ❌ SCP deny |
| EventBridge | ❌ SCP deny |
| ECR | ❌ SCP deny |
| SSM Parameter Store | ❌ SCP deny |
| CloudFront, ACM, Route 53, CloudWatch Logs, Budgets, IAM | ✅ allowed |

The deny is **service-scoped, not region-scoped** — confirmed identical in `us-east-1`,
`us-west-2`, `eu-west-1`, `sa-east-1`, so switching regions does not help.

**To unblock, one of:**
1. Use a personal AWS account outside this Organization (fastest).
2. Have the Organization admin amend SCP `p-df5yhmjp` for this account.

The Terraform below is account-agnostic — `account_id` is a variable, so it applies
unchanged to whichever account you use.

---

## Layout

```
infra/terraform/
├── bootstrap/          # run ONCE, local state → creates the state bucket
├── backend.tf          # remote state config (points at the bootstrap bucket)
├── main.tf             # module wiring
├── variables.tf        # inputs
├── outputs.tf          # bucket names + next steps
└── modules/
    ├── observability/  # budget alarm — applied before anything billable
    └── storage/        # source + media buckets
```

## Prerequisites

```bash
brew install terraform     # needs >= 1.10 for S3 native state locking
aws configure              # or export AWS_PROFILE
aws sts get-caller-identity   # confirm the right account before applying
```

## First run

```bash
# 1. State backend (once per account). Uses local state by design.
cd infra/terraform/bootstrap
terraform init
terraform apply -var="account_id=<YOUR_ACCOUNT_ID>"

# 2. If your account ID differs from 118167167817, update the bucket name in
#    ../backend.tf — backend blocks cannot use variables.

# 3. Main config
cd ..
cp terraform.tfvars.example terraform.tfvars   # fill in account_id + email
terraform init
terraform plan      # READ THIS. Never apply a plan you haven't read.
terraform apply
```

Confirm the budget alert email — AWS sends a subscription confirmation; an unconfirmed
alert is not an alert.

## What Phase 1 creates

| Resource | Cost |
|---|---|
| Budget + 3 notifications (50% actual, 100% actual, 100% forecast) | free |
| `mypunch-source-<account>` — versioned, private, originals | ~$0 empty |
| `mypunch-media-<account>` — private, HLS output | ~$0 empty |
| State bucket (bootstrap) | pennies |

Nothing here runs continuously, so idle cost is effectively zero.

## What Phase 1 deliberately does NOT create

Aurora, Lambda, API Gateway, CloudFront, MediaConvert and Cognito are **gated behind the
two spikes** in the plan (§3, Phase 0). Building infrastructure before the two open
technical questions are answered is how you end up with a stack shaped around an
assumption that turned out to be false.

## Guardrails when adding Phases 2+

Re-read the cost traps in the plan (§4) at every `terraform plan`. If a diff introduces a
NAT Gateway, an always-on RDS instance, RDS Proxy, a Fargate service, or a log group
without `retention_in_days`, stop — the ~$2–5/month model is gone and ADR-011's premise
with it.
