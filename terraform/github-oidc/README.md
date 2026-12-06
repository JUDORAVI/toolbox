# GitHub OIDC role

Creates the AWS OIDC provider and an IAM role that GitHub Actions can assume
without long-lived keys.

```bash
cd terraform/github-oidc
terraform init
terraform apply -var="github_repo=*"          # shared role for all repos
# or: terraform apply -var="github_repo=sre-slo-forge"
```

Copy the `role_arn` output into the repo secret `AWS_ROLE_ARN`.

Attach deployment permissions to the role (ECS and/or EKS). The module supports
an optional inline policy via `-var='policy_json=...'`, or attach managed
policies out of band.

If the GitHub OIDC provider already exists in the account, set
`create_oidc_provider=false` and pass `oidc_provider_arn`.
