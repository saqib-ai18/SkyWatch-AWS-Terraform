# ---------------------------------------------------------------------------
# SQS — decouples the poller from the detector.
#
# Without this the poller would call the detector synchronously and a slow or
# failing detector would fail the poll itself. With the queue, a poll always
# completes; processing happens on its own schedule and retries on failure.
# ---------------------------------------------------------------------------
resource "aws_sqs_queue" "dlq" {
  name                      = "skywatch-snapshots-dlq"
  message_retention_seconds = 1209600 # 14 days, the max — time to inspect failures
  tags                      = local.tags
}

resource "aws_sqs_queue" "snapshots" {
  name = "skywatch-snapshots"

  # Must be >= the detector's timeout, or SQS re-delivers a message that is
  # still being processed and the work happens twice.
  visibility_timeout_seconds = 180
  message_retention_seconds  = 86400

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })

  tags = local.tags
}

# ---------------------------------------------------------------------------
# SNS — event alert fan-out.
# ---------------------------------------------------------------------------
resource "aws_sns_topic" "alerts" {
  name = "skywatch-alerts"
  tags = local.tags
}

# Only created when var.alert_email is set. AWS sends a confirmation email
# that must be clicked before anything is delivered.
resource "aws_sns_topic_subscription" "email" {
  count = var.alert_email == "" ? 0 : 1

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
