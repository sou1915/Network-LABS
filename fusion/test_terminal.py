"""Validate the WAN plan and reconcile FRR with the raw OSPFv2 capture."""

import json
import struct
import unittest

from netlabs.project import load

from .runner import WAN, topology
from .wan import learned, ospf_packets, validate_ospf, verify_hellos
from .web import Session


class TerminalTest(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(WAN.with_name("example-ospf.json").read_text())
        self.ports = topology(load(str(WAN)).to_dict())[3]

    def test_reject_unsafe_or_inconsistent_values(self):
        for change in (
            {"area": 7.0},
            {"area": True},
            {"area": -1},
            {"area": 256},
            {"area": 6},
            {"router_id": "2.2.2.2"},
            {"router_id": "0.0.0.0"},
            {"router_id": "239.0.0.5"},
            {"router_id": "1.2.3.4\nexit"},
            {"router_id": 1},
            {"extra": True},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_ospf({**self.plan, "R1": {**self.plan["R1"], **change}})
        self.assertEqual(validate_ospf(self.plan), self.plan)

    def test_only_native_wan(self):
        s = Session("wan", None, "ospf")
        request = {
            "lab": "wan",
            "mode": "linux",
            "ospf_plan": self.plan,
            "routing": "ospf",
            "reverse": False,
        }
        for change in (
            {"lab": "firewall"},
            {"mode": "simulation"},
            {"mode": "archive"},
            {"routing": "static"},
            {"ospf_plan": None},
        ):
            with self.assertRaises(ValueError):
                s.start({**request, **change})
        self.assertIsNone(s.worker)

    def test_distinguish_transit_address_from_neighbor_id(self):
        route = "192.168.20.0/24 nhid 8 via 10.0.0.2 dev eth1 proto ospf metric 20"
        args = ("192.168.20.0/24", "10.0.0.2", "ospf", "2.2.2.2")
        self.assertIsNone(learned([route, "10.0.0.2 1 Full/-"], *args))
        self.assertIsNone(learned([route, "2.2.2.2 1 Init/-"], *args))
        self.assertEqual(learned([route, "2.2.2.2 1 Full/-"], *args)["via"], "10.0.0.2")

    def test_packet_evidence(self):
        folder = WAN.parents[1] / "evidence/terminal"
        report = json.loads((folder / "report.json").read_text())
        raw = (folder / "router.pcap").read_bytes()
        pos = 24
        frames = []
        while pos < len(raw):
            size = struct.unpack_from("<I", raw, pos + 8)[0]
            pos += 16
            frames.append((0, raw[pos : pos + size]))
            pos += size
        info = report["info"]
        self.assertTrue(report["ok"])
        self.assertEqual(len(frames), report["frames"])
        self.assertEqual(info["ospf_plan"], self.plan)
        packets = ospf_packets(frames)
        self.assertEqual(packets, info["ospf_packets"])
        verify_hellos(packets, self.ports, self.plan)
        for field, value in (
            ("area", 8),
            ("router_id", "3.3.3.3"),
            ("source", "10.0.0.9"),
        ):
            hello = next(m for m in packets if m["type"] == "Hello")
            with self.assertRaises(RuntimeError):
                verify_hellos(
                    [*packets, {**hello, field: value}], self.ports, self.plan
                )
        with self.assertRaises(RuntimeError):
            verify_hellos(
                [m for m in packets if m["source"] == "10.0.0.2"], self.ports, self.plan
            )
        for n in self.plan:
            self.assertEqual(info["routes"][n]["neighbor"], "Full")
            self.assertEqual(info["outage"]["recovered_routes"][n]["neighbor"], "Full")
