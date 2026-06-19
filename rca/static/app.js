function el(html) { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; }

function renderCards(c) {
  const cards = [
    ["Nodes Ready", `${c.nodes_ready}/${c.nodes_total}`, c.nodes_ready === c.nodes_total ? "good" : "bad"],
    ["Pods Running", c.pods.Running || 0, "good"],
    ["Pods Pending", c.pods.Pending || 0, (c.pods.Pending || 0) ? "warn" : ""],
    ["Pods Failed", c.pods.Failed || 0, (c.pods.Failed || 0) ? "bad" : ""],
    ["Restarts (total)", c.restarts_total, c.restarts_total > 20 ? "warn" : ""],
    ["Namespaces", c.namespaces, ""],
  ];
  document.getElementById("cards").innerHTML = cards
    .map(([l, v, cls]) => `<div class="metric"><div class="l">${l}</div><div class="v ${cls}">${v}</div></div>`)
    .join("");
}

function renderRCA(rca) {
  const sec = document.getElementById("rca");
  const body = document.getElementById("rca-body");
  if (!rca || rca.status !== "incident" || !rca.incidents.length) {
    sec.className = "card rca-ok";
    body.innerHTML = '<span class="good">✓ No active incidents — cluster nominal.</span>';
    return;
  }
  sec.className = "card rca-incident";
  body.innerHTML = rca.incidents.map((i) => `
    <div class="incident">
      <span class="conf">confidence ${Math.round(i.confidence * 100)}%</span>
      <div class="root">⛳ Root cause: ${i.root_cause} <small class="muted">(${i.kind}, ${i.severity})</small></div>
      <p>${i.explanation}</p>
      <div>${i.triggering_alerts.map((a) => `<span class="chip">${a.alertname}</span>`).join("")}</div>
      ${i.affected_components.length ? `<div>Affected: ${i.affected_components.map((c) => `<span class="chip affected">${c}</span>`).join("")}</div>` : ""}
    </div>`).join("");
}

function renderAlerts(alerts) {
  document.getElementById("alerts").innerHTML = alerts.length
    ? alerts.map((a) => `<li class="sev-${a.severity}">● <b>${a.alertname}</b> <span class="muted">${a.target}</span><br><span class="muted">${a.summary || ""}</span></li>`).join("")
    : '<li class="muted">none</li>';
}

function renderRestarts(rows) {
  document.querySelector("#restarts tbody").innerHTML = rows.length
    ? rows.map((r) => `<tr><td>${r.pod}</td><td class="${r.restarts > 5 ? "bad" : ""}">${r.restarts}</td></tr>`).join("")
    : '<tr><td colspan="2" class="muted">none</td></tr>';
}

function renderTopo(nodePods, impacted) {
  const imp = new Set(impacted);
  const div = document.getElementById("topo");
  div.innerHTML = "";
  Object.entries(nodePods).forEach(([node, pods]) => {
    const box = el(`<div class="node-box"><h3>🖥️ ${node}</h3></div>`);
    pods.sort().forEach((p) => {
      box.appendChild(el(`<div class="pod ${imp.has(p) ? "bad" : ""}">${p}</div>`));
    });
    div.appendChild(box);
  });
}

function render(s) {
  renderCards(s.cluster);
  renderRCA(s.rca);
  renderAlerts(s.alerts);
  renderRestarts(s.top_restarts);
  renderTopo(s.topology.node_pods, s.impacted);
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  const badge = document.getElementById("conn");
  ws.onopen = () => { badge.textContent = "live"; badge.className = "badge online"; };
  ws.onclose = () => { badge.textContent = "reconnecting…"; badge.className = "badge offline"; setTimeout(connect, 2000); };
  ws.onmessage = (e) => render(JSON.parse(e.data));
}
connect();
