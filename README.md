# SRE Toolbox

The build, validation, bootstrap and deployment toolkit for the 12 SRE demo
repos. Each app is a small Go + HTMX service with Docker, Kubernetes, Terraform
(AWS ECS + EKS), Prometheus and GitHub Actions.

## What is in here

| Path | Purpose |
|---|---|
| `scripts/gen_common.py` | Shared scaffolding for every app (Go server, UI, Docker, Terraform, K8s, CI). |
| `scripts/gen.py` | The 12 domain definitions (logic, seed data, actions). |
| `scripts/add_deploy_files.py` | Adds `.github/workflows/deploy.yml`, deployment docs, `.env.example` and helper scripts to every repo. |
| `scripts/validate_all.sh` | Runs gofmt, vet, tests and build across all Go repos. |
| `scripts/smoke_test.sh` | Builds and starts every app, checks `/api/health`, `/`, `/api/items`, `/metrics`, then stops it. |
| `scripts/terraform_validate.sh` | Runs `terraform fmt`, `init -backend=false` and `validate` for ECS + EKS roots. |
| `scripts/bootstrap_repos.sh` | Initialises git, commits and creates/pushes the GitHub repos with `gh`. |
| `scripts/push_updates.sh` | Commits and pushes local changes to every repo. |
| `scripts/set_github_config.sh` | Sets `AWS_ROLE_ARN` + all ECS/EKS variables on all 12 repos. |
| `docs/SECRETS.md` | The exact GitHub secrets/variables to add per repo. |
| `docs/REPOS.md` | The 12 app repos and their URLs. |
| `terraform/github-oidc/` | Reusable AWS IAM role + GitHub OIDC provider for keyless deploys. |

## The 12 repos

See [`docs/REPOS.md`](docs/REPOS.md). Short version:

`sre-slo-forge`, `sre-incident-copilot`, `sre-canary-controller`,
`sre-chaos-lite`, `sre-runbook-runner`, `sre-capacity-oracle`,
`sre-oncall-roulette`, `sre-drift-sentinel`, `sre-status-page`,
`sre-k8s-cost-radar`, `sre-edge-probe`, `sre-deploy-guard`.

## Regenerate

```bash
export SRE_REPOS_DIR="$HOME/projects/sre-repos"
python3 scripts/gen.py
python3 scripts/add_deploy_files.py
```

`gen.py` overwrites the repo directories. It is the source of truth for the
shared scaffold and the domain logic.

## Validate

```bash
./scripts/validate_all.sh
./scripts/smoke_test.sh
./scripts/terraform_validate.sh
```

If Terraform runs on a host without a working resolver (for example Android /
Termux), point `TF_CLI_CONFIG_FILE` at a filesystem mirror and set
`TF_PLUGIN_CACHE_DIR`. GitHub Actions runners use the normal registry and need
no mirror.

## Bootstrap / push

```bash
export GITHUB_OWNER=JUDORAVI
export VISIBILITY=public
./scripts/bootstrap_repos.sh
```

GitHub may rate-limit creation after about 10 repos. Re-run the script later; it
skips repos that already exist.

## Set GitHub secrets/variables

Once you have an AWS OIDC role ARN:

```bash
export AWS_ROLE_ARN="arn:aws:iam::<ACCOUNT_ID>:role/github-actions-sre-deploy"
export AWS_REGION=us-east-1
./scripts/set_github_config.sh
```

This sets `AWS_ROLE_ARN` plus every ECS/EKS variable for all 12 repos.

## Deploy

Every app repo has a manual `deploy` workflow:

```bash
gh workflow run deploy.yml --repo JUDORAVI/<repo> -f target=ecs
gh workflow run deploy.yml --repo JUDORAVI/<repo> -f target=eks
```

The workflow builds once, pushes to GHCR, then rolls out. See
[`docs/SECRETS.md`](docs/SECRETS.md) for the secrets and variables.

## License

MIT.
