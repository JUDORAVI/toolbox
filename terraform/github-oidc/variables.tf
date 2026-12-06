variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "github_org" {
  description = "GitHub user or organisation"
  type        = string
  default     = "JUDORAVI"
}

variable "github_repo" {
  description = "Repo name, or * for all repos in the owner"
  type        = string
  default     = "*"
}

variable "role_name" {
  description = "IAM role name used by GitHub Actions"
  type        = string
  default     = "github-actions-sre-deploy"
}

variable "create_oidc_provider" {
  description = "Create the GitHub OIDC provider (set false if it already exists)"
  type        = bool
  default     = true
}

variable "oidc_provider_arn" {
  description = "Existing OIDC provider ARN when create_oidc_provider = false"
  type        = string
  default     = ""
}

variable "policy_json" {
  description = "Optional inline IAM policy JSON for the role"
  type        = string
  default     = ""
}

variable "tags" {
  type    = map(string)
  default = {}
}
