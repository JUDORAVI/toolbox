"""Add deployment workflows, docs, env example and helper scripts to every repo."""
import os
import pathlib
import stat
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import gen  # noqa: E402

BASE = pathlib.Path(os.environ.get(
    "SRE_REPOS_DIR", str(pathlib.Path.home() / "projects" / "platform-repos")))

DEPLOY_YML = r'''name: deploy

on:
  workflow_dispatch:
    inputs:
      target:
        description: "Deployment target"
        type: choice
        options: [ecs, eks]
        default: ecs
      image_tag:
        description: "Image tag (defaults to the commit SHA)"
        required: false
        default: ""

permissions:
  contents: read
  id-token: write
  packages: write

concurrency:
  group: deploy-__REPO__-${{ inputs.target || 'ecs' }}
  cancel-in-progress: false

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository }}

jobs:
  build:
    runs-on: ubuntu-latest
    outputs:
      image: ${{ steps.meta.outputs.image }}
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - id: meta
        env:
          TAG: ${{ inputs.image_tag }}
        run: |
          tag="${TAG:-${GITHUB_SHA}}"
          echo "image=${REGISTRY}/${IMAGE_NAME}:${tag}" >> "$GITHUB_OUTPUT"
      - uses: docker/build-push-action@v6
        with:
          context: .
          push: true
          tags: ${{ steps.meta.outputs.image }}
          cache-from: type=gha
          cache-to: type=gha,mode=max

  deploy-ecs:
    if: ${{ inputs.target == 'ecs' }}
    needs: build
    runs-on: ubuntu-latest
    environment: production
    steps:
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ secrets.AWS_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - name: Fetch current task definition
        env:
          ECS_TASK_DEFINITION: ${{ vars.ECS_TASK_DEFINITION }}
        run: aws ecs describe-task-definition --task-definition "$ECS_TASK_DEFINITION" --query taskDefinition > task-def.json
      - id: render
        uses: aws-actions/amazon-ecs-render-task-definition@v1
        with:
          task-definition: task-def.json
          container-name: ${{ vars.ECS_CONTAINER_NAME }}
          image: ${{ needs.build.outputs.image }}
      - uses: aws-actions/amazon-ecs-deploy-task-definition@v1
        with:
          task-definition: ${{ steps.render.outputs.task-definition }}
          service: ${{ vars.ECS_SERVICE }}
          cluster: ${{ vars.ECS_CLUSTER }}
          wait-for-service-stability: true

  deploy-eks:
    if: ${{ inputs.target == 'eks' }}
    needs: build
    runs-on: ubuntu-latest
    environment: production
    steps:
      - uses: actions/checkout@v4
      - uses: azure/setup-kubectl@v4
        with:
          version: v1.30.0
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ secrets.AWS_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - name: Roll out image
        env:
          AWS_REGION: ${{ vars.AWS_REGION }}
          EKS_CLUSTER_NAME: ${{ vars.EKS_CLUSTER_NAME }}
          K8S_NAMESPACE: ${{ vars.K8S_NAMESPACE }}
          K8S_DEPLOYMENT: ${{ vars.K8S_DEPLOYMENT }}
          IMAGE: ${{ needs.build.outputs.image }}
        run: |
          aws eks update-kubeconfig --name "$EKS_CLUSTER_NAME" --region "$AWS_REGION"
          kubectl -n "$K8S_NAMESPACE" set image deployment/"$K8S_DEPLOYMENT" app="$IMAGE"
          kubectl -n "$K8S_NAMESPACE" rollout status deployment/"$K8S_DEPLOYMENT" --timeout=180s
'''

