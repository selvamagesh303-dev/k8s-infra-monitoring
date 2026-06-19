"""Builds the live cluster topology from kube-state-metrics.

pod -> node  (kube_pod_info)
pod -> workload  (kube_pod_owner; ReplicaSet owners are collapsed to their Deployment)

The RCA engine uses this to decide whether a pod alert is explained by its node
or by its workload.
"""
import re

from . import prometheus

_RS_HASH = re.compile(r"-[a-z0-9]{8,10}$")


def _workload_name(owner_kind: str, owner_name: str) -> str:
    if owner_kind == "ReplicaSet":
        return _RS_HASH.sub("", owner_name)  # ReplicaSet -> Deployment name
    return owner_name


async def build() -> dict:
    pod_info, pod_owner = await prometheus.query("kube_pod_info"), await prometheus.query("kube_pod_owner")

    pod_node: dict[str, str] = {}
    for r in pod_info:
        m = r["metric"]
        key = f"{m.get('namespace')}/{m.get('pod')}"
        if m.get("node"):
            pod_node[key] = m["node"]

    pod_workload: dict[str, str] = {}
    for r in pod_owner:
        m = r["metric"]
        key = f"{m.get('namespace')}/{m.get('pod')}"
        kind, name = m.get("owner_kind", ""), m.get("owner_name", "")
        if name and name != "<none>":
            pod_workload[key] = f"{m.get('namespace')}/{_workload_name(kind, name)}"

    # node -> set of pods (for the dashboard topology view)
    node_pods: dict[str, list[str]] = {}
    for pod, node in pod_node.items():
        node_pods.setdefault(node, []).append(pod)

    return {"pod_node": pod_node, "pod_workload": pod_workload, "node_pods": node_pods}
