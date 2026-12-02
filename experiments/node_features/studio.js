"use strict";

const $ = (id) => document.getElementById(id);
const devices = {
  FW1: {
    group: "Infrastructure",
    role: "Pare-feu",
    art: "firewall",
    x: 49,
    y: 20,
    label: "AS 65001",
    output: "filter",
    address: "10.255.0.1/30",
  },
  R2: {
    group: "Infrastructure",
    role: "Routeur",
    art: "router",
    x: 85,
    y: 20,
    label: "AS 65002",
    output: "routes",
    address: "10.255.0.2/30",
  },
  SW1: {
    group: "Infrastructure",
    role: "Switch",
    art: "switch",
    x: 36,
    y: 49,
    label: "Trunk 10, 20",
    output: "vlans",
  },
  PC10: {
    group: "Postes clients",
    role: "Client VLAN 10",
    art: "host-blue",
    x: 18.5,
    y: 82,
    label: "192.168.10.10",
    output: "https10",
    address: "192.168.10.10/24",
  },
  PC20: {
    group: "Postes clients",
    role: "Client VLAN 20",
    art: "host-red",
    x: 51.5,
    y: 82,
    label: "192.168.20.10",
    output: "https20",
    address: "192.168.20.10/24",
  },
  SRV1: {
    group: "Serveurs",
    role: "Serveur HTTPS",
    art: "server",
    x: 85,
    y: 57.5,
    label: "172.16.0.10",
    output: "https10",
    address: "172.16.0.10/24",
  },
};
const outputs = {
  filter: {
    node: "FW1",
    name: "Politique de filtrage",
    command: "iptables-legacy -nxvL FORWARD",
    read: (r) => r.firewall.counters,
    test: "firewall",
  },
  https10: {
    node: "PC10",
    name: "HTTPS depuis le VLAN 10",
    command: "curl · https://172.16.0.10/",
    read: (r) => r.firewall.responses.PC10,
    test: "firewall",
  },
  https20: {
    node: "PC20",
    name: "HTTPS depuis le VLAN 20",
    command: "curl · https://172.16.0.10/",
    read: (r) => r.firewall.responses.PC20,
    test: "firewall",
  },
  vlans: {
    node: "SW1",
    name: "VLAN du switch",
    command: "bridge vlan show",
    read: (r) => r.firewall.vlans,
  },
  routes: {
    node: "R2",
    name: "Table BGP IPv4",
    command: "show bgp ipv4 unicast json",
    read: (r) => r.bgp.raw,
    test: "bgp",
  },
  ipsec: {
    node: "R2",
    name: "Associations IPsec",
    command: "swanctl --list-sas",
    read: (r) => r.vpn.peer || "(Aucune association installée)",
    test: "vpn",
  },
  ping: {
    node: "FW1",
    name: "Ping inter-sites",
    command: "ping -I 172.20.1.9 -c 2 -W 2 172.20.2.9",
    read: (r) => r.vpn.ping,
    test: "vpn",
  },
  games: {
    node: "PC10",
    name: "DNS du domaine filtré",
    command: "nslookup -type=A games.campus.test 192.168.10.1",
    read: (r) => r.dns.raw,
    test: "dns",
  },
  portal: {
    node: "PC10",
    name: "DNS du portail",
    command: "nslookup -type=A portal.campus.test 192.168.10.1",
    read: (r) => r.dns.portal_raw,
    test: "dns",
  },
};
const keys = ["acl", "export", "dns", "vpn"];
let links = [];
const edit = new Map();
let state,
  selected = "FW1",
  output = "filter",
  inspect = "settings",
  busy = false,
  connected = null,
  pollGeneration = 0;
const catalog = new Map(),
  mapNodes = new Map();

