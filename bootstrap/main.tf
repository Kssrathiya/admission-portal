# Run this ONCE from your own computer. It lets your GitLab project deploy to
# your AWS account without storing any AWS password in GitLab.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "gitlab_project" {
  description = "Path of your project, for example kishan/admission-portal"
  type        = string
}

variable "gitlab_url" {
  type    = string
  default = "https://gitlab.com"
}

variable "region" {
  type    = string
  default = "ca-central-1"
}

variable "project" {
  description = "Must match the project variable in infra/."
  type        = string
  default     = "admission-portal"
}

provider "aws" {
  region = var.region
}

data "aws_caller_identity" "current" {}

locals {
  gitlab_host = trimprefix(var.gitlab_url, "https://")
}

# Tells AWS to accept identity tokens signed by GitLab.
resource "aws_iam_openid_connect_provider" "gitlab" {
  url            = var.gitlab_url
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.gitlab.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.gitlab_host}:aud"
      values   = ["sts.amazonaws.com"]
    }
    # Only the main branch of this one project can deploy.
    condition {
      test     = "StringEquals"
      variable = "${local.gitlab_host}:sub"
      values   = ["project_path:${var.gitlab_project}:ref_type:branch:ref:main"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name               = "${var.project}-gitlab-deploy"
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

# Broad access to AWS services, but no control over users and roles.
resource "aws_iam_role_policy_attachment" "services" {
  role       = aws_iam_role.deploy.name
  policy_arn = "arn:aws:iam::aws:policy/PowerUserAccess"
}

# Terraform must also create the two Lambda roles, so allow just those names.
data "aws_iam_policy_document" "lambda_roles" {
  statement {
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:GetRole", "iam:UpdateAssumeRolePolicy",
      "iam:TagRole", "iam:UntagRole", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies",
      "iam:ListInstanceProfilesForRole", "iam:GetRolePolicy", "iam:PutRolePolicy",
      "iam:DeleteRolePolicy", "iam:PassRole",
    ]
    resources = [
      "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project}-api",
      "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project}-notifier",
    ]
  }
}

resource "aws_iam_role_policy" "lambda_roles" {
  name   = "manage-lambda-roles"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.lambda_roles.json
}

output "aws_role_arn" {
  description = "Save this in GitLab as the CI/CD variable AWS_ROLE_ARN."
  value       = aws_iam_role.deploy.arn
}
