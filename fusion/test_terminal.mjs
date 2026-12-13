import assert from "node:assert/strict";
import test from "node:test";
import {
  commands,
  probeCommands,
  inspect,
  execute,
  ospfPlan,
  prompt,
  shell,
  snippet,
} from "./studio/terminal.mjs";
const base = {
  R1: { router_id: "1.1.1.1", area: 7 },
  R2: { router_id: "2.2.2.2", area: 7 },
};
for (const key of ["ios", "vrp", "junos"]) {
  test(key + " applies a scoped transcript on either router", () => {
    for (const name of ["R1", "R2"]) {
      const s = shell(name, key),
        plan = ospfPlan(base),
        start = prompt(s);
      for (const line of snippet(key, { router_id: "3.3.3.3", area: 20 }).split(
        "\n",
      ))
        execute(s, line, plan);
      assert.deepEqual(plan[name], { router_id: "3.3.3.3", area: 20 });
      assert.equal(prompt(s), start);
      assert.throws(() => ospfPlan(plan));
      assert.throws(() => execute(s, commands(s, plan[name])[0], plan));
      assert.throws(() => execute(s, "unknown", plan));
    }
  });
}
test("Junos stages until commit and supports rollback", () => {
  const s = shell("R1", "junos"),
    plan = ospfPlan(base);
  execute(s, "configure", plan);
  execute(s, "set routing-options router-id 3.3.3.3", plan);
  assert.deepEqual(plan, base);
  assert.throws(() => execute(s, "exit", plan));
  execute(s, "rollback 0", plan);
  execute(s, "commit", plan);
  assert.deepEqual(plan, base);
});
test("reject bad drafts", () => {
  for (const item of [
    { area: 256 },
    { area: true },
    { router_id: "1.2.3.999" },
    { router_id: "2.2.2.2" },
    { router_id: "0.0.0.0" },
    { area: 1 },
  ]) {
    assert.throws(() => ospfPlan({ ...base, R1: { ...base.R1, ...item } }));
  }
});
test("routing inspection reads the matching report only", () => {
  const r = {
    via: "10.0.0.2",
    neighbor: "Established",
    protocol: "bgp",
    prefix: "192.168.20.0/24",
    route: "kernel output",
  };
  for (const os of ["ios", "vrp", "junos"]) {
    const s = shell("R1", os);
    const [routes, summary] = probeCommands(os, "bgp");
    const info = { routes: { R1: r } };
    assert.equal(inspect(s, routes, "bgp", info), r.route);
    assert.match(inspect(s, summary, "bgp", info), /Established/);
    assert.throws(() => inspect(s, routes, "rip", info));
    assert.throws(() => inspect(s, summary, "bgp", null));
    assert.throws(() => inspect(s, "configure terminal", "bgp", info));
  }
  assert.deepEqual(probeCommands("junos", "eigrp"), ["show route"]);
});
