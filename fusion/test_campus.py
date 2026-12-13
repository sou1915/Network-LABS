"""Exercise the same three-port configuration in V2, Studio and captured packets."""

import json
import os
import struct
import unittest

from netlabs.project import from_dict, load

from .campus import build, validate_access
from .pc_vm import ping_counts
from .runner import CAMPUS, run
from .web import Session


class CampusTest(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(CAMPUS.with_name("example-access.json").read_text())

    def test_reject_invalid_before_job(self):
        session = Session("campus", None, "ospf")
        request = {
            "mode": "linux",
            "lab": "campus",
            "routing": "ospf",
            "reverse": False,
            "access": self.plan,
        }
        for override in (
            {"lab": "wan"},
            {"mode": "archive"},
            {"access": None},
            {"access": []},
            {"access": self.plan * 2},
        ):
            with self.assertRaises(ValueError):
                session.start({**request, **override})
        self.assertIsNone(session.worker)
        for change in (
            {"id": True},
            {"id": 1},
            {"id": 1002},
            {"id": 220},
            {"name": "staff"},
            {"name": "X\nY"},
            {"name": "A" * 32},
            {"port": 2},
        ):
            with self.assertRaises(ValueError):
                validate_access([{**self.plan[0], **change}, *self.plan[1:]])

    def test_swap_and_reload(self):
        original = CAMPUS.read_bytes()
        for item, vid in zip(self.plan, [30, 10, 20], strict=True):
            item["id"] = vid
        project = Session("campus", None, "ospf").query(
            {"action": "campus-project", "access": self.plan}
        )
        loaded = from_dict(project)
        self.assertFalse(loaded.refused)
        sw = loaded.devices["SW1"]
        uplink = sw.switchports["GigabitEthernet0/1"]
        self.assertEqual(uplink.mode, "trunk")
        self.assertEqual(uplink.allowed, {10, 20, 30})
        for i, row in enumerate(self.plan, 1):
            self.assertEqual(
                sw.switchports[f"FastEthernet0/{i}"].access_vlan, row["id"]
            )
            self.assertEqual(sw.vlans[row["id"]], row["name"])
        for src, dst, tags in (("PC1", "PC2", [30, 10]), ("PC2", "PC1", [10, 30])):
            report = run(project, src, dst, hybrid=False)
            self.assertTrue(report.ok)
            self.assertEqual([p["vlan"] for p in report.info["ports"][:2]], tags)
            self.assertEqual(report.runs[2]["control"]["replies"], 4)
        self.assertEqual(CAMPUS.read_bytes(), original)

    def test_simulation_job(self):
        session = Session("campus", None, "ospf")
        job = session.start(
            {
                "lab": "campus",
                "mode": "simulation",
                "routing": "ospf",
                "reverse": False,
                "access": self.plan,
            }
        )
        session.worker.join(5)
        result = session.query({"action": "poll", **job})["result"]
        self.assertTrue(result["report"]["ok"])
        self.assertEqual(result["report"]["info"]["access"], self.plan)
        self.assertFalse(result["pcap"])

    def test_capture_matches_router_tags(self):
        self.check_capture("vendors", self.plan)

    def test_sw1_recording(self):
        original = load(str(CAMPUS))
        sw = original.devices["SW1"]
        self.assertEqual(sw.switchports["FastEthernet0/1"].access_vlan, 10)
        plan = [
            {"id": 120, "name": "SALES"},
            {"id": 20, "name": "PROFS"},
            {"id": 30, "name": "SERVICES"},
        ]
        self.check_capture("switch", plan)

    def check_capture(self, name, plan):
        folder = CAMPUS.parents[1] / "evidence" / name
        report = json.loads((folder / "report.json").read_text())
        self.assertEqual(report["info"]["access"], plan)
        self.assertTrue(report["ok"])
        self.assertEqual([row["replies"] for row in report["runs"]], [4, 4, 0, 4])
        self.assertEqual(report["runs"][2]["control"]["replies"], 4)
        raw = (folder / "router.pcap").read_bytes()
        pos = 24
        tags = []
        while pos < len(raw):
            size = struct.unpack_from("<I", raw, pos + 8)[0]
            pos += 16
            ethertype, tci = struct.unpack_from("!HH", raw, pos + 12)
            self.assertEqual(ethertype, 0x8100)
            tags.append(tci & 4095)
            pos += size
        self.assertEqual(len(tags), report["frames"])
        self.assertEqual(set(tags), {row["id"] for row in plan})
        for step in [*report["runs"][1:], report["runs"][2]["control"]]:
            for hop in step["trace"]:
                self.assertEqual(tags[hop["number"] - 1], hop["vlan"])

    def test_vlan_boundaries(self):
        for row, vid in zip(self.plan, [2, 1001, 200], strict=True):
            row["id"] = vid
        self.assertTrue(run(build(self.plan).to_dict(), hybrid=False).ok)


class CampusDraftTest(unittest.TestCase):
    def setUp(self):
        from .web import server

        self.s = Session("campus", None, "ospf")
        self.addCleanup(server(self.s).server_close)
        self.measure()
        self.desk = self.s.desks["campus"]

    def measure(self, **params):
        job = self.s.start(
            dict(
                lab="campus", mode="simulation", routing="ospf", reverse=True, **params
            )
        )
        self.s.worker.join(5)
        state = self.s.query({"action": "poll", **job})
        self.assertIn("result", state)
        self.s.query({"action": "node-links", **job})
        report = state["result"]["report"]
        self.assertTrue(report["ok"])
        return report["info"]["access"]

    def preview(self, **params):
        return self.s.query(dict(action="vlan-preview", lab="campus", **params))

    def cli(self, *lines):
        cmd = {"action": "console", "lab": "campus", "node": "SW1"}
        cmd["console"] = self.s.query(cmd)["console"]
        for line in ("enable", *lines):
            res = self.s.query({**cmd, "line": line})
        return res["reply"]

    def test_node_to_router(self):
        self.cli(
            "configure terminal",
            "vlan 120",
            "name SALES",
            "exit",
            "interface fa0/1",
            "switchport access vlan 120",
            "end",
        )
        plan = self.preview()
        self.assertEqual(plan["rows"][0], {"id": 120, "name": "SALES"})
        self.assertEqual(plan["before"][0]["id"], 10)
        self.assertEqual(self.measure(), plan["before"])
        with self.assertRaisesRegex(ValueError, "topologie"):
            self.preview(access=plan["before"])
        self.assertEqual(self.measure(draft_revision=plan["revision"]), plan["rows"])
        self.assertFalse(self.preview()["changed"])
        self.assertEqual(self.measure(), plan["rows"])
        nodes = {n["name"]: n for n in self.desk.spec["nodes"]}
        self.assertEqual(
            nodes["R1"]["subinterfaces"]["eth0.120"]["address"], "192.168.10.1/24"
        )
        self.assertEqual(nodes["SW1"]["switchports"]["eth3"]["allowed"], [20, 30, 120])

    def test_stale_review_and_swap(self):
        rows = self.preview()["rows"]
        swapped = rows[1:] + rows[:1]
        token = self.preview(access=swapped)["revision"]
        with self.assertRaisesRegex(ValueError, "changé"):
            self.measure(access=rows, draft_revision=token)
        self.cli("configure terminal", "vlan 400", "end")
        with self.assertRaisesRegex(ValueError, "changé"):
            self.measure(access=swapped, draft_revision=token)
        self.measure(
            access=swapped, draft_revision=self.preview(access=swapped)["revision"]
        )
        self.assertEqual(self.preview()["rows"], swapped)
        self.assertIn("ETUDIANTS", self.cli("show vlan brief"))

    def test_reject_duplicate_or_down(self):
        self.cli(
            "configure terminal", "interface fa0/1", "switchport access vlan 20", "end"
        )
        with self.assertRaisesRegex(ValueError, "distincts"):
            self.preview()
        self.cli("configure terminal", "interface fa0/1", "shutdown", "end")
        with self.assertRaisesRegex(ValueError, "actif"):
            self.preview()

    def test_linux_evidence_and_stale_fdb(self):
        from .switch_vm import verify_table

        info = json.loads(
            (CAMPUS.parents[1] / "evidence/switch-linux/report.json").read_text()
        )["info"]
        rows = info["access"]
        self.measure(access=rows, draft_revision=self.preview(access=rows)["revision"])
        self.desk.observe_switch(info)
        table = self.cli("show mac address-table")
        self.assertEqual(table.count("DYNAMIC"), 6, table)
        self.assertEqual(table.count("Gi0/1"), 3, table)
        device = self.desk.submit("state", {"node": "SW1"})[1]["device"]
        self.assertEqual(device["vlan_names"][120], "SALES")
        self.assertEqual(len(device["linux_fdb"]), 6)
        self.cli("configure terminal", "vlan 200", "end")
        self.assertNotIn("DYNAMIC", self.cli("show mac address-table"))
        vlan_table = info["switch"]["vlans"]
        tags = [r["id"] for r in rows]
        verify_table(vlan_table, tags)
        vlan_table[0]["vlans"][0]["flags"] = []
        with self.assertRaisesRegex(RuntimeError, "Table VLAN"):
            verify_table(vlan_table, tags)

    def test_pc_cli_applied_with_vlan_and_reused_on_reverse(self):
        cmd = {"action": "console", "lab": "campus", "node": "PC1"}
        cmd["console"] = self.s.query(cmd)["console"]
        self.s.query(
            {
                **cmd,
                "line": 'netsh interface ip set address "Ethernet" static 192.168.10.42 255.255.255.0 192.168.10.1',
            }
        )
        plan = self.preview()
        self.assertTrue(plan["changed"])
        self.assertEqual(plan["previous_pcs"]["PC1"], "192.168.10.10/24")
        self.assertEqual(plan["pcs"]["PC1"], "192.168.10.42/24")
        self.measure()
        self.assertEqual(
            self.s.state["result"]["report"]["info"]["dst"], "192.168.10.10"
        )
        self.cli(
            "configure terminal",
            "vlan 110",
            "exit",
            "interface fa0/1",
            "switchport access vlan 110",
            "end",
        )
        with self.assertRaisesRegex(ValueError, "changé"):
            self.measure(draft_revision=plan["revision"])
        self.measure(draft_revision=self.preview()["revision"])
        self.assertFalse(self.preview()["changed"])
        self.measure()
        info = self.s.state["result"]["report"]["info"]
        self.assertEqual(info["dst"], "192.168.10.42")
        self.assertEqual(info["ports"][1]["vlan"], 110)
        self.assertNotIn("endpoints", info)

    def test_pc_gui_validation(self):
        def edit(mode, gw):
            rev = self.desk.submit("state", {"node": "PC2"})[1]["revision"]
            code, _ = self.desk.submit(
                "host_ip",
                {
                    "node": "PC2",
                    "revision": rev,
                    "port": "eth0",
                    "mode": mode,
                    "address": "192.168.20.72/24",
                    "gateway": gw,
                },
            )
            self.assertEqual(code, 200)

        edit("static", "192.168.20.99")
        with self.assertRaisesRegex(ValueError, "passerelle"):
            self.preview()
        edit("dhcp", "")
        with self.assertRaisesRegex(ValueError, "fixe"):
            self.preview()
        edit("static", "192.168.20.1")
        self.measure(draft_revision=self.preview()["revision"])
        self.assertEqual(
            self.s.state["result"]["report"]["info"]["src"], "192.168.20.72"
        )


class PingTest(unittest.TestCase):
    def test_guest_summary(self):

        ok = "4 packets transmitted, 4 packets received, 0% packet loss"
        denied = "4 packets transmitted, 0 packets received, 100% packet loss"
        self.assertEqual(ping_counts([ok, "EXIT 0"]), (4, 4))
        self.assertEqual(ping_counts([denied, "EXIT 1"]), (4, 0))
        for lines in (
            ["EXIT 1"],
            [ok, "EXIT 1"],
            [denied, "EXIT 2"],
            [ok],
            ["0 packets transmitted, 0 packets received,", "EXIT 1"],
        ):
            with self.assertRaises(RuntimeError):
                ping_counts(lines)

    def test_recorded_endpoint_counters_and_capture(self):
        from .replay import standalone

        html = standalone(False, endpoints=True)
        data = json.loads(
            html.split('<script id="recording" type="application/json">', 1)[1].split(
                "</script>", 1
            )[0]
        )
        self.assertTrue(data["archived"])
        report = data["report"]
        self.assertTrue(report["ok"])
        hosts = report["info"]["endpoints"]
        self.assertEqual(hosts["PC1"]["address"], "192.168.10.42/24")
        for pc in data["nodes"]:
            if pc["kind"] == "pc":
                self.assertEqual(pc["address"], hosts[pc["name"]]["address"])
        for phase in [*report["runs"][1:], report["runs"][2]["control"]]:
            self.assertEqual(
                ping_counts(phase["ping"]), (phase["sent"], phase["replies"])
            )
            before, after = phase["in_echos"]
            self.assertEqual(after - before, phase["delivered"])
        self.assertEqual(report["runs"][2]["in_echos"], [4, 4])


class LiveTest(unittest.TestCase):
    def setUp(self):
        from .web import server

        self.s = Session("campus", None, "ospf")
        self.http = server(self.s)
        self.addCleanup(self.http.server_close)
        self.params = {
            "lab": "campus",
            "mode": "linux",
            "routing": "ospf",
            "reverse": False,
        }

    def test_guard(self):
        for change in (
            {"persist": 1},
            {"persist": True, "mode": "simulation"},
            {"persist": True, "lab": "lan"},
        ):
            with self.assertRaises(ValueError):
                self.s.start({**self.params, **change})
        with self.assertRaises(ValueError):
            self.s.query({"action": "live-stop"})
        self.assertFalse(self.s.query({"action": "live-status"})["active"])

    def test_capture_after_live_update(self):
        from .replay import standalone

        html = standalone(False, live=True)
        recording = json.loads(
            html.split('<script id="recording" type="application/json">', 1)[1].split(
                "</script>", 1
            )[0]
        )
        self.assertTrue(recording["archived"])
        info = recording["report"]["info"]
        live = info["live"]
        self.assertEqual(live["runs"], 2)
        self.assertEqual(live["changes"], ["PC1"])
        self.assertEqual(len(set(live["boot_ids"].values())), 5)
        self.assertEqual(live["hosts"]["PC1"], "192.168.10.42")
        for name, pc in info["endpoints"].items():
            self.assertEqual(pc["boot_id"], live["boot_ids"][name])
            self.assertEqual(pc["address"].split("/")[0], live["hosts"][name])

    def test_outdated_image_releases_all_guests(self):
        from unittest.mock import MagicMock

        router = MagicMock()
        guest = router.__enter__.return_value
        guest.pcs = dict.fromkeys(("PC1", "PC2", "PC3"))
        guest.machines = [MagicMock(live_capable=False) for _ in range(5)]
        with self.assertRaisesRegex(RuntimeError, "setup"), self.s.live.reuse(router):
            self.fail("An outdated image must never enter live mode")
        router.__exit__.assert_called_once()
        self.assertFalse(self.s.live.status()["active"])

    @unittest.skipUnless(os.getenv("FUSION_NATIVE") == "1", "requires QEMU")
    def test_hot_update(self):
        def run_job(**changes):
            job = self.s.start({**self.params, **changes})
            self.s.worker.join(180)
            self.assertIn("result", self.s.state, str(self.s.state)[:500])
            self.s.query({"action": "node-links", **job})
            report = self.s.state["result"]["report"]
            self.assertTrue(
                report["ok"], str([(x["mode"], x["ok"]) for x in report["runs"]])
            )
            return report["info"]["live"]

        first = run_job(persist=True)
        self.assertEqual(self.s.query({"action": "config"})["resume"], self.s.serial)
        vms = [vm.proc for vm in self.s.live.guest.machines]
        self.assertEqual(len(set(first["boot_ids"].values())), 5)
        ping = {
            "action": "live-ping",
            "session": first["session"],
            "source": "PC3",
            "target": "PC1",
        }
        for change in (
            {"session": "stale"},
            {"target": "PC3"},
            {"target": "example.org"},
        ):
            with self.assertRaises(ValueError):
                self.s.query({**ping, **change})
        result = self.s.query(ping)
        self.assertEqual((result["replies"], result["delivered"]), (4, 4))
        cmd = {"action": "console", "lab": "campus", "node": "PC1"}
        cmd["console"] = self.s.query(cmd)["console"]
        self.s.query(
            {
                **cmd,
                "line": 'netsh interface ip set address "Ethernet" static 192.168.10.42 255.255.255.0 192.168.10.1',
            }
        )
        rows = [
            {"id": vid, "name": name}
            for vid, name in zip((30, 10, 20), ("USERS", "STAFF", "INFRA"), strict=True)
        ]
        plan = self.s.query({"action": "vlan-preview", "lab": "campus", "access": rows})
        second = run_job(reverse=True, access=rows, draft_revision=plan["revision"])
        self.assertEqual(second["boot_ids"], first["boot_ids"])
        self.assertEqual(second["runs"], 2)
        self.assertEqual(second["hosts"]["PC1"], "192.168.10.42")
        self.assertEqual(second["vlans"], [30, 10, 20])
        with self.assertRaises(ValueError):
            self.s.query({**ping, "runs": 1})
        self.assertEqual(self.s.query(ping)["replies"], 4)
        self.assertFalse(
            self.s.query({"action": "live-stop", "session": first["session"]})["active"]
        )
        self.assertTrue(all(vm.poll() is not None for vm in vms))
        self.assertNotIn("resume", self.s.query({"action": "config"}))