DEPLOY_MD = r'''# Deploying __NAME__

The image is built once, pushed to **GHCR**, then rolled out to **ECS Fargate** or
**EKS** with the `deploy` GitHub Actions workflow. Deployments are manual
(`workflow_dispatch`) so a normal `main` push never touches production.

## Required GitHub configuration

Go to **Settings → Secrets and variables → Actions** for `JUDORAVI/__REPO__`.

### Secrets

| Name | Required | Used by | Notes |
|---|---|---|---|
| `AWS_ROLE_ARN` | **yes** | ECS + EKS | IAM role assumed via GitHub OIDC. No long-lived keys. |
| `AWS_ACCESS_KEY_ID` | alt | ECS + EKS | Only if you replace OIDC with static keys. |
| `AWS_SECRET_ACCESS_KEY` | alt | ECS + EKS | Only with static keys. |
| `SLACK_WEBHOOK_URL` | no | notifications | Not wired by default; add a step if needed. |

### Repository variables (not secrets)

| Name | Target | Example / default |
|---|---|---|
| `AWS_REGION` | both | `us-east-1` |
| `ECS_CLUSTER` | ECS | `__SLUG__-dev` |
| `ECS_SERVICE` | ECS | `__SLUG__-dev` |
| `ECS_TASK_DEFINITION` | ECS | `__SLUG__-dev` (family or ARN) |
| `ECS_CONTAINER_NAME` | ECS | `__SLUG__` |
| `EKS_CLUSTER_NAME` | EKS | `__SLUG__-dev` |
| `K8S_NAMESPACE` | EKS | `__SLUG__` |
| `K8S_DEPLOYMENT` | EKS | `__SLUG__` |

`GITHUB_TOKEN` is provided automatically for GHCR. You do **not** need to create a
registry secret.

## Configure with the GitHub CLI

```bash
gh secret set AWS_ROLE_ARN --repo JUDORAVI/__REPO__ \
  --body "arn:aws:iam::<ACCOUNT_ID>:role/github-actions-__SLUG__"

gh variable set AWS_REGION --repo JUDORAVI/__REPO__ --body "us-east-1"
gh variable set ECS_CLUSTER --repo JUDORAVI/__REPO__ --body "__SLUG__-dev"
gh variable set ECS_SERVICE --repo JUDORAVI/__REPO__ --body "__SLUG__-dev"
gh variable set ECS_TASK_DEFINITION --repo JUDORAVI/__REPO__ --body "__SLUG__-dev"
gh variable set ECS_CONTAINER_NAME --repo JUDORAVI/__REPO__ --body "__SLUG__"
gh variable set EKS_CLUSTER_NAME --repo JUDORAVI/__REPO__ --body "__SLUG__-dev"
gh variable set K8S_NAMESPACE --repo JUDORAVI/__REPO__ --body "__SLUG__"
gh variable set K8S_DEPLOYMENT --repo JUDORAVI/__REPO__ --body "__SLUG__"
```

## AWS OIDC role

1. Create (or reuse) the GitHub OIDC provider in IAM:
   - Provider URL: `https://token.actions.githubusercontent.com`
   - Audience: `sts.amazonaws.com`
2. Create a role with the trust policy in
   [`deploy/github-oidc-trust-policy.json`](../deploy/github-oidc-trust-policy.json).
   Replace `<ACCOUNT_ID>` before saving.
3. Attach permissions:
   - ECS: `AmazonECS_FullAccess` for a demo, or a least-privilege policy with
     `ecs:DescribeTaskDefinition`, `ecs:RegisterTaskDefinition`,
     `ecs:UpdateService`, `ecs:DescribeServices`, `iam:PassRole`,
     `ecr:GetAuthorizationToken`, `ecr:BatchCheckLayerAvailability`,
     `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, `logs:*`.
   - EKS: `eks:DescribeCluster`, `sts:GetCallerIdentity`, plus whatever your
     cluster RBAC expects for the mapped IAM principal.
4. Set `AWS_ROLE_ARN` to the role ARN.

The reusable Terraform for this lives in the `toolbox` repo under
`terraform/github-oidc/`.

## Run a deployment

```bash
gh workflow run deploy.yml --repo JUDORAVI/__REPO__ -f target=ecs
gh workflow run deploy.yml --repo JUDORAVI/__REPO__ -f target=eks
```

Or locally:

```bash
# ECS
AWS_REGION=us-east-1 \
ECS_CLUSTER=__SLUG__-dev \
ECS_SERVICE=__SLUG__-dev \
ECS_TASK_DEFINITION=__SLUG__-dev \
ECS_CONTAINER_NAME=__SLUG__ \
IMAGE=ghcr.io/JUDORAVI/__REPO__:latest \
./scripts/deploy-ecs.sh

# EKS
AWS_REGION=us-east-1 \
EKS_CLUSTER_NAME=__SLUG__-dev \
K8S_NAMESPACE=__SLUG__ \
K8S_DEPLOYMENT=__SLUG__ \
IMAGE=ghcr.io/JUDORAVI/__REPO__:latest \
./scripts/deploy-eks.sh
```

## Image visibility

GHCR packages are private by default. Either:

- make the package public (recommended for these demos), or
- add an image pull secret / ECS `repositoryCredentials` for the cluster.

For ECS you can also push the image to the ECR repository created by Terraform and
set `ECS_TASK_DEFINITION`/image accordingly.

## Environment secrets later

If you prefer environment-scoped configuration, create a GitHub **Environment**
named `production` and put `AWS_ROLE_ARN` there instead of at repo level. The
workflow already references `environment: production`, so both work.
'''

