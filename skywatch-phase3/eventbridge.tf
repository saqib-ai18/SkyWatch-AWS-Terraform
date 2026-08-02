# ---------------------------------------------------------------------------
# The schedule. This is what turns SkyWatch from request-driven into a
# pipeline that accumulates history on its own.
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_event_rule" "poll_schedule" {
  name                = "skywatch-poll-schedule"
  description         = "Triggers the SkyWatch poller"
  schedule_expression = var.schedule_expression
  tags                = local.tags
}

resource "aws_cloudwatch_event_target" "poller" {
  rule      = aws_cloudwatch_event_rule.poll_schedule.name
  target_id = "skywatch-poller"
  arn       = aws_lambda_function.poller.arn
}

# Resource-based policy, not an IAM role — no iam:CreateRole involved.
resource "aws_lambda_permission" "eventbridge_invoke" {
  statement_id  = "AllowEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.poller.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.poll_schedule.arn
}
