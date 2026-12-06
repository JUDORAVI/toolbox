output "role_arn" {
  description = "Set this as the AWS_ROLE_ARN GitHub secret"
  value       = aws_iam_role.this.arn
}

output "oidc_provider_arn" {
  value = local.oidc_arn
}

output "aws_account_id" {
  value = data.aws_caller_identity.current.account_id
}
