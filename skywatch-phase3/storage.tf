# ---------------------------------------------------------------------------
# Secrets Manager — query config, value set out of band (never in this repo).
# ---------------------------------------------------------------------------
resource "aws_secretsmanager_secret" "config" {
  name        = "skywatch/adsb/config"
  description = "SkyWatch query config: lat/lon/radius, source list, optional api_key. Value set out-of-band."

  recovery_window_in_days = 0
  tags                    = local.tags
}

# ---------------------------------------------------------------------------
# DynamoDB — the time series.
#
# Phase 2 keyed on icao24 alone, so each poll OVERWROTE the previous position
# and no history survived. Adding snapshot_time as the sort key turns the same
# table into a real time series: one row per aircraft per poll, and a Query on
# icao24 with a sort-key range returns that aircraft's track.
#
# TimeIndex (snapshot_day + snapshot_time) answers the other direction:
# "everything seen recently", across all aircraft, without a Scan.
#
# TTL expires rows automatically so the table cannot grow without bound.
# ---------------------------------------------------------------------------
resource "aws_dynamodb_table" "aircraft" {
  name         = "skywatch-aircraft-timeseries"
  billing_mode = "PAY_PER_REQUEST"

  hash_key  = "icao24"
  range_key = "snapshot_time"

  attribute {
    name = "icao24"
    type = "S"
  }
  attribute {
    name = "snapshot_time"
    type = "N"
  }
  attribute {
    name = "snapshot_day"
    type = "S"
  }

  global_secondary_index {
    name            = "TimeIndex"
    hash_key        = "snapshot_day"
    range_key       = "snapshot_time"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  tags = local.tags
}

# ---------------------------------------------------------------------------
# S3 — raw snapshot archive. Also the claim-check store: the poller writes the
# full snapshot here and SQS only carries the key.
# ---------------------------------------------------------------------------
resource "aws_s3_bucket" "archive" {
  bucket        = local.archive_bucket
  force_destroy = true # lab convenience: terraform destroy works with objects present
  tags          = local.tags
}

resource "aws_s3_bucket_public_access_block" "archive" {
  bucket                  = aws_s3_bucket.archive.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "archive" {
  bucket = aws_s3_bucket.archive.id

  rule {
    id     = "expire-raw-snapshots"
    status = "Enabled"

    filter {
      prefix = "snapshots/"
    }

    # Raw snapshots are only needed for replay/debug. Expiring them keeps
    # storage cost at effectively zero.
    expiration {
      days = 7
    }
  }
}
