###############################################################################
# Two buckets, two very different jobs (ADR-015).
#
#   source : originals you upload by hand. Versioned — these are irreplaceable
#            training footage. An ObjectCreated event here triggers ingest.
#   media  : HLS output from MediaConvert. NOT versioned — every byte is
#            reproducible by re-running a transcode, so versioning would only
#            cost money. Served through CloudFront only; never public.
#
# The CloudFront OAC bucket policy on `media` is added in Phase 2, when the
# distribution exists to reference. Until then both buckets are fully private.
###############################################################################

locals {
  source_bucket = "${var.project}-source-${var.account_id}"
  media_bucket  = "${var.project}-media-${var.account_id}"
}

# ----------------------------------------------------------------- source ---

resource "aws_s3_bucket" "source" {
  bucket = local.source_bucket
}

resource "aws_s3_bucket_versioning" "source" {
  bucket = aws_s3_bucket.source.id
  versioning_configuration {
    status = "Enabled" # originals are irreplaceable
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "source" {
  bucket = aws_s3_bucket.source.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "source" {
  bucket                  = aws_s3_bucket.source.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "source" {
  bucket = aws_s3_bucket.source.id
  rule {
    id     = "tidy-uploads"
    status = "Enabled"
    filter {}
    # A failed multipart upload of a 2 GB video otherwise bills forever, invisibly.
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
    noncurrent_version_expiration {
      noncurrent_days = 180
    }
  }
}

# ------------------------------------------------------------------ media ---

resource "aws_s3_bucket" "media" {
  bucket = local.media_bucket
}

resource "aws_s3_bucket_server_side_encryption_configuration" "media" {
  bucket = aws_s3_bucket.media.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "media" {
  bucket                  = aws_s3_bucket.media.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "media" {
  bucket = aws_s3_bucket.media.id
  rule {
    id     = "tidy-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

# CORS: AVPlayer fetches the playlist and every segment. Same-origin through
# CloudFront in production, but this keeps browser-based debugging possible.
resource "aws_s3_bucket_cors_configuration" "media" {
  bucket = aws_s3_bucket.media.id
  cors_rule {
    allowed_methods = ["GET", "HEAD"]
    allowed_origins = ["*"]
    allowed_headers = ["*"]
    expose_headers  = ["Content-Length", "Content-Range"]
    max_age_seconds = 3600
  }
}