function make(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function art(id) {
  const img = make("img");
  img.src = "/devices/" + devices[id].art + "@100.png";
  img.alt = "";
  return img;
}
function initDevices() {
  const groups = new Map();
  for (const [id, device] of Object.entries(devices)) {
    if (!groups.has(device.group)) {
      const group = make("section");
      group.append(make("h3", device.group, "catalog-group"));
      $("device-list").append(group);
      groups.set(device.group, group);
    }
    const row = make("button", undefined, "device-row"),
      words = make("span");
    words.append(make("strong", id), make("small", device.role));
    row.append(art(id), words);
    row.onclick = () => selectDevice(id);
    groups.get(device.group).append(row);
    catalog.set(id, row);
    const node = make("button", undefined, "node");
    node.dataset.node = id;
    node.setAttribute("aria-label", id + " · " + device.role);
    node.style.setProperty("--x", device.x + "%");
    node.style.setProperty("--y", device.y + "%");
    node.append(
      art(id),
      make("strong", id),
      make("small", device.label),
      make("span", undefined, "dot off"),
    );
    node.onclick = () => selectDevice(id);
    mapNodes.set(id, node);
    $("map").append(node);
  }
  const empty = make("p", "Aucun équipement trouvé.", "hint");
  empty.hidden = true;
  empty.style.margin = "12px";
  $("device-list").append(empty);
  $("search").oninput = () => {
    const term = $("search").value.trim().toLocaleLowerCase("fr");
    let count = 0;
    for (const [id, row] of catalog) {
      const d = devices[id];
      row.hidden = ![id, d.role, d.group, d.label]
        .join(" ")
        .toLocaleLowerCase("fr")
        .includes(term);
      if (!row.hidden) count++;
    }
    for (const group of groups.values())
      group.hidden = ![...group.querySelectorAll("button")].some(
        (b) => !b.hidden,
      );
    $("count").textContent = count;
    empty.hidden = count !== 0;
  };
  $("search").oninput();
  for (const [id, item] of Object.entries(outputs)) {
    $("command").add(new Option(item.node + " · " + item.name, id));
  }
  $("command").onchange = () => showOutput($("command").value);
  $("library-toggle").onclick = () => {
    const open = $("inventory").classList.toggle("open");
    $("library-toggle").setAttribute("aria-expanded", String(open));
    if (open) $("search").focus();
  };
}
function draw() {
  const map = $("map"),
    canvas = map.querySelector("canvas"),
    area = map.getBoundingClientRect(),
    scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(area.width * scale);
  canvas.height = Math.round(area.height * scale);
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  ctx.lineJoin = "round";
  function anchor(id, side) {
    const r = mapNodes.get(id).getBoundingClientRect(),
      x = r.left - area.left,
      y = r.top - area.top;
    if (side === "left") return [x, y + r.height * 0.4];
    if (side === "right") return [x + r.width, y + r.height * 0.4];
    return [x + r.width / 2, y + (side === "bottom" ? r.height : 0)];
  }
  // Route WAN and DMZ independently; access ports and the trunk approach the switch vertically.
  const ordered = [...links].sort(
    (a, b) => Number(a.includes(selected)) - Number(b.includes(selected)),
  );
  for (const [a, b] of ordered) {
    const wan = a === "FW1" && b === "R2",
      dmz = b === "SRV1",
      active = a === selected || b === selected;
    let start, end, corner;
    if (wan || dmz) {
      start = anchor(a, "right");
      end = anchor(b, "left");
      if (dmz) start[1] += 9;
      const x = dmz
        ? start[0] + (end[0] - start[0]) * 0.62
        : (start[0] + end[0]) / 2;
      corner = [
        [x, start[1]],
        [x, end[1]],
      ];
    } else {
      start = anchor(a, "top");
      end = anchor(b, "bottom");
      const y =
        (start[1] + end[1]) / 2 + (a === "PC10" ? -4 : a === "PC20" ? 4 : 0);
      if (a === "PC10") end[0] -= 6;
      if (a === "PC20") end[0] += 6;
      corner = [
        [start[0], y],
        [end[0], y],
      ];
    }
    ctx.strokeStyle = active ? "#328ac9" : "#8aa0b4";
    ctx.lineWidth = active ? 2.2 : 1.6;
    ctx.beginPath();
    ctx.moveTo(...start);
    for (const xy of corner) ctx.lineTo(...xy);
    ctx.lineTo(...end);
    ctx.stroke();
    for (const xy of [start, end]) {
      ctx.beginPath();
      ctx.arc(...xy, 2.8, 0, 2 * Math.PI);
      ctx.fillStyle = active ? "#227db6" : "#738ea4";
      ctx.fill();
    }
  }
}
function selectDevice(id) {
  selected = id;
  inspect = id === "FW1" ? "settings" : "details";
  output = devices[id].output;
  if (matchMedia("(max-width:1100px)").matches) {
    $("inventory").classList.remove("open");
    $("library-toggle").setAttribute("aria-expanded", "false");
  }
  render();
}
function showOutput(id) {
  const node = outputs[id].node;
  if (selected !== node) {
    selected = node;
    inspect = node === "FW1" ? "settings" : "details";
  }
  output = id;
  render();
  if (matchMedia("(max-width:740px)").matches)
    document.querySelector(".console").scrollIntoView({ block: "nearest" });
}
function renderSelection() {
  const d = devices[selected],
    online = connected && state?.online?.[selected];
  for (const [id, button] of mapNodes) {
    button.setAttribute("aria-pressed", String(id === selected));
    catalog.get(id).setAttribute("aria-pressed", String(id === selected));
    button
      .querySelector(".dot")
      .classList.toggle("off", !connected || !state?.online?.[id]);
  }
  $("device-name").textContent = selected;
  $("device-role").textContent = d.role;
  const src = "/devices/" + d.art + "@100.png";
  if ($("device-image").getAttribute("src") !== src)
    $("device-image").src = src;
  $("device-online").classList.toggle("off", !online);
  $("device-online").title = !connected
    ? "Connexion inconnue"
    : online
      ? "VM en ligne"
      : "VM arrêtée";
  $("settings-tab").hidden = selected !== "FW1";
  $("settings-tab").setAttribute(
    "aria-pressed",
    String(inspect === "settings"),
  );
  $("details-tab").setAttribute("aria-pressed", String(inspect === "details"));
  $("settings").hidden = inspect !== "settings";
  $("details").hidden = inspect !== "details";
  const peers = links
    .filter((l) => l.includes(selected))
    .map((l) => l.find((id) => id !== selected));
  $("map-caption").textContent = peers.length
    ? selected + " est relié à " + peers.join(" · ")
    : "Lecture de la topologie…";
  $("links-count").textContent = links.length
    ? links.length + " liaisons Ethernet"
    : "";
  const details = $("details");
  if (inspect === "details") {
    const dl = make("dl"),
      fields = [
        ["Fonction", d.role],
        [
          "Mémoire allouée",
          state?.ram?.[selected] ? state.ram[selected] + " Mio" : "—",
        ],
      ];
    if (d.address) fields.push(["IPv4 du scénario", d.address]);
    if (state?.boot_ids?.[selected])
      fields.push(["ID de démarrage", state.boot_ids[selected].slice(0, 8)]);
    if (state?.report) {
      const r = state.report;
      if (selected === "R2")
        fields.push(
          ["Session eBGP", r.bgp.state],
          ["Préfixes reçus", r.bgp.prefixes.join(", ")],
        );
      if (selected.startsWith("PC"))
        fields.push(["Dernier test HTTPS", r.firewall[selected.toLowerCase()]]);
      if (selected === "SRV1")
        fields.push(
          ["Service testé", "HTTPS · TCP 443"],
          ["Depuis PC10", r.firewall.pc10],
        );
      if (selected === "SW1") fields.push(["VLAN du scénario", "10 et 20"]);
    }
    for (const [k, v] of fields) dl.append(make("dt", k), make("dd", v));
    const adjacent = make("div");
    for (const peer of peers) {
      const b = make("button", peer, "peer-button");
      b.onclick = () => selectDevice(peer);
      adjacent.append(b);
    }
    // Background polls should preserve the user's keyboard focus on adjacent-node buttons.
    if (details.dataset.signature !== JSON.stringify(fields) + selected) {
      details.replaceChildren(dl, make("h3", "Équipements reliés"), adjacent);
      details.dataset.signature = JSON.stringify(fields) + selected;
    }
  }
  draw();
}
function trafficRows(r) {
  const blocked = r.firewall.pc20 === "HTTP 000",
    encrypted = r.vpn.esp > 0;
  return [
    [
      "firewall",
      "HTTPS",
      "PC10 → SRV1",
      r.firewall.pc10,
      "",
      "#b86c18",
      "https10",
    ],
    [
      "firewall",
      "HTTPS",
      "PC20 → SRV1",
      blocked ? "VLAN 20 bloqué" : r.firewall.pc20,
      blocked ? "warn" : "",
      "#b86c18",
      "https20",
    ],
    [
      "bgp",
      "BGP",
      "FW1 → R2",
      r.bgp.prefixes.length +
        " préfixe" +
        (r.bgp.prefixes.length === 1 ? "" : "s"),
      "neutral",
      "#6552b4",
      "routes",
    ],
    [
      "vpn",
      "IPsec",
      "FW1 ↔ R2",
      encrypted
        ? r.vpn.esp + " ESP · " + r.vpn.icmp + " en clair"
        : r.vpn.icmp + " ICMP en clair",
      encrypted ? "" : "warn",
      "#1479a1",
      "ipsec",
    ],
    [
      "dns",
      "DNS",
      "PC10 → FW1",
      r.dns.games,
      r.dns.games === "NXDOMAIN" ? "warn" : "",
      "#228b69",
      "games",
    ],
  ];
}
function renderEvidence() {
  const report = state?.report,
    chosen = outputs[output];
  $("command").value = output;
  $("prompt").textContent = chosen.node + " › " + chosen.command;
  $("raw").textContent = report
    ? chosen.read(report) || "Aucune sortie."
    : "Aucun résultat disponible.";
  $("stamp").title = report?.time || "";
  $("stamp").textContent = report
    ? "Mesuré à " + report.time.split(" ").slice(1).join(" ")
    : "";
  const body = $("probes");
  const rows = report ? trafficRows(report) : [];
  if (body.dataset.results !== JSON.stringify(rows)) {
    const focus = body.contains(document.activeElement)
      ? document.activeElement.dataset.output
      : null;
    body.replaceChildren();
    for (const [id, protocol, path, verdict, cls, color, source] of rows) {
      const tr = make("tr"),
        td = make("td"),
        btn = make("button", protocol, "protocol");
      tr.dataset.test = id;
      btn.style.setProperty("--tone", color);
      btn.dataset.output = source;
      btn.onclick = () => showOutput(source);
      btn.setAttribute("aria-label", protocol + " · " + path);
      btn.title = "Afficher la sortie de " + protocol;
      tr.onclick = (ev) => {
        if (!ev.target.closest("button")) showOutput(source);
      };
      td.append(btn);
      const result = make("td");
      result.append(make("span", verdict, "verdict " + cls));
      tr.append(td, make("td", path), result);
      body.append(tr);
    }
    body.dataset.results = JSON.stringify(rows);
    if (focus) body.querySelector('[data-output="' + focus + '"]')?.focus();
  }
  for (const row of body.children) {
    const key = row.querySelector("button").dataset.output;
    const active =
      key === output ||
      (output === "filter"
        ? key === "https20"
        : row.dataset.test === chosen.test && chosen.test !== "firewall");
    row.classList.toggle("active", active);
  }
  if ($("console-dialog").open) renderDialog();
}
function renderControls() {
  const ready =
    connected && state && Object.values(state.online).every(Boolean) && !busy;
  for (const key of keys) {
    const control = $(key),
      item = edit.get(key);
    if (state) control.value = item ? item.to : state.policy[key];
    control.disabled = !ready;
    control.closest(".field").classList.toggle("changed", !!item);
  }
  $("apply").disabled = !ready || !edit.size;
  $("discard").hidden = !edit.size;
  $("discard").disabled = busy;
  $("verify").disabled = !ready;
  $("save").disabled = !ready || !!edit.size;
  $("save").title = edit.size
    ? "Appliquer ou annuler les modifications avant d’enregistrer."
    : "Enregistrer la configuration active";
  $("edit-status").classList.toggle("dirty", !!edit.size);
  $("edit-status").textContent = !connected
    ? "État du laboratoire indisponible."
    : edit.size
      ? edit.size + " modification" + (edit.size > 1 ? "s" : "") + " en attente"
      : "Les réglages affichés sont appliqués.";
  $("command").disabled = !state?.report;
  $("expand").disabled = !state?.report;
  const saved = state?.saved_policy,
    same = saved && keys.every((k) => saved[k] === state.policy[k]);
  $("saved").textContent = state
    ? same
      ? "Configuration enregistrée"
      : "Configuration active à enregistrer"
    : "";
  $("saved").classList.toggle("dirty", !!state && !same);
}
function render() {
  const online =
    connected && state ? Object.values(state.online).filter(Boolean).length : 0;
  $("online").textContent =
    connected === null
      ? "Connexion…"
      : !connected
        ? "Hors connexion"
        : online + " VM en ligne";
  $("online").classList.toggle(
    "off",
    !connected || online !== Object.keys(devices).length,
  );
  $("engine").textContent = state?.engine || "";
  renderSelection();
  renderEvidence();
  renderControls();
  captureViewer.update(state?.captures || [], connected);
}
function renderDialog() {
  $("dialog-title").textContent =
    outputs[output].node + " · " + outputs[output].name;
  $("dialog-prompt").textContent = $("prompt").textContent;
  $("dialog-raw").textContent = $("raw").textContent;
}
$("expand").onclick = () => {
  renderDialog();
  $("console-dialog").showModal();
};
$("close").onclick = () => $("console-dialog").close();
function notify(text, error = false) {
  $("notice").textContent = text;
  $("notice").classList.toggle("error", error);
}
function adopt(next) {
  state = next;
  links = next.links;
  connected = true;
  for (const [key, item] of edit)
    if (next.policy[key] === item.to) edit.delete(key);
}
async function poll() {
  if (busy) return;
  const ticket = ++pollGeneration;
  try {
    const res = await fetch("/state", { cache: "no-store" });
    if (!res.ok) throw Error();
    const next = await res.json();
    if (busy || ticket !== pollGeneration) return;
    if (connected && JSON.stringify(state) === JSON.stringify(next)) return;
    const reconnect = !connected;
    adopt(next);
    if (reconnect) notify("");
    render();
  } catch {
    if (!busy && ticket === pollGeneration) {
      connected = false;
      notify(
        "Connexion au laboratoire interrompue. Nouvelle tentative automatique.",
        true,
      );
      render();
    }
  }
}
async function run(action) {
  if (busy || !state || !connected) return;
  busy = true;
  ++pollGeneration;
  renderControls();
  const activity = {
    apply: "Application des réglages et vérification du trafic…",
    save: "Vérification avant enregistrement…",
    verify: "Tests en cours sur les six VM…",
  };
  notify(activity[action]);
  const changes = {},
    expected = {};
  if (action === "apply")
    for (const [key, item] of edit) {
      changes[key] = item.to;
      expected[key] = item.from;
    }
  if (action === "save") Object.assign(expected, state.policy);
  try {
    const response = await fetch("/" + action, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Lab-Expected": JSON.stringify(expected),
      },
      body: JSON.stringify(changes),
    });
    const result = await response.json();
    if (!response.ok) {
      if (result.state) adopt(result.state);
      throw Error(result.error || "La demande a échoué.");
    }
    adopt(result);
    notify(
      {
        apply: "Configuration appliquée et trafic vérifié.",
        save: "Configuration enregistrée pour le prochain démarrage.",
        verify: "Tests terminés sur les six VM.",
      }[action],
    );
  } catch (err) {
    notify(err.message, true);
  } finally {
    busy = false;
    render();
    void poll();
  }
}
for (const key of keys) {
  $(key).onchange = () => {
    if (!state) return;
    const to = $(key).value,
      from = state.policy[key];
    if (to === from) edit.delete(key);
    else edit.set(key, { from, to });
    renderControls();
  };
}
$("discard").onclick = () => {
  edit.clear();
  notify("Modifications annulées.");
  renderControls();
};
$("settings-tab").onclick = () => {
  inspect = "settings";
  renderSelection();
};
$("details-tab").onclick = () => {
  inspect = "details";
  renderSelection();
};
for (const action of ["verify", "save", "apply"])
  $(action).onclick = () => run(action);
initDevices();
render();
new ResizeObserver(draw).observe($("map"));
document.fonts.ready.then(draw);
void poll();
setInterval(poll, 3500);
