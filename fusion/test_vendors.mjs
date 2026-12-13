import test from "node:test";
import assert from "node:assert/strict";
import {
  vendors,
  formatConfig,
  readFragment,
  checkPlan,
} from "./studio/vendors.mjs";

const rows = [
  { id: 10, name: "SALES" },
  { id: 20, name: "OPS" },
  { id: 30, name: "VOICE" },
];
for (const source of Object.keys(vendors)) {
  test(source + " round trip through all profiles", () => {
    for (const target of Object.keys(vendors)) {
      for (let n = 1; n <= 3; n++) {
        const base = rows.map((r) => ({ ...r }));
        base[n - 1] = { id: 404, name: "NEW" };
        const parsed = readFragment(
          source,
          n,
          formatConfig(source, rows, n),
          base,
        );
        assert.deepEqual(parsed, rows);
        assert.deepEqual(
          readFragment(target, n, formatConfig(target, parsed, n), base),
          rows,
        );
        assert.equal(base[n - 1].id, 404);
      }
    }
  });
  test(source + " refuses unsupported or inconsistent blocks", () => {
    const good = formatConfig(source, rows, 1);
    for (const text of [
      good + "\nunknown",
      good.replace("10", "20"),
      good.replace("10", "1002"),
      formatConfig(source, rows, 2),
      "",
      good.repeat(100),
    ]) {
      assert.throws(() => readFragment(source, 1, text, rows));
    }
  });
}
test("short forms bind the selected port only", () => {
  for (const [key, text] of [
    ["ios", "configure terminal\nvlan 42\nname LAB"],
    ["vrp", "system-view\nvlan 42\nname LAB"],
    ["junos", "set vlans LAB vlan-id 42"],
  ]) {
    assert.deepEqual(readFragment(key, 1, text, rows), [
      { id: 42, name: "LAB" },
      ...rows.slice(1),
    ]);
  }
  assert.throws(() => readFragment("vrp", 1, "vlan 42\ndescription LAB", rows));
  assert.throws(() =>
    readFragment("junos", 1, "configure\nset vlans LAB vlan-id 42", rows),
  );
  assert.throws(() => checkPlan([{ id: 110, name: "ops" }, ...rows.slice(1)]));
});
test("the full switch export carries exactly the lab VLANs on a separate uplink", () => {
  const plan = [rows[2], rows[1], rows[0]];
  assert.match(
    formatConfig("ios", plan),
    /switchport trunk allowed vlan 10,20,30\nexit\nend$/,
  );
  assert.match(
    formatConfig("vrp", plan),
    /undo port trunk allow-pass vlan 1\n port trunk allow-pass vlan 10 20 30/,
  );
  assert.match(
    formatConfig("junos", plan),
    /ge-0\/0\/3 .* vlan members \[ SALES OPS VOICE \]/,
  );
  assert.equal(plan[0].id, 30);
});
