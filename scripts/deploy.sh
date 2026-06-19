#!/usr/bin/env bash
# One-shot deploy of the whole stack to the current kube context.
# Prereqs: helm, kubectl, docker, a running cluster (e.g. docker-desktop).
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> 1/4 install kube-prometheus-stack (release: kps, ns: monitoring)"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update >/dev/null
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace -f helm/values.yaml --wait --timeout 10m

echo "==> 2/4 build RCA dashboard image"
docker build -t k8s-infra-rca:latest ./rca
# For kind: kind load docker-image k8s-infra-rca:latest

echo "==> 3/4 apply alert rules, sample workload, and RCA dashboard"
kubectl apply -f manifests/alert-rules.yaml
kubectl apply -f manifests/sample-app.yaml
kubectl apply -f manifests/rca-app.yaml

echo "==> 4/4 wait for RCA dashboard"
kubectl -n monitoring rollout status deploy/rca-dashboard --timeout=120s

cat <<'EOF'

Done. Port-forward the UIs:
  kubectl -n monitoring port-forward svc/rca-dashboard 8000:8000     # RCA dashboard -> http://localhost:8000
  kubectl -n monitoring port-forward svc/kps-grafana 3000:80         # Grafana (admin/admin)
  kubectl -n monitoring port-forward svc/kps-kube-prometheus-stack-prometheus 9090:9090

The `flaky` deployment in namespace `demo` crashloops on purpose, so within ~1-2
min the PodCrashLooping alert fires and the RCA dashboard names it as root cause.
EOF
