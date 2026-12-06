# GitHub secrets and variables

Add these under **repo → Settings → Secrets and variables → Actions**.

## Common secret (one per repo, or use an environment)

| Name | Required | Value |
|---|---|---|
| `AWS_ROLE_ARN` | yes for deploys | `arn:aws:iam::<ACCOUNT_ID>:role/github-actions-sre-deploy` |

The workflow uses GitHub OIDC (`id-token: write`) and assumes this role. No
long-lived AWS keys are needed. If you must use static keys instead, replace the
`configure-aws-credentials` step with `aws-access-key-id` /
`aws-secret-access-key` and add those two as secrets.

## Common variable

| Name | Value |
|---|---|
| `AWS_REGION` | `us-east-1` (or your region) |

## Per-repo variables

These names come from the Terraform defaults (`project = <slug>`,
`environment = dev`). Replace `<slug>` with the value in the table.

| Repo | ECS_CLUSTER | ECS_SERVICE | ECS_TASK_DEFINITION | ECS_CONTAINER_NAME | EKS_CLUSTER_NAME | K8S_NAMESPACE | K8S_DEPLOYMENT |
|---|---|---|---|---|---|---|---|
| `sre-slo-forge` | `slo-forge-dev` | `slo-forge-dev` | `slo-forge-dev` | `slo-forge` | `slo-forge-dev` | `slo-forge` | `slo-forge` |
| `sre-incident-copilot` | `incident-copilot-dev` | `incident-copilot-dev` | `incident-copilot-dev` | `incident-copilot` | `incident-copilot-dev` | `incident-copilot` | `incident-copilot` |
| `sre-canary-controller` | `canary-controller-dev` | `canary-controller-dev` | `canary-controller-dev` | `canary-controller` | `canary-controller-dev` | `canary-controller` | `canary-controller` |
| `sre-chaos-lite` | `chaos-lite-dev` | `chaos-lite-dev` | `chaos-lite-dev` | `chaos-lite` | `chaos-lite-dev` | `chaos-lite` | `chaos-lite` |
| `sre-runbook-runner` | `runbook-runner-dev` | `runbook-runner-dev` | `runbook-runner-dev` | `runbook-runner` | `runbook-runner-dev` | `runbook-runner` | `runbook-runner` |
| `sre-capacity-oracle` | `capacity-oracle-dev` | `capacity-oracle-dev` | `capacity-oracle-dev` | `capacity-oracle` | `capacity-oracle-dev` | `capacity-oracle` | `capacity-oracle` |
| `sre-oncall-roulette` | `oncall-roulette-dev` | `oncall-roulette-dev` | `oncall-roulette-dev` | `oncall-roulette` | `oncall-roulette-dev` | `oncall-roulette` | `oncall-roulette` |
| `sre-drift-sentinel` | `drift-sentinel-dev` | `drift-sentinel-dev` | `drift-sentinel-dev` | `drift-sentinel` | `drift-sentinel-dev` | `drift-sentinel` | `drift-sentinel` |
| `sre-status-page` | `status-page-dev` | `status-page-dev` | `status-page-dev` | `status-page` | `status-page-dev` | `status-page` | `status-page` |
| `sre-k8s-cost-radar` | `k8s-cost-radar-dev` | `k8s-cost-radar-dev` | `k8s-cost-radar-dev` | `k8s-cost-radar` | `k8s-cost-radar-dev` | `k8s-cost-radar` | `k8s-cost-radar` |
| `sre-edge-probe` | `edge-probe-dev` | `edge-probe-dev` | `edge-probe-dev` | `edge-probe` | `edge-probe-dev` | `edge-probe` | `edge-probe` |
| `sre-deploy-guard` | `deploy-guard-dev` | `deploy-guard-dev` | `deploy-guard-dev` | `deploy-guard` | `deploy-guard-dev` | `deploy-guard` | `deploy-guard` |

## Optional

| Name | Type | Purpose |
|---|---|---|
| `SLACK_WEBHOOK_URL` | secret | Add a notification step if you want deploy pings. |
| `AWS_ACCESS_KEY_ID` | secret | Only for the static-key fallback. |
| `AWS_SECRET_ACCESS_KEY` | secret | Only for the static-key fallback. |

`GITHUB_TOKEN` is automatic; do not create a registry secret. Make the GHCR
package public, or configure an image pull secret for the cluster.

## One-shot script

From the `sre-toolbox` repo, once you have the role ARN:

```bash
AWS_ROLE_ARN="arn:aws:iam::<ACCOUNT_ID>:role/github-actions-sre-deploy" \
AWS_REGION=us-east-1 \
./scripts/set_github_config.sh
```

It sets `AWS_ROLE_ARN` and all per-repo ECS/EKS variables above.

## Set everything with gh

```bash
OWNER=JUDORAVI
ROLE="arn:aws:iam::<ACCOUNT_ID>:role/github-actions-sre-deploy"

for repo in sre-slo-forge sre-incident-copilot sre-canary-controller sre-chaos-lite sre-runbook-runner sre-capacity-oracle sre-oncall-roulette sre-drift-sentinel sre-status-page sre-k8s-cost-radar sre-edge-probe sre-deploy-guard; do
  gh secret set AWS_ROLE_ARN --repo "$OWNER/$repo" --body "$ROLE"
  gh variable set AWS_REGION --repo "$OWNER/$repo" --body "us-east-1"
done
```

Then set the per-repo ECS/EKS variables with `gh variable set`. Example for one
repo:

```bash
repo=sre-slo-forge
slug=slo-forge
gh variable set ECS_CLUSTER --repo "$OWNER/$repo" --body "$slug-dev"
gh variable set ECS_SERVICE --repo "$OWNER/$repo" --body "$slug-dev"
gh variable set ECS_TASK_DEFINITION --repo "$OWNER/$repo" --body "$slug-dev"
gh variable set ECS_CONTAINER_NAME --repo "$OWNER/$repo" --body "$slug"
gh variable set EKS_CLUSTER_NAME --repo "$OWNER/$repo" --body "$slug-dev"
gh variable set K8S_NAMESPACE --repo "$OWNER/$repo" --body "$slug"
gh variable set K8S_DEPLOYMENT --repo "$OWNER/$repo" --body "$slug"
```

## Run a deploy

```bash
gh workflow run deploy.yml --repo "$OWNER/$repo" -f target=ecs
gh workflow run deploy.yml --repo "$OWNER/$repo" -f target=eks
```

## OIDC role

Use `terraform/github-oidc/` in this repo. For a single shared role across all
apps, set `github_repo = "*"` (the trust policy becomes
`repo:JUDORAVI/*:*`). Attach the permissions your deployment needs:

- ECS: `ecs:DescribeTaskDefinition`, `ecs:RegisterTaskDefinition`,
  `ecs:UpdateService`, `ecs:DescribeServices`, `iam:PassRole`,
  `ecr:GetAuthorizationToken`, `ecr:BatchCheckLayerAvailability`,
  `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, `logs:*`.
- EKS: `eks:DescribeCluster`, `sts:GetCallerIdentity`, plus cluster RBAC.
