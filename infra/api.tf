resource "aws_apigatewayv2_api" "api" {
  name          = var.project
  protocol_type = "HTTP"

  # Only our own website may call the API from a browser.
  cors_configuration {
    allow_origins = [local.site_url]
    allow_methods = ["GET", "POST", "PUT"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 3600
  }
}

# Checks the Cognito token before any of our code runs.
resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.api.id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.users.id}"
    audience = [aws_cognito_user_pool_client.web.id]
  }
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

# These match ROUTES in backend/portal/api.py exactly.
resource "aws_apigatewayv2_route" "routes" {
  for_each = toset([
    "POST /applications",
    "GET /applications",
    "GET /applications/{id}",
    "PUT /applications/{id}",
    "POST /applications/{id}/documents",
    "GET /applications/{id}/documents/{doc_type}",
    "POST /applications/{id}/submit",
    "GET /admin/applications",
    "POST /admin/applications/{id}/status",
  ])

  api_id             = aws_apigatewayv2_api.api.id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
}

resource "aws_apigatewayv2_stage" "live" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true

  # A ceiling on traffic, so a bot cannot run up the bill.
  default_route_settings {
    throttling_rate_limit  = 20
    throttling_burst_limit = 40
  }
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}
