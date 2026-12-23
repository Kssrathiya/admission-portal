variable "project" {
  description = "Prefix for the name of every resource."
  type        = string
  default     = "admission-portal"
}

variable "region" {
  description = "AWS region to deploy to."
  type        = string
  default     = "ca-central-1"
}

variable "sender_email" {
  description = "Address that status emails come from. AWS sends it a link you must click once."
  type        = string
}

variable "alert_email" {
  description = "Address that receives error alarms and budget warnings."
  type        = string
}

variable "monthly_budget_usd" {
  description = "AWS emails you when spending gets close to this amount."
  type        = number
  default     = 5
}
