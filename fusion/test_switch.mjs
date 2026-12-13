import test from "node:test";
import assert from "node:assert/strict";
import {
  switchSession,
  switchCommand,
  switchPrompt,
  switchHelp,
} from "./studio/switch.mjs";
import { formatConfig } from "./studio/vendors.mjs";
const base = [
  { id: 10, name: "STUDENTS" },
  { id: 20, name: "PROFS" },
  { id: 30, name: "SERVICES" },
];
const changed = [{ id: 110, name: "SALES" }, ...base.slice(1)];
for (const os of ["ios", "vrp", "junos"]) {
  test(os + " can apply the editor fragment and consult SW1", () => {
    const s = switchSession(os),
      plan = structuredClone(base),
      prompt = switchPrompt(s);
    for (const line of formatConfig(os, changed, 1).split("\n"))
      switchCommand(s, line, plan);
    assert.deepEqual(plan, changed);
    if (os === "junos") switchCommand(s, "exit", plan);
    assert.equal(s.pending, null);
    assert.equal(switchPrompt(s), prompt);
    for (const cmd of switchHelp(s).slice(0, 3))
      assert.match(switchCommand(s, cmd, plan), /110|SALES/);
    assert.throws(() => switchCommand(s, "bogus", plan));
  });
}
test("invalid VLAN, port and partial configuration cannot mutate other ports", () => {
  const s = switchSession(),
    plan = structuredClone(base),
    exec = (line) => switchCommand(s, line, plan);
  exec("configure terminal");
  for (const cmd of ["vlan 1", "vlan 4095", "interface fa0/4"])
    assert.throws(() => exec(cmd));
  for (const cmd of ["vlan 20", "exit", "interface Fa0/1"]) exec(cmd);
  assert.throws(() => exec("switchport access vlan 20"));
  assert.throws(() => exec("switchport access vlan 10"));
  assert.deepEqual(plan, base);
});
test("Junos commit is atomic", () => {
  const s = switchSession("junos"),
    plan = structuredClone(base),
    exec = (line) => switchCommand(s, line, plan);
  exec("configure");
  exec("set vlans SALES vlan-id 110");
  assert.throws(() => exec("commit"));
  exec(
    "set interfaces ge-0/0/0 unit 0 family ethernet-switching vlan members SALES",
  );
  assert.deepEqual(plan, base);
  exec("rollback 0");
  assert.equal(s.pending, null);
  assert.deepEqual(plan, base);
});
