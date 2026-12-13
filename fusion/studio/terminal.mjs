// Small WAN lab grammar. Only the two typed fields per router cross the API.
const names = ["R1", "R2"];
const reject = (reason) => {
  throw Error(reason);
};
function id(value) {
  if (
    typeof value !== "string" ||
    !/^((0|[1-9]\d{0,2})\.){3}(0|[1-9]\d{0,2})$/.test(value) ||
    value.split(".").some((s) => +s > 255) ||
    +value.split(".")[0] >= 224 ||
    value === "0.0.0.0"
  )
    reject("Identifiant IPv4 invalide.");
  return value;
}
function area(value) {
  if (!Number.isInteger(value) || value < 0 || value > 255)
    reject("La zone doit être comprise entre 0 et 255.");
  return value;
}
export function ospfPlan(value) {
  if (!value || Object.keys(value).sort().join(" ") !== "R1 R2")
    reject("R1 et R2 sont requis.");
  const plan = {};
  for (const n of names) {
    const r = value[n];
    if (!r || Object.keys(r).sort().join(" ") !== "area router_id")
      reject(n + " · Format invalide.");
    plan[n] = { router_id: id(r.router_id), area: area(r.area) };
  }
  if (plan.R1.router_id === plan.R2.router_id)
    reject("Deux identifiants distincts sont requis.");
  if (plan.R1.area !== plan.R2.area)
    reject("Les zones de R1 et R2 doivent être identiques.");
  return plan;
}
export function shell(name, os) {
  return {
    name,
    os,
    mode: 0,
    selected: null,
    candidate: null,
    log: [],
    history: [],
    input: "",
  };
}
export function prompt(s) {
  const { name: n, mode: m } = s;
  if (s.os === "ios") return n + ["#", "(config)#", "(config-router)#"][m];
  if (s.os === "vrp")
    return [
      `<${n}>`,
      `[${n}]`,
      `[${n}-ospf-1]`,
      `[${n}-ospf-1-area-0.0.0.${s.selected}]`,
    ][m];
  return "lab@" + n + (m ? "#" : ">");
}
const transit = "10.0.0.0 0.0.0.3";
const show = {
  ios: ["show ip ospf neighbor", "show ip route", "show running-config"],
  vrp: [
    "display ospf peer",
    "display ip routing-table",
    "display current-configuration",
  ],
  junos: ["show ospf neighbor", "show route", "show configuration"],
};
export function commands(s, record) {
  const { mode: m, os } = s;
  const rid = record.router_id,
    a = record.area;
  if (!m)
    return [
      ...show[os],
      os === "ios"
        ? "configure terminal"
        : os === "vrp"
          ? "system-view"
          : "configure",
    ];
  if (os === "ios")
    return m === 1
      ? ["router ospf 1", "end"]
      : [`router-id ${rid}`, `network ${transit} area ${a}`, "exit", "end"];
  if (os === "vrp")
    return [
      [],
      [`ospf 1 router-id ${rid}`, "return"],
      [`area ${a}`, "quit", "return"],
      ["network " + transit, "quit", "return"],
    ][m];
  return [
    `set routing-options router-id ${rid}`,
    `set protocols ospf area 0.0.0.${a} interface ge-0/0/1.0`,
    "show",
    "commit",
    "rollback 0",
    "exit",
  ];
}
export function snippet(os, r) {
  const rid = r.router_id,
    a = r.area;
  if (os === "ios")
    return `configure terminal\nrouter ospf 1\n router-id ${rid}\n network ${transit} area ${a}\nend`;
  if (os === "vrp")
    return `system-view\nospf 1 router-id ${rid}\n area ${a}\n  network ${transit}\nreturn`;
  return `configure\nset routing-options router-id ${rid}\nset protocols ospf area 0.0.0.${a} interface ge-0/0/1.0\ncommit\nexit`;
}
export function execute(s, line, plan, measurement) {
  const cmd = line.toLowerCase().trim().replace(/\s+/g, " ");
  const { mode: m, os, name: n } = s,
    row = plan[n],
    other = n === "R1" ? "R2" : "R1";
  let match;
  if (cmd === "?" || cmd === "help")
    return commands(s, s.candidate ?? row).join("\n");
  if (!m) {
    const i = show[os].indexOf(cmd);
    if (i === 2) return snippet(os, row);
    if (i >= 0) {
      if (!measurement)
        reject("Aucune mesure de ce plan. Lancez le test Linux.");
      const route = measurement.routes[n];
      return i === 0
        ? `Neighbor ID     State    Address\n${plan[other].router_id.padEnd(16)}${route.neighbor.padEnd(9)}${route.via}`
        : route.route;
    }
    if (cmd === commands(s, row).at(-1)) {
      s.mode = 1;
      return "";
    }
  } else if (os === "ios") {
    if (cmd === "end" || cmd === "exit") {
      s.mode = cmd === "end" ? 0 : m - 1;
      return "";
    }
    if (m === 1 && cmd === "router ospf 1") {
      s.mode = 2;
      return "";
    }
    if (m === 2 && (match = cmd.match(/^router-id (\S+)$/))) {
      row.router_id = id(match[1]);
      return "";
    }
    if (
      m === 2 &&
      (match = cmd.match(/^network 10\.0\.0\.0 0\.0\.0\.3 area (\d{1,3})$/))
    ) {
      row.area = area(+match[1]);
      return "";
    }
  } else if (os === "vrp") {
    if (cmd === "quit" || cmd === "return") {
      s.mode = cmd === "return" ? 0 : m - 1;
      return "";
    }
    if (m === 1 && (match = cmd.match(/^ospf 1(?: router-id (\S+))?$/))) {
      if (match[1]) row.router_id = id(match[1]);
      s.mode = 2;
      return "";
    }
    if (m === 2 && (match = cmd.match(/^area (?:0\.0\.0\.)?(\d{1,3})$/))) {
      s.selected = area(+match[1]);
      s.mode = 3;
      return "";
    }
    if (m === 3 && cmd === "network " + transit) {
      row.area = s.selected;
      return "";
    }
  } else if (os === "junos") {
    if (cmd === "exit") {
      if (s.candidate) reject("Utilisez commit ou rollback 0.");
      s.mode = 0;
      return "";
    }
    if (cmd === "rollback 0") {
      s.candidate = null;
      return "rollback complete";
    }
    if (cmd === "commit") {
      Object.assign(row, s.candidate);
      s.candidate = null;
      return "commit complete · brouillon Studio";
    }
    if (cmd === "show") return snippet(os, s.candidate ?? row);
    if ((match = cmd.match(/^set routing-options router-id (\S+)$/))) {
      s.candidate = { ...(s.candidate ?? row), router_id: id(match[1]) };
      return "";
    }
    if (
      (match = cmd.match(
        /^set protocols ospf area (?:0\.0\.0\.)?(\d{1,3}) interface ge-0\/0\/1\.0$/,
      ))
    ) {
      s.candidate = { ...(s.candidate ?? row), area: area(+match[1]) };
      return "";
    }
  }
  reject("Commande non prise en charge dans ce mode. Tapez ?");
}

