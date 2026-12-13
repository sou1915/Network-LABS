// A port-scoped configuration fragment. No CLI text goes to a host or a guest.
export const vendors = {
  ios: "Cisco IOS",
  vrp: "Huawei VRP",
  junos: "Juniper Junos",
};
const adapters = {
  ios: {
    port: (n) => "FastEthernet0/" + n,
    open: "configure terminal",
    close: "end",
    back: "exit",
    mode: "switchport mode access",
    assign: "switchport access vlan",
  },
  vrp: {
    port: (n) => "GigabitEthernet0/0/" + n,
    open: "system-view",
    close: "return",
    back: "quit",
    mode: "port link-type access",
    assign: "port default vlan",
  },
  junos: {
    port: (n) => "ge-0/0/" + (n - 1),
    open: "configure",
    close: "commit",
  },
};
export function portName(key, n) {
  if (!Object.hasOwn(adapters, key) || !Number.isInteger(n) || n < 1 || n > 3)
    throw Error("Port ou profil inconnu.");
  return adapters[key].port(n);
}
export function checkPlan(rows) {
  if (!Array.isArray(rows) || rows.length !== 3)
    throw Error("Trois ports requis.");
  const names = new Set(),
    ids = new Set();
  for (const r of rows) {
    if (
      !r ||
      Object.keys(r).sort().join(",") !== "id,name" ||
      !Number.isInteger(r.id) ||
      r.id < 2 ||
      r.id > 1001
    )
      throw Error("VLAN attendu entre 2 et 1001.");
    if (
      typeof r.name !== "string" ||
      !/^[a-zA-Z][a-zA-Z0-9_-]{0,30}$/.test(r.name)
    )
      throw Error(
        "Nom attendu sur 1 à 31 caractères, commençant par une lettre.",
      );
    if (ids.has(r.id) || names.has(r.name.toLowerCase()))
      throw Error("VLAN ou nom déjà utilisé sur un autre port.");
    names.add(r.name.toLowerCase());
    ids.add(r.id);
  }
  return rows.map(({ id, name }) => ({ id, name }));
}
function body(key, n, { id, name }) {
  const port = portName(key, n),
    a = adapters[key];
  if (key === "junos") {
    const scope = `set interfaces ${port} unit 0 family ethernet-switching`;
    return [
      `set vlans ${name} vlan-id ${id}`,
      scope + " interface-mode access",
      scope + " vlan members " + name,
    ];
  }
  return [
    "vlan " + id,
    " name " + name,
    a.back,
    "interface " + port,
    " " + a.mode,
    ` ${a.assign} ${id}`,
    a.back,
  ];
}
// The Campus uplink carries exactly the three access VLANs. The router
// subinterfaces are generated from the same port order in campus.py.
export function trunk(key, rows) {
  const plan = checkPlan(rows).sort((a, b) => a.id - b.id);
  const ids = plan.map((r) => r.id);
  if (key === "ios")
    return [
      "interface GigabitEthernet0/1",
      " switchport mode trunk",
      " switchport trunk allowed vlan " + ids.join(","),
      "exit",
    ];
  if (key === "vrp")
    return [
      "interface GigabitEthernet0/0/4",
      " port link-type trunk",
      " undo port trunk allow-pass vlan 1",
      " port trunk allow-pass vlan " + ids.join(" "),
      "quit",
    ];
  if (key !== "junos") throw Error("Profil inconnu.");
  const uplink = "set interfaces ge-0/0/3 unit 0 family ethernet-switching";
  return [
    uplink + " interface-mode trunk",
    uplink + " vlan members [ " + plan.map((r) => r.name).join(" ") + " ]",
  ];
}
export function formatConfig(key, rows, n = null) {
  const plan = checkPlan(rows);
  if (n !== null) portName(key, n);
  const a = adapters[key];
  const commands =
    n === null
      ? [
          ...plan.flatMap((row, i) => body(key, i + 1, row)),
          ...trunk(key, plan),
        ]
      : body(key, n, plan[n - 1]);
  return [a.open, ...commands, a.close].join("\n");
}
export function readFragment(key, n, text, rows) {
  const port = portName(key, n),
    a = adapters[key],
    plan = checkPlan(rows);
  if (typeof text !== "string" || text.length > 4096)
    throw Error("Bloc trop long.");
  const lines = text
    .split(/\r?\n/)
    .map((s, i) => ({ s: s.trim().replace(/\s+/g, " "), line: i + 1 }))
    .filter((l) => l.s && l.s !== "!");
  let pos = 0;
  const peek = () => lines[pos]?.s ?? "";
  const fail = (msg) => {
    throw Error(
      `Ligne ${lines[pos]?.line ?? (lines.at(-1)?.line ?? 0) + 1} · ${msg}`,
    );
  };
  function expect(wanted) {
    if (peek().toLowerCase() !== wanted.toLowerCase())
      fail("Commande attendue « " + wanted + " »");
    pos++;
  }
  function take(re, hint) {
    const match = peek().match(re);
    if (!match) fail(hint);
    pos++;
    return match.slice(1);
  }
  const wrapped = peek().toLowerCase() === a.open;
  if (wrapped) pos++;
  let id, name;
  if (key === "junos") {
    [name, id] = take(
      /^set vlans (\S+) vlan-id ([1-9]\d{0,3})$/,
      "set vlans NOM vlan-id ID",
    );
    const scope = `set interfaces ${port} unit 0 family ethernet-switching`;
    if (peek().startsWith("set interfaces ")) {
      expect(scope + " interface-mode access");
      if (peek() !== scope + " vlan members " + name)
        fail("Vérifiez le nom du VLAN et le port " + port + ".");
      pos++;
    }
  } else {
    [id] = take(/^vlan ([1-9]\d{0,3})$/i, "vlan ID");
    [name] = take(/^name (\S+)$/i, "name NOM");
    if (peek().toLowerCase() === a.back) {
      pos++;
      if (/^interface /i.test(peek())) {
        expect("interface " + port);
        expect(a.mode);
        expect(a.assign + " " + id);
        if (peek().toLowerCase() === a.back) pos++;
      }
    }
  }
  if (peek().toLowerCase() === a.close) pos++;
  else if (key === "junos" && wrapped) fail("commit attendu.");
  if (pos !== lines.length) fail("Commande non prise en charge dans ce bloc.");
  plan[n - 1] = { id: Number(id), name };
  return checkPlan(plan);
}
