# ---------------------------------------------------------------------------
# Packaging. Each handler is a single file, so archive_file zips it directly
# and source_code_hash redeploys automatically whenever the code changes.
# ---------------------------------------------------------------------------
data "archive_file" "poller" {
  type        = "zip"
  source_file = "${path.module}/lambda/poller.py"
  output_path = "${path.module}/build/poller.zip"
}

data "archive_file" "detector" {
  type        = "zip"
  source_file = "${path.module}/lambda/detector.py"
  output_path = "${path.module}/build/detector.zip"
}

data "archive_file" "query" {
  type        = "zip"
  source_file = "${path.module}/lambda/query.py"
  output_path = "${path.module}/build/query.zip"
}

# ---------------------------------------------------------------------------
# Poller — EventBridge-triggered. Fetches, archives to S3, enqueues a pointer.
# ---------------------------------------------------------------------------
resource "aws_lambda_function" "poller" {
  function_name = "skywatch-poller"
  description   = "Scheduled fetch with multi-source failover; archives to S3 and enqueues a pointer."

  filename         = data.archive_file.poller.output_path
  source_code_hash = data.archive_file.poller.output_base64sha256

  handler = "poller.lambda_handler"
  runtime = "python3.12"
  role    = data.aws_iam_role.lab_role.arn

  # Three sources x 8s per-source timeout, plus S3/SQS writes.
  timeout     = 45
  memory_size = 256

  environment {
    variables = {
      SECRET_NAME      = aws_secretsmanager_secret.config.name
      ARCHIVE_BUCKET   = aws_s3_bucket.archive.id
      QUEUE_URL        = aws_sqs_queue.snapshots.id
      METRIC_NAMESPACE = "SkyWatch"
    }
  }

  tags = local.tags
}

# ---------------------------------------------------------------------------
# Detector — SQS-triggered. Enriches, classifies, stores, alerts.
# ---------------------------------------------------------------------------
resource "aws_lambda_function" "detector" {
  function_name = "skywatch-detector"
  description   = "Consumes snapshot pointers, enriches and classifies, writes the time series, publishes alerts."

  filename         = data.archive_file.detector.output_path
  source_code_hash = data.archive_file.detector.output_base64sha256

  handler = "detector.lambda_handler"
  runtime = "python3.12"
  role    = data.aws_iam_role.lab_role.arn

  # Must stay under the queue's visibility timeout (180s).
  timeout     = 120
  memory_size = 512

  environment {
    variables = {
      TABLE_NAME       = aws_dynamodb_table.aircraft.name
      TOPIC_ARN        = aws_sns_topic.alerts.arn
      TTL_DAYS         = tostring(var.ttl_days)
      METRIC_NAMESPACE = "SkyWatch"
    }
  }

  tags = local.tags
}

# Wires the queue to the detector. Batch size 1 keeps a poison message from
# taking a whole batch of good snapshots down with it.
resource "aws_lambda_event_source_mapping" "sqs_to_detector" {
  event_source_arn                   = aws_sqs_queue.snapshots.arn
  function_name                      = aws_lambda_function.detector.arn
  batch_size                         = 1
  maximum_batching_window_in_seconds = 0
}

# ---------------------------------------------------------------------------
# Query — the read path behind API Gateway.
# ---------------------------------------------------------------------------
resource "aws_lambda_function" "query" {
  function_name = "skywatch-query"
  description   = "Analytics read API over the DynamoDB time series."

  filename         = data.archive_file.query.output_path
  source_code_hash = data.archive_file.query.output_base64sha256

  handler = "query.lambda_handler"
  runtime = "python3.12"
  role    = data.aws_iam_role.lab_role.arn

  timeout     = 30
  memory_size = 256

  environment {
    variables = {
      TABLE_NAME = aws_dynamodb_table.aircraft.name
      TIME_INDEX = "TimeIndex"
    }
  }

  tags = local.tags
}
