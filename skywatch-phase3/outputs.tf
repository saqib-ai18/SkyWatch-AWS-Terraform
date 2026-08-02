output "api_base_url" {
  description = "Base URL of the analytics API"
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "endpoints" {
  description = "Every route on the analytics API"
  value = {
    aircraft    = "${aws_apigatewayv2_api.http.api_endpoint}/aircraft"
    track       = "${aws_apigatewayv2_api.http.api_endpoint}/aircraft/{icao24}"
    stats       = "${aws_apigatewayv2_api.http.api_endpoint}/stats?minutes=60"
    emergencies = "${aws_apigatewayv2_api.http.api_endpoint}/emergencies?minutes=120"
    health      = "${aws_apigatewayv2_api.http.api_endpoint}/health"
  }
}

output "secret_name" {
  description = "Set this secret's value out of band before the first poll"
  value       = aws_secretsmanager_secret.config.name
}

output "poller_function_name" { value = aws_lambda_function.poller.function_name }
output "detector_function_name" { value = aws_lambda_function.detector.function_name }
output "table_name" { value = aws_dynamodb_table.aircraft.name }
output "archive_bucket" { value = aws_s3_bucket.archive.id }
output "queue_url" { value = aws_sqs_queue.snapshots.id }
output "dlq_url" { value = aws_sqs_queue.dlq.id }
output "alerts_topic_arn" { value = aws_sns_topic.alerts.arn }
output "schedule" { value = aws_cloudwatch_event_rule.poll_schedule.schedule_expression }

output "lambda_execution_role_arn" {
  description = "Should end in /LabRole"
  value       = data.aws_iam_role.lab_role.arn
}

output "dashboard_url" {
  value = "https://console.aws.amazon.com/cloudwatch/home?region=us-east-1#dashboards:name=${aws_cloudwatch_dashboard.skywatch.dashboard_name}"
}