// Read-only projections of an existing WAN report. No command is sent to a guest.
const inspection = {
  ios: {
    bgp: "show ip bgp summary",
    isis: "show isis neighbors",
    rip: "show ip rip database",
    eigrp: "show ip eigrp neighbors",
  },
  vrp: {
    bgp: "display bgp peer",
    isis: "display isis peer",
    rip: "display rip 1 route",
  },
  junos: {
    bgp: "show bgp summary",
    isis: "show isis adjacency",
    rip: "show route protocol rip",
  },
};
export function probeCommands(os, protocol) {
  return [show[os][1], inspection[os][protocol]].filter(Boolean);
}
export function inspect(s, line, protocol, info) {
  const cmds = probeCommands(s.os, protocol);
  const command = line.toLowerCase().trim().replace(/\s+/g, " ");
  if (command === "?" || command === "help") return cmds.join("\n");
  if (!cmds.includes(command))
    reject("Commande indisponible · ? pour la liste.");
  const route = info?.routes?.[s.name];
  if (!route || route.protocol !== protocol)
    reject("Ouvrez la capture ou lancez le test Linux.");
  if (command === cmds[0] || protocol === "rip") return route.route;
  return `Peer            State           Prefix\n${route.via.padEnd(16)}${route.neighbor.padEnd(16)}${route.prefix}`;
}
