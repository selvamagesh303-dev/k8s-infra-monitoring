# Kubernetes Infra Monitoring + RCA

Production-style cluster observability built on **kube-prometheus-stack**, plus a
custom **Root Cause Analysis** layer that correlates firing alerts across the
**node → workload → pod** topology to name the likely cause instead of dumping a
wall of alerts.

```
                          kube-prometheus-stack (Helm)
   ┌───────────────────────────────────────────────────────────┐
   │  Prometheus Operator · Prometheus · Alertmanager · Grafana  │
   │  kube-state-metrics · node-exporter                         │
   └───────────────┬───────────────────────────┬────────────────┘
        metrics +  │ firing alerts             │ Grafana dashboards
        topology   ▼                           ▼
              RCA dashboard (FastAPI)      (cluster/node/pod views)
              node→workload→pod RCA
              live web UI + WebSocket
```

## What it does

- **Collection & dashboards**: kube-prometheus-stack (the de-facto standard) gives
  Prometheus + Alertmanager + Grafana + kube-state-metrics + node-exporter.
- **Custom alert rules** (`manifests/alert-rules.yaml`): `PodCrashLooping`,
  `PodNotReady`, `ContainerOOMKilled`, `DeploymentReplicasMismatch`, `NodeNotReady`,
  `NodeMemoryPressure` — labelled (`kind`) for RCA correlation.
- **RCA engine** (`rca/`): reads firing alerts + builds live topology from
  kube-state-metrics (`kube_pod_info`, `kube_pod_owner`), then applies a
  precedence heuristic — **node > workload > pod** — so a node failure is reported
  as one incident with its pods as symptoms, and crashlooping pods roll up to their
  Deployment.
- **Sample workload** (`manifests/sample-app.yaml`): a healthy `web` Deployment and
  a deliberately crashing `flaky` Deployment so the alerts + RCA actually fire.

## Deploy (docker-desktop / kind / any cluster)

```bash
./scripts/deploy.sh           # helm install + build image + apply manifests
```

Or step by step:
```bash
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace -f helm/values.yaml --wait
docker build -t k8s-infra-rca:latest ./rca         # kind: also `kind load docker-image k8s-infra-rca:latest`
kubectl apply -f manifests/
```

Then port-forward:
```bash
kubectl -n monitoring port-forward svc/rca-dashboard 8000:8000   # http://localhost:8000
kubectl -n monitoring port-forward svc/kps-grafana 3000:80       # Grafana (admin/admin)
```

The `flaky` pod crashloops on purpose → within ~1-2 min the **RCA dashboard**
(http://localhost:8000) shows `PodCrashLooping` and names the pod/workload as root
cause.

## Layout

```
.
├── helm/values.yaml          # kube-prometheus-stack config (docker-desktop tuned)
├── manifests/
│   ├── alert-rules.yaml      # PrometheusRule (custom, RCA-labelled)
│   ├── sample-app.yaml       # healthy + deliberately-crashing workloads
│   └── rca-app.yaml          # RCA dashboard Deployment + Service
├── rca/                      # RCA backend + served dashboard
│   ├── app/{prometheus,topology,rca,main}.py
│   └── static/               # vanilla-JS dashboard (cards, alerts, topology, RCA)
└── scripts/deploy.sh
```

## Notes
- `kubeControllerManager/Scheduler/etcd/kubeProxy` scrape jobs are disabled in
  `values.yaml` (not reachable on docker-desktop) to keep targets green.
- node-exporter's host rootfs mount is disabled (it CrashLoops on Docker Desktop
  / WSL2); node/pod state comes from kube-state-metrics regardless.
- The RCA dashboard only needs network access to Prometheus — no Kubernetes API
  RBAC — because it derives topology from kube-state-metrics via PromQL.

## License

MIT
