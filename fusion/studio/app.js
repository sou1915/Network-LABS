import {
  switchSession,
  switchPrompt,
  switchHelp,
  switchCommand,
} from "./switch.mjs";
import {
  shell,
  commands,
  prompt,
  execute,
  snippet,
  ospfPlan,
  inspect,
  probeCommands,
} from "./terminal.mjs";
import {
  vendors,
  portName,
  formatConfig,
  trunk,
  readFragment,
  checkPlan,
} from "./vendors.mjs";
import { icon, defs } from "./devices.js";
const $ = (s) => document.querySelector(s);
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const replay = $("#recording");
const labs = {
  wan: "WAN intersites",
  firewall: "Pare-feu WAN",
  lan: "Deux réseaux",
  trunk: "Trunk 802.1Q",
  campus: "Campus",
};
const basic = { ospf: "OSPF", static: "Statique" };
const protocols = {
  ...basic,
  bgp: "eBGP",
  isis: "IS-IS",
  rip: "RIPv2",
  eigrp: "EIGRP",
};
function routeLabel(r) {
  return protocols[r.protocol] + (r.neighbor ? " · " + r.neighbor : "");
}
const labels = {
  simulation: "Référence V2",
  allow: "Autoriser",
  block: "Bloquer",
  restore: "Rétablir",
};
const types = {
  firewall: "Pare-feu",
  router: "Routeur",
  switch: "Switch",
  pc: "Poste",
};
const tabs = { map: "Topologie", packet: "Paquets", route: "Routage" };
const state = { lab: "wan", routing: "ospf", reverse: false };
let data,
  info,
  runs,
  pcap,
  packets,
  sel = 1,
  node,
  tab = "map",
  busy = false,
  job,
  control = false;
let zoom = 1,
  positions = Object.create(null),
  seq = 0,
  step = -1,
  timer = null,
  filter = "Tous",
  query = "",
  frame = 0;
const btn = (action, label, glyph = "", style = "", disabled = false) =>
  `<button data-act="${action}" class="${style}" ${disabled ? "disabled" : ""}>${glyph ? icon(glyph) : ""}${label}</button>`;
const tool = (action, label, glyph, cls = "plain") =>
  `<button class="${cls}" data-act="${action}" title="${label}" aria-label="${label}">${icon(glyph, 17)}</button>`;
const row = (k, v, mono = false) =>
  `<div class="row">${esc(k)}<${mono ? "code" : "b"}>${esc(v)}</${mono ? "code" : "b"}></div>`;
const tag = (t, c = "") =>
  `<span class="tag ${c}"><i class="dot"></i>${esc(t)}</span>`;
const title = (txt, ic) =>
  `<div class="section">${icon(ic, 16)}${esc(txt)}</div>`;
const metric = (ic, value, label) =>
  `<div class="metric">${icon(ic, 21)}<div><b>${esc(value)}</b><small>${esc(label)}</small></div></div>`;
function picker(id, options, v, txt, cls = "", disabled = false) {
  return `<label class="select ${cls}">${txt}${icon("down", 16)}<select id="${id}" aria-label="${id}" ${disabled ? "disabled" : ""}>${Object.entries(
    options,
  )
    .map(
      ([k, l]) =>
        `<option value="${k}" ${v === k ? "selected" : ""}>${l}</option>`,
    )
    .join("")}</select></label>`;
}
const current = () => (control ? runs[sel].control : runs[sel]);
const native = () => !!data?.pcap;
const origin = () =>
  data.archived
    ? "Capture incluse"
    : native()
      ? "Mesure Linux"
      : "Simulation V2";
