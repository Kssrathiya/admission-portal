# The web pages. Unlike the original project, this bucket is private too:
# visitors go through CloudFront, which adds HTTPS and security headers.
resource "aws_s3_bucket" "website" {
  bucket        = "${local.unique_name}-website"
  force_destroy = true # Safe: every file here is also in Git.
}

resource "aws_s3_bucket_public_access_block" "website" {
  bucket                  = aws_s3_bucket.website.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

locals {
  site_url     = "https://${aws_cloudfront_distribution.website.domain_name}"
  website_dir  = "${path.module}/../frontend"
  content_type = { html = "text/html", css = "text/css", js = "text/javascript", svg = "image/svg+xml", woff2 = "font/woff2", jpg = "image/jpeg" }
}

resource "aws_s3_object" "website" {
  # config.js is generated below. The copy in Git is for running on a laptop.
  for_each = setsubtract(fileset(local.website_dir, "*.{html,css,js,svg,woff2,jpg}"), ["config.js"])

  bucket        = aws_s3_bucket.website.id
  key           = each.value
  source        = "${local.website_dir}/${each.value}"
  etag          = filemd5("${local.website_dir}/${each.value}")
  content_type  = local.content_type[reverse(split(".", each.value))[0]]
  cache_control = "no-cache" # Always check for a newer version after a deploy.
}

resource "aws_s3_object" "config" {
  bucket        = aws_s3_bucket.website.id
  key           = "config.js"
  content_type  = "text/javascript"
  cache_control = "no-cache"
  content = "export const config = ${jsonencode({
    apiUrl   = aws_apigatewayv2_api.api.api_endpoint
    loginUrl = local.login_url
    clientId = aws_cognito_user_pool_client.web.id
  })};\n"
}

# CloudFront signs its requests to S3, and the bucket accepts only those.
resource "aws_cloudfront_origin_access_control" "website" {
  name                              = "${var.project}-website"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_iam_policy_document" "website" {
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.website.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.website.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "website" {
  bucket     = aws_s3_bucket.website.id
  policy     = data.aws_iam_policy_document.website.json
  depends_on = [aws_s3_bucket_public_access_block.website]
}

resource "aws_cloudfront_response_headers_policy" "security" {
  name = "${var.project}-security"

  security_headers_config {
    content_security_policy {
      override = true
      # The browser may only run our own scripts and talk to these addresses.
      content_security_policy = join("; ", [
        "default-src 'self'",
        "connect-src 'self' https://*.execute-api.${var.region}.amazonaws.com https://${local.unique_name}.auth.${var.region}.amazoncognito.com https://${aws_s3_bucket.documents.bucket}.s3.${var.region}.amazonaws.com",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
      ])
    }
    strict_transport_security {
      override                   = true
      access_control_max_age_sec = 31536000
    }
    content_type_options {
      override = true
    }
    referrer_policy {
      override        = true
      referrer_policy = "no-referrer"
    }
  }
}

data "aws_cloudfront_cache_policy" "optimized" {
  name = "Managed-CachingOptimized"
}

resource "aws_cloudfront_distribution" "website" {
  enabled             = true
  default_root_object = "index.html"
  price_class         = "PriceClass_100" # North America and Europe, the cheapest option

  origin {
    origin_id                = "website"
    domain_name              = aws_s3_bucket.website.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.website.id
  }

  default_cache_behavior {
    target_origin_id           = "website"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
