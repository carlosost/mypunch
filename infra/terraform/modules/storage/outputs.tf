output "source_bucket" {
  value       = aws_s3_bucket.source.id
  description = "Upload originals here; ObjectCreated triggers ingest (Phase 3)."
}

output "source_bucket_arn" {
  value = aws_s3_bucket.source.arn
}

output "media_bucket" {
  value       = aws_s3_bucket.media.id
  description = "MediaConvert HLS output; CloudFront origin (Phase 2)."
}

output "media_bucket_arn" {
  value = aws_s3_bucket.media.arn
}