async function api(params) {
  const response = await fetch("/api", {
    method: "POST",
    headers: {
      "X-Studio": $("meta[name=session]").content,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(params),
  });
  const result = await response.json();
  if (!response.ok || result.error)
    throw Error(result.error || "Session expirée. Actualisez la page.");
  return result;
}
function notice(text, error = false) {
  const n = $("#notice");
  n.hidden = !text;
  n.className = error ? "danger" : "";
  n.innerHTML =
    esc(text) +
    (busy && job
      ? btn("stop", "Annuler", "stop")
      : error
        ? btn("dismiss", "Fermer")
        : "");
}
function present(result, next, mode) {
  const bytes = Uint8Array.from(atob(result.pcap), (c) => c.charCodeAt(0));
  const frames = decode(bytes, result.report.info);
  inspectSessions = null;
  if (state.lab !== next.lab) {
    zoom = 1;
    positions = Object.create(null);
    cli.applied = null;
  }
  if (next.lab !== "campus") delete state.access;
  Object.assign(state, next);
  const previousAccess = info?.access;
  data = result;
  info = data.report.info;
  if (info.ospf_plan) cli.applied = info.ospf_plan;
  else if (
    state.lab === "wan" &&
    (data.archived || (info.routing === "static" && next.routing === "static"))
  )
    cli.applied = null;
  runs = data.report.runs;
  pcap = bytes;
  packets = frames;
  sel = runs.length > 1 ? 1 : 0;
  node = policyNode();
  stageIndex = 1;
  choice = info.services?.choice || "all";
  const wasTerminal = tab === "terminal";
  const wasSwitch = tab === "switch";
  const workshopActive = tab === "vendors" && next.lab === "campus";
  tab = (tab === "services" || replay) && info.services ? "services" : "map";
  if (state.lab === "campus" && info.access) {
    state.access = info.access;
    if (workshopActive || (replay && !info.endpoints)) tab = "vendors";
    if (wasSwitch || data.console === "SW1") tab = "switch";
    if (
      !workshop.plan ||
      (!sw.pending &&
        !workshopActive &&
        !wasSwitch &&
        previousAccess &&
        JSON.stringify(previousAccess) !== JSON.stringify(info.access))
    )
      loadPort(info.access);
    if (wasSwitch && !sw.pending && native() && data.report.ok) {
      sw.log.push({
        prompt: "✓",
        line:
          origin() +
          " · " +
          packets.length +
          " trames · VLAN " +
          info.access.map((r) => r.id).join(" / "),
      });
    }
  }
  if (info.services?.policy) {
    draft = normalizeRules(info.services.policy);
    choice = "all";
    tab = "rules";
  }
  if (state.lab === "wan" && (wasTerminal || (replay && info.ospf_plan))) {
    tab = "terminal";
    if (!cli.plan) resetShell(measuredPlan() ?? basePlan);
    if (info.ospf_plan && termStatus().measured) {
      for (const key of ["R1", "R2"]) {
        const c = cli[key];
        c.log.push({
          prompt: "✓",
          line:
            origin() +
            " · " +
            info.routes[key].neighbor +
            " · " +
            info.routes[key].route,
        });
      }
      if (replay) {
        runLine("show ip ospf neighbor");
        runLine("show ip route");
      }
    }
  }
  if (replay && info.routing_packets) tab = "route";
  resetTrace();
  busy = false;
  notice(
    !data.report.ok
      ? "Résultat inattendu. Vérifiez les liens et les règles."
      : mode === "linux" && !native()
        ? "La référence a échoué avant le démarrage de Linux."
        : "",
    !data.report.ok,
  );
  render();
}
let live = null;
function timeLive() {
  const s =
    live.seconds + Math.floor((performance.now() - live.checked) / 1000);
  return [Math.floor(s / 60), s % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}
function hasLive(lab = state.lab) {
  return !replay && ["campus", "wan", "firewall"].includes(lab);
}
function liveStrip() {
  if (replay && info.live && info.endpoints)
    return `<div class="live-strip"><div><strong>Capture · Test ${esc(info.live.runs)}</strong><small>5 VM · Mise à jour de ${esc(info.live.changes.join(", "))} sans redémarrage</small></div>${btn("host-report", "Voir les mesures", "activity")}</div>`;
  if (!hasLive() || !(state.routing in basic)) return "";
  const campus = state.lab === "campus",
    fw = state.lab === "firewall";
  const count = campus ? 5 : fw ? 3 : 2;
  if (!live)
    return `<div class="live-strip"><div><strong>${esc(labs[state.lab])} en direct</strong><small>Gardez les ${count} VM actives entre les tests.</small></div>${btn("live-start", "Démarrer", "chip", "", busy)}</div>`;
  return `<div class="live-strip online"><div><strong><i class="dot"></i> ${Object.keys(live.boot_ids).length} VM en ligne</strong><code data-uptime>${timeLive()}</code><small>${live.runs > 1 ? `Test ${live.runs} · Sans redémarrage` : "Session Linux"}</small></div><div>${campus ? btn("live-ping", "Ping", "activity", "", busy) : btn("live-routes", fw ? "Routes et règles" : "Routes", "activity", "", busy)}${btn("live-stop", "Arrêter", "stop", "stop-vm", busy)}</div></div>`;
}
function liveRoutes() {
  if (!live || busy || live.lab === "campus") return;
  pause();
  dismissAccess();
  const snapshot = live,
    dialog = document.createElement("dialog");
  dialog.className = "live-probe live-wan";
  dialog.setAttribute("aria-label", "État du WAN");
  dialog.innerHTML = `<div class="spread"><div><div class="section">${esc(labs[state.lab])} · ${esc(protocols[live.routing])}</div><h2>État des machines Linux</h2></div><form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div>
 <div class="live-read" role="status"></div>
 <div class="spread"><small class="read-label">Lecture directe dans les VM</small><button class="read-again">${icon("activity", 16)} Actualiser</button></div>`;
  const read = dialog.querySelector(".live-read"),
    button = dialog.querySelector(".read-again");
  const load = async () => {
    button.disabled = true;
    try {
      const s = await api({
        action: "live-routes",
        session: snapshot.session,
        runs: snapshot.runs,
      });
      const fw = s.lab === "firewall",
        ids = s.boot_ids;
      const line = fw ? ["R1", "FW1", "R2"] : ["R1", "R2"];
      read.innerHTML = `<div class="live-ids">${line.map((name) => `<div title="${esc(ids[name])}"><b>${icon(name === "FW1" ? "shield" : "route", 17)}${name}</b><code>${esc(ids[name].slice(0, 8))}</code></div>`).join("")}</div>
 <div class="continuity">${icon("chip", 17)}${s.runs > 1 ? `Test ${s.runs} · Identifiants de démarrage inchangés` : "Identifiants de démarrage Linux"}</div>
 <div class="spread"><b>Routes distantes</b>${tag(`${Object.keys(s.routes).length} / 2 routes`, Object.keys(s.routes).length === 2 ? "" : "red")}</div>
 <div class="wan-paths">${["R1", "R2"]
   .map((name) => {
     const r = s.routes[name];
     return `<div><div class="spread"><b>${name}</b>${r ? tag(r.neighbor || "Statique") : tag("Absente", "red")}</div>${r ? `<code>${esc(r.prefix)}</code><small>via ${esc(r.via)} · eth1</small>` : ""}</div>`;
   })
   .join("")}</div>
 ${
   fw
     ? `<div class="spread"><b>FW1 · Règles actives</b>${tag("Entrée " + s.ingress, "blue")}</div>
 <pre>${esc(s.rules.filter((l) => l.includes("iifname")).join("\n"))}</pre>
 <p>Le test rétablit HTTP et DNS à la fin de chaque cycle. L’onglet Services conserve les résultats de chaque étape.</p>`
     : `<details><summary>Table de routage Linux</summary><pre>${esc(
         Object.values(s.routes)
           .map((r) => r.route)
           .join("\n"),
       )}</pre></details>`
 }`;
      dialog.querySelector(".read-label").textContent =
        "Lecture Linux · " + new Date().toLocaleTimeString("fr-FR");
    } catch (e) {
      read.textContent = e.message;
    } finally {
      button.disabled = false;
    }
  };

  button.onclick = load;
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
  read.textContent = "Lecture des tables Linux…";
  load();
}
async function refreshLive(redraw = false, lab = state.lab) {
  const old = live;
  const status = await api({ action: "live-status" });
  if (redraw && (busy || !hasLive() || old !== live)) return;
  live =
    status.active && status.lab === lab
      ? { ...status, checked: performance.now() }
      : null;
  if (redraw && (old?.session !== live?.session || old?.runs !== live?.runs)) {
    render();
    if (status.reason) notice(status.reason, true);
  }
}
if (!replay) {
  setInterval(() => {
    if (live)
      for (const el of document.querySelectorAll("[data-uptime]"))
        el.textContent = timeLive();
  }, 1000);
  setInterval(() => {
    if (!busy && hasLive() && !document.hidden)
      refreshLive(true).catch(() => {});
  }, 6000);
}
async function stopLive() {
  if (!live || busy) return;
  try {
    await api({ action: "live-stop", session: live.session });
    live = null;
    render();
  } catch (e) {
    notice(e.message, true);
  }
}
async function directPing(snapshot, source, target) {
  if (
    !snapshot ||
    snapshot.session !== live?.session ||
    snapshot.runs !== live?.runs
  )
    throw Error("Session expirée. Rouvrez le Campus.");
  return api({
    action: "live-ping",
    session: snapshot.session,
    runs: snapshot.runs,
    source,
    target,
  });
}
function livePing() {
  if (!live || busy) return;
  pause();
  dismissAccess();
  const snapshot = live;
  const dialog = document.createElement("dialog");
  dialog.className = "live-probe";
  dialog.setAttribute("aria-label", "Ping en direct");
  const hosts = Object.keys(snapshot.hosts);
  const choose = (id, label, index) =>
    `<label>${label}<select name="${id}">${hosts.map((pc, i) => `<option value="${pc}" ${i === index ? "selected" : ""}>${pc} · ${esc(snapshot.hosts[pc])}</option>`).join("")}</select></label>`;
  dialog.innerHTML = `<div class="spread"><div><div class="section">Campus · Linux en direct</div><h2>Test de connexion</h2></div><form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div>
 <div class="live-ids">${Object.entries(snapshot.boot_ids)
   .map(
     ([name, id]) =>
       `<div title="${esc(id)}"><b><i class="dot"></i> ${esc(name)}</b><code>${esc(id.slice(0, 8))}</code></div>`,
   )
   .join("")}</div>
 <div class="continuity">${icon("chip", 17)} ${snapshot.runs === 1 ? "Identifiants de démarrage Linux" : `Test ${snapshot.runs} · 5 identifiants de démarrage inchangés`} ${snapshot.changes.length ? ` · Mise à jour de ${esc(snapshot.changes.join(", "))}` : ""}</div>
 <form class="ping-controls">${choose("source", "Départ", state.reverse ? 1 : 0)}<button type="button" aria-label="Inverser">${icon("flip", 18)}</button>${choose("target", "Destination", state.reverse ? 0 : 1)}<button class="primary">${icon("activity", 18)} Envoyer</button></form>
 <div class="live-output" role="status"></div>`;
  const form = dialog.querySelector(".ping-controls"),
    out = dialog.querySelector(".live-output");
  const { source, target } = form.elements;
  function route() {
    const vlan = (pc) => snapshot.vlans[hosts.indexOf(pc)];
    const same = source.value === target.value;
    form.querySelector(".primary").disabled = same;
    out.innerHTML = same
      ? "Sélectionnez deux postes différents."
      : `<div class="ping-path">${[source.value, "VLAN " + vlan(source.value), "R1", "VLAN " + vlan(target.value), target.value].map((t) => `<b>${esc(t)}</b>`).join(icon("right", 16))}</div><small>4 requêtes ICMP avec les adresses actives dans Linux. Le brouillon et le rapport précédent sont conservés.</small>`;
  }
  form.onchange = route;
  form.querySelector("button").onclick = () => {
    [source.value, target.value] = [target.value, source.value];
    route();
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    for (const el of form.elements) el.disabled = true;
    out.textContent = "Envoi des requêtes ICMP…";
    try {
      const r = await directPing(snapshot, source.value, target.value);
      const ok = r.sent === r.replies && r.sent === r.delivered;
      out.innerHTML = `<div class="host-flow"><div><small>${r.source} · Réponses</small><b>${r.replies} / ${r.sent}</b></div><div><small>${r.target} · InEchos</small><b>${r.in_echos.join(" → ")}</b></div><div><small>Perte</small><b>${(100 * (r.sent - r.replies)) / r.sent} %</b></div></div>
 <div class="ping-log"><div class="spread"><b>${esc(r.source)} → ${esc(r.target)}</b>${tag(ok ? "Connexion vérifiée" : "À vérifier", ok ? "" : "red")}</div><pre>${esc(r.ping.filter((l) => !l.startsWith("EXIT ")).join("\n"))}</pre></div>`;
    } catch (err) {
      out.textContent = err.message;
    } finally {
      for (const el of form.elements) el.disabled = false;
    }
  };
  route();
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
}
function campusLive() {
  return state.lab === "campus" && !replay && !!data?.management;
}
function syncButton() {
  if (campusLive())
    return btn(
      "vlan-preview",
      "Plan VLAN · SW1",
      "port",
      "plan-link vlan-link",
      busy,
    );
  return canSync() ? planButton() : "";
}
function showEndpoints() {
  if (!info.endpoints || busy) return;
  pause();
  dismissAccess();
  const dialog = document.createElement("dialog");
  dialog.className = "host-report";
  dialog.setAttribute("aria-label", "Postes Linux");
  const choices = [
    ["Autoriser", runs[1]],
    ["Bloquer", runs[2]],
    ["Flux témoin", runs[2].control],
    ["Rétablir", runs[3]],
  ];
  dialog.innerHTML = `<div class="spread"><div><div class="section">Campus · Dernière mesure Linux</div><h2>Postes et tests de connexion</h2></div>
 <form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div>
 <div class="host-pool">${icon("chip", 18)} ${info.vms} VM <span>${info.vcpus} vCPU</span><span>${info.memory_mib} Mio alloués</span><span>${esc(info.engine)}</span></div>
 <div class="host-tiles">${Object.entries(info.endpoints)
   .map(
     ([name, pc], i) => `<article data-pc="${esc(name)}">
 <div class="spread"><b>${icon("terminal", 17)} ${esc(name)}</b>${tag("VLAN " + info.access[i].id, "blue")}</div>
 <code>${esc(pc.address)}</code><small>Passerelle · ${esc(pc.gateway)}</small>
 <small>1 vCPU · ${pc.memory_mib} Mio</small>
 <details><summary>Lecture Linux</summary><pre>${esc(pc.console.join("\n"))}</pre></details></article>`,
   )
   .join("")}</div>
 <div class="host-steps" role="group" aria-label="Scénario">${choices.map(([label], i) => `<button data-phase="${i}">${label}</button>`).join("")}</div>
 <div class="host-result" aria-live="polite"></div>`;
  const selectPhase = (idx) => {
    const [, f] = choices[idx];
    const dest = f.info?.target || info.target;
    const [before, after] = f.in_echos;
    for (const b of dialog.querySelectorAll("[data-phase]"))
      b.setAttribute("aria-pressed", Number(b.dataset.phase) === idx);
    for (const tile of dialog.querySelectorAll("[data-pc]")) {
      tile.classList.toggle("from", tile.dataset.pc === info.source);
      tile.classList.toggle("to", tile.dataset.pc === dest);
    }
    dialog.querySelector(".host-result").innerHTML = `<div class="host-flow">
  <div><small>${esc(info.source)} · Requêtes émises</small><b>${f.sent}</b></div>
  <div><small>${esc(dest)} · InEchos</small><b>${before} ${icon("right", 16)} ${after}</b></div>
  <div><small>${esc(info.source)} · Réponses</small><b>${f.replies} / ${f.sent}</b></div></div>
  <div class="ping-log"><div class="spread"><b>${esc(info.source)} → ${esc(dest)} · ping</b>${tag(f.ok ? (idx === 1 ? "Blocage confirmé" : "Connexion vérifiée") : "Écart", f.ok ? "" : "blue")}</div>
  <pre>${esc(f.ping.filter((l) => !l.startsWith("EXIT ")).join("\n"))}</pre></div>
  <p>Compteur InEchos de ${esc(dest)} · ${after === before ? "Aucune nouvelle requête reçue" : `${after - before} requêtes reçues`}. ${live && info.live?.session === live.session ? "Session toujours active." : "Session terminée."}</p>`;
  };
  for (const b of dialog.querySelectorAll("[data-phase]"))
    b.onclick = () => selectPhase(+b.dataset.phase);
  selectPhase(control ? 2 : sel === 2 ? 1 : sel === 3 ? 3 : 0);
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
}

function vlanBody(plan) {
  const snapshot = info.switch;
  const matches =
    snapshot &&
    Object.entries(plan.pcs).every(
      ([name, ip]) => info.endpoints?.[name]?.address === ip,
    ) &&
    plan.rows.every(
      (r, i) => r.id === info.access[i].id && r.name === info.access[i].name,
    ) &&
    !plan.changed;
  const portRows = plan.rows
    .map((r, i) => {
      const prior = plan.before[i];
      const delta = prior.id !== r.id || prior.name !== r.name;
      return `<div class="vlan-row"><b>PC${i + 1}</b><code>Fa0/${i + 1}</code><span>${delta ? `<del>${prior.id} · ${esc(prior.name)}</del> ${icon("right", 14)}` : ""}<strong>${r.id} · ${esc(r.name)}</strong></span><code>eth0.${r.id}</code></div>`;
    })
    .join("");
  const learned = snapshot?.learned || [];
  const ports = snapshot?.vlans || [];
  const proof = snapshot
    ? `<div class="sw-readback">
 <div class="spread"><h3>${icon("chip", 18)} Dernière lecture de SW1</h3>${tag("Linux · br0")}</div>
 <div class="sw-reading">${ports.map((p) => `<div><b>${esc(p.ifname)}</b> <small>${p.ifname === "eth3" ? "Trunk" : "Accès"}</small><code>${p.vlans.map((v) => v.vlan).join(" · ")}</code></div>`).join("")}</div>
 <div class="spread"><h3>${icon("activity", 18)} Table MAC</h3><small>${learned.length} entrées dynamiques</small></div>
 <div class="sw-fdb">${learned.map((m) => `<div><b>${esc(m.ifname)}</b><code>${esc(m.mac)}</code><span>VLAN ${esc(m.vlan)}</span></div>`).join("")}</div></div>`
    : "";
  return `<div class="spread"><div><div class="section">Campus · SW1 vers R1</div><h2>Plan VLAN</h2></div><div class="flex">${tag(plan.changed ? "À appliquer" : matches ? "Relu sous Linux" : "Plan actuel", matches ? "" : "blue")}<form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div></div>
 <div class="vlan-list"><div class="vlan-row"><small>Poste</small><small>SW1</small><small>VLAN · Nom</small><small>R1</small></div>${portRows}</div>
 ${Object.entries(plan.pcs)
   .filter(([name, ip]) => ip !== plan.previous_pcs[name])
   .map(
     ([name, ip]) =>
       `<div class="vlan-uplink"><b>${esc(name)}</b><del>${esc(plan.previous_pcs[name])}</del>${icon("right", 16)}<code>${esc(ip)}</code></div>`,
   )
   .join("")}
 <div class="vlan-uplink">${icon("port", 18)} Trunk 802.1Q <code>${plan.tags.join(" · ")}</code></div>
 ${proof}
 <p>${plan.changed ? "La validation applique les IPv4 des postes et les VLAN de SW1 et R1. " : ""}${live ? "Le test réutilise les cinq VM en ligne." : "Le test démarre cinq VM Linux indépendantes, une par équipement."}</p>
 <div class="ip-actions"><button class="vlan-sim">${icon("layers", 16)}${plan.changed ? "Appliquer à V2" : "Simuler dans V2"}</button><button class="vlan-run primary">${icon("play", 16)}${live ? "Appliquer à chaud et tester" : plan.changed ? "Appliquer et tester sous Linux" : "Tester sous Linux"}</button></div>`;
}
async function vlanDialog(mode = null, changes = {}) {
  if (!campusLive() || busy || checkingPlan) return;
  checkingPlan = true;
  pause();
  dismissAccess();
  const current = data;
  try {
    const plan = await api({
      action: "vlan-preview",
      lab: "campus",
      access: changes.access,
    });
    if (current !== data || busy) return;
    const launch = (kind) =>
      measure(kind, changes, "all", null, null, plan.revision);
    if (mode && !plan.changed) return launch(mode);
    const dialog = document.createElement("dialog");
    dialog.className = "address-review vlan-review";
    dialog.setAttribute("aria-label", "Plan VLAN");
    dialog.innerHTML = vlanBody(plan);
    document.body.append(dialog);
    dialog.onclose = () => dialog.remove();
    for (const [selector, kind] of [
      [".vlan-sim", "simulation"],
      [".vlan-run", "linux"],
    ])
      dialog.querySelector(selector).onclick = () => {
        dialog.close();
        launch(kind);
      };
    dialog.showModal();
  } catch (e) {
    notice(e.message, true);
  } finally {
    checkingPlan = false;
  }
}

function canSync() {
  return (
    !replay &&
    !!data?.management &&
    ["wan", "lan", "firewall"].includes(state.lab)
  );
}
function planButton() {
  return btn("ip-preview", "Plan IPv4", "port", "plan-link", busy);
}
function verifiedPort(measured, port) {
  return measured.some(
    (m) =>
      m.name === port.router &&
      m.device === port.linux &&
      m.ip === port.address,
  );
}
function readAddresses() {
  const addresses = [];
  for (const [name, lines] of Object.entries(info.linux_addresses || {})) {
    for (const line of lines) {
      const match = line.match(/^\d+:\s+(\S+)\s+inet\s+(\S+)/);
      if (match) addresses.push({ name, device: match[1], ip: match[2] });
    }
  }
  return addresses;
}
let checkingPlan = false;
async function addressDialog(launch = null) {
  if (!canSync() || checkingPlan || busy) return;
  checkingPlan = true;
  pause();
  dismissAccess();
  const current = data;
  try {
    const plan = await api({ action: "ipv4-preview", lab: state.lab });
    if (current !== data || busy) return;
    if (launch && !plan.changed) return launch(plan.revision);
    const dialog = document.createElement("dialog");
    dialog.className = "address-review";
    dialog.setAttribute("aria-label", "Plan IPv4");
    const measured = readAddresses();
    const diff = (title, before, after) =>
      `<div class="ip-line"><span>${esc(title)}</span><div>${before !== after ? `<del>${esc(before || "—")}</del>${icon("right", 14)}` : ""}<code>${esc(after)}</code></div></div>`;
    const title =
      state.lab === "lan" ? "Routage direct" : protocols[state.routing];
    const matched =
      !plan.changed &&
      plan.links.every(
        (l) =>
          info.ports.some(
            (p) =>
              p.router === l.router &&
              p.name === l.interface &&
              p.address === l.address &&
              verifiedPort(measured, p),
          ) &&
          data.nodes.some(
            (d) =>
              d.name === l.pc &&
              d.address === l.host &&
              d.gateway === l.gateway,
          ),
      );
    const cards = plan.links
      .map(
        (l) => `<section>
     <div class="spread"><div class="flex">${icon("route", 21)}<strong>${esc(l.router)}</strong></div>${tag(l.interface.replace("GigabitEthernet", "Gi"), "blue")}</div>
     ${diff("Interface LAN", l.previous, l.address)}
     ${diff(l.pc + " · IPv4", l.previous_host, l.host)}
     ${diff(l.pc + " · Passerelle", l.previous_gateway, l.gateway)}
   </section>`,
      )
      .join("");
    dialog.innerHTML = `<div class="spread"><div><div class="section">${esc(labs[state.lab])} · ${esc(title)}</div><h2>Plan IPv4</h2></div><div class="flex">${tag(plan.changed ? "À appliquer" : matched ? "Relu sous Linux" : "Plan actuel", matched ? "" : "blue")}<form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div></div>
   <div class="ip-grid">${cards}</div>
   ${
     measured.length
       ? `<div class="ip-proof"><h3>${icon("chip", 17)} Dernière lecture Linux · ip -4 addr</h3>
   ${measured.map((m) => `<div><b>${esc(m.name)}</b><code>${esc(m.device)}</code><code>${esc(m.ip)}</code></div>`).join("")}
   </div>`
       : ""
   }
   <p>${plan.changed ? "Les adresses LAN, les passerelles et les routes de référence seront mises à jour dans cette session. " : "Modifiez une adresse dans la CLI ou la GUI du nœud pour préparer un changement. "}Les autres réglages du brouillon restent dans V1.</p>
   <div class="ip-actions"><button class="ip-sim">${icon("layers", 16)}${plan.changed ? "Appliquer à V2" : "Simuler dans V2"}</button><button class="ip-run primary">${icon("play", 16)}${plan.changed ? "Appliquer et tester sous Linux" : "Tester sous Linux"}</button></div>`;
    document.body.append(dialog);
    dialog.onclose = () => dialog.remove();
    dialog.querySelector(".ip-sim").onclick = () => {
      dialog.close();
      measure("simulation", {}, "all", null, null, plan.revision);
    };
    dialog.querySelector(".ip-run").onclick = () => {
      dialog.close();
      if (launch) return launch(plan.revision);
      const ospf =
        state.lab === "wan" && state.routing === "ospf" ? cli.applied : null;
      measure("linux", {}, "all", null, ospf, plan.revision);
    };
    dialog.showModal();
  } catch (e) {
    notice(e.message, true);
  } finally {
    checkingPlan = false;
  }
}

async function measure(
  mode,
  changes = {},
  profile = "all",
  policy = null,
  ospf = null,
  draftRevision = null,
  resume = null,
) {
  if (busy) return;
  if (campusLive() && !draftRevision && (mode === "linux" || changes.access))
    return vlanDialog(mode, changes);
  if (mode === "linux" && canSync() && !draftRevision)
    return addressDialog((token) =>
      measure(mode, changes, profile, policy, ospf, token),
    );
  pause();
  busy = true;
  job = null;
  if (data) render();
  notice("Préparation du labo…");
  const next = { ...state, ...changes };
  delete next.persist;
  if (next.lab !== "campus" || !changes.access) delete next.access;
  if (next.lab !== "wan" && !(next.routing in basic)) next.routing = "ospf";
  try {
    job =
      resume ??
      (
        await api({
          action: "start",
          mode,
          profile,
          ...next,
          ...(changes.persist && mode === "linux" ? { persist: true } : {}),
          ...(draftRevision ? { draft_revision: draftRevision } : {}),
          ...(ospf ? { ospf_plan: ospf } : {}),
          ...(policy ? { policy } : {}),
        })
      ).id;
    for (;;) {
      const s = await api({ action: "poll", id: job });
      if (s.result) {
        let accessError;
        try {
          s.result.management = await api({ action: "node-links", id: job });
        } catch (e) {
          accessError = e.message;
        }
        if (hasLive(next.lab))
          await refreshLive(false, next.lab).catch(() => {
            live = null;
          });
        else live = null;
        present(s.result, next, mode);
        if (accessError)
          notice("Accès aux équipements indisponible · " + accessError, true);
        break;
      }
      notice(s.progress + "…");
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
  } catch (e) {
    if (live)
      await refreshLive().catch(() => {
        live = null;
      });
    busy = false;
    if (data) render();
    else $("main").innerHTML = btn("fallback", "Charger le labo WAN", "map");
    notice(e.message, true);
  }
}
function save(name, bytes) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([bytes], { type: "application/octet-stream" }),
  );
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const profileNames = {
  custom: "Mes règles",
  open: "Référence",
  http: "Bloquer HTTP",
  dns: "Bloquer DNS",
  both: "Bloquer les deux",
  restore: "Rétablir",
};
let stageIndex = 1,
  choice = "all",
  selectedService = "http";
function servicePanel(name, check) {
  const dropped = check.verdict === "drop";
  const http = name === "http";
  const label = http ? "HTTP" : "DNS";
  const output = check.received
    ? http
      ? "FUSION-HTTP-OK"
      : info.services.server
    : check.ok
      ? "Délai expiré"
      : check.output;
  return `<article class="svc-box ${dropped ? "reject" : ""}">
 <div class="spread"><span class="svc-icon">${icon(http ? "web" : "dns", 24)}</span>
 ${tag(!check.ok ? "Écart" : dropped ? "Bloqué" : "Autorisé", dropped || !check.ok ? "red" : "")}</div>
 <h2>${label}<small>${http ? "TCP / 8080" : "UDP / 53"}</small></h2>
 <p>${http ? "GET /" : "portal.test · A"}</p>
 <div class="svc-route"><div><b>${check.incoming.length}</b>Entrée</div>
 <i></i>${icon("shield", 24)}<i></i><div><b>${check.outgoing.length}</b>Sortie</div></div>
 ${row("Résultat", output, true)}
 ${row("Paquets en retour", check.responses.length)}
 ${btn("serviceframes:" + name, "Inspecter le trafic " + label, "packet", "foot", !check.incoming.length)}
 </article>`;
}
function servicePage() {
  const measurement = info.services,
    stage = measurement?.stages[stageIndex];
  const choose = replay
    ? ""
    : `<div class="flex service-actions">
 ${picker("profile", { all: "Cycle complet", http: profileNames.http, dns: profileNames.dns, both: profileNames.both }, choice, choice === "all" ? "Cycle complet" : profileNames[choice], "", busy)}
 ${live ? btn("live-routes", "Routes et règles", "activity", "", busy) : ""}${btn("service-test", busy ? "En cours…" : live ? "Retester" : "Tester sous Linux", "play", "primary", busy)}</div>`;
  const heading = `<div class="spread svc-head"><div><h2>Services du pare-feu</h2>
 <p>FW1 &nbsp;·&nbsp; nftables &nbsp;·&nbsp; Pont br0</p></div>${choose}</div>`;
  const sides = `<div class="svc-endpoints"><span>${icon("web")} Client &nbsp;<code>${esc(measurement?.client)}</code></span>${icon("right")}${tag("FW1 · " + (info.routing === "ospf" ? "OSPF" : "Statique") + (measurement?.ingress ? " · " + measurement.ingress : ""), "blue")}${icon("right")}<span>Serveur &nbsp;<code>${esc(measurement?.server)}</code>${icon("layers")}</span></div>`;
  if (!stage) {
    $("main").innerHTML =
      `<div class="card content">${heading}<div class="svc-help">
  ${icon("shield", 40)}<h2>HTTP et DNS</h2><p>Le client demande une page web sur le port TCP 8080 et résout portal.test sur le port UDP 53. Les deux tests utilisent des espaces réseau Linux isolés dans les VM des routeurs.</p>
  <p>Choisissez une règle à tester entre deux mesures sans blocage. Le cycle complet teste trois combinaisons.</p>
  ${!state.reverse && state.routing === "ospf" ? btn("service-archive", "Ouvrir la capture incluse", "folder", "", busy) : ""}</div></div>
  <aside><h2>Préparation</h2><p>Pour une nouvelle mesure, reconstruisez l’image Linux avec les services.</p><pre>bash fusion.sh setup</pre><p>Les règles sont temporaires et s’appliquent uniquement au labo.</p></aside>`;
    return;
  }
  const list = measurement.stages
    .map(
      (
        s,
        i,
      ) => `<tr tabindex="0" data-act="stage:${i}" class="${i === stageIndex ? "chosen" : ""}"><td>${i + 1} &nbsp; ${profileNames[s.profile]}</td>
 ${["http", "dns"].map((k) => `<td>${tag(!s[k].ok ? "Écart" : s[k].received ? "Reçu" : "Bloqué", s[k].received && s[k].ok ? "" : "red")}</td>`).join("")}
 <td>${Object.keys(s.routes).length} / 2</td><td class="${s.ok ? "verdict" : "danger"}">${icon(s.ok ? "ok" : "close", 16)} ${s.ok ? "Conforme" : "Écart"}</td></tr>`,
    )
    .join("");
  $("main").innerHTML =
    `<div class="workspace"><div class="card content svc-card">${heading}${sides}
 <div class="svc-grid">${servicePanel("http", stage.http)}${servicePanel("dns", stage.dns)}</div>
 </div><div class="card results"><div class="spread"><h2>Scénarios mesurés</h2>${tag(origin(), "blue")}</div><div class="scroll"><table><thead><tr><th>Étape</th><th>HTTP</th><th>DNS</th><th>Routes</th><th>Résultat</th></tr></thead><tbody>${list}</tbody></table></div></div></div>
 <aside><div class="spread"><h2>Règles nftables</h2>${tag(stage.ok ? "Vérifiées" : "Écart", stage.ok ? "" : "red")}</div>
 <div class="device"><span class="svc-icon">${icon("shield", 28)}</span><div><h2>${profileNames[stage.profile]}</h2><div class="subtitle">Étape ${stageIndex + 1} sur ${measurement.stages.length}</div></div></div>
 ${["http", "dns"]
   .map(
     (
       k,
     ) => `<section><div class="spread"><h3>${k.toUpperCase()}</h3>${tag(stage[k].verdict.toUpperCase(), stage[k].verdict === "drop" ? "red" : "")}</div>
 <pre>${esc(stage[k].rule)}</pre>${row("Compteur", stage[k].packets + (stage[k].packets === 1 ? " paquet · " : " paquets · ") + stage[k].bytes + " octets")}</section>`,
   )
   .join("")}
 <section>${title("Environnement", "chip")}${row("Machines virtuelles", info.vms)}${row("Espaces réseau", 2)}${row("RAM allouée", info.memory_mib + " Mio")}</section>
 <p class="quiet">Les compteurs incluent les retransmissions TCP. Chaque trame transmise par FW1 apparaît sur les deux côtés du pont.</p></aside>`;
}

const initialRules = {
  default: "drop",
  rules: [
    { enabled: true, service: "dns", action: "accept" },
    { enabled: true, service: "both", action: "drop" },
    { enabled: true, service: "http", action: "accept" },
  ],
};
const serviceLabels = {
  http: "HTTP · TCP 8080",
  dns: "DNS · UDP 53",
  both: "HTTP + DNS",
};
const verdictLabels = { accept: "Autoriser", drop: "Bloquer" };
function normalizeRules(doc) {
  const valid = (o, keys) =>
    o && typeof o === "object" && Object.keys(o).sort().join(" ") === keys;
  const verdict = (v) => v === "accept" || v === "drop";
  if (
    !valid(doc, "default rules") ||
    !verdict(doc.default) ||
    !Array.isArray(doc.rules) ||
    doc.rules.length > 12
  )
    throw Error("Politique invalide. 12 règles maximum.");
  return {
    default: doc.default,
    rules: doc.rules.map((rule, i) => {
      if (
        !valid(rule, "action enabled service") ||
        !Object.hasOwn(rule, "service") ||
        !["dns", "http", "both"].includes(rule.service) ||
        !verdict(rule.action) ||
        typeof rule.enabled !== "boolean"
      )
        throw Error(`Règle ${i + 1} invalide.`);
      return {
        enabled: rule.enabled,
        service: rule.service,
        action: rule.action,
      };
    }),
  };
}
let draft = normalizeRules(initialRules);
function rulesPage() {
  const saved = info.services?.policy;
  const measured =
    saved && JSON.stringify(normalizeRules(saved)) === JSON.stringify(draft)
      ? info.services.stages[1]
      : null;
  const rules = draft.rules;
  const matches = ["http", "dns"].map((service) => {
    const index =
      rules.findIndex(
        (r) => r.enabled && [service, "both"].includes(r.service),
      ) + 1;
    return {
      service,
      index,
      action: rules[index - 1]?.action ?? draft.default,
    };
  });
  const field = (id, options, value, label) =>
    `<select id="${id}" aria-label="${label}" class="${value}" ${busy ? "disabled" : ""}>${Object.entries(
      options,
    )
      .map(
        ([k, v]) =>
          `<option value="${k}" ${value === k ? "selected" : ""}>${v}</option>`,
      )
      .join("")}</select>`;
  const moves = (i, cmd, label, glyph, limit) =>
    `<button aria-label="${label} la règle ${i + 1}" title="${label}" class="plain" data-act="rule-${cmd}:${i}" ${limit || busy ? "disabled" : ""}>${icon(glyph, 17)}</button>`;

  const lines = rules
    .map(({ service, action, enabled }, i) => {
      const n = i + 1;
      const effective = matches.filter((m) => m.index === n);
      const status = !enabled
        ? "Désactivée"
        : !effective.length
          ? "Masquée"
          : service === "both" && effective.length === 1
            ? effective[0].service.toUpperCase() + " seul"
            : "Active";
      const count =
        measured && enabled
          ? measured.chain
              .filter((r) => r.index === n)
              .reduce((s, r) => s + r.packets, 0)
          : null;
      return `<div class="rule-line ${enabled ? "" : "inactive"}">
 <div class="rule-id"><b>${String(n).padStart(2, "0")}</b><input type="checkbox" role="switch" id="enabled-${i}" aria-label="Activer la règle ${n}" ${enabled ? "checked" : ""} ${busy ? "disabled" : ""}></div>
 ${field("service-" + i, serviceLabels, service, "Service " + n)}
 ${field("action-" + i, verdictLabels, action, "Décision " + n)}
 <div class="rule-hits"><b>${status}</b>${count === null ? "" : `<small>${count} paquet${count > 1 ? "s" : ""}</small>`}</div>
 <div class="move">${moves(i, "up", "Monter", "up", !i)}${moves(i, "down", "Descendre", "down", n === rules.length)}${moves(i, "remove", "Supprimer", "trash")}</div></div>`;
    })
    .join("");
  const cards = matches
    .map(({ service, index, action }) => {
      const test = measured?.[service];
      const deny = action === "drop";
      return `<div class="outcome ${deny ? "denied" : ""}">
 <div class="spread"><div class="flex">${icon(service === "dns" ? "dns" : "web", 20)}<h3>${service.toUpperCase()}</h3></div>${tag(deny ? "Bloqué" : "Autorisé", deny ? "red" : "")}</div>
 ${row("Décision", index ? "Règle " + index : "Par défaut")}
 ${test ? row("Compteur", test.packets + " pkt · " + test.bytes + " o", true) + row("Test applicatif", !test.ok ? "À vérifier" : test.received ? "Réponse reçue" : "Sans réponse") + btn("serviceframes:" + service, "Voir les paquets", "packet") : ""}
 </div>`;
    })
    .join("");
  const example =
    !replay && !state.reverse && state.routing === "ospf" && !saved;
  $("main").innerHTML = `<div class="card content rule-editor">
 <div class="spread svc-head"><div><h2>Règles de FW1</h2><p>La première règle active qui correspond au service décide.</p></div>
 <div class="flex service-actions">${btn("rule-add", "Ajouter", "plus", "", busy || rules.length >= 12)}
 ${replay ? "" : btn("rule-run", busy ? "Test en cours…" : "Tester sous Linux", "play", "primary", busy)}</div></div>
 <div class="rule-path">${icon("web")} Client ${icon("right")}<strong>${icon("shield")} FW1 · br0</strong>${icon("right")} Serveur ${icon("layers")}</div>
 <div class="rule-line rule-label"><span>Priorité</span><span>Service</span><span>Décision</span><span>Effet</span><span>Ordre</span></div>
 ${lines || "<p>Aucune règle. La décision par défaut s’applique aux deux services.</p>"}
 <div class="rule-default">${icon("shield")}<div><b>Par défaut</b><p>Pour les services sans règle applicable.</p></div>${field("fallback", verdictLabels, draft.default, "Décision par défaut")}</div>
 <div class="rule-files flex"><input type="file" accept="application/json,.json" id="policy-file" hidden>
 ${btn("rule-import", "Importer", "folder", "", busy)}${btn("rule-export", "Sauver JSON", "export")}
 ${btn("rule-reset", saved ? "Restaurer la mesure" : "Réinitialiser", "reset", "plain", busy)}</div>
 ${example ? btn("rule-example", "Ouvrir l’exemple mesuré", "activity", "", busy) : ""}
 </div>
 <aside class="inspector"><div class="spread"><h2>${measured ? "Résultats" : "Prévision"}</h2>${tag(measured ? origin() : "Non mesurée", "blue")}</div>
 ${cards}
 <p>${measured ? "Les compteurs viennent de nftables. Les tests ont été effectués entre deux espaces réseau Linux." : replay ? "Les règles modifiées sont simulées ici. Importez le JSON dans Studio pour les tester sous Linux." : "Lancez le test pour vérifier les décisions sur FW1 et capturer les paquets."}</p>
 ${measured ? btn("tab:services", "Comparer les étapes", "services") : ""}
 </aside>`;
}
function ruleAction(cmd, i) {
  if (cmd === "rule-export")
    return save("fw1.json", JSON.stringify(draft, null, 2));
  if (busy) return;
  if (cmd === "rule-run" && !replay) return measure("linux", {}, "all", draft);
  if (cmd === "rule-example" && !replay) return measure("example");
  if (cmd === "rule-import") return $("#policy-file").click();
  const list = draft.rules;
  if (cmd === "rule-add" && list.length < 12)
    list.push({ enabled: true, service: "http", action: "accept" });
  if (cmd === "rule-remove") list.splice(i, 1);
  if (cmd === "rule-reset")
    draft = normalizeRules(info.services?.policy ?? initialRules);
  const j = cmd === "rule-up" ? i - 1 : i + 1;
  if ((cmd === "rule-up" || cmd === "rule-down") && list[j])
    [list[i], list[j]] = [list[j], list[i]];
  rulesPage();
  if (cmd === "rule-add") $("#service-" + (list.length - 1)).focus();
}
async function changeRule(el) {
  if (busy) return;
  try {
    if (el.id === "policy-file") {
      const file = el.files[0];
      if (!file) return;
      if (file.size > 16384)
        throw Error("Fichier trop volumineux. Maximum 16 Ko.");
      const imported = normalizeRules(JSON.parse(await file.text()));
      if (busy || !el.isConnected) return;
      draft = imported;
    } else if (el.id === "fallback") draft.default = el.value;
    else {
      const [field, i] = el.id.split("-");
      draft.rules[i][field] = field === "enabled" ? el.checked : el.value;
    }
    notice("");
    rulesPage();
    if (el.id !== "policy-file") $("#" + el.id).focus({ preventScroll: true });
  } catch (e) {
    el.value = "";
    notice(
      e instanceof SyntaxError ? "Fichier JSON invalide." : e.message,
      true,
    );
  }
}

// Keep the edited fragment independent from the last measured Campus snapshot.
const workshop = {
  source: "ios",
  target: "junos",
  port: 1,
  plan: null,
  text: null,
};
function loadPort(plan) {
  workshop.plan = checkPlan(plan);
  workshop.text = formatConfig(workshop.source, workshop.plan, workshop.port);
}
function candidate() {
  const { source, port, text, plan } = workshop;
  return readFragment(source, port, text, plan);
}
function vendorPage() {
  if (!workshop.plan) loadPort(info.access);
  const { source, target, text, port } = workshop;
  const profile = (id, key, label) =>
    `<label>${label}<select aria-label="${label}" id="${id}" ${busy ? "disabled" : ""}>${Object.entries(
      vendors,
    )
      .map(
        ([k, v]) =>
          `<option value="${k}" ${k === key ? "selected" : ""}>${v}</option>`,
      )
      .join("")}</select></label>`;
  $("main").innerHTML = `<div class="card content workshop">
 <div class="spread svc-head"><div><h2>Atelier CLI</h2><p>Campus &nbsp;·&nbsp; SW1 &nbsp;·&nbsp; VLAN et ports d’accès</p></div>
 <div class="flex service-actions">${replay ? tag("Atelier hors ligne", "blue") : btn("v-sim", "Simuler", "layers", "", busy) + btn("v-linux", busy ? "Test en cours…" : "Tester sous Linux", "play", "primary", busy)}</div></div>
 <div class="ports"></div>
 <div class="translator">
 <section class="console-box">
 ${profile("v-source", source, "Source")}
 <div class="cli-top">${icon("vendors")}<b>SW1</b> / ${portName(source, port)}<span>Édition</span></div>
 <textarea id="v-text" spellcheck="false" autocapitalize="off" autocomplete="off" maxlength="4096" aria-label="Commandes du port" ${busy ? "disabled" : ""}>${esc(text)}</textarea>
 </section>
 ${btn("v-swap", "<span>Inverser les profils</span>", "flip", "swap", busy)}
 <section class="console-box">
 ${profile("v-target", target, "Traduction")}
 <div class="cli-top">${icon("vendors")}<b>SW1</b> / ${portName(target, port)}<span>Lecture</span></div>
 <pre id="v-result"></pre>
 </section>
 </div>
 <div id="v-feedback" role="status"></div>
 <details class="uplink"><summary>Trunk SW1 ↔ R1 · 802.1Q</summary><div></div></details>
 <div class="v-files flex">${btn("v-config", "CLI + trunk", "export")}${btn("v-json", "Plan JSON", "layers")}${btn("v-import", "Importer", "folder", "", busy)}<input type="file" id="v-file" accept=".json,application/json" hidden>
 ${replay ? "" : btn("v-project", "Projet V2", "export", "", busy)}
 ${btn("v-reset", "Restaurer", "reset", "plain", busy)}</div>
 </div><aside class="v-side"></aside>`;
  $("#v-text").oninput = (e) => {
    workshop.text = e.target.value;
    previewPort();
  };
  previewPort();
}
function previewPort() {
  const { source, target, port, plan } = workshop;
  let next, problem;
  try {
    next = candidate();
  } catch (e) {
    problem = e.message;
  }
  const rows = next ?? plan;
  const measured =
    next && JSON.stringify(next) === JSON.stringify(checkPlan(info.access));
  const r = rows[port - 1];
  $(".ports").innerHTML = rows
    .map(
      ({ id, name }, i) =>
        `<button data-act="v-port:${i + 1}" aria-pressed="${port === i + 1}" ${busy ? "disabled" : ""}><span>${icon("port", 16)}PC${i + 1} · ${portName(source, i + 1)}</span><b>${esc(name)}</b><code>VLAN ${id}</code></button>`,
    )
    .join("");
  $("#v-result").textContent = next
    ? formatConfig(target, next, port)
    : "Traduction suspendue";
  $(".uplink div").innerHTML = next
    ? [source, target]
        .map(
          (key) =>
            `<section><b>${vendors[key]}</b><pre>${esc(trunk(key, next).join("\n"))}</pre></section>`,
        )
        .join("")
    : "Corrigez le port sélectionné.";
  $("#v-feedback").className = problem ? "danger" : "";
  $("#v-feedback").innerHTML = problem
    ? icon("close") + esc(problem)
    : icon("ok") +
      `<span>VLAN ${r.id} · ${esc(r.name)} &nbsp;→&nbsp; ${portName(target, port)}</span>`;
  for (const action of ["linux", "sim", "config", "json", "project", "swap"]) {
    const button = $(`[data-act="v-${action}"]`);
    if (button) button.disabled = !!problem || busy;
  }
  const tags = [...new Set(packets.map((f) => f.vlan).filter(Boolean))].sort(
    (a, b) => a - b,
  );
  const run = runs.find((run) => run.mode === "block");
  $(".v-side").innerHTML =
    `<div class="spread"><h2>Port ${port}</h2>${tag(measured ? origin() : problem ? "À corriger" : "Brouillon", measured && native() ? "" : "blue")}</div>
 <div class="v-route">
 ${row("Poste", "PC" + port)}
 ${row("Réseau", `192.168.${port * 10}.0/24`, true)}
 ${row("Port SW1", portName(source, port), true)}
 ${row("VLAN", next ? r.id : "—")}
 ${row("R1 sous Linux", next ? "eth0." + r.id : "—", true)}
 </div>
 ${
   measured
     ? `<div class="v-proof">${title(native() ? "Capture 802.1Q" : "Simulation V2", "activity")}
 ${native() ? row("Tags observés", tags.join(" · "), true) : ""}
 ${row("Ping " + info.source + " → " + info.target, (runs.find((r) => r.mode === "allow") ?? runs[0]).replies + " / 4")}
 ${run ? row("Avec blocage", run.replies + " / 4") + row("Témoin vers PC3", run.control.replies + " / 4") : ""}
 ${btn("tab:" + (native() ? "packet" : "map"), native() ? "Voir les paquets" : "Voir la topologie", native() ? "packet" : "map")}</div>`
     : `<p>${problem ? "Corrigez la commande ou restaurez la dernière configuration testée." : replay ? "Exportez le plan JSON et importez-le dans Studio pour tester cette modification." : "Lancez la simulation ou le test Linux pour appliquer les trois ports et vérifier le trafic."}</p>`
 }
 <p>Modifiez le bloc du port sélectionné. Le labo synchronise le trunk de R1 et conserve les adresses IP. Le trunk transporte les trois VLAN du plan.</p>`;
}
async function vendorAction(a, v) {
  if (busy) return;
  if (a === "v-reset") {
    loadPort(info.access);
    notice("");
    return vendorPage();
  }
  if (a === "v-import") return $("#v-file").click();
  try {
    const plan = candidate();
    if (a === "v-config")
      return save(
        "SW1-" + workshop.target + ".txt",
        formatConfig(workshop.target, plan) + "\n",
      );
    if (a === "v-json")
      return save("campus.json", JSON.stringify(plan, null, 2));
    if (a === "v-project" && !replay) {
      const project = await api({ action: "campus-project", access: plan });
      return save("Campus.netlab", JSON.stringify(project, null, 2));
    }
    if (a === "v-linux" || a === "v-sim") {
      if (!replay)
        return measure(a === "v-linux" ? "linux" : "simulation", {
          access: plan,
        });
      return;
    }
    if (a === "v-port") workshop.port = Number(v);
    if (
      a === "v-swap" ||
      (a === "v-source" && v === workshop.target) ||
      (a === "v-target" && v === workshop.source)
    ) {
      [workshop.source, workshop.target] = [workshop.target, workshop.source];
    } else if (a === "v-target") workshop.target = v;
    else if (a === "v-source") workshop.source = v;
    loadPort(plan);
    notice("");
    vendorPage();
  } catch (e) {
    vendorPage();
    $("#v-text").focus();
    notice(e.message, true);
  }
}
async function importPorts(input) {
  const file = input.files[0];
  if (!file || busy) return;
  try {
    if (file.size > 4096) throw Error("Maximum 4 Ko.");
    const plan = checkPlan(JSON.parse(await file.text()));
    if (busy || !input.isConnected) return;
    loadPort(plan);
    vendorPage();
    notice("");
  } catch (e) {
    input.value = "";
    notice(
      e instanceof SyntaxError ? "Fichier JSON invalide." : e.message,
      true,
    );
  }
}

const cli = {
  active: "R1",
  target: "junos",
  R1: shell("R1", "ios"),
  R2: shell("R2", "vrp"),
  plan: null,
};
const basePlan = {
  R1: { router_id: "1.1.1.1", area: 0 },
  R2: { router_id: "2.2.2.2", area: 0 },
};
function measuredPlan() {
  if (!info.routes || info.routing !== "ospf") return null;
  return (
    info.ospf_plan ?? {
      R1: { router_id: "10.0.0.1", area: 0 },
      R2: { router_id: "10.0.0.2", area: 0 },
    }
  );
}
function termStatus() {
  if (cli.R1.candidate || cli.R2.candidate)
    return { error: "Junos · Utilisez commit ou rollback 0 avant le test." };
  try {
    const plan = ospfPlan(cli.plan),
      saved = measuredPlan();
    return {
      plan,
      measured:
        saved && JSON.stringify(plan) === JSON.stringify(ospfPlan(saved)),
    };
  } catch (e) {
    return { error: e.message };
  }
}
function runLine(line) {
  const s = cli[cli.active];
  line = line.trim();
  if (!line || busy) return;
  const entry = { prompt: prompt(s), line };
  try {
    entry.output = execute(
      s,
      line,
      cli.plan,
      termStatus().measured ? info : null,
    );
  } catch (e) {
    entry.error = e.message;
  }
  storeCommand(s, entry);
}
function storeCommand(s, entry) {
  s.log.push(entry);
  s.log = s.log.slice(-80);
  s.history = [...s.history, entry.line].slice(-80);
  s.cursor = s.history.length;
  s.input = "";
}
const profiles = (key, os, label) =>
  `<select id="${key}" aria-label="${label}" ${busy ? "disabled" : ""}>${Object.entries(
    vendors,
  )
    .map(
      ([k, v]) =>
        `<option value="${k}" ${k === os ? "selected" : ""}>${v}</option>`,
    )
    .join("")}</select>`;

function consoleBox(s, promptText, help, prefix) {
  const n = s.name;
  const output = s.log
    .map(
      (l) =>
        `<div><b>${esc(l.prompt)}</b> ${esc(l.line)}</div>${l.output ? `<div class="answer">${esc(l.output)}</div>` : ""}${l.error ? `<div class="danger">% ${esc(l.error)}</div>` : ""}`,
    )
    .join("");
  return ` <div class="shell">
 <div class="spread"><div class="flex">${icon("vendors", 20)}<b>${n}</b>${profiles(prefix + "-profile", s.os, "Profil de la console")}</div>${tool(prefix + "-clear", "Effacer la console", "trash")}</div>
 <div id="term-log" role="log"><div class="welcome">${esc(vendors[s.os])} · ${n} &nbsp; / &nbsp; ? pour les commandes du mode courant</div>${output}</div>
 <form id="term-form"><label for="term-input">${esc(promptText)}</label><input id="term-input" autocomplete="off" spellcheck="false" autocapitalize="off" maxlength="180" placeholder="Saisir une commande…" value="${esc(s.input)}" ${busy ? "disabled" : ""}><button aria-label="Exécuter" ${busy ? "disabled" : ""}>${icon("right")}</button></form>
 </div>
 <div class="term-help">${help.map((c, i) => btn(prefix + "-fill:" + i, esc(c), "", "", busy)).join("")}</div>`;
}
function bindConsole(s, submit, renderConsole, focus) {
  const input = $("#term-input"),
    log = $("#term-log");
  log.scrollTop = log.scrollHeight;
  input.oninput = () => (s.input = input.value);
  input.onkeydown = (e) => {
    if (["ArrowUp", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
      s.cursor = Math.max(
        0,
        Math.min(
          s.history.length,
          (s.cursor ?? 0) + (e.key === "ArrowUp" ? -1 : 1),
        ),
      );
      input.value = s.input = s.history[s.cursor] ?? "";
    }
  };
  $("#term-form").onsubmit = (e) => {
    e.preventDefault();
    submit(input.value);
    renderConsole(true);
  };
  if (focus) input.focus({ preventScroll: true });
}
let sw = switchSession();
function switchLine(line) {
  line = line.trim();
  if (!line || busy) return;
  const entry = { prompt: switchPrompt(sw), line };
  try {
    const plan = candidate();
    entry.output = switchCommand(sw, line, plan);
    if (JSON.stringify(plan) !== JSON.stringify(candidate())) {
      workshop.port = sw.port;
      loadPort(plan);
    }
  } catch (e) {
    entry.error = e.message;
  }
  storeCommand(sw, entry);
}
function switchPage(focus = false) {
  const plan = candidate();
  const measured =
    !sw.pending &&
    JSON.stringify(plan) === JSON.stringify(checkPlan(info.access));
  const status = sw.pending ? "En attente" : measured ? origin() : "Brouillon";
  const run = runs.find((r) => r.mode === "allow"),
    blocked = runs.find((r) => r.mode === "block");
  const seen = [...new Set(packets.map((p) => p.vlan).filter(Boolean))].sort(
    (a, b) => a - b,
  );
  const disabled = busy || !!sw.pending;
  const help = switchHelp(sw);
  const cards = plan
    .map(
      ({ id, name }, i) =>
        `<div class="sw-access"><span>${icon("port", 16)} ${portName(sw.os, i + 1)}</span><strong>${esc(name)}</strong><code>VLAN ${id}</code></div>`,
    )
    .join("");
  $("main").innerHTML = `<div class="card content terminals switch-panel">
 <div class="spread svc-head"><div><h2>Console SW1</h2><p>Campus &nbsp;·&nbsp; Switch V2 &nbsp;·&nbsp; Trunk 802.1Q vers R1</p></div>
 <div class="flex service-actions">${tag(status, measured && native() ? "" : "blue")}${replay ? "" : btn("sw-sim", "Simuler", "layers", "", disabled) + btn("sw-linux", busy ? "En cours…" : "Tester sous Linux", "play", "primary", disabled)}</div></div>
 <div class="sw-grid">${cards}</div>
 ${consoleBox(sw, switchPrompt(sw), help, "sw")}
 ${sw.pending ? `<p class="sw-pending">VLAN ${sw.pending.id} · ${esc(sw.pending.name)} &nbsp; / &nbsp; ${sw.pending.port ? "Validez avec commit." : "Affectez le VLAN à un port d’accès pour finaliser le plan."}</p>` : ""}
 <div class="v-files flex">${btn("sw-save", "Plan JSON", "export", "", disabled)}${btn("tab:vendors", "Atelier CLI", "vendors", "", disabled)}${sw.pending ? btn("sw-cancel", "Annuler la saisie", "close", "", busy) : ""}${btn("sw-reset", "Restaurer", "reset", "plain", busy)}</div>
 </div><aside class="term-aside">
 <div class="spread"><h2>Trunk vers R1</h2>${tag("802.1Q", "blue")}</div>
 <pre class="sw-config">${esc(trunk(sw.os, plan).join("\n"))}</pre>
 ${
   measured
     ? `<div class="v-proof">${title(native() ? "Capture 802.1Q" : "Simulation V2", "activity")}
 ${native() ? `<div class="sw-chips">${seen.map((id) => btn("sw-vlan:" + id, "VLAN " + id, "", "", busy)).join("")}</div>` : ""}
 ${row(info.source + " → " + info.target, (run ?? runs[0]).replies + " / 4")}
 ${blocked ? row("Avec blocage", blocked.replies + " / 4") + row("Témoin vers PC3", blocked.control.replies + " / 4") : ""}
 ${btn("tab:" + (native() ? "packet" : "map"), native() ? "Voir les paquets" : "Voir la topologie", native() ? "packet" : "map")}</div>`
     : `<p>${replay ? "Exportez le plan et importez-le dans l’Atelier CLI de Studio pour lancer le test Linux." : "Les résultats apparaîtront après un nouveau test. R1 utilise les trois VLAN du plan."}</p>`
 }
 <p>Le profil change la syntaxe de SW1. Chaque poste garde son réseau IP et utilise un VLAN distinct. Cliquez sur une commande puis validez avec Entrée.</p>
 </aside>`;
  bindConsole(sw, switchLine, switchPage, focus);
}
function switchAction(a, v) {
  if (busy) return;
  notice("");
  if (a === "sw-vlan") {
    filter = "VLAN " + v;
    query = "";
    frame = 0;
    tab = "packet";
    return render();
  }
  if (a === "sw-fill") sw.input = switchHelp(sw)[+v];
  if (a === "sw-clear") sw.log = [];
  if (a === "sw-profile") {
    if (sw.pending)
      notice(
        "Affectez le VLAN ou annulez la saisie avant de changer de profil.",
        true,
      );
    else sw = switchSession(v);
  }
  if (a === "sw-reset" || a === "sw-cancel") {
    if (a === "sw-reset") loadPort(info.access);
    sw = switchSession(sw.os);
  }
  if (!sw.pending) {
    if (a === "sw-save")
      return save("SW1.json", JSON.stringify(candidate(), null, 2));
    if (!replay && (a === "sw-linux" || a === "sw-sim"))
      return measure(a === "sw-linux" ? "linux" : "simulation", {
        access: candidate(),
      });
  }
  return switchPage(true);
}

function resetShell(plan) {
  cli.plan = ospfPlan(plan);
  for (const n of ["R1", "R2"]) cli[n] = shell(n, cli[n].os);
}
let inspectSessions;
function initInspection() {
  if (!inspectSessions)
    inspectSessions = {
      active: "R1",
      R1: shell("R1", "ios"),
      R2: shell("R2", state.routing === "eigrp" ? "ios" : "vrp"),
    };
}
function inspectionPage(focus = false) {
  initInspection();
  const n = inspectSessions.active,
    s = inspectSessions[n],
    protocol = state.routing;
  const help = probeCommands(s.os, protocol);
  const route = info.routes?.[n];
  const nodes = ["R1", "R2"].map(
    (k) =>
      `<button data-act="probe-node:${k}" aria-pressed="${k === n}">${icon("route", 22)}<span><b>${k}</b> · ${vendors[inspectSessions[k].os]}<code>${esc(info.routes?.[k]?.prefix || "Aucune mesure")}</code></span></button>`,
  );
  $("main").innerHTML = `<div class="card content terminals">
 <div class="spread svc-head"><div><h2>Consoles ${protocols[protocol]}</h2><p>WAN intersites · Consultation des résultats Linux</p></div>
 <div class="flex">${tag(origin(), "blue")}${replay ? "" : btn("linux", busy ? "En cours…" : "Tester sous Linux", "play", "primary", busy)}</div></div>
 <div class="term-nodes">${nodes[0]}<div class="transit">${icon("flip")}<code>10.0.0.0/30</code></div>${nodes[1]}</div>
 ${consoleBox(s, prompt(s), help, "probe")}</div>
 <aside class="term-aside"><h2>${n} · ${protocols[protocol]}</h2><p>Sorties adaptées du rapport. Les commandes de consultation ne modifient pas les VM.</p>
 ${route ? row("Prochain saut", route.via, true) + row("Réseau appris", route.prefix, true) + (route.neighbor ? row("Voisinage", route.neighbor) : "") + btn("tab:route", "Voir le routage", "route", "foot") : !state.reverse && protocol !== "static" ? btn("archive", "Ouvrir la capture incluse", "folder", "foot", busy) : "<p>Lancez le test Linux pour consulter la table.</p>"}</aside>`;
  bindConsole(
    s,
    (line) => {
      if (!line.trim() || busy) return;
      const entry = { line, prompt: prompt(s) };
      try {
        entry.output = inspect(s, line, protocol, info);
      } catch (e) {
        entry.error = e.message;
      }
      storeCommand(s, entry);
    },
    inspectionPage,
    focus,
  );
}
function inspectionAction(a, v) {
  if (busy) return;
  const s = inspectSessions[inspectSessions.active];
  if (a === "probe-clear") s.log = [];
  if (a === "probe-profile") inspectSessions[s.name] = shell(s.name, v);
  if (a === "probe-fill")
    s.input = probeCommands(s.os, state.routing)[Number(v)];
  if (a === "probe-node") inspectSessions.active = v;
  inspectionPage(true);
}

function terminalPage(focus = false) {
  if (state.routing !== "ospf") return inspectionPage(focus);
  if (!cli.plan) resetShell(measuredPlan() ?? basePlan);
  const n = cli.active,
    s = cli[n],
    r = s.candidate ?? cli.plan[n];
  const { error, measured } = termStatus();
  const disabled = busy || !!error;
  const help = commands(s, r);
  const stats = measured ? info.outage : null;
  const nodes = ["R1", "R2"].map(
    (k) =>
      `<button data-act="term-node:${k}" aria-pressed="${k === n}" ${busy ? "disabled" : ""}>${icon("route", 22)}<span><b>${k}</b> · ${vendors[cli[k].os]}<code>${cli.plan[k].router_id} &nbsp;·&nbsp; Area ${cli.plan[k].area}</code></span></button>`,
  );
  $("main").innerHTML = `<div class="card content terminals">
 <div class="spread svc-head"><div><h2>Consoles OSPF</h2><p>WAN intersites &nbsp;·&nbsp; R1 ↔ R2 &nbsp;·&nbsp; FRRouting</p></div>
 <div class="flex">${tag(measured ? origin() : error ? "À vérifier" : "Brouillon", error ? "red" : "blue")}${replay ? "" : btn("term-linux", busy ? "En cours…" : "Tester sous Linux", "play", "primary", disabled)}</div></div>
 <div class="term-nodes">${nodes[0]}<div class="transit">${icon("flip")}<code>10.0.0.0/30</code></div>${nodes[1]}</div>
 ${consoleBox(s, prompt(s), help, "term")}
 ${error ? `<p class="danger">${esc(error)}</p>` : ""}
 <div class="v-files flex">${btn("term-save", "Plan OSPF", "export", "", disabled)}${btn("term-import", "Importer", "folder", "", busy)}<input type="file" id="term-file" hidden accept=".json,application/json">${btn("term-reset", "Restaurer", "reset", "plain", busy)}</div>
 </div>
 <aside class="term-aside">
 <div class="spread"><h2>${n} · Extrait</h2>${profiles("term-target", cli.target, "Traduction")}</div>
 <pre>${esc(snippet(cli.target, r))}</pre>
 ${
   stats
     ? `<div class="v-proof">
 ${title("Voisinage OSPF", "activity")}
 ${row("État", info.routes[n].neighbor)}
 ${row("Réseau appris", info.routes[n].prefix, true)}
 ${row("Retrait", seconds(stats.withdraw_ms))}
 ${row("Retour", seconds(stats.recovery_ms))}
 ${btn("message:Hello", "Messages Hello", "packet")}
 </div>`
     : `<p>${replay ? "Cette page traduit les commandes hors ligne. Importez le plan dans Studio pour obtenir de nouvelles mesures." : "Choisissez deux identifiants distincts et une zone commune de 0 à 255. Le test lance deux VM et vérifie les messages Hello, la coupure et le rétablissement."}</p>`
 }
 <p>Le labo place le LAN passif et le transit dans la même zone. Les commandes de consultation lisent la dernière mesure compatible.</p>
 </aside>`;
  bindConsole(s, runLine, terminalPage, focus);
}
function termAction(a, v) {
  if (busy) return;
  const s = cli[cli.active];
  notice("");
  if (a === "term-node") cli.active = v;
  if (a === "term-clear") s.log = [];
  if (a === "term-save")
    return save("ospf.json", JSON.stringify(ospfPlan(cli.plan), null, 2));
  if (a === "term-import") return $("#term-file").click();
  if (a === "term-reset") {
    resetShell(measuredPlan() ?? basePlan);
    notice("");
  }
  if (a === "term-target") cli.target = v;
  if (a === "term-profile") {
    if (s.candidate) {
      notice("Junos · Utilisez commit ou rollback 0.", true);
      return terminalPage(true);
    }
    if (cli.target === v) cli.target = s.os;
    cli[s.name] = shell(s.name, v);
  }
  if (a === "term-fill")
    s.input = commands(s, s.candidate ?? cli.plan[s.name])[Number(v)];
  if (a === "term-linux" && !replay && !termStatus().error)
    return measure(
      "linux",
      { routing: "ospf" },
      "all",
      null,
      ospfPlan(cli.plan),
    );
  terminalPage(true);
}
async function importOspf(input) {
  const file = input.files[0];
  if (!file || busy) return;
  try {
    if (file.size > 4096) throw Error("Maximum 4 Ko.");
    const plan = ospfPlan(JSON.parse(await file.text()));
    if (!input.isConnected || busy) return;
    resetShell(plan);
    notice("");
    terminalPage();
  } catch (e) {
    input.value = "";
    notice(
      e instanceof SyntaxError ? "Fichier JSON invalide." : e.message,
      true,
    );
  }
}

async function equipmentPage() {
  const modal = document.createElement("dialog");
  modal.className = "equipment";
  modal.innerHTML = `<div class="spread"><div><h2>Équipements V1</h2><p>Interfaces pédagogiques · Les brouillons restent dans cette session, séparés des VM du WAN.</p></div><form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div>
 <div class="eq-grid"><div><input type="search" aria-label="Rechercher un modèle" placeholder="Marque ou modèle…" /><div class="eq-list"></div></div>
 <div class="eq-preview"></div></div>`;
  document.body.append(modal);
  modal.onclose = () => modal.remove();
  modal.showModal();
  const el = (s) => modal.querySelector(s),
    preview = el(".eq-preview"),
    list = el(".eq-list");
  let catalog,
    selected,
    version = 0;
  const fail = (e) => (preview.textContent = e.message);
  try {
    catalog = await api({ action: "equipment" });
  } catch (e) {
    return fail(e);
  }
  function showList() {
    const search = el("input").value.trim().toLowerCase();
    list.innerHTML =
      Object.entries(catalog)
        .filter(([key, m]) =>
          [key, m.brand, m.model, types[m.role]]
            .join(" ")
            .toLowerCase()
            .includes(search),
        )
        .sort(
          ([, a], [, b]) =>
            a.brand.localeCompare(b.brand) || a.model.localeCompare(b.model),
        )
        .map(
          ([key, m]) =>
            `<button data-model="${esc(key)}" aria-pressed="${key === selected}">${icon(m.role === "firewall" ? "shield" : m.role === "switch" ? "layers" : "route", 18)}<span>${esc(m.brand)}<small>${esc(m.model)}</small></span></button>`,
        )
        .join("") || "<p>Aucun modèle</p>";
  }
  async function select(model, changes = {}) {
    const request = ++version;
    selected = model;
    showList();
    const m = catalog[model];
    if (!changes.text) preview.textContent = "Chargement…";
    try {
      const result = await api({ action: "equipment", model, ...changes });
      if (request !== version) return;
      preview.innerHTML = `<div class="spread"><div>${tag(types[m.role] + " · " + result.name, "blue")}<h2>${esc(m.brand)} · ${esc(m.model)}</h2></div>
 <a class="eq-open" href="${esc(result.url)}" target="_blank" rel="noreferrer noopener">Ouvrir l’interface ${icon("right", 16)}</a></div>
 <div class="spread">${title("Configuration du brouillon", "terminal")}<div class="flex"><button class="eq-refresh">${icon("reset", 16)}Actualiser</button>${result.config ? '<button class="eq-save">Exporter</button>' : ""}</div></div>
 ${
   result.config
     ? `${result.ospf && state.lab === "wan" && !busy ? `<div class="spread eq-copy"><span>Copier l’identité OSPF · ${esc(result.ospf.router_id)} · Aire 0</span><div class="flex"><button data-copy="R1">Vers R1</button><button data-copy="R2">Vers R2</button></div></div>` : ""}<pre>${esc(result.config)}</pre><form class="eq-cli"><textarea aria-label="Bloc CLI" placeholder="${esc(result.hint || "Saisir les commandes de configuration…")}" spellcheck="false" maxlength="4000" required></textarea>
 <div class="spread"><span role="status">${changes.text ? "Brouillon mis à jour." : ""}</span><button class="primary">Appliquer au brouillon</button></div></form>`
     : "<p>Ce modèle ne dispose pas de traduction CLI dans V1. Ouvrez son interface pour consulter les fonctions disponibles.</p>"
 }`;
      for (const button of preview.querySelectorAll("[data-copy]"))
        button.onclick = async () => {
          if (busy) return;
          const target = button.dataset.copy;
          try {
            if (cli.R1.candidate || cli.R2.candidate)
              throw Error(
                "Terminez le commit ou rollback Junos avant la copie.",
              );
            const fresh = await api({ action: "equipment", model });
            if (request !== version || busy || !modal.open) return;
            if (fresh.revision !== result.revision)
              throw Error("Le brouillon a changé. Actualisez avant la copie.");
            const plan = ospfPlan({
              ...(cli.plan ?? measuredPlan() ?? basePlan),
              [target]: result.ospf,
            });
            if (state.routing !== "ospf") {
              await measure("simulation", { routing: "ospf" });
              if (state.routing !== "ospf") return;
            }
            cli.plan = plan;
            cli.active = target;
            cli[target] = shell(target, cli[target].os);
            modal.close();
            tab = "terminal";
            render();
            notice(
              "Identité OSPF copiée vers " +
                target +
                ". Lancez le test Linux pour vérifier le plan.",
            );
          } catch (e) {
            const msg = el(".eq-cli span");
            msg.className = "danger";
            msg.textContent = e.message;
          }
        };
      el(".eq-refresh").onclick = () => select(model);
      if (result.config) {
        el(".eq-save").onclick = () => save(model + ".txt", result.config);
        el(".eq-cli").onsubmit = (e) => {
          e.preventDefault();
          const text = el("textarea").value.trim();
          if (text) select(model, { revision: result.revision, text });
        };
      }
    } catch (e) {
      if (request !== version) return;
      if (!changes.text) return fail(e);
      const warning = el(".eq-cli span");
      warning.className = "danger";
      warning.textContent = e.message;
    }
  }
  list.onclick = (e) => {
    const button = e.target.closest("button");
    if (button) select(button.dataset.model);
  };
  el("input").oninput = showList;
  await select(
    state.lab === "firewall"
      ? "fortigate"
      : state.lab === "campus"
        ? "cisco-9200l"
        : "cisco-isr4331",
  );
  list
    .querySelector("[aria-pressed=true]")
    ?.scrollIntoView({ block: "nearest" });
}

// Both views use the same topology, measurements and live session.
let simple = !replay && localStorage.getItem("studio.view") !== "advanced";
const guided = () => simple && tab === "map" && state.lab !== "custom";

function changeView(useSimple) {
  pause();
  simple = useSimple;
  localStorage.setItem("studio.view", simple ? "simple" : "advanced");
  if (simple) {
    tab = "map";
    if (control) resetTrace();
  }
  render();
}

function guideHelp() {
  const dialog = document.createElement("dialog");
  dialog.className = "guide-help";
  dialog.setAttribute("aria-labelledby", "guide-title");
  dialog.innerHTML = `<div class="spread"><h2 id="guide-title">Prendre en main le labo</h2>
    <form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div>
    <ol>
      <li><b>Suivre un ping</b><p>Un ping vérifie si un autre poste répond. Cliquez sur « Voir le trajet » pour suivre un paquet entre ${esc(info.source)} et ${esc(info.target)}.</p></li>
      <li><b>Comparer les résultats</b><p>Choisissez un scénario sous la carte. Lors du blocage, aucune réponse n’est attendue. La carte indique où le paquet s’arrête.</p></li>
      <li><b>Ouvrir un appareil</b><p>Cliquez sur son icône. CLI ouvre le terminal. GUI ouvre l’interface web dans un autre onglet quand elle est disponible.</p></li>
      <li><b>Tester sous Linux</b><p>La simulation fonctionne sans machine virtuelle (VM). Le bouton en haut de la carte lance les tests sous Linux. Si les VM restent en ligne, cliquez sur « Arrêter » pour libérer la mémoire.</p></li>
    </ol><p>La vue avancée donne accès aux protocoles, aux paquets et aux exports. Changer de vue conserve vos résultats.</p>`;
  document.body.append(dialog);
  dialog.onclose = () => dialog.remove();
  dialog.showModal();
}

function simpleResults() {
  const r = runs[sel];
  const blocked = r.mode === "block";
  const names = {
    simulation: "Référence",
    allow: "Autorisé",
    block: "Bloqué",
    restore: "Rétabli",
  };
  const explanation = !r.ok
    ? "Résultat inattendu. Vérifiez les règles et les liens dans la vue avancée."
    : blocked
      ? `Aucune réponse attendue. ${esc(policyNode())} bloque le ping avant ${esc(info.target)}.`
      : r.mode === "simulation"
        ? "La simulation sert de point de comparaison avant le filtrage."
        : r.mode === "restore"
        ? `Après le rétablissement, ${esc(info.target)} répond de nouveau à ${esc(info.source)}.`
        : `${esc(info.target)} a répondu à ${r.replies} pings sur ${r.sent} envoyés par ${esc(info.source)}.`;
  return `<div class="card ping-results">
    <div class="spread"><h2>Résultats du ping</h2>${tag(native() ? origin() : "Simulation", native() && !data.archived ? "" : "blue")}</div>
    <div class="scenarios" role="group" aria-label="Comparer les scénarios">${runs.map((test,i) =>
      `<button data-act="run:${i}" aria-pressed="${sel === i}" class="${test.ok ? "" : "danger"}">
        ${icon(test.mode === "simulation" ? "layers" : test.mode === "restore" ? "reset" : "shield", 16)}
        ${names[test.mode]}<b>${test.replies}/${test.sent}</b></button>`).join("")}</div>
    <p role="status" class="${r.ok ? "" : "danger"}">${icon(r.ok ? "ok" : "close", 18)}${explanation}</p>
  </div>`;
}

function simpleMap() {
  const persist = hasLive() && state.routing in basic;
  const count = {campus: 5, firewall: 3, wan: 2}[state.lab];
  const start = live ? "Retester" : persist ? `Démarrer les ${count} VM` : "Tester sous Linux";
  const path = hops();
  const playback = timer ? "Pause" : step >= 0 && step < path.length - 1 ? "Continuer" : "Voir le trajet";
  const status = live
    ? `<span class="online-label"><i class="dot"></i>${Object.keys(live.boot_ids).length} VM en ligne · <span data-uptime>${timeLive()}</span></span>`
    : persist ? "Lance les tests et garde les VM en ligne" : "Arrêt automatique après le test";
  $("nav").innerHTML = btn("simple", "Vue simple", "map", "active") + btn("advanced", "Vue avancée", "rules");
  $("nav .active").setAttribute("aria-pressed", "true");
  $(".tools").innerHTML = btn("help", "Aide") + tool("theme", "Changer de thème",
    document.documentElement.classList.contains("light") ? "moon" : "sun");
  $("main").innerHTML = `<div class="workspace"><div class="map card">
    <div class="guide-bar">
      <div>${picker("lab", labs, state.lab, labs[state.lab], "title", busy || !!live)}
        <p>${esc(info.source)} → ${esc(info.target)} · ${data.nodes.length} équipements</p></div>
      <div class="guide-start"><div class="flex">
        ${live ? btn("live-stop", "Arrêter", "stop", "stop-vm", busy) : ""}
        ${btn(!live && persist ? "live-start" : "linux", busy ? "En cours…" : start, live ? "reset" : "play", "primary", busy)}
      </div><small>${busy ? "Test en cours" : status}</small></div>
    </div>
    <div class="graph"></div>
    <div class="guide-play">
      ${btn("play", playback, timer ? "pause" : "play", "play", busy || !path.length)}
      <span class="readout"></span>
      <div class="flex">${tool("prev", "Étape précédente", "prev")}${tool("next", "Étape suivante", "next")}</div>
    </div>
  </div>${simpleResults()}</div><aside></aside>`;
  $("#lab").setAttribute("aria-label", "Choisir un labo");
  draw();
  inspector();
}

function simpleDevice(d, links, vm) {
  const descriptions = {
    firewall: "Filtre les paquets entre les deux réseaux selon les règles du pare-feu.",
    router: "Choisit le chemin des paquets pour les envoyer vers un autre réseau.",
    switch: "Relie les appareils du réseau local et transmet les trames au bon port.",
    pc: d.name === info.source ? "Envoie les pings dans ce test."
      : d.name === info.target ? "Répond aux pings qui lui parviennent." : "Poste du réseau local.",
  };
  const access = accessButtons(d);
  const mode = data.archived
    ? "Capture"
    : vm ? (live ? "VM en ligne" : "Mesure Linux") : "Simulé";
  $("aside").innerHTML = `<div class="spread"><h2>Appareil sélectionné</h2>${tag(mode, vm && !data.archived ? "" : "blue")}</div>
    <div class="device"><svg viewBox="0 0 110 90"><use href="#${d.kind}" width="110" height="90"/></svg>
      <div><strong>${esc(node)}</strong><div class="subtitle">${types[d.kind]}</div></div></div>
    <p>${descriptions[d.kind]}</p>
    ${access ? `<section>${title("Accès à " + node, "terminal")}${access}</section>` : ""}
    <section>${title("Connexions directes", "port")}
      ${links.map(([a,,b]) => {
        const peer = a === node ? b : a;
        const index = data.nodes.findIndex((x) => x.name === peer);
        return `<button class="peer" data-act="peer:${index}">${esc(peer)}<span>${types[data.nodes[index].kind]}</span>${icon("right",16)}</button>`;
      }).join("")}
    </section>
    ${d.address ? row("Adresse IP", d.address, true) : ""}
    ${btn("advanced", "Détails techniques", "layers", "foot")}`;
}

function render() {
  document.body.classList.toggle("guided", guided());
  if (guided()) return simpleMap();
  $("nav").innerHTML = Object.entries(
    info.firewall
      ? { ...tabs, services: "Services", rules: "Règles" }
      : state.lab === "campus"
        ? { ...tabs, vendors: "Atelier CLI", switch: "SW1" }
        : state.lab === "wan"
          ? { ...tabs, terminal: "Terminal" }
          : tabs,
  )
    .map(([k, v]) => btn("tab:" + k, v, k, k === tab ? "active" : ""))
    .join("");
  $(".tools").innerHTML =
    (!replay && state.lab !== "custom" ? btn("simple", "Vue simple", "map", "back-simple") : "") +
    (replay
      ? ""
      : '<button class="eq-launch" data-act="equipment" title="Équipements V1" aria-label="Équipements V1">' +
        icon("layers", 17) +
        "Équipements</button>") +
    tool(
      "theme",
      "Changer de thème",
      document.documentElement.classList.contains("light") ? "moon" : "sun",
    ) +
    picker(
      "export",
      {
        "": "Exporter",
        json: "Rapport JSON",
        ...(native() ? { pcap: "Capture PCAP" } : {}),
      },
      "",
      icon("export") + "Exporter",
    );
  if (tab === "switch") return switchPage();
  if (tab === "terminal") return terminalPage();
  if (tab === "vendors") return vendorPage();
  if (tab === "rules") return rulesPage();
  if (tab === "services") return servicePage();
  if (tab === "packet") return packetPage();
  if (tab === "route") return routing();
  const route = info.wan
    ? picker(
        "routing",
        state.lab === "wan" ? protocols : basic,
        state.routing,
        "Linux · " + protocols[state.routing],
        "",
        busy,
      )
    : "";
  const sub = `${data.nodes.length} équipements &nbsp;·&nbsp; ${data.links.length} liaisons`;
  $("main").innerHTML = `<div class="workspace"><div class="map card">
 <div class="bar"><div>${replay ? `<h2>${labs[state.lab]}</h2>` : picker("lab", labs, state.lab, labs[state.lab], "title", busy)}
 <div class="subtitle">${sub}</div></div>
 <div class="flex">${info.endpoints ? btn("host-report", `${info.vms} VM<span> · ${info.memory_mib} Mio</span>`, "chip", "vm-proof", busy) : ""}${replay ? tag(info.trunk ? "Capture · 802.1Q" : "Lecture hors ligne · " + protocols[info.routing], "blue") : `${route}${tool("flip", "Inverser le sens", "flip", "")}${btn("linux", busy ? "En cours…" : live ? "Retester" : "Tester sous Linux", "play", "primary", busy)}`}</div></div>
 ${liveStrip()}
 <div class="graph"></div>
 <div class="playbar"><div class="mini">${tool("prev", "Saut précédent", "prev")}${btn("play", timer ? "Pause" : "Rejouer", timer ? "pause" : "play", "play")}${tool("next", "Saut suivant", "next")}
 <select id="seq" aria-label="Ping">${[0, 1, 2, 3].map((n) => `<option value="${n}" ${n === seq ? "selected" : ""}>Ping ${n + 1}</option>`).join("")}</select></div>
 <span class="readout"></span>
 <div class="mini">${tool("minus", "Zoom arrière", "minus")}${btn("fit", Math.round(zoom * 100) + "%", "", "plain")}${tool("plus", "Zoom avant", "plus")}${tool("reset", "Réinitialiser la disposition", "fit")}</div></div>
 </div><div class="card results">${results()}</div></div><aside></aside>`;
  draw();
  inspector();
}
function results() {
  return `<div class="spread"><div class="flex"><h2>Tests de flux</h2>${tag(origin(), native() && !data.archived ? "" : "blue")}</div>
 ${runs[sel].control ? btn("control", control ? "Flux principal" : "Flux témoin", "flip", "plain") : `<small>${esc(info.source)} &nbsp; → &nbsp; ${esc(info.target)} &nbsp; · &nbsp; ICMP</small>`}</div>
 <div class="scroll"><table><thead><tr><th>Scénario</th><th>Règle ACL</th><th>Reçus à destination</th><th>Réponses</th><th>Résultat</th></tr></thead>
 <tbody>${runs
   .map((r, i) => {
     const f = control && sel === i ? r.control : r;
     return `<tr data-act="run:${i}" tabindex="0" class="${sel === i ? "chosen" : ""}"><td><span class="inline">${icon(["layers", "shield", "shield", "reset"][i], 17)}${f === r ? labels[r.mode] : "Témoin · " + esc(f.info.target)}</span></td>
 <td>${f !== r ? "Hors règle" : r.decision === "deny" ? '<span class="danger">Deny</span>' : r.decision ? "Permit" : "—"}</td>
 <td>${f.delivered} / ${f.sent}</td><td><span class="bars">${[0, 1, 2, 3].map((k) => `<i class="${k >= f.replies ? "off" : ""}"></i>`).join("")}</span>${f.replies} / ${f.sent}</td>
 <td><span class="verdict ${f.ok ? "" : "danger"}">${icon(f.ok ? "ok" : "close", 16)} ${f.ok ? "Conforme" : "Écart"}</span></td></tr>`;
   })
   .join("")}</tbody></table></div>`;
}
function policyNode() {
  return info.firewall?.name || info.router;
}
function bridgePanel() {
  const r = current();
  const inbound = r.trace.filter(
    (h) => h.echo === 8 && h.direction === "transit",
  );
  const outbound = r.trace.filter(
    (h) => h.echo === 8 && h.direction === "forward",
  );
  const pass = r.decision !== "deny";
  const routes =
    r.mode === "block"
      ? info.firewall.routes_during_block
      : r.mode === "simulation"
        ? "La simulation sert de point de comparaison avant le filtrage."
        : r.mode === "restore"
        ? info.outage?.recovered_routes || info.routes
        : info.routes;
  const neighbor = routes?.[info.router]?.neighbor;
  return `<section>${title("Pont transparent · br0", "port")}
 <div class="bridge-counts">
 ${[inbound, outbound].map((frames, i) => `<button data-act="side:${i}" ${frames.length ? "" : "disabled"}><small>${i ? "Sortie" : "Entrée"} · ${esc(info.firewall.links[i][3])}</small><b>${frames.length} / 4</b><small>${i ? "Vers " + esc(info.target) : "Depuis " + esc(info.source)}</small></button>`).join("")}
 </div></section><section>
 <div class="spread"><h3>Requêtes ICMP</h3>${tag(!r.ok ? "Écart" : pass ? "Transmises" : "Bloquées", r.ok && pass ? "" : "red")}</div>
 <div class="fire-flow"><span>${esc(info.routers[0])}</span><b>→</b><strong>FW1</strong><b class="${pass ? "" : "danger"}">${pass ? "→" : "×"}</b><span>${esc(info.routers[1])}</span></div>
 ${row("TTL avant / après", (inbound[0]?.ttl ?? "—") + " / " + (outbound[0]?.ttl ?? "—"))}
 ${sel > 0 && neighbor ? row("Voisinage OSPF", neighbor) : ""}
 </section>`;
}
function labConsole(d) {
  if (
    state.lab === "wan" &&
    d.kind === "router" &&
    ["R1", "R2"].includes(d.name)
  )
    return "terminal";
  if (state.lab === "campus" && d.kind === "switch" && d.name === "SW1")
    return "switch";
  return null;
}
function guiLink(d, access) {
  if (!access?.url) return "";
  return `<a href="${esc(access.url)}" target="_blank" rel="noopener noreferrer" title="${esc(access.gui)} · ${esc(d.name)}" aria-label="GUI · ${esc(d.name)}">${icon("web", 17)}${guided() ? "Web GUI" : "GUI"}</a>`;
}
function accessButtons(d) {
  const access = data.management?.[d.name];
  if (!access && !labConsole(d)) return "";
  return `<div class="node-actions" role="group" aria-label="Accès à ${esc(d.name)}"><button data-act="node-cli" aria-label="CLI · ${esc(d.name)}">${icon("terminal", 18)}${guided() ? "Terminal CLI" : "CLI"}</button>${guiLink(d, access)}</div>`;
}
function dismissAccess() {
  $(".node-menu")?.remove();
}
function chooseAccess(keyboard = false) {
  dismissAccess();
  const d = data.nodes.find((x) => x.name === node);
  const graph = $(".graph");
  if (!graph || !d) return;
  const actions = accessButtons(d);
  if (!actions) return;
  const anchor = Array.from(graph.querySelectorAll("[data-node]")).find(
    (g) => g.dataset.node === node,
  );
  const rect = anchor.getBoundingClientRect(),
    area = graph.getBoundingClientRect();
  const menu = document.createElement("div");
  menu.className = "node-menu";
  menu.innerHTML = `<div class="spread"><strong>${esc(node)}</strong><small>${esc(data.management?.[node]?.profile ?? "Console du labo")}</small></div>${actions}`;
  graph.append(menu);
  // Prefer a nearby gap that keeps other nodes available to click.
  const w = menu.offsetWidth,
    h = menu.offsetHeight;
  const left = rect.left - area.left,
    top = rect.top - area.top,
    mid = left + rect.width / 2 - w / 2;
  const next = top + rect.height + 8,
    above = top - h - 8,
    side = top + (rect.height - h) / 2;
  const others = Array.from(graph.querySelectorAll("[data-node], svg > g[pointer-events=none]"), (g) =>
    g.getBoundingClientRect(),
  );
  const placements = [
    [mid, next],
    [mid, above],
    [left + rect.width + 8, side],
    [left - w - 8, side],
    [mid - w / 3, next],
    [mid + w / 3, next],
    [(area.width - w) / 2, area.height - h - 12],
  ];
  let least = Infinity;
  for (const [x, y] of placements) {
    const px = Math.max(5, Math.min(x, area.width - w - 5)),
      py = Math.max(5, Math.min(y, area.height - h - 5));
    const l = area.left + px,
      t = area.top + py;
    const overlap = others.reduce(
      (sum, r) =>
        sum +
        Math.max(0, Math.min(r.right + 4, l + w) - Math.max(r.left - 4, l)) *
          Math.max(0, Math.min(r.bottom + 4, t + h) - Math.max(r.top - 4, t)),
      0,
    );
    if (overlap < least) {
      menu.style.left = px + "px";
      menu.style.top = py + "px";
      least = overlap;
    }
    if (!overlap) break;
  }
  if (keyboard) menu.querySelector("button").focus();
}
function openLabConsole(d) {
  const target = labConsole(d);
  if (target === "terminal") {
    cli.active = d.name;
    if (state.routing !== "ospf") {
      initInspection();
      inspectSessions.active = d.name;
    }
  }
  if (target) action("tab:" + target);
}
async function nodeConsole() {
  const d = data.nodes.find((x) => x.name === node),
    access = data.management?.[node];
  dismissAccess();
  pause();
  if (!access) return openLabConsole(d);
  const context = { action: "console", node: d.name, lab: state.lab };
  const direct = d.kind === "pc" && campusLive() ? live : null;
  const routerLive =
    d.kind === "router" && live && live.lab !== "campus" ? live : null;
  const modal = document.createElement("dialog");
  modal.className = "node-console";
  modal.setAttribute("aria-label", "CLI · " + d.name);
  const commands = {
    router: [
      "enable",
      "show ip interface brief",
      "show ip route",
      ...(routerLive?.routing === "ospf" ? ["show ip ospf neighbor"] : []),
    ],
    switch: [
      "enable",
      "show vlan brief",
      "show interfaces status",
      ...(info.switch ? ["show mac address-table"] : []),
    ],
    pc: [
      "ipconfig",
      "ipconfig /all",
      "arp -a",
      ...(direct
        ? Object.keys(direct.hosts)
            .filter((n) => n !== d.name)
            .map((n) => "ping " + n)
        : []),
    ],
    firewall: [
      "get system status",
      "show system interface",
      "show firewall policy",
    ],
  }[d.kind];
  modal.innerHTML = `<div class="spread"><div class="flex">${icon("terminal", 22)}<h2>CLI · ${esc(d.name)}</h2>${tag(access.profile, "blue")}</div><div class="flex">${guiLink(d, access)}<form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div></div>
  <p>${esc(labs[state.lab])} · Brouillon V1 partagé avec la GUI. ${routerLive ? "Routes et voisinage lus dans Linux. La configuration reste dans le brouillon." : canSync() ? "Ouvrez le plan IPv4 pour appliquer les adresses LAN." : campusLive() ? (d.kind === "pc" ? (direct ? "Ping entre PC en direct sous Linux. Les autres commandes utilisent le brouillon. Appliquez les IPv4 via le plan VLAN." : "Les IPv4 fixes du même sous-réseau sont appliquées via le plan VLAN. Les commandes de ce terminal restent simulées.") : info.switch && d.kind === "switch" ? "Table MAC de la dernière mesure Linux, disponible tant que le brouillon reste identique." : "Ouvrez le plan VLAN pour appliquer les accès de SW1.") : "Les mesures Linux restent séparées."}</p>
  <div class="node-shell"><div role="log" aria-live="polite"></div><form><label for="node-line">…</label><input id="node-line" aria-label="Commande" maxlength="512" autocomplete="off" autocapitalize="off" spellcheck="false" disabled/><button aria-label="Exécuter">${icon("right")}</button></form></div>
  <div class="node-help">${[...commands, "?"].map((cmd) => `<button type="button">${esc(cmd)}</button>`).join("")}</div>
  <div class="flex ip-console">${syncButton()}${labConsole(d) ? `<button class="node-lab">${icon("activity", 16)}${d.kind === "switch" ? "Atelier VLAN de SW1" : "Console WAN · " + protocols[state.routing]} ${icon("right", 15)}</button>` : ""}</div>`;
  document.body.append(modal);
  const input = modal.querySelector("input"),
    log = modal.querySelector('[role="log"]'),
    prompt = modal.querySelector("label");
  const history = [];
  let cursor = 0;
  const append = (text, cls = "") => {
    if (!text) return;
    if (text === "\f") {
      log.replaceChildren();
      return;
    }
    const line = document.createElement("div");
    line.className = cls;
    line.textContent = text;
    log.append(line);
    while (log.childElementCount > 240) log.firstChild.remove();
    log.scrollTop = log.scrollHeight;
  };
  const release = () => {
    if (context.console) api({ ...context, close: true }).catch(() => {});
  };
  modal.onclose = () => {
    release();
    modal.remove();
  };
  modal.showModal();
  const lab = modal.querySelector(".node-lab");
  if (lab)
    lab.onclick = () => {
      modal.close();
      openLabConsole(d);
    };
  const send = async (line) => {
    input.disabled = true;
    try {
      if (
        routerLive &&
        /^show ip (route|ospf neighbor)$/i.test(line?.trim() || "")
      ) {
        const result = await api({
          action: "live-routes",
          session: routerLive.session,
          runs: routerLive.runs,
        });
        const table = result.readbacks[d.name];
        const neighbor = /neighbor$/i.test(line.trim());
        const lines = table.filter(
          (l) => l && (neighbor ? !l.includes(" dev ") : l.includes(" dev ")),
        );
        append(`${d.name} · Linux · ${neighbor ? "FRRouting" : "ip -4 route"}`);
        append(lines.join("\n") || "Aucun voisin OSPF.");
        input.disabled = false;
        input.focus();
        return;
      }
      if (direct && /^ping(?:\s|$)/i.test(line?.trim() || "")) {
        const arg = line.trim().split(/\s+/).slice(1).join(" ").toUpperCase();
        const name = Object.keys(direct.hosts).find(
          (n) => n === arg || direct.hosts[n] === arg,
        );
        if (!name || name === d.name)
          throw Error(
            "Ping Linux · Choisissez un autre PC du Campus ou son IPv4 active.",
          );
        const r = await directPing(direct, d.name, name);
        append(
          `Linux · ${d.name} → ${name} · InEchos ${r.in_echos.join(" → ")}`,
        );
        append(r.ping.filter((l) => !l.startsWith("EXIT ")).join("\n"));
        input.disabled = false;
        input.focus();
        return;
      }
      const result = await api({ ...context, line });
      if (result.closed) {
        delete context.console;
        modal.close();
        return;
      }
      context.console = result.console;
      if (!modal.open) {
        release();
        return;
      }
      append(result.reply);
      prompt.textContent = result.prompt;
      input.type = result.secret ? "password" : "text";
    } catch (e) {
      append(e.message, "danger");
      if (!context.console) return;
    }
    input.disabled = false;
    input.focus();
  };
  input.form.onsubmit = (e) => {
    e.preventDefault();
    if (input.disabled) return;
    const line = input.value;
    append(
      prompt.textContent + (input.type === "password" ? "" : line),
      "typed",
    );
    if (line && input.type !== "password") history.push(line);
    cursor = history.length;
    input.value = "";
    send(line);
  };
  input.onkeydown = (e) => {
    if (input.type === "password" || !["ArrowUp", "ArrowDown"].includes(e.key))
      return;
    e.preventDefault();
    cursor = Math.max(
      0,
      Math.min(history.length, cursor + (e.key === "ArrowUp" ? -1 : 1)),
    );
    input.value = history[cursor] ?? "";
  };
  for (const button of modal.querySelectorAll(".node-help button"))
    button.onclick = () => {
      if (input.disabled || input.type === "password") return;
      input.value = button.textContent;
      input.form.requestSubmit();
    };
  await send();
}

function inspector() {
  const d = data.nodes.find((x) => x.name === node);
  const ports = info.ports.filter((p) => p.router === node);
  const measuredPorts = readAddresses();
  const host = info.endpoints?.[node];
  const rt = sel ? info.routes?.[node] : null,
    vm =
      sel > 0 &&
      native() &&
      (["router", "firewall"].includes(d.kind) ||
        info.switch?.name === node ||
        !!host);
  const links = data.links.filter(([a, , b]) => a === node || b === node);
  if (guided()) return simpleDevice(d, links, live ? Object.hasOwn(live.boot_ids, node) : vm);
  const dev = `<div class="device"><svg viewBox="0 0 110 90"><use href="#${d.kind}" width="110" height="90"/></svg>
 <div><strong>${esc(node)}</strong><div class="subtitle">${types[d.kind]} · ${vm ? "VM Linux" : "Simulation V2"}</div></div></div>`;
  const resources = vm
    ? `<div class="flex">${metric("chip", info.vcpus / info.vms + " vCPU", "Processeur")}${metric("memory", (info.vm_memory?.[node] ?? info.memory_mib / info.vms) + " Mio", "Mémoire")}</div>`
    : "";
  const interfaces = ports.length
    ? ports
        .map(
          (p) =>
            `<div class="iface"><div class="row"><b class="inline"><i class="dot"></i>${esc(vm ? p.linux : p.name.replace("GigabitEthernet", "Gi"))}</b>${esc(p.vlan ? "VLAN " + p.vlan : p.linux === "eth1" && info.wan ? "Transit" : "LAN")}</div><div class="row"><code>${esc(p.address)}</code>${vm && verifiedPort(measuredPorts, p) ? `<span class="ip-ok" title="Adresse relue dans Linux">${icon("ok", 15)}Linux</span>` : ""}</div></div>`,
        )
        .join("")
    : links
        .map(([a, x, b, y]) =>
          row(
            (a === node ? x : y)
              .replace("GigabitEthernet", "Gi")
              .replace("FastEthernet", "Fa"),
            a === node ? b : a,
          ),
        )
        .join("");
  const routingInfo = rt
    ? `<section>${title("Routage", "route")}${row("Protocole", rt.protocol === "ospf" ? "OSPF · Aire " + (info.ospf_plan?.[node]?.area ?? 0) : protocols[rt.protocol])}${row("Réseau distant", rt.prefix, true)}${row("Prochain saut", rt.via, true)}${rt.neighbor ? row("Voisinage", rt.neighbor) : ""}</section>`
    : "";
  const pc =
    d.kind === "pc"
      ? `<section>${title("Adressage", "map")}${row("IPv4", d.address, true)}${row("Passerelle", d.gateway, true)}${vm && host ? `${row("MAC", host.mac, true)}${row("ID de démarrage", host.boot_id.slice(0, 8), true)}${btn("host-report", "Mesures des PC", "activity", "foot vm-proof", busy)}` : ""}</section>`
      : "";
  const acl =
    node === policyNode() && sel > 0 && !control
      ? `<section><div class="spread">${title("Filtrage ICMP", "shield")}${btn("rule", "Détails", "right", "plain details")}</div>${row("Décision", runs[sel].decision.toUpperCase())}${row("Paquets correspondants", runs[sel].hits)}</section>`
      : "";
  const archive =
    ["wan", "firewall"].includes(state.lab) &&
    !native() &&
    !state.reverse &&
    state.routing !== "static";
  $("aside").innerHTML =
    `<div class="spread"><h2>Équipement</h2>${tag(vm ? "QEMU" : "Simulé", vm ? "" : "blue")}</div>
 ${dev}${accessButtons(d)}${syncButton()}${resources}${vm && info.switch?.name === node ? `<div class="iface sw-summary">${row("Pont Linux", info.switch.bridge, true)}${row("Entrées MAC", info.switch.learned.length)}${row("Trunk", "802.1Q", true)}</div>` : ""}${pc}${d.kind === "firewall" ? bridgePanel() : `<section>${title("Interfaces", "port")}${interfaces}</section>`}${routingInfo}${acl}
 ${archive ? btn("archive", "Ouvrir la capture incluse", "folder", "foot", busy) : btn("tab:packet", "Inspecter les paquets", "packet", "foot")}`;
}
function layout() {
  const width = $(".graph").clientWidth;
  const small = width < 540;
  const [w, h] = small ? [550, 390] : [1000, 320];
  const coords = small
    ? {
        firewall: [
          [106, 78],
          [106, 192],
          [106, 305],
          [444, 78],
          [444, 192],
          [444, 305],
          [275, 78],
        ],
        wan: [
          [141, 78],
          [118, 190],
          [85, 300],
          [409, 78],
          [432, 190],
          [465, 300],
        ],
        lan: [
          [275, 72],
          [138, 175],
          [412, 175],
          [118, 295],
          [432, 295],
        ],
        trunk: [
          [275, 72],
          [275, 173],
          [100, 292],
          [450, 292],
        ],
        campus: [
          [275, 72],
          [275, 173],
          [100, 292],
          [275, 292],
          [450, 292],
        ],
      }
    : {
        firewall: [
          [264, 80],
          [211, 210],
          [71, 210],
          [736, 80],
          [789, 210],
          [929, 210],
          [500, 80],
        ],
        wan: [
          [358, 78],
          [241, 207],
          [75, 207],
          [642, 78],
          [759, 207],
          [925, 207],
        ],
        lan: [
          [500, 66],
          [295, 185],
          [705, 185],
          [90, 185],
          [910, 185],
        ],
        trunk: [
          [500, 63],
          [500, 193],
          [222, 193],
          [778, 193],
        ],
        campus: [
          [500, 65],
          [500, 157],
          [213, 206],
          [500, 239],
          [787, 206],
        ],
      };
  const defaults =
    coords[state.lab] ||
    data.nodes.map((_, i) => [
      w / 2 + w * 0.37 * Math.cos((i * 2 * Math.PI) / data.nodes.length),
      h / 2 + (h / 2 - 75) * Math.sin((i * 2 * Math.PI) / data.nodes.length),
    ]);
  return { w, h, defaults, small };
}
// Hybrid events stop at the virtio ports. Reinsert only recorded transit frames.
function hops() {
  const f = current(),
    events = [];
  for (const e of f.events.filter((e) => e.seq === seq)) {
    events.push(e);
    if (info.wan && f.frame_range && info.routers.includes(e.receiver)) {
      const peer = info.routers.find((n) => n !== e.receiver);
      for (const t of f.trace.filter(
        (t) => t.seq === seq && t.echo === e.echo,
      )) {
        if (t.direction === "transit")
          events.push({
            ...t,
            sender: e.receiver,
            receiver: info.firewall?.name || peer,
          });
        if (t.direction === "forward")
          events.push({ ...t, sender: info.firewall.name, receiver: peer });
      }
    }
  }
  return events;
}
function draw() {
  const { w, h, defaults } = layout();
  const coords = new Map(
    data.nodes.map(({ name }, i) => [name, positions[name] || defaults[i]]),
  );
  const path = hops(),
    now = path[step],
    blocked = !control && runs[sel].mode === "block";
  const links = data.links
    .map(([a, , b]) => {
      const [x, y] = coords.get(a),
        [u, v] = coords.get(b);
      const match = (e) =>
        (e.sender === a && e.receiver === b) ||
        (e.receiver === a && e.sender === b);
      const active = now && match(now),
        used = path.some(match);
      const color = active
        ? "var(--ink)"
        : used
          ? blocked
            ? "var(--red)"
            : "var(--a)"
          : "var(--muted)";
      return `<path d="M${x} ${y}L${u} ${v}" stroke="${color}" stroke-width="${active ? 4 : 2.3}" stroke-dasharray="${used ? "none" : "6 6"}" opacity="${used ? 1 : 0.5}"/>`;
    })
    .join("");
  const devices = data.nodes
    .map(({ name, kind, address }) => {
      const [x, y] = coords.get(name),
        selected = name === node;
      const scale = state.lab === "campus" ? 0.81 : 1;
      const active = blocked && name === policyNode();
      const tint = active ? "var(--red)" : "var(--blue)";
      const top = kind === "router" || kind === "firewall";
      const labelY = top ? -48 : 55;
      const side = kind === "switch" && ["campus", "trunk"].includes(state.lab);
      return `<g data-node="${esc(name)}" class="node" role="button" aria-label="${esc(name)}" tabindex="0" transform="translate(${x} ${y})">
  <g transform="scale(${scale})">
  <rect x="-52" y="-40" width="104" height="82" rx="19" class="halo" fill="${selected || active ? tint : "transparent"}" fill-opacity=".13" stroke="${selected || active ? tint : "transparent"}" stroke-width="1.6"/>
  <use href="#${kind}" x="-47" y="-39" width="94" height="78"/>
  ${active ? `<circle cx="39" cy="-27" r="11" fill="var(--red)"/><path d="M34 -27h10" stroke="var(--map)" stroke-width="3"/>` : ""}</g>
  <text class="label" x="${side ? 72 : 0}" y="${side ? 4 : labelY * scale}" text-anchor="middle">${esc(name)}</text>
  ${address ? `<text class="addr" y="${labelY * scale + 19}" text-anchor="middle">${esc(address.split("/")[0])}</text>` : ""}</g>`;
    })
    .join("");
  let annotation = "";
  if (info.firewall) {
    const [x, y] = coords.get(info.firewall.name);
    const protocol = guided() ? "Ping" : "ICMP";
    const text = blocked ? protocol + " bloqué" : sel ? protocol + " autorisé" : "Référence";
    annotation = `<g transform="translate(${x} ${y + 65})" pointer-events="none"><rect x="-65" y="-13" width="130" height="26" rx="13" fill="${blocked ? "var(--pink)" : "var(--tint)"}"/><text text-anchor="middle" fill="${blocked ? "var(--red)" : "var(--a)"}" y="5" font-weight="500" font-size="14">${text}</text></g>`;
  } else if (info.wan) {
    const [x, y] = coords.get(info.routers[0]),
      [u, v] = coords.get(info.routers[1]);
    const label =
      sel > 0 && info.routes?.[info.router]
        ? routeLabel(info.routes[info.router])
        : "V2 · Statique";
    if (Math.hypot(x - u, y - v) > 224)
      annotation = `<g transform="translate(${(x + u) / 2} ${(y + v) / 2})" text-anchor="middle" pointer-events="none"><rect x="-78" y="-34" width="156" height="24" rx="12" fill="var(--tint)"/><text fill="var(--a)" font-size="13" font-weight="500" y="-17">${label}</text>
  <text class="addr" y="24">${esc(info.ports[2].address.split("/")[0])} ↔ ${esc(info.ports[3].address.split("/")[0])}</text></g>`;
  }
  let pulse = "";
  if (now) {
    const [x, y] = coords.get(now.sender),
      [u, v] = coords.get(now.receiver);
    pulse = `<circle r="8" fill="var(--btn)" stroke="#12243f" stroke-width="2"><animateMotion dur="${timer ? ".65s" : ".1s"}" fill="freeze" path="M${x} ${y}L${u} ${v}"/></circle>`;
  }
  $(".graph").innerHTML =
    `<svg viewBox="${(w - w / zoom) / 2} ${(h - h / zoom) / 2} ${w / zoom} ${h / zoom}">${defs}${links}${annotation}${devices}${pulse}</svg>`;
  if (guided()) {
    $(".readout").textContent = now
      ? `${step + 1}/${path.length} · ${now.sender} → ${now.receiver}${blocked && step === path.length - 1 ? " · Bloqué" : ""}`
      : "Cliquez sur un appareil pour l’ouvrir.";
    return;
  }
  $(".readout").textContent = now
    ? `${now.sender} → ${now.receiver} · TTL ${now.ttl}${blocked && step === path.length - 1 ? " · Bloqué" : ""}`
    : "";
}
function pause() {
  if (timer && guided() && $(".guide-play .play")) {
    $(".guide-play .play").innerHTML = icon("play") + "Continuer";
  }
  clearInterval(timer);
  timer = null;
}
function resetTrace() {
  pause();
  control = false;
  seq = 0;
  step = -1;
  frame = 0;
  filter = "Tous";
  query = "";
}
function advance(delta) {
  const n = hops().length;
  if (n) {
    step = step === -1 && delta < 0 ? n - 1 : (step + delta + n) % n;
    draw();
  }
}
function play() {
  if (timer) {
    pause();
    return render();
  }
  if (step >= hops().length - 1) step = -1;
  advance(1);
  timer = setInterval(() => {
    if (step >= hops().length - 1) {
      pause();
      render();
    } else advance(1);
  }, 850);
  render();
}
const hex = (a) => Array.from(a, (n) => n.toString(16).padStart(2, "0"));
// Only the little-endian Ethernet capture produced by Report.pcap is accepted.
function decode(bytes, info) {
  if (!bytes.length) return [];
  const view = new DataView(bytes.buffer),
    frames = [];
  const ospf = new Map((info.ospf_packets || []).map((p) => [p.number, p]));
  const extra = new Map();
  for (const msg of info.routing_packets || [])
    extra.set(msg.number, [
      ...(extra.get(msg.number) || []),
      msg.prefix ? msg.type + " · " + msg.prefix : msg.type,
    ]);
  const [from, to] = info.outage?.dropped_range || [];
  for (let pos = 24; pos < bytes.length; ) {
    const size = view.getUint32(pos + 8, true);
    pos += 16;
    if (size < 14 || pos + size > bytes.length)
      throw Error("Capture incomplète");
    const raw = bytes.subarray(pos, pos + size);
    const word = (i) => raw[i] * 256 + raw[i + 1];
    const ip = (i) => raw.slice(i, i + 4).join(".");
    const vlan = word(12) === 0x8100 ? word(14) & 4095 : null;
    const h = vlan === null ? 14 : 18,
      eth = word(h - 2);
    const number = frames.length + 1;
    const f = {
      number,
      raw,
      vlan,
      mac_src: hex(raw.slice(6, 12)).join(":"),
      mac_dst: hex(raw.slice(0, 6)).join(":"),
      protocol: "Ethernet",
      desc: "",
      dropped: frames.length >= from && frames.length < to,
    };
    if (eth === 0x800) {
      f.source = ip(h + 12);
      f.destination = ip(h + 16);
      f.ttl = raw[h + 8];
      const offset = h + (raw[h] & 15) * 4;
      f.protocol =
        { 1: "ICMP", 6: "TCP", 17: "UDP", 89: "OSPF" }[raw[h + 9]] || "IPv4";
      if (["TCP", "UDP"].includes(f.protocol) && raw.length >= offset + 8) {
        f.sport = word(offset);
        f.dport = word(offset + 2);
        if (f.protocol === "TCP" && raw.length >= offset + 20) {
          const flags = raw[offset + 13];
          const pos = offset + (raw[offset + 12] >> 4) * 4;
          const lead = new TextDecoder().decode(raw.slice(pos, pos + 14));
          f.desc = lead.startsWith("GET ")
            ? "HTTP · GET /"
            : lead.startsWith("HTTP/")
              ? "HTTP · " + lead.slice(9, 12)
              : ["FIN", "SYN", "RST", "PSH", "ACK"]
                  .filter((_, i) => flags & (1 << i))
                  .join(" ");
        } else if (f.protocol === "UDP")
          f.desc =
            f.dport === 53
              ? "DNS · Requête"
              : f.sport === 53
                ? "DNS · Réponse"
                : "UDP";
      }
      if (f.protocol === "ICMP") {
        f.echo = raw[offset];
        f.seq = word(offset + 6);
        f.desc = (f.echo === 8 ? "Requête" : "Réponse") + " · " + (f.seq + 1);
      }
      if (f.protocol === "OSPF") f.desc = ospf.get(number)?.type || "OSPF";
    } else if (eth === 0x806) {
      f.protocol = "ARP";
      f.desc = word(h + 6) === 1 ? "Requête" : "Réponse";
      f.source = ip(h + 14);
      f.destination = ip(h + 24);
    }
    if (extra.has(number)) {
      f.protocol = protocols[info.routing];
      f.desc = extra.get(number).join(" · ");
    }
    frames.push(f);
    pos += size;
  }
  return frames;
}
function visibleFrames() {
  if (filter === "Service") {
    const [start, end] = info.services.stages[stageIndex].frame_range;
    const port = selectedService === "http" ? 8080 : 53;
    return packets
      .slice(start, end)
      .filter(
        (f) =>
          (f.sport === port || f.dport === port) &&
          f.protocol === (port === 53 ? "UDP" : "TCP"),
      );
  }
  if (filter === "Entrée FW1" || filter === "Sortie FW1") {
    return current()
      .trace.filter(
        (t) =>
          t.echo === 8 &&
          t.direction === (filter === "Entrée FW1" ? "transit" : "forward"),
      )
      .map((t, i) =>
        t.number
          ? packets[t.number - 1]
          : {
              ...t,
              number: i + 1,
              protocol: "ICMP",
              desc: "Requête · " + (t.seq + 1),
            },
      );
  }
  if (native() && filter !== "Flux") return packets;
  return current().trace.map((t, i) =>
    t.number
      ? packets[t.number - 1]
      : {
          ...t,
          number: i + 1,
          protocol: "ICMP",
          desc: (t.echo === 8 ? "Requête" : "Réponse") + " · " + (t.seq + 1),
        },
  );
}
function packetPage() {
  const choices = native()
    ? [
        "Tous",
        "Flux",
        ...new Set(packets.map((f) => f.protocol)),
        ...new Set(
          packets.filter((f) => f.vlan != null).map((f) => "VLAN " + f.vlan),
        ),
        ...(info.outage ? ["Coupure"] : []),
      ]
    : ["Flux"];
  if (info.services) choices.push("Service");
  if (info.firewall) choices.push("Entrée FW1", "Sortie FW1");
  $("main").innerHTML =
    `<div class="card content"><div class="spread"><h2>Inspecteur de paquets</h2>${tag(["Flux", "Entrée FW1", "Sortie FW1"].includes(filter) && sel === 0 ? "Simulation V2" : origin(), "blue")}</div>
 <div class="flex filters"><input type="search" aria-label="Rechercher" placeholder="Adresse IP, MAC ou message" value="${esc(query)}">
 <select id="filter" aria-label="Filtrer">${choices.map((s) => `<option ${s === filter ? "selected" : ""} value="${s}">${s === "Service" ? selectedService.toUpperCase() + " · " + profileNames[info.services.stages[stageIndex].profile] : s === "Flux" ? "Flux · " + (control ? "Témoin" : labels[runs[sel].mode]) : s}</option>`).join("")}</select>
 <small id="count"></small></div>
 <div class="scroll packets"><table><thead><tr><th>N°</th><th>Protocole</th><th>Source</th><th>Destination</th><th>TTL</th><th>Message</th></tr></thead><tbody></tbody></table></div></div><aside></aside>`;
  $("input").oninput = (e) => {
    query = e.target.value;
    packetRows();
  };
  packetRows();
  $(".chosen")?.scrollIntoView({ block: "nearest" });
}
function bridgeEvidence(f) {
  if (!info.firewall || !f.raw) return "";
  if (["TCP", "UDP"].includes(f.protocol) && info.services) {
    const stage = info.services.stages.find(
      (s) => s.frame_range[0] < f.number && s.frame_range[1] >= f.number,
    );
    if (stage) {
      const check = stage[f.protocol === "TCP" ? "http" : "dns"];
      const incoming = check.incoming.indexOf(f.number),
        outgoing = check.outgoing.indexOf(f.number);
      const peer =
        incoming >= 0 ? check.outgoing[incoming] : check.incoming[outgoing];
      const side =
        incoming >= 0 ? "Entrée" : outgoing >= 0 ? "Sortie" : "Réponse";
      return `<section>${title(profileNames[stage.profile], "shield")}${row("FW1", side)}${peer ? btn("pair:" + peer, "Trame associée · " + peer, "packet", "msg") : incoming >= 0 && check.ok ? tag("Bloquée sur br0", "red") : ""}</section>`;
    }
  }
  const forward = runs
    .flatMap((r) => r.trace)
    .find(
      (t) =>
        t.direction === "forward" &&
        (t.number === f.number || t.ingress_number === f.number),
    );
  if (forward) {
    const entering = forward.ingress_number === f.number;
    const other = entering ? forward.number : forward.ingress_number;
    return `<section>${title("FW1 · Pont transparent", "shield")}${row("Position", entering ? "Entrée" : "Sortie")}${row("Comparaison", forward.unchanged ? "Octets identiques" : "Écart")}${btn("pair:" + other, (entering ? "Sortie" : "Entrée") + " · Trame " + other, "packet", "msg")}</section>`;
  }
  if (
    runs
      .find((r) => r.mode === "block" && r.ok)
      ?.trace.some((t) => t.number === f.number && t.direction === "transit")
  )
    return `<section>${title("FW1 · Entrée", "shield")}${tag("Bloquée sur br0", "red")}</section>`;
  return "";
}
function packetRows() {
  const frames = visibleFrames().filter(
    (f) =>
      (["Tous", "Service", "Flux", "Entrée FW1", "Sortie FW1"].includes(
        filter,
      ) ||
        filter === f.protocol ||
        filter === "VLAN " + f.vlan ||
        (filter === "Coupure" && f.dropped)) &&
      [f.source, f.destination, f.mac_src, f.mac_dst, f.desc]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  $("#count").textContent = frames.length + " trames";
  const f = frames.find((f) => f.number === frame) || frames[0];
  frame = f?.number || 0;
  $(".packets tbody").innerHTML = frames
    .map(
      (p) =>
        `<tr class="${p === f ? "chosen" : ""}" tabindex="0" data-act="frame:${p.number}"><td>${p.number}</td><td>${tag(p.protocol, p.protocol === "OSPF" ? "blue" : "")}</td><td>${esc(p.source || p.mac_src)}</td><td>${esc(p.destination || p.mac_dst)}</td><td>${p.ttl ?? "—"}</td><td class="${p.dropped ? "danger" : ""}">${esc(p.desc)}${p.dropped ? " · Perdu" : ""}</td></tr>`,
    )
    .join("");
  $("aside").innerHTML = f
    ? `<div class="spread"><h2>Trame ${f.number}</h2>${tag(f.protocol)}</div>
 ${bridgeEvidence(f)}
 ${f.dropped ? '<p class="danger">Émise pendant la coupure et écartée par le relais WAN.</p>' : ""}
 <section>${title("Ethernet", "port")}${row("Source", f.mac_src, true)}${row("Destination", f.mac_dst, true)}${row("VLAN", f.vlan ?? "Non tagué")}</section>
 <section>${title(f.desc || f.protocol, "packet")}${row("Source", f.source || "—", true)}${row("Destination", f.destination || "—", true)}${f.sport ? row("Ports", f.sport + " → " + f.dport, true) : ""}${row("TTL", f.ttl ?? "—")}</section>
 ${
   f.raw
     ? `<section>${title(f.raw.length + " octets", "layers")}<pre>${hex(f.raw)
         .map((s, i) => (i && i % 8 === 0 ? "\n" + s : s))
         .join(" ")}</pre></section>`
     : "<p>Les octets bruts sont disponibles après un test Linux.</p>"
 }`
    : "<p>Aucune trame trouvée.</p>";
}
const seconds = (n) => (n / 1000).toFixed(2) + " s";
function routing() {
  const out = info.outage;
  const routes = Object.entries(info.routes || {});
  const counts = {};
  for (const msg of info.routing_packets || info.ospf_packets || [])
    counts[msg.type] = (counts[msg.type] || 0) + 1;
  $("main").innerHTML =
    `<div class="card content"><div class="spread"><h2>Tables de routage</h2>${tag(origin(), "blue")}</div>
 <div class="routecards">${info.routers
   .map((n) => {
     const route = info.routes?.[n];
     return `<div class="iface"><h2 class="spread">${esc(n)} ${tag(route ? routeLabel(route) : info.wan ? "Statique" : "Direct", "blue")}</h2>
 ${info.ports
   .filter((p) => p.router === n)
   .map((p) => row(native() ? p.linux : p.name, p.address, true))
   .join("")}
 ${route ? row("Réseau distant", route.prefix, true) + row("Prochain saut", route.via, true) + `<pre>${esc(route.route)}</pre>` : ""}</div>`;
   })
   .join("")}</div>
 ${
   out
     ? `<h2>Coupure du transit WAN</h2><div class="routecards">${metric("clock", seconds(info.convergence_ms), info.live?.runs > 1 ? "Vérification des routes" : "Installation initiale")}${metric("minus", seconds(out.withdraw_ms), "Retrait des routes")}${metric("reset", seconds(out.recovery_ms), "Réapprentissage")}</div>
 <p>Durées relevées par sondage des deux VM. Les paquets émis sur le transit pendant la coupure restent visibles dans la capture.</p>
 <div class="routecards">${routes.map(([n]) => `<div><h3>${esc(n)} · Pendant la coupure</h3><pre>${esc(out.withdrawn_tables[n].join("\n"))}</pre><h3>Après rétablissement</h3><pre>${esc(out.recovered_routes[n].route)}</pre></div>`).join("")}</div>${btn("dropped", "Paquets de la coupure", "packet")}`
     : info.routing_packets
       ? `<div class="routecards">${metric("clock", seconds(info.convergence_ms), info.live?.runs > 1 ? "Vérification des routes" : "Installation initiale")}${metric("packet", info.routing_packets.length, "Messages de routage")}${metric("activity", runs.at(-1).replies + " / 4", "Réponses après rétablissement")}</div><p>${{ bgp: "AS 65001 ↔ AS 65002 · Chaque routeur annonce son LAN et filtre le préfixe reçu.", rip: "RIPv2 · Annonces UDP 520. Ce protocole ne forme pas d’adjacence.", isis: "IS-IS niveau 2 · Circuit point à point. Les LSP transportent les préfixes IPv4.", eigrp: "EIGRP · AS 100 sur les deux routeurs. Les mises à jour passent sur le protocole IP 88." }[info.routing]}</p>`
       : "<p>Pour observer le retrait et le retour des routes, sélectionnez WAN intersites et lancez le test Linux en OSPF.</p>"
 }
 </div><aside><h2>${out || info.routing_packets ? "Messages " + protocols[info.routing] : "Chemin testé"}</h2>
 ${
   out || info.routing_packets
     ? Object.entries(counts)
         .map(([type, n]) =>
           btn("message:" + type, esc(type) + " · " + n, "packet", "msg"),
         )
         .join("")
     : row("Source", info.src, true) + row("Destination", info.dst, true)
 }
 ${native() ? `<section>${title("Environnement", "chip")}${row("Moteur", info.engine)}${row("Noyau", info.kernel)}${row("Mémoire allouée", info.memory_mib + " Mio")}</section>` : ""}
 ${btn("tab:map", "Retour à la topologie", "map", "foot")}</aside>`;
}
function showRule() {
  const r = runs[sel];
  const dialog = document.createElement("dialog");
  dialog.innerHTML = `<div class="spread"><h2>Filtrage ICMP · ${esc(policyNode())}</h2><form method="dialog"><button aria-label="Fermer">${icon("close")}</button></form></div>
 <p>${esc(info.src)} → ${esc(info.dst)}</p>
 <div class="routecards">${[r.reference, r]
   .filter(Boolean)
   .map(
     (m) =>
       `<div class="iface"><h3>${m.rules ? "Linux" : "Modèle V1 dans V2"}</h3>${row("Décision", m.decision.toUpperCase())}${row("Compteur", m.hits)}${row("Réponses", m.replies + " / " + m.sent)}</div>`,
   )
   .join("")}</div>
 ${r.rules ? `<h3>Règles lues dans Linux</h3><pre>${esc(r.rules.join("\n"))}</pre>` : ""}
 ${btn("flow", "Voir les trames de ce flux", "packet", "primary")}`;
  document.body.appendChild(dialog);
  dialog.onclose = () => dialog.remove();
  dialog.showModal();
}
function action(key) {
  const [a, v] = key.split(":");
  if (a === "simple" || a === "advanced") return changeView(a === "simple");
  if (a === "help") {
    pause();
    render();
    return guideHelp();
  }
  if (a === "peer") {
    pause();
    node = data.nodes[Number(v)].name;
    draw();
    inspector();
    return;
  }
  if (a === "live-routes") return liveRoutes();
  if (
    a === "live-start" ||
    (live && (a === "flip" || a === "linux") && state.lab !== "campus")
  ) {
    const changes =
      a === "flip"
        ? { reverse: !state.reverse }
        : a === "live-start"
          ? { persist: true }
          : {};
    const plan =
      state.lab === "wan" && state.routing === "ospf" ? cli.applied : null;
    const fw = state.lab === "firewall" ? info.services : null;
    return measure(
      "linux",
      changes,
      fw?.policy ? "all" : fw?.choice || "all",
      fw?.policy || null,
      plan,
    );
  }
  if (a === "live-stop") return stopLive();
  if (a === "live-ping") return livePing();
  if (a === "host-report") return showEndpoints();
  if (a === "vlan-preview") {
    $("dialog.node-console")?.close();
    return vlanDialog();
  }
  if (a === "ip-preview") {
    $("dialog.node-console")?.close();
    return addressDialog();
  }
  if (a === "node-cli") return nodeConsole();
  if (a === "equipment") return equipmentPage();
  if (a.startsWith("probe-")) return inspectionAction(a, v);
  if (a.startsWith("sw-")) return switchAction(a, v);
  if (a.startsWith("term-")) return termAction(a, v);
  if (a.startsWith("v-")) return vendorAction(a, v);
  if (a.startsWith("rule-")) return ruleAction(a, +v);
  if (a === "service-test") return measure("linux", {}, choice);
  if (a === "service-archive") return measure("archive");
  if (a === "stage") {
    stageIndex = +v;
    filter = "Tous";
    query = "";
    frame = 0;
    return servicePage();
  }
  if (a === "serviceframes") {
    if (tab === "rules") stageIndex = 1;
    selectedService = v;
    tab = "packet";
    filter = "Service";
    query = "";
    frame = 0;
    return render();
  }
  if (a === "rule") {
    pause();
    render();
    return showRule();
  }
  if (a === "pair") {
    frame = Number(v);
    filter = "Tous";
    query = "";
    return packetPage();
  }
  if (a === "side") {
    tab = "packet";
    filter = +v ? "Sortie FW1" : "Entrée FW1";
    query = "";
    frame = 0;
  }
  if (a === "flow") {
    $("dialog").close();
    tab = "packet";
    query = "";
    filter = "Flux";
    frame = 0;
  }
  if (a === "theme") {
    const light = document.documentElement.classList.toggle("light");
    if (!replay) localStorage.setItem("studio.theme", light ? "light" : "dark");
    return render();
  }
  if (a === "stop")
    return api({ action: "stop", id: job }).catch((e) =>
      notice(e.message, true),
    );
  if (a === "fallback") return measure("simulation", { lab: "wan" });
  if (a === "dismiss") return notice("");
  if (
    a === "linux" &&
    state.lab === "wan" &&
    state.routing === "ospf" &&
    cli.applied
  )
    return measure("linux", {}, "all", null, cli.applied);
  if (a === "linux" || a === "archive") return measure(a);
  if (a === "flip") return measure("simulation", { reverse: !state.reverse });
  if (a === "play" && !busy) return play();
  if (a === "frame") {
    frame = +v;
    return packetRows();
  }
  pause();
  if (a === "tab") {
    if (v === "switch") {
      try {
        candidate();
      } catch (e) {
        return notice(
          "Corrigez le bloc de l’atelier avant d’ouvrir SW1. " + e.message,
          true,
        );
      }
    }
    if (v === "vendors" && sw.pending)
      return notice("Terminez ou annulez la saisie dans SW1.", true);
    if (!busy) notice("");
    if (tab === "rules" && v === "services" && info.services?.policy)
      stageIndex = 1;
    tab = v;
    if (tab === "map") step = -1;
  }
  if (a === "run") {
    sel = +v;
    if (!guided()) node = policyNode();
    resetTrace();
  }
  if (a === "control") {
    control = !control;
    step = -1;
    filter = "Flux";
    query = "";
  }
  if (a === "prev" || a === "next") advance(a === "next" ? 1 : -1);
  if (a === "plus" || a === "minus")
    zoom = Math.min(1.7, Math.max(0.6, zoom + (a === "plus" ? 0.1 : -0.1)));
  if (a === "fit" || a === "reset") zoom = 1;
  if (a === "reset") positions = Object.create(null);
  if (a === "message" || a === "dropped") {
    tab = "packet";
    query = v || "";
    filter = v ? protocols[info.routing] : "Coupure";
    frame = 0;
  }
  render();
}
document.addEventListener("click", (e) => {
  const item = e.target.closest("[data-act]");
  if (item) action(item.dataset.act);
});
document.addEventListener("change", (e) => {
  const v = e.target.value;
  if (e.target.closest(".rule-editor")) return changeRule(e.target);
  switch (e.target.id) {
    case "probe-profile":
      return inspectionAction(e.target.id, v);
    case "sw-profile":
      return switchAction("sw-profile", v);
    case "term-profile":
    case "term-target":
      return termAction(e.target.id, v);
    case "term-file":
      return importOspf(e.target);
    case "v-source":
    case "v-target":
      return vendorAction(e.target.id, v);
    case "v-file":
      return importPorts(e.target);
    case "profile":
      choice = v;
      return servicePage();
    case "lab":
      return measure("simulation", { lab: v, reverse: false });
    case "routing":
      return measure("simulation", { routing: v });
    case "export":
      if (v === "json")
        save("report.json", JSON.stringify(data.report, null, 2));
      if (v === "pcap") save("router.pcap", pcap);
      e.target.value = "";
      break;
    case "seq":
      pause();
      seq = +v;
      step = -1;
      render();
      break;
    case "filter":
      filter = v;
      frame = 0;
      packetRows();
      $(".packets").scrollTop = 0;
      break;
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $(".node-menu")) {
    dismissAccess();
    Array.from(document.querySelectorAll("[data-node]"))
      .find((g) => g.dataset.node === node)
      ?.focus();
    return;
  }
  if ($("dialog") || e.target.matches("input,select,button,textarea,a")) return;
  if (e.key === "Enter" || (e.key === " " && e.target.dataset.node)) {
    if (e.target.dataset.act) action(e.target.dataset.act);
    if (e.target.dataset.node) {
      e.preventDefault();
      pause();
      node = e.target.dataset.node;
      draw();
      inspector();
      chooseAccess(true);
    }
  } else if (tab === "map" && ["ArrowLeft", "ArrowRight"].includes(e.key))
    action(e.key === "ArrowLeft" ? "prev" : "next");
});
let drag;
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest(".node-menu")) dismissAccess();
  const g = e.target.closest("[data-node]");
  if (!g || e.button !== 0 || !e.isPrimary) return;
  pause();
  e.preventDefault();
  node = g.dataset.node;
  drag = {
    x: e.clientX,
    y: e.clientY,
    id: e.pointerId,
    name: node,
    moved: false,
  };
  draw();
  inspector();
});
document.addEventListener("pointermove", (e) => {
  if (
    !drag ||
    drag.id !== e.pointerId ||
    !$(".graph") ||
    Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4
  )
    return;
  drag.moved = true;
  const svg = $(".graph>svg");
  const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(
    svg.getScreenCTM().inverse(),
  );
  const { w, h } = layout();
  positions[node] = [
    Math.min(w - 60, Math.max(60, pt.x)),
    Math.min(h - 78, Math.max(60, pt.y)),
  ];
  draw();
});
window.addEventListener("pointerup", (e) => {
  if (!drag || drag.id !== e.pointerId) return;
  const open =
    !drag.moved &&
    node === drag.name &&
    Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4;
  drag = null;
  if (open) chooseAccess();
});
for (const type of ["pointercancel", "blur"])
  window.addEventListener(type, () => (drag = null));
document.addEventListener("contextmenu", (e) => {
  const g = e.target.closest("[data-node]");
  if (!g) return;
  e.preventDefault();
  pause();
  node = g.dataset.node;
  draw();
  inspector();
  chooseAccess(true);
});
window.addEventListener("resize", () => {
  positions = Object.create(null);
  if ($(".graph")) draw();
});
if (!replay && localStorage.getItem("studio.theme") !== "dark")
  document.documentElement.classList.add("light");
try {
  if (replay) {
    const recorded = JSON.parse(replay.textContent);
    present(
      recorded,
      {
        routing:
          recorded.report.info.routing in protocols
            ? recorded.report.info.routing
            : "ospf",
        lab: recorded.report.info.access
          ? "campus"
          : recorded.report.info.firewall
            ? "firewall"
            : "wan",
      },
      "archive",
    );
  } else {
    const config = await api({ action: "config" });
    if (config.lab === "custom") labs.custom = "Projet local";
    const { resume, mode, ...initial } = config;
    await measure(
      mode || "simulation",
      initial,
      "all",
      null,
      null,
      null,
      resume,
    );
  }
} catch (e) {
  notice(e.message, true);
}
