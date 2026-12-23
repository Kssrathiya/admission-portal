data "archive_file" "backend" {
  type        = "zip"
  source_dir  = "${path.module}/../backend"
  output_path = "${path.module}/build/backend.zip"
  excludes    = ["tests/**", "**/__pycache__/**", ".pytest_cache/**", ".ruff_cache/**", ".venv/**", ".coverage", "coverage.xml", "report.xml", "pyproject.toml", "requirements-dev.txt"]
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# ---------- API function ----------

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${var.project}-api"
  retention_in_days = 14
}

resource "aws_iam_role" "api" {
  name               = "${var.project}-api"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

# Exactly what the API needs and nothing more. Note there is no delete anywhere.
data "aws_iam_policy_document" "api" {
  statement {
    sid       = "Applications"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.applications.arn]
  }
  statement {
    sid       = "ApplicationIndexes"
    actions   = ["dynamodb:Query"]
    resources = ["${aws_dynamodb_table.applications.arn}/index/*"]
  }
  statement {
    sid       = "Documents"
    actions   = ["s3:PutObject", "s3:GetObject", "s3:GetObjectVersion"]
    resources = ["${aws_s3_bucket.documents.arn}/*"]
  }
  statement {
    # Without this, S3 answers "forbidden" instead of "not found" for a missing file.
    sid       = "TellMissingFromForbidden"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.documents.arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "least-privilege"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_lambda_function" "api" {
  function_name    = "${var.project}-api"
  role             = aws_iam_role.api.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "portal.api.handler"
  filename         = data.archive_file.backend.output_path
  source_code_hash = data.archive_file.backend.output_base64sha256
  memory_size      = 512
  timeout          = 10

  environment {
    variables = {
      TABLE_NAME       = aws_dynamodb_table.applications.name
      DOCUMENTS_BUCKET = aws_s3_bucket.documents.bucket
    }
  }

  depends_on = [aws_cloudwatch_log_group.api, aws_iam_role_policy.api]
}

# ---------- Email function ----------

resource "aws_cloudwatch_log_group" "notifier" {
  name              = "/aws/lambda/${var.project}-notifier"
  retention_in_days = 14
}

resource "aws_iam_role" "notifier" {
  name               = "${var.project}-notifier"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

data "aws_iam_policy_document" "notifier" {
  statement {
    sid       = "ReadChanges"
    actions   = ["dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:DescribeStream"]
    resources = [aws_dynamodb_table.applications.stream_arn]
  }
  statement {
    sid       = "FindStreams"
    actions   = ["dynamodb:ListStreams"]
    resources = ["*"] # AWS does not allow narrowing this action.
  }
  statement {
    # While SES is in its test mode, AWS also checks the recipient's identity.
    sid       = "SendEmail"
    actions   = ["ses:SendEmail"]
    resources = ["arn:aws:ses:${var.region}:${data.aws_caller_identity.current.account_id}:identity/*"]
    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [var.sender_email]
    }
  }
  statement {
    sid       = "ParkFailures"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.failed_emails.arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.notifier.arn}:*"]
  }
}

resource "aws_iam_role_policy" "notifier" {
  name   = "least-privilege"
  role   = aws_iam_role.notifier.id
  policy = data.aws_iam_policy_document.notifier.json
}

resource "aws_lambda_function" "notifier" {
  function_name    = "${var.project}-notifier"
  role             = aws_iam_role.notifier.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "portal.notifier.handler"
  filename         = data.archive_file.backend.output_path
  source_code_hash = data.archive_file.backend.output_base64sha256
  memory_size      = 256
  timeout          = 30

  environment {
    variables = {
      SENDER_EMAIL = var.sender_email
    }
  }

  depends_on = [aws_cloudwatch_log_group.notifier, aws_iam_role_policy.notifier]
}

resource "aws_lambda_event_source_mapping" "notifier" {
  event_source_arn        = aws_dynamodb_table.applications.stream_arn
  function_name           = aws_lambda_function.notifier.arn
  starting_position       = "LATEST"
  batch_size              = 10
  maximum_retry_attempts  = 3
  function_response_types = ["ReportBatchItemFailures"]

  # After 3 retries, details of the failure go to a queue instead of being lost.
  destination_config {
    on_failure {
      destination_arn = aws_sqs_queue.failed_emails.arn
    }
  }
}

resource "aws_sqs_queue" "failed_emails" {
  name                      = "${var.project}-failed-emails"
  message_retention_seconds = 1209600 # 14 days
}

resource "aws_sesv2_email_identity" "sender" {
  email_identity = var.sender_email
}
