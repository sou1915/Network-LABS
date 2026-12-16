"""V2's own OSPF on the WAN, its read-only console and its comparison with FRRouting."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from netlabs.project import load

from . import v2_ospf
from .runner import WAN, Report, run, topology
from .web import Session

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
NEIGHBOR = "10.0.0.2          1   FULL/  -        00:00:03    10.0.0.2        GigabitEthernet0/1"


class V2OspfTest(unittest.TestCase):
    def setUp(self):
        self.data = load(str(WAN)).to_dict()

    def test_the_wan_runs_ospf_in_v2(self):
        with patch("fusion.runner.RouterPair", side_effect=AssertionError):
            report = run(self.data, hybrid=False)
        self.assertTrue(report.ok)
        self.assertEqual([row["replies"] for row in report.runs], [4, 4, 0, 4])
        self.assertEqual(report.info["routing"], "static")  # what Linux would have run
        v2 = report.info["v2"]
        self.assertEqual(v2["routing"], "ospf")
        r1, r2 = v2["routers"]["R1"], v2["routers"]["R2"]
        self.assertEqual(
            (r1["prefix"], r1["via"], r1["metric"], r1["neighbor"], r1["area"]),
            ("192.168.20.0/24", "10.0.0.2", 2, "10.0.0.2", 0),
        )
        self.assertEqual((r2["prefix"], r2["via"]), ("192.168.10.0/24", "10.0.0.1"))
        self.assertIn(NEIGHBOR, r1["show"]["show ip ospf neighbor"].splitlines())
        self.assertIn(
            "O     192.168.20.0/24 [110/2] via 10.0.0.2, 00:00:30, GigabitEthernet0/1",
            r1["show"]["show ip route ospf"].splitlines(),
        )
        self.assertLessEqual(v2["seconds"], 20)

    def test_static_routing_keeps_the_static_reference(self):
        report = run(self.data, hybrid=False, routing="static")
        self.assertTrue(report.ok)
        self.assertNotIn("v2", report.info)
        self.assertIsNone(report.console)

    def test_ospf_crosses_the_firewall(self):
        report = run(self.data, hybrid=False, firewall=True)
        self.assertTrue(report.ok)
        self.assertEqual(report.info["v2"]["routers"]["R2"]["via"], "10.0.0.1")

    def test_a_plan_is_typed_on_the_command_line(self):
        p, _, _, ports = topology(self.data)
        plan = {
            "R1": {"router_id": "1.1.1.1", "area": 3},
            "R2": {"router_id": "2.2.2.2", "area": 3},
        }
        self.assertEqual(v2_ospf.configure(p, ports, plan), plan)
        config = v2_ospf.show(p, "R1", "show running-config")
        self.assertNotIn("ip route", config)
        self.assertIn(
            "router ospf 1\n router-id 1.1.1.1\n passive-interface GigabitEthernet0/0\n",
            config,
        )
        self.assertIn(
            " ip ospf network point-to-point\n ip ospf dead-interval 4\n"
            " ip ospf hello-interval 1\n ip ospf 1 area 3\n",
            config,
        )
        r1 = v2_ospf.converge(p, ports, plan)["routers"]["R1"]
        self.assertEqual((r1["neighbor"], r1["area"]), ("2.2.2.2", 3))
        self.assertIn(
            "Gi0/1        1     3               10.0.0.1/30        1     P2P   1/1",
            r1["show"]["show ip ospf interface brief"].splitlines(),
        )

    def test_the_console_reads_show_commands_only(self):
        p, _, _, ports = topology(self.data)
        v2_ospf.converge(p, ports, v2_ospf.configure(p, ports))
        console = v2_ospf.Console(p, ["R1", "R2"])
        self.assertIn(NEIGHBOR, console.show("R1", "sh ip ospf nei").splitlines())
        for name, line in [
            ("R1", "configure terminal"),
            ("R1", "s ip route"),
            ("R1", "show " + "x" * 600),
            ("R3", "show ip route"),
            ("R1", None),
        ]:
            with self.subTest(name=name, line=line), self.assertRaises(ValueError):
                console.show(name, line)

    def test_the_console_follows_the_wall_clock(self):
        p, _, _, ports = topology(self.data)
        v2_ospf.converge(p, ports, v2_ospf.configure(p, ports))
        console = v2_ospf.Console(p, ["R1", "R2"])
        start = p.lab.clock.now
        with patch("fusion.v2_ospf.time.monotonic", return_value=console.since + 100):
            routes = console.show("R1", "show ip route ospf")
        self.assertEqual(p.lab.clock.now - start, 100_000_000)
        self.assertIn("[110/2] via 10.0.0.2, 00:02:", routes)
        with patch("fusion.v2_ospf.time.monotonic", return_value=console.since + 10**6):
            console.show("R1", "show ip ospf")
        self.assertEqual(p.lab.clock.now - start, (100 + v2_ospf.MAX_IDLE) * 1_000_000)

    def test_v2_and_frr_must_agree(self):
        v2 = {
            "routers": {
                "R1": {"prefix": "192.168.20.0/24", "via": "10.0.0.2"},
                "R2": {"prefix": "192.168.10.0/24", "via": "10.0.0.1"},
            }
        }
        linux = {
            "R1": {"prefix": "192.168.20.0/24", "via": "10.0.0.2", "protocol": "ospf"},
            "R2": {"prefix": "192.168.10.0/24", "via": "10.0.0.1", "protocol": "ospf"},
        }
        self.assertTrue(v2_ospf.agrees(v2, linux))
        self.assertFalse(v2_ospf.agrees(v2, {"R1": linux["R1"]}))
        self.assertFalse(
            v2_ospf.agrees(v2, {**linux, "R2": {**linux["R2"], "via": "10.0.0.9"}})
        )
        report = Report({"v2": {"agrees": False}}, runs=[{"ok": True}])
        self.assertFalse(report.ok)

    def test_v2_agrees_with_the_recorded_frr_run(self):
        recorded = json.loads((EVIDENCE / "wan/report.json").read_text(encoding="utf-8"))
        with patch("fusion.runner.RouterPair", side_effect=AssertionError):
            report = run(self.data, hybrid=False)
        self.assertEqual(recorded["info"]["routes"]["R1"]["protocol"], "ospf")
        self.assertTrue(v2_ospf.agrees(report.info["v2"], recorded["info"]["routes"]))


class StudioV2Test(unittest.TestCase):
    def measure(self, session, routing):
        job = session.query(
            {
                "action": "start",
                "lab": "wan",
                "mode": "simulation",
                "reverse": False,
                "routing": routing,
            }
        )
        session.worker.join(30)
        self.assertIn("result", session.query({**job, "action": "poll"}))
        return job

    def test_show_commands_reach_v2(self):
        session = Session("wan", None, "ospf")
        job = self.measure(session, "ospf")
        reply = session.query(
            {**job, "action": "v2-show", "node": "R2", "line": "show ip ospf neighbor"}
        )
        self.assertEqual(reply["node"], "R2")
        self.assertIn("FULL/  -", reply["output"])
        with self.assertRaises(ValueError):
            session.query(
                {"id": job["id"] + 1, "action": "v2-show", "node": "R2", "line": "show ip route"}
            )
        job = self.measure(session, "static")
        with self.assertRaises(ValueError):
            session.query({**job, "action": "v2-show", "node": "R2", "line": "show ip route"})


if __name__ == "__main__":
    unittest.main()
