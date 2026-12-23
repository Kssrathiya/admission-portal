resource "aws_dynamodb_table" "applications" {
  name         = "${var.project}-applications"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "application_id"

  # Sends every change to the notifier Lambda.
  stream_enabled   = true
  stream_view_type = "NEW_AND_OLD_IMAGES"

  # Only fields used in a key are declared. DynamoDB has no fixed columns.
  dynamic "attribute" {
    for_each = ["application_id", "applicant_id", "status", "created_at", "updated_at"]
    content {
      name = attribute.value
      type = "S"
    }
  }

  # Answers "show me my applications".
  global_secondary_index {
    name            = "by_applicant"
    projection_type = "ALL"

    key_schema {
      attribute_name = "applicant_id"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "created_at"
      key_type       = "RANGE"
    }
  }

  # Answers "show staff everything waiting for review, oldest first".
  global_secondary_index {
    name            = "by_status"
    projection_type = "ALL"

    key_schema {
      attribute_name = "status"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "updated_at"
      key_type       = "RANGE"
    }
  }

  # Allows restoring the table to any second in the last 35 days.
  point_in_time_recovery {
    enabled = true
  }
}
