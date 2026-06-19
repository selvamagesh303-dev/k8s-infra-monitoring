"""Kubernetes infra monitoring + RCA backend.

Polls the kube-prometheus-stack Prometheus for cluster metrics + firing alerts,
builds the live topology, runs the RCA engine, and serves a dashboard.
"""
import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from . import prometheus, rca, topology
from .config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("rca")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")


def _by(rows, label):
    return {r["metric"].get(label): r["value"] for r in rows if r["metric"].get(label)}


def _alert_target(labels: dict) -> str:
    kind = labels.get("kind")
    if kind == "node" and labels.get("node"):
        return f"node/{labels['node']}"
    if kind == "workload" and labels.get("deployment"):
        return f"{labels.get('namespace')}/{labels['deployment']}"
    if labels.get("pod"):
        return f"{labels.get('namespace')}/{labels.get('pod')}"
    if labels.get("deployment"):
        return f"{labels.get('namespace')}/{labels.get('deployment')}"
    return labels.get("alertname", "?")


async def cluster_summary() -> dict:
    nodes_ready, phases, restarts, ns = await asyncio.gather(
        prometheus.query('kube_node_status_condition{condition="Ready",status="true"}'),
        prometheus.query("sum by (phase) (kube_pod_status_phase)"),
        prometheus.query("sum(kube_pod_container_status_restarts_total)"),
        prometheus.query("count(count by (namespace) (kube_pod_info))"),
    )
    nodes = [{"node": r["metric"].get("node"), "ready": r["value"] == 1} for r in nodes_ready]
    return {
        "nodes_total": len(nodes),
        "nodes_ready": sum(1 for n in nodes if n["ready"]),
        "nodes": nodes,
        "pods": {k: int(v) for k, v in _by(phases, "phase").items()},
        "restarts_total": int(restarts[0]["value"]) if restarts else 0,
        "namespaces": int(ns[0]["value"]) if ns else 0,
    }


async def top_restarts() -> list[dict]:
    rows = await prometheus.query("topk(8, sum by (namespace, pod) (kube_pod_container_status_restarts_total) > 0)")
    return [{"pod": f"{r['metric'].get('namespace')}/{r['metric'].get('pod')}", "restarts": int(r["value"])} for r in rows]


async def build_snapshot() -> dict:
    alerts_raw, topo, summary, restarts = await asyncio.gather(
        prometheus.active_alerts(), topology.build(), cluster_summary(), top_restarts()
    )
    rca_result = rca.analyze(alerts_raw, topo)
    alerts = [
        {"alertname": a["labels"].get("alertname"), "severity": a["labels"].get("severity"),
         "kind": a["labels"].get("kind"), "target": _alert_target(a["labels"]),
         "summary": a.get("annotations", {}).get("summary")}
        for a in alerts_raw
    ]
    return {
        "type": "snapshot",
        "cluster": summary,
        "top_restarts": restarts,
        "alerts": alerts,
        "rca": rca_result,
        "topology": {"node_pods": topo.get("node_pods", {})},
        "impacted": rca_result.get("impacted", []),
    }


class Hub:
    def __init__(self):
        self.conns: set[WebSocket] = set()
        self.latest: dict | None = None

    async def broadcast(self, msg: dict):
        data = json.dumps(msg)
        for ws in list(self.conns):
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                self.conns.discard(ws)


hub = Hub()


async def _poller():
    while True:
        try:
            hub.latest = await build_snapshot()
            await hub.broadcast(hub.latest)
        except Exception:  # noqa: BLE001
            log.exception("poll failed")
        await asyncio.sleep(settings.poll_interval_seconds)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_poller())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="K8s Infra Monitoring + RCA", version="1.0.0", lifespan=lifespan)


@app.get("/api/health")
async def health():
    return {"status": "ok", "prometheus": settings.prometheus_url}


@app.get("/api/snapshot")
async def snapshot():
    return hub.latest or await build_snapshot()


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    hub.conns.add(websocket)
    try:
        if hub.latest:
            await websocket.send_text(json.dumps(hub.latest))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        hub.conns.discard(websocket)
    except Exception:  # noqa: BLE001
        hub.conns.discard(websocket)


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