ENV_EXAMPLE = r'''# Local runtime
ADDR=:8080

# Never commit real secrets. Deployment values live in GitHub Actions
# Secrets and Variables; see docs/DEPLOYMENT.md.
'''

OIDC_POLICY = r'''{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::<ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com"
        },
        "StringLike": {
          "token.actions.githubusercontent.com:sub": "repo:JUDORAVI/__REPO__:*"
        }
      }
    }
  ]
}
'''

DEPLOY_ECS_SH = r'''#!/usr/bin/env bash
set -euo pipefail

: "${AWS_REGION:?set AWS_REGION}"
: "${ECS_CLUSTER:?set ECS_CLUSTER}"
: "${ECS_SERVICE:?set ECS_SERVICE}"
: "${ECS_TASK_DEFINITION:?set ECS_TASK_DEFINITION}"
: "${ECS_CONTAINER_NAME:?set ECS_CONTAINER_NAME}"
: "${IMAGE:?set IMAGE}"

tmp="$(mktemp)"
trap 'rm -f "$tmp" "$tmp.new"' EXIT

aws ecs describe-task-definition \
  --task-definition "$ECS_TASK_DEFINITION" \
  --query taskDefinition > "$tmp"

jq --arg image "$IMAGE" --arg name "$ECS_CONTAINER_NAME" \
  '(.containerDefinitions[] | select(.name == $name) | .image) = $image' \
  "$tmp" > "$tmp.new"

arn="$(aws ecs register-task-definition \
  --cli-input-json "file://$tmp.new" \
  --query 'taskDefinition.taskDefinitionArn' --output text)"

aws ecs update-service \
  --cluster "$ECS_CLUSTER" \
  --service "$ECS_SERVICE" \
  --task-definition "$arn" \
  --force-new-deployment >/dev/null

aws ecs wait services-stable --cluster "$ECS_CLUSTER" --services "$ECS_SERVICE"
echo "deployed $IMAGE to $ECS_CLUSTER/$ECS_SERVICE"
'''

DEPLOY_EKS_SH = r'''#!/usr/bin/env bash
set -euo pipefail

: "${AWS_REGION:?set AWS_REGION}"
: "${EKS_CLUSTER_NAME:?set EKS_CLUSTER_NAME}"
: "${K8S_NAMESPACE:?set K8S_NAMESPACE}"
: "${K8S_DEPLOYMENT:?set K8S_DEPLOYMENT}"
: "${IMAGE:?set IMAGE}"

aws eks update-kubeconfig --name "$EKS_CLUSTER_NAME" --region "$AWS_REGION"
kubectl -n "$K8S_NAMESPACE" set image deployment/"$K8S_DEPLOYMENT" app="$IMAGE"
kubectl -n "$K8S_NAMESPACE" rollout status deployment/"$K8S_DEPLOYMENT" --timeout=180s
echo "deployed $IMAGE to $EKS_CLUSTER_NAME/$K8S_NAMESPACE/$K8S_DEPLOYMENT"
'''


def render(text: str, p: dict) -> str:
    return (text
            .replace("__REPO__", p["repo"])
            .replace("__SLUG__", p["slug"])
            .replace("__NAME__", p["name"])
            .replace("__TAGLINE__", p["tagline"]))


def main():
    for p in gen.PROJECTS:
        root = BASE / p["repo"]
        files = {
            ".github/workflows/deploy.yml": DEPLOY_YML,
            "docs/DEPLOYMENT.md": DEPLOY_MD,
            ".env.example": ENV_EXAMPLE,
            "deploy/github-oidc-trust-policy.json": OIDC_POLICY,
            "scripts/deploy-ecs.sh": DEPLOY_ECS_SH,
            "scripts/deploy-eks.sh": DEPLOY_EKS_SH,
        }
        for rel, content in files.items():
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(render(content, p), encoding="utf-8")
            if rel.endswith(".sh"):
                dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print("deploy files:", root)


if __name__ == "__main__":
    main()
