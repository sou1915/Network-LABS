"""Prove filtering happens on the bridge rather than either WAN router."""

import base64
import json
import os
import struct
import unittest
from copy import deepcopy

from netlabs.project import load

from . import trace
from .runner import SAMPLE, WAN, run
from .web import measure


class FirewallTest(unittest.TestCase):
    def setUp(self):
        self.data = load(str(WAN)).to_dict()

    def test_inline_both_directions(self):
        original = deepcopy(self.data)
        for src, dst in [("PC1", "PC2"), ("PC2", "PC1")]:
            with self.subTest(src=src):
                result = run(self.data, src, dst, hybrid=False, firewall=True)
                self.assertTrue(result.ok)
                self.assertEqual([r["replies"] for r in result.runs], [4, 4, 0, 4])
                allow, block = result.runs[1:3]
                self.assertEqual(
                    [h["ttl"] for h in allow["trace"]], [128, 127, 127, 126] * 8
                )
                self.assertEqual(
                    [h["direction"] for h in block["trace"]], ["in", "transit"] * 4
                )
                self.assertEqual(
                    [
                        e["receiver"]
                        for e in block["events"]
                        if e["echo"] == 8 and e["seq"] == 0
                    ][-1],
                    "FW1",
                )
        self.assertEqual(self.data, original)

    def test_reject_bad_path(self):
        with self.assertRaises(ValueError):
            run(load(str(SAMPLE)).to_dict(), firewall=True, hybrid=False)
        result = run(self.data, firewall=True, hybrid=False)
        for key, value in (
            ("ttl", 126),
            ("direction", "transit"),
            ("mac_src", "02:00:00:00:00:01"),
        ):
            bad = deepcopy(result.runs[1]["trace"])
            bad[2][key] = value
            self.assertFalse(trace.valid(bad, result.info, False))
        self.assertFalse(trace.valid(result.runs[2]["trace"][::2], result.info, True))

    def test_capture_and_firewall_ports(self):
        data = measure(WAN, "archive", "ospf", False, None, None, firewall=True)
        report = data["report"]
        self.assertTrue(report["ok"])
        self.assertEqual(len(data["nodes"]), 7)
        self.assertEqual(len(data["links"]), 6)
        self.assertEqual(
            {l[3] for l in data["links"] if l[2] == "FW1"}, {"eth0", "eth1"}
        )
        self.assertEqual(report["info"]["vms"], 3)
        for status in report["info"]["firewall"]["routes_during_block"].values():
            self.assertEqual(status["neighbor"], "Full")
        for bad_field, value in (
            ("unchanged", False),
            ("egress", "eth0"),
            ("ingress_number", 0),
        ):
            hops = deepcopy(report["runs"][1]["trace"])
            self.assertTrue(trace.valid(hops, report["info"], False))
            hops[2][bad_field] = value
            self.assertFalse(trace.valid(hops, report["info"], False))

    @unittest.skipUnless(os.getenv("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_native_reverse(self):
        result = run(self.data, "PC2", "PC1", firewall=True, routing="static")
        self.assertTrue(result.ok)
        self.assertEqual(result.info["vms"], 3)
        self.assertEqual(result.info["memory_mib"], 1056)
        self.assertEqual(result.info["routers"], ["R2", "R1"])
        self.assertEqual(result.info["firewall"]["links"][0][-1], "eth0")
        self.assertEqual([r["hits"] for r in result.runs[1:]], [4, 4, 4])
        self.assertEqual([r["replies"] for r in result.runs], [4, 4, 0, 4])
        self.assertIn("-i br0 -p icmp -j DROP", "\n".join(result.runs[2]["rules"]))
        for r in result.runs[1:]:
            for hop in r["trace"]:
                if hop["direction"] == "forward":
                    self.assertEqual(
                        result.frames[hop["ingress_number"] - 1][1],
                        result.frames[hop["number"] - 1][1],
                    )


class PersistentWanTest(unittest.TestCase):
    def setUp(self):
        from .web import Session, server

        self.s = Session("wan", None, "ospf")
        self.addCleanup(server(self.s).server_close)

    def measure(self, **changes):
        job = self.s.start(
            {
                "lab": "firewall",
                "mode": "linux",
                "routing": "static",
                "reverse": False,
                **changes,
            }
        )
        self.s.worker.join(180)
        state = self.s.query({"action": "poll", **job})
        self.assertIn("result", state, str(state)[:600])
        report = state["result"]["report"]
        self.assertTrue(report["ok"], [(r["mode"], r["ok"]) for r in report["runs"]])
        self.assertEqual([r["replies"] for r in report["runs"]], [4, 4, 0, 4])
        return report["info"]

    def test_reverse_capture(self):
        from .replay import standalone
        from .services import crossings, evaluate

        html = standalone(False, live_wan=True)
        recording = json.loads(
            html.split('<script id="recording" type="application/json">', 1)[1].split(
                "</script>", 1
            )[0]
        )
        info = recording["report"]["info"]
        self.assertEqual(info["live"]["runs"], 2)
        self.assertEqual(info["source"], "PC2")
        self.assertEqual(info["firewall"]["links"][0][-1], "eth1")
        for cable in info["firewall"]["links"]:
            self.assertIn(cable, recording["links"])
        for row in recording["report"]["runs"][1:]:
            self.assertTrue(trace.valid(row["trace"], info, row["mode"] == "block"))
        raw = base64.b64decode(recording["pcap"])
        frames = []
        offset = 24
        while offset < len(raw):
            size = struct.unpack_from("<I", raw, offset + 8)[0]
            offset += 16
            frames.append((0, raw[offset : offset + size]))
            offset += size
        self.assertEqual(len(frames), recording["report"]["frames"])
        forwarded = {int(k): v for k, v in info["firewall"]["forwarded"].items()}
        svc = info["services"]
        self.assertEqual(svc["ingress"], "eth1")
        for stage in svc["stages"]:
            start, end = stage["frame_range"]
            observed = crossings(
                frames[:end], start, forwarded, svc["client"], svc["server"], "eth1"
            )
            for name, packets in observed.items():
                check = stage[name]
                self.assertIn('iifname "eth1"', check["rule"])
                audit = evaluate(
                    name, svc["server"], [check["output"]], check, packets, frames
                )
                self.assertTrue(audit["ok"])

    def test_unsupported(self):
        for changes in (
            {"lab": "wan", "routing": "rip"},
            {"lab": "firewall", "mode": "simulation"},
        ):
            with self.assertRaises(ValueError):
                self.measure(**changes, persist=True)
        self.assertIsNone(self.s.worker)

    @unittest.skipUnless(os.getenv("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_firewall_reversal(self):
        from pathlib import Path

        policy = json.loads(Path(__file__).with_name("example-policy.json").read_text())
        first = self.measure(persist=True, profile="dns")
        token = first["live"]["session"]
        self.assertEqual(set(first["live"]["boot_ids"]), {"R1", "R2", "FW1"})
        procs = [vm.proc for vm in self.s.live.guest.machines]
        with self.assertRaises(ValueError):
            self.s.query(
                {
                    "action": "live-ping",
                    "session": token,
                    "source": "PC1",
                    "target": "PC2",
                }
            )
        before = deepcopy(first)
        second = self.measure(reverse=True, policy=policy)
        self.assertEqual(first, before)
        self.assertEqual(second["live"]["boot_ids"], first["live"]["boot_ids"])
        self.assertEqual(second["live"]["runs"], 2)
        self.assertEqual(second["firewall"]["links"], first["firewall"]["links"][::-1])
        svc = second["services"]
        self.assertEqual(svc["client"], first["services"]["server"])
        self.assertEqual(svc["ingress"], "eth1")
        self.assertFalse(svc["stages"][1]["http"]["received"])
        self.assertTrue(svc["stages"][1]["dns"]["received"])
        read = self.s.query({"action": "live-routes", "session": token, "runs": 2})
        self.assertEqual(len(read["routes"]), 2)
        self.assertIn('iifname "eth1"', str(read["rules"]))
        self.s.query({"action": "live-stop", "session": token})
        self.assertTrue(all(p.poll() is not None for p in procs))

    @unittest.skipUnless(os.getenv("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_live_ospf(self):
        first = self.measure(lab="wan", routing="ospf", persist=True)
        second = self.measure(lab="wan", routing="ospf", reverse=True)
        self.assertEqual(second["live"]["boot_ids"], first["live"]["boot_ids"])
        self.assertEqual(second["live"]["runs"], 2)
        self.assertEqual(second["routers"], ["R2", "R1"])
        status = self.s.query(
            {"action": "live-routes", "session": first["live"]["session"]}
        )
        self.assertEqual(
            [r["neighbor"] for r in status["routes"].values()], ["Full", "Full"]
        )
        self.assertTrue(
            all(
                any("Full/" in line for line in status["readbacks"][r])
                for r in ("R1", "R2")
            )
        )
        self.assertTrue(second["ospf_packets"])
        self.assertEqual(len(second["outage"]["recovered_routes"]), 2)
