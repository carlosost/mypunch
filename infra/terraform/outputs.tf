output "source_bucket" {
  value       = module.storage.source_bucket
  description = "Set STORAGE_SOURCE_BUCKET to this; upload originals here."
}

output "media_bucket" {
  value       = module.storage.media_bucket
  description = "Set STORAGE_MEDIA_BUCKET to this; HLS output lands here."
}

output "next_steps" {
  value = <<-EOT
    Phase 1 complete. Before Phase 2, both spikes must pass:
      #1 HLS playback from private CloudFront (signed cookies vs manifest rewrite)
      #2 SQLAlchemy + Alembic over the Aurora Data API
    See docs/AWS_MIGRATION_PLAN.md §3 and PROJECT_MEMORY.md Q6/Q7.
  EOT
}
