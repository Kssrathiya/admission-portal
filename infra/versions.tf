terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }

  # Terraform's record of what it created is kept in GitLab, not on a laptop.
  # The address and password come from TF_HTTP_* variables (see .gitlab-ci.yml).
  backend "http" {}
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  # Bucket names and login domains must be unique across all of AWS,
  # so the account number is added to them.
  unique_name = "${var.project}-${data.aws_caller_identity.current.account_id}"
}
