#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   AWS_ROLE_ARN="arn:aws:iam::<acct>:role/github-actions-sre-deploy" \
#   AWS_REGION=us-east-1 ./scripts/set_github_config.sh
#
# Requires: gh authenticated with repo scope.

OWNER="${GITHUB_OWNER:-JUDORAVI}"
REGION="${AWS_REGION:-us-east-1}"
ROLE_ARN="${AWS_ROLE_ARN:?set AWS_ROLE_ARN to the IAM role ARN}"

REPOS=(
  sre-slo-forge
  sre-incident-copilot
  sre-canary-controller
  sre-chaos-lite
  sre-runbook-runner
  sre-capacity-oracle
  sre-oncall-roulette
  sre-drift-sentinel
  sre-status-page
  sre-k8s-cost-radar
  sre-edge-probe
  sre-deploy-guard
)

for repo in "${REPOS[@]}"; do
  slug="${repo#sre-}"
  echo "== $OWNER/$repo =="
  gh secret set AWS_ROLE_ARN --repo "$OWNER/$repo" --body "$ROLE_ARN"
  gh variable set AWS_REGION --repo "$OWNER/$repo" --body "$REGION"
  gh variable set ECS_CLUSTER --repo "$OWNER/$repo" --body "$slug-dev"
  gh variable set ECS_SERVICE --repo "$OWNER/$repo" --body "$slug-dev"
  gh variable set ECS_TASK_DEFINITION --repo "$OWNER/$repo" --body "$slug-dev"
  gh variable set ECS_CONTAINER_NAME --repo "$OWNER/$repo" --body "$slug"
  gh variable set EKS_CLUSTER_NAME --repo "$OWNER/$repo" --body "$slug-dev"
  gh variable set K8S_NAMESPACE --repo "$OWNER/$repo" --body "$slug"
  gh variable set K8S_DEPLOYMENT --repo "$OWNER/$repo" --body "$slug"
done
