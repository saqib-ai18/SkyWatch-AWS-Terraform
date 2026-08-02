# ---------------------------------------------------------------------------
# Public read API. Routes are explicit so the URL surface is documented in
# code rather than everything falling through a catch-all.
# ---------------------------------------------------------------------------
resource "aws_apigatewayv2_api" "http" {
  name          = "skywatch-analytics-api"
  protocol_type = "HTTP"
  tags          = local.tags
}

resource "aws_apigatewayv2_integration" "query" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.query.invoke_arn
  integration_method     = "POST"
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "routes" {
  for_each = toset([
    "GET /aircraft",
    "GET /aircraft/{icao24}",
    "GET /stats",
    "GET /emergencies",
    "GET /health",
  ])

  api_id    = aws_apigatewayv2_api.http.id
  route_key = each.value
  target    = "integrations/${aws_apigatewayv2_integration.query.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true

  # The endpoint is public and unauthenticated: cap the blast radius at the
  # front door so a burst cannot fan out into unbounded Lambda and DynamoDB
  # usage. (Carried over from the Phase 2 review finding.)
  default_route_settings {
    throttling_rate_limit  = 10
    throttling_burst_limit = 20
  }

  tags = local.tags
}

resource "aws_lambda_permission" "apigw_invoke" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.query.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}
