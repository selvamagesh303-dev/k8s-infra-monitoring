"""Heuristic root-cause analysis for the cluster.

Precedence: node > workload > pod. A pod alert whose node is also alerting is a
symptom of the node; otherwise pod alerts are grouped under their workload
(Deployment). Each incident reports one root cause plus the affected components.
"""
_KIND_WEIGHT = {"node": 3, "workload": 2, "pod": 1}


def _brief(alert: dict) -> dict:
    L, A = alert.get("labels", {}), alert.get("annotations", {})
    return {"alertname": L.get("alertname"), "severity": L.get("severity"), "summary": A.get("summary")}


def _incident(root: str, kind: str, alerts: list[dict], affected: list[str]) -> dict:
    crit = any(a.get("severity") == "critical" for a in alerts)
    sevw = 3 if crit else 2
    names = sorted({a["alertname"] for a in alerts if a.get("alertname")})
    expl = f"'{root}' ({kind}) is the likely root cause — firing: {', '.join(names)}."
    if affected:
        expl += f" {len(affected)} dependent component(s) affected: {', '.join(sorted(affected))}."
    else:
        expl += " No dependent components alerting — isolated so far."
    return {
        "root_cause": root,
        "kind": kind,
        "severity": "critical" if crit else "warning",
        "score": _KIND_WEIGHT[kind] + sevw + 2 * len(affected),
        "confidence": round(min(0.55 + 0.12 * len(affected) + 0.05 * (sevw - 1), 0.97), 2),
        "triggering_alerts": alerts,
        "affected_components": sorted(affected),
        "explanation": expl,
    }


def analyze(alerts: list[dict], topo: dict) -> dict:
    pod_node = topo.get("pod_node", {})
    pod_workload = topo.get("pod_workload", {})

    impacted: dict[str, dict] = {}
    for a in alerts:
        L = a.get("labels", {})
        kind = L.get("kind")
        if kind == "node" and L.get("node"):
            cid = f"node/{L['node']}"
            d = impacted.setdefault(cid, {"kind": "node", "alerts": [], "node": L["node"]})
        elif kind == "pod" and L.get("pod"):
            key = f"{L.get('namespace')}/{L.get('pod')}"
            d = impacted.setdefault(key, {"kind": "pod", "alerts": [],
                                          "node": pod_node.get(key), "workload": pod_workload.get(key)})
        elif kind == "workload" and L.get("deployment"):
            cid = f"{L.get('namespace')}/{L.get('deployment')}"
            d = impacted.setdefault(cid, {"kind": "workload", "alerts": []})
        else:
            continue  # alerts without our topology labels aren't correlated
        d["alerts"].append(_brief(a))

    if not impacted:
        return {"status": "healthy", "incidents": [], "impacted": []}

    claimed: set[str] = set()
    incidents: list[dict] = []

    # 1) Node-rooted incidents: a node alert explains every alerting component on it.
    for cid, d in impacted.items():
        if d["kind"] != "node":
            continue
        node = d["node"]
        affected = [c for c, dd in impacted.items() if c != cid and dd.get("node") == node]
        claimed.update(affected)
        incidents.append(_incident(cid, "node", d["alerts"], affected))

    # 2) Group remaining pod alerts under their workload.
    groups: dict[str, list[str]] = {}
    for cid, d in impacted.items():
        if d["kind"] != "pod" or cid in claimed:
            continue
        groups.setdefault(d.get("workload") or cid, []).append(cid)

    for root, pods in groups.items():
        is_workload = root not in pods
        alerts_for = list(impacted.get(root, {}).get("alerts", [])) if is_workload else []
        for p in pods:
            alerts_for += impacted[p]["alerts"]
        affected = [p for p in pods if p != root]
        incidents.append(_incident(root, "workload" if is_workload else "pod", alerts_for, affected))
        claimed.update(pods)
        claimed.add(root)

    # 3) Standalone workload alerts with no pod symptoms.
    for cid, d in impacted.items():
        if d["kind"] == "workload" and cid not in claimed:
            incidents.append(_incident(cid, "workload", d["alerts"], []))
            claimed.add(cid)

    incidents.sort(key=lambda i: i["score"], reverse=True)
    return {"status": "incident", "incidents": incidents, "impacted": sorted(impacted.keys())}
