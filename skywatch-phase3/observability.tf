# ---------------------------------------------------------------------------
# Log groups declared explicitly so retention is bounded. Left implicit,
# Lambda creates them with retention "never expire" and logs accrue forever.
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "poller" {
  name              = "/aws/lambda/${aws_lambda_function.poller.function_name}"
  retention_in_days = 7
  tags              = local.tags
}

resource "aws_cloudwatch_log_group" "detector" {
  name              = "/aws/lambda/${aws_lambda_function.detector.function_name}"
  retention_in_days = 7
  tags              = local.tags
}

resource "aws_cloudwatch_log_group" "query" {
  name              = "/aws/lambda/${aws_lambda_function.query.function_name}"
  retention_in_days = 7
  tags              = local.tags
}

# ---------------------------------------------------------------------------
# Alarms — the three failures actually worth waking up for.
# ---------------------------------------------------------------------------

# 1. The poller is erroring (all sources down, bad config, missing secret).
resource "aws_cloudwatch_metric_alarm" "poller_errors" {
  alarm_name          = "skywatch-poller-errors"
  alarm_description   = "Poller Lambda failed twice in a row - likely all data sources unreachable."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 2
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  dimensions    = { FunctionName = aws_lambda_function.poller.function_name }
  alarm_actions = [aws_sns_topic.alerts.arn]
  tags          = local.tags
}

# 2. Anything in the DLQ means snapshots were dropped after 3 attempts.
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "skywatch-dlq-not-empty"
  alarm_description   = "Messages landed in the dead letter queue - the detector is failing repeatedly."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"

  dimensions    = { QueueName = aws_sqs_queue.dlq.name }
  alarm_actions = [aws_sns_topic.alerts.arn]
  tags          = local.tags
}

# 3. Ingestion has gone silent - the pipeline is up but no data is arriving.
#    This is the one that would have caught the adsb.lol block immediately.
resource "aws_cloudwatch_metric_alarm" "no_aircraft_ingested" {
  alarm_name          = "skywatch-no-data-ingested"
  alarm_description   = "No aircraft stored in 15 minutes - the pipeline is running but ingesting nothing."
  namespace           = "SkyWatch"
  metric_name         = "AircraftStored"
  statistic           = "Sum"
  period              = 900
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching" # no data points at all is itself the failure

  alarm_actions = [aws_sns_topic.alerts.arn]
  tags          = local.tags
}

# ---------------------------------------------------------------------------
# Dashboard — one screen for the whole pipeline.
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_dashboard" "skywatch" {
  dashboard_name = "SkyWatch"

  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric", x = 0, y = 0, width = 12, height = 6,
        properties = {
          title  = "Ingestion",
          region = "us-east-1",
          view   = "timeSeries",
          metrics = [
            ["SkyWatch", "AircraftFetched"],
            ["SkyWatch", "AircraftStored"],
          ]
        }
      },
      {
        type = "metric", x = 12, y = 0, width = 12, height = 6,
        properties = {
          title  = "Events detected",
          region = "us-east-1",
          view   = "timeSeries",
          metrics = [
            ["SkyWatch", "EventsDetected"],
            ["SkyWatch", "HighSeverityEvents"],
          ]
        }
      },
      {
        type = "metric", x = 0, y = 6, width = 12, height = 6,
        properties = {
          title  = "Source health",
          region = "us-east-1",
          view   = "timeSeries",
          metrics = [
            ["SkyWatch", "PollSuccess"],
            ["SkyWatch", "PollFailure"],
            ["SkyWatch", "SourceFailure"],
          ]
        }
      },
      {
        type = "metric", x = 12, y = 6, width = 12, height = 6,
        properties = {
          title  = "Queue depth",
          region = "us-east-1",
          view   = "timeSeries",
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.snapshots.name],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.dlq.name],
          ]
        }
      },
    ]
  })
}
