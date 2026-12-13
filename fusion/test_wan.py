"""WAN reference, route evidence, link failure and recovery."""

import os
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from netlabs.project import load

from . import trace
from .runner import WAN, run, topology
from .wan import RouterPair, learned


class WanTest(unittest.TestCase):
    def setUp(self):
        self.data = load(str(WAN)).to_dict()

    def test_status_keeps_relaying_during_slow_console_reads(self):
        _, _, _, ports = topology(self.data)
        pair = RouterPair(ports, None, "ospf", lambda _: None)

        def delayed(marker, *, pump):
            self.assertEqual(marker, "STATUS")
            pump(0.003)
            return []

        pair.routers = [
            Mock(ports=[lan, transit])
            for lan, transit in zip(ports[:2], ports[2:], strict=True)
        ]
        pair.edge, pair.remote = pair.routers
        pair.firewall = Mock()
        for vm in pair.routers:
            vm.read_until.side_effect = delayed
        self.assertEqual(pair.status(), {})
        for vm in pair.machines:
            self.assertEqual(vm.pump.call_count, 2)

    def test_reference_from_either_site(self):
        for source, target in [("PC1", "PC2"), ("PC2", "PC1")]:
            with (
                self.subTest(source=source),
                patch("fusion.runner.RouterPair", side_effect=AssertionError),
            ):
                r = run(self.data, source, target, hybrid=False)
                self.assertTrue(r.ok)
                self.assertEqual(r.info["routing"], "static")
                self.assertEqual([row["replies"] for row in r.runs], [4, 4, 0, 4])
                self.assertEqual(
                    [h["ttl"] for h in r.runs[1]["trace"]], [128, 127, 126] * 8
                )
                self.assertEqual(
                    [h["direction"] for h in r.runs[2]["trace"]], ["in"] * 4
                )

    def test_missing_route_or_cable_is_not_accepted(self):
        with patch("fusion.runner.RouterPair", side_effect=AssertionError):
            broken = deepcopy(self.data)
            broken["links"].pop()
            with self.assertRaises(ValueError):
                run(broken)
            ios = self.data["devices"][0]["ios"]
            ios["running"] = [
                line for line in ios["running"] if not line.startswith("ip route ")
            ]
            with self.assertRaisesRegex(ValueError, "statique"):
                run(self.data)

    def test_wrong_transit_or_ttl_is_rejected(self):
        report = run(self.data, hybrid=False)
        for key, value in [
            ("mac_dst", "00:01:02:03:04:05"),
            ("ttl", 128),
            ("direction", "out"),
        ]:
            hops = deepcopy(report.runs[1]["trace"])
            hops[1][key] = value
            self.assertFalse(trace.valid(hops, report.info, False))

    def test_ospf_requires_both_the_neighbor_and_the_correct_route(self):
        route = "192.168.20.0/24 nhid 8 via 10.0.0.2 dev eth1 proto ospf metric 20"
        peer = "10.0.0.2 1 Full/- 1.51s"
        for lines in [
            [route],
            [peer],
            [route, peer.replace("Full", "Init")],
            [route.replace("ospf", "static"), peer],
            [route.replace("eth1", "eth0"), peer],
        ]:
            self.assertIsNone(learned(lines, "192.168.20.0/24", "10.0.0.2", "ospf"))
        self.assertEqual(
            learned([route, peer], "192.168.20.0/24", "10.0.0.2", "ospf")["neighbor"],
            "Full",
        )

    @unittest.skipUnless(os.getenv("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_ospf_withdrawal_and_recovery(self):
        report = run(self.data)
        self.assertTrue(report.ok)
        info = report.info
        self.assertEqual(info["vms"], 2)
        self.assertEqual([row["replies"] for row in report.runs], [4, 4, 0, 4])
        self.assertEqual(
            {m["router_id"] for m in info["ospf_packets"]}, {"10.0.0.1", "10.0.0.2"}
        )
        self.assertTrue(
            {"Hello", "DB Description", "LS Update"}.issubset(
                {m["type"] for m in info["ospf_packets"]}
            )
        )
        outage = info["outage"]
        self.assertLess(*outage["dropped_range"])
        for name in info["routers"]:
            self.assertEqual(info["routes"][name]["neighbor"], "Full")
            prefix = info["routes"][name]["prefix"]
            self.assertFalse(
                any(
                    line.startswith(prefix + " ")
                    for line in outage["withdrawn_tables"][name]
                )
            )
            self.assertEqual(outage["recovered_routes"][name]["prefix"], prefix)
        for h in report.runs[-1]["trace"]:
            self.assertEqual(report.frames[h["number"] - 1][1][22], h["ttl"])

    @unittest.skipUnless(os.getenv("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_static_reverse(self):
        report = run(self.data, "PC2", "PC1", routing="static")
        self.assertTrue(report.ok)
        self.assertEqual(report.info["routers"], ["R2", "R1"])
        self.assertEqual(report.info["ospf_packets"], [])
        self.assertNotIn("outage", report.info)
        for route in report.info["routes"].values():
            self.assertEqual(route["protocol"], "static")
        self.assertEqual([r["delivered"] for r in report.runs], [4, 4, 0, 4])
