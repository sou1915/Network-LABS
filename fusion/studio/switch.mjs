// SW1 has one independent access network per PC. Unassigned definitions stay
// in the console until an access port is selected. Only a complete plan runs.
import { checkPlan, portName, formatConfig, trunk } from "./vendors.mjs";

const dialects = {
  ios: {
    show: ["show vlan brief", "show interfaces trunk", "show running-config"],
    open: "configure terminal",
    leave: "exit",
    end: "end",
    access: "switchport mode access",
    assign: "switchport access vlan",
  },
  vrp: {
    show: [
      "display vlan",
      "display port vlan",
      "display current-configuration",
    ],
    open: "system-view",
    leave: "quit",
    end: "return",
    access: "port link-type access",
    assign: "port default vlan",
  },
  junos: {
    show: [
      "show vlans",
      "show ethernet-switching interfaces",
      "show configuration",
    ],
    open: "configure",
    leave: "exit",
  },
};
const ports = [1, 2, 3];
export function switchSession(os = "ios") {
  if (!Object.hasOwn(dialects, os)) throw Error("Profil inconnu.");
  return {
    name: "SW1",
    os,
    mode: "exec",
    pending: null,
    port: 1,
    log: [],
    input: "",
    history: [],
  };
}
export function switchPrompt(s) {
  const { os, mode } = s;
  if (os === "junos") return mode === "exec" ? "lab@SW1>" : "lab@SW1#";
  if (os === "ios")
    return {
      exec: "SW1#",
      config: "SW1(config)#",
      vlan: "SW1(config-vlan)#",
      port: "SW1(config-if)#",
    }[mode];
  return {
    exec: "<SW1>",
    config: "[SW1]",
    vlan: `[SW1-vlan${s.pending?.id}]`,
    port: `[SW1-${portName(os, s.port)}]`,
  }[mode];
}
export function switchHelp(s) {
  const d = dialects[s.os],
    id = s.pending?.id ?? 110,
    name = s.pending?.name ?? "SALES";
  if (s.mode === "exec") return [...d.show, d.open];
  if (s.os === "junos")
    return !s.pending
      ? ["set vlans SALES vlan-id 110", "exit"]
      : s.pending.port
        ? ["commit", "rollback 0"]
        : [
            "set interfaces ge-0/0/0 unit 0 family ethernet-switching vlan members " +
              name,
            "rollback 0",
          ];
  if (s.mode === "config")
    return [
      `vlan ${id}`,
      ...ports.map((n) => "interface " + portName(s.os, n)),
      d.end,
    ];
  if (s.mode === "vlan") return ["name " + name, d.leave, d.end];
  return [
    d.access,
    ...(s.pending ? [`${d.assign} ${id}`] : []),
    d.leave,
    d.end,
  ];
}
function define(s, plan, id, name) {
  if (id < 2 || id > 1001) throw Error("Utilisez un VLAN de 2 à 1001.");
  if (s.pending && s.pending.id !== id)
    throw Error("Affectez le VLAN en attente ou annulez le brouillon.");
  const r = plan.find((row) => row.id === id);
  s.pending = {
    id,
    name:
      name ??
      s.pending?.name ??
      r?.name ??
      "VLAN" + String(id).padStart(4, "0"),
  };
}
function assign(s, plan, port) {
  const next = checkPlan(plan);
  next[port - 1] = { id: s.pending.id, name: s.pending.name };
  checkPlan(next);
  plan[port - 1] = next[port - 1];
  s.port = port;
  s.pending = null;
}
function table(s, plan) {
  const heading = "VLAN    Nom                               Port";
  return [
    heading,
    ...plan.map(
      ({ id, name }, i) =>
        String(id).padEnd(8) + name.padEnd(34) + portName(s.os, i + 1),
    ),
  ].join("\n");
}
export function switchCommand(s, line, plan) {
  const raw = line.trim().replace(/\s+/g, " "),
    cmd = raw.toLowerCase(),
    d = dialects[s.os];
  let m;
  if (cmd === "?" || cmd === "help") return switchHelp(s).join("\n");
  if (s.mode === "exec") {
    if (cmd === d.open) {
      s.mode = "config";
      return "";
    }
    if (cmd === d.show[0]) return table(s, plan);
    if (cmd === d.show[1]) return trunk(s.os, plan).join("\n");
    if (cmd === d.show[2]) return formatConfig(s.os, plan);
  } else if (s.os === "junos") {
    if (cmd === "rollback 0") {
      s.pending = null;
      return "rollback complete";
    }
    if (cmd === "commit") {
      if (!s.pending?.port)
        throw Error("Définissez le VLAN et le port avant commit.");
      assign(s, plan, s.pending.port);
      return "commit complete · brouillon Studio";
    }
    if (cmd === "exit") {
      if (s.pending) throw Error("Utilisez commit ou rollback 0.");
      s.mode = "exec";
      return "";
    }
    if (
      (m = raw.match(
        /^set vlans ([A-Za-z][A-Za-z0-9_-]{0,30}) vlan-id ([1-9]\d{0,3})$/,
      ))
    ) {
      define(s, plan, +m[2], m[1]);
      return "";
    }
    if (
      (m = raw.match(
        /^set interfaces ge-0\/0\/([0-2]) unit 0 family ethernet-switching (interface-mode access|vlan members (\S+))$/,
      ))
    ) {
      if (!s.pending) throw Error("Définissez le VLAN avant le port.");
      if (m[3]) {
        if (m[3] !== s.pending.name)
          throw Error("Nom de VLAN différent du brouillon.");
        if (s.pending.selected && s.pending.selected !== +m[1] + 1)
          throw Error("Port différent du mode access.");
        s.pending.port = +m[1] + 1;
      } else {
        s.pending.selected = +m[1] + 1;
        delete s.pending.port;
      }
      return "";
    }
  } else {
    if (cmd === d.end || cmd === d.leave) {
      s.mode = cmd === d.end || s.mode === "config" ? "exec" : "config";
      return "";
    }
    if (s.mode === "config") {
      if ((m = cmd.match(/^vlan ([1-9]\d{0,3})$/))) {
        define(s, plan, +m[1]);
        s.mode = "vlan";
        return "";
      }
      const port = ports.find(
        (n) =>
          cmd === "interface " + portName(s.os, n).toLowerCase() ||
          (s.os === "ios" && cmd === "interface fa0/" + n),
      );
      if (port) {
        s.port = port;
        s.mode = "port";
        return "";
      }
    }
    if (
      s.mode === "vlan" &&
      (m = raw.match(/^name ([A-Za-z][A-Za-z0-9_-]{0,30})$/i))
    ) {
      const row = plan.find((r) => r.id === s.pending.id);
      if (
        row &&
        plan.some(
          (r) => r !== row && r.name.toLowerCase() === m[1].toLowerCase(),
        )
      )
        throw Error("Nom déjà utilisé.");
      s.pending.name = m[1];
      return "";
    }
    if (s.mode === "port") {
      if (cmd === d.access) return "";
      if (cmd.startsWith(d.assign + " ")) {
        if (!s.pending || cmd !== d.assign + " " + s.pending.id)
          throw Error("Sélectionnez le VLAN défini dans le brouillon.");
        assign(s, plan, s.port);
        return "";
      }
    }
  }
  throw Error("Commande non prise en charge dans ce mode. Tapez ?");
}
