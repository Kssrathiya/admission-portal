output "website_url" {
  description = "Open this in your browser."
  value       = local.site_url
}

output "user_pool_id" {
  description = "Needed to add someone to the admins group."
  value       = aws_cognito_user_pool.users.id
}

output "api_url" {
  value = aws_apigatewayv2_api.api.api_endpoint
}
