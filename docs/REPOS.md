# The 12 repos

| Repo | What it does |
|---|---|
| `slo-forge` | `slo-forge-dev` | `slo-forge-dev` | `slo-forge-dev` | `slo-forge` | `slo-forge-dev` | `slo-forge` | `slo-forge` |
| `incident-copilot` | `incident-copilot-dev` | `incident-copilot-dev` | `incident-copilot-dev` | `incident-copilot` | `incident-copilot-dev` | `incident-copilot` | `incident-copilot` |
| `canary-controller` | `canary-controller-dev` | `canary-controller-dev` | `canary-controller-dev` | `canary-controller` | `canary-controller-dev` | `canary-controller` | `canary-controller` |
| `chaos-lite` | `chaos-lite-dev` | `chaos-lite-dev` | `chaos-lite-dev` | `chaos-lite` | `chaos-lite-dev` | `chaos-lite` | `chaos-lite` |
| `runbook-runner` | `runbook-runner-dev` | `runbook-runner-dev` | `runbook-runner-dev` | `runbook-runner` | `runbook-runner-dev` | `runbook-runner` | `runbook-runner` |
| `capacity-oracle` | `capacity-oracle-dev` | `capacity-oracle-dev` | `capacity-oracle-dev` | `capacity-oracle` | `capacity-oracle-dev` | `capacity-oracle` | `capacity-oracle` |
| `oncall-roulette` | `oncall-roulette-dev` | `oncall-roulette-dev` | `oncall-roulette-dev` | `oncall-roulette` | `oncall-roulette-dev` | `oncall-roulette` | `oncall-roulette` |
| `drift-sentinel` | `drift-sentinel-dev` | `drift-sentinel-dev` | `drift-sentinel-dev` | `drift-sentinel` | `drift-sentinel-dev` | `drift-sentinel` | `drift-sentinel` |
| `status-page` | `status-page-dev` | `status-page-dev` | `status-page-dev` | `status-page` | `status-page-dev` | `status-page` | `status-page` |
| `k8s-cost-radar` | `k8s-cost-radar-dev` | `k8s-cost-radar-dev` | `k8s-cost-radar-dev` | `k8s-cost-radar` | `k8s-cost-radar-dev` | `k8s-cost-radar` | `k8s-cost-radar` |
| `edge-probe` | `edge-probe-dev` | `edge-probe-dev` | `edge-probe-dev` | `edge-probe` | `edge-probe-dev` | `edge-probe` | `edge-probe` |
| `deploy-guard` | `deploy-guard-dev` | `deploy-guard-dev` | `deploy-guard-dev` | `deploy-guard` | `deploy-guard-dev` | `deploy-guard` | `deploy-guard` |

Each repo has: Go + HTMX UI, JSON API, SSE activity stream, Prometheus metrics,
Dockerfile (distroless), docker-compose, Kubernetes manifests, Terraform for
ECS Fargate + EKS, GitHub Actions CI and a manual deploy workflow.
