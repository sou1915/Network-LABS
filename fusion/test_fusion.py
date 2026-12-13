"""Offline acceptance by default. FUSION_NATIVE=1 also starts an actual QEMU router."""

import json
import os
import struct
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from ipaddress import IPv4Address
from pathlib import Path
from unittest.mock import patch

from netlabs.net.mac import Mac
from netlabs.net.packets import Arp, Frame, Icmp, Ipv4
from netlabs.project import load

from . import policy, trace, wire
from .runner import CAMPUS, SAMPLE, TRUNK, run


class FusionTest(unittest.TestCase):
    def setUp(self):
        self.data = load(str(SAMPLE)).to_dict()

    def test_offline_bidirectional_and_snapshot(self):
        before = deepcopy(self.data)
        for src, dst in [("PC1", "PC2"), ("PC2", "PC1")]:
            with patch("fusion.runner.Guest", side_effect=AssertionError):
                report = run(self.data, src, dst, hybrid=False)
            self.assertTrue(report.ok)
            self.assertEqual([r["delivered"] for r in report.runs], [4, 4, 0, 4])
            self.assertEqual([r["replies"] for r in report.runs], [4, 4, 0, 4])
            self.assertEqual(report.runs[2]["hits"], 4)
            self.assertEqual(report.frames, [])
            self.assertEqual(self.data, before)

    def test_broken_cable_is_not_a_policy_success(self):
        self.data["links"].pop()
        with patch("fusion.runner.Guest", side_effect=AssertionError):
            report = run(self.data)
        self.assertFalse(report.ok)
        self.assertEqual(len(report.runs), 1)

    def test_unsupported_lab_does_not_launch_linux(self):
        with patch("fusion.runner.Guest", side_effect=AssertionError):
            for path in SAMPLE.parent.glob("*.netlab"):
                if path not in (SAMPLE, TRUNK):
                    with self.subTest(path=path), self.assertRaises(ValueError):
                        run(load(str(path)).to_dict())

    def test_campus_control_and_wrong_cable(self):
        data = load(str(CAMPUS)).to_dict()
        for src, dst in [("PC1", "PC2"), ("PC2", "PC1"), ("PC1", "PC3")]:
            with self.subTest(source=src, target=dst):
                report = run(data, src, dst, hybrid=False)
                self.assertTrue(report.ok)
                blocked = report.runs[2]
                self.assertEqual(blocked["delivered"], 0)
                self.assertEqual(blocked["control"]["replies"], 4)
                self.assertNotEqual(blocked["control"]["info"]["target"], dst)
        data["links"] = [link for link in data["links"] if "PC3" not in link]
        report = run(data, hybrid=False)
        self.assertFalse(report.ok)
        self.assertEqual(report.runs[2]["hits"], 4)
        self.assertFalse(report.runs[2]["control"]["ok"])

    @unittest.skipUnless(os.environ.get("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_campus_native(self):
        report = run(load(str(CAMPUS)).to_dict(), campus=True)
        self.assertEqual(report.info["vms"], 5)
        self.assertEqual(report.info["vcpus"], 5)
        self.assertEqual(report.info["memory_mib"], 992)
        self.assertEqual(sum(report.info["vm_memory"].values()), 992)
        hosts = report.info["endpoints"]
        self.assertEqual(set(hosts), {"PC1", "PC2", "PC3"})
        self.assertEqual(len({h["boot_id"] for h in hosts.values()}), 3)
        for name, h in hosts.items():
            self.assertEqual(h["memory_mib"], 96)
            self.assertEqual(h["address"], f"192.168.{int(name[-1]) * 10}.10/24")
        for row in report.runs[1:]:
            self.assertEqual(row["delivered"], row["in_echos"][1] - row["in_echos"][0])
            self.assertEqual(row["trace"][0]["ttl"], 64)
            self.assertEqual(row["events"][0]["sender"], "PC1")
            self.assertIn("4 packets transmitted", " ".join(row["ping"]))
        self.assertEqual(report.runs[2]["control"]["in_echos"], [0, 4])
        switch = report.info["switch"]
        self.assertEqual(switch["name"], "SW1")
        self.assertEqual(
            {(r["ifname"], r["vlan"]) for r in switch["learned"]},
            {(f"eth{i}", vid) for i, vid in enumerate((10, 20, 30))}
            | {("eth3", vid) for vid in (10, 20, 30)},
        )
        self.assertTrue(report.ok)
        row = report.runs[2]
        self.assertEqual(row["hits"], 4)
        self.assertEqual(row["delivered"], 0)
        self.assertEqual(row["control"]["replies"], 4)
        self.assertEqual(row["frame_range"][1], row["control"]["frame_range"][0])
        self.assertEqual(
            [h["vlan"] for h in row["control"]["trace"]], [10, 30, 30, 10] * 4
        )

    def test_wrong_guest_policy_fails(self):
        decision, chain, rules = policy.compile_policy(
            "192.168.1.10", "192.168.2.10", "deny"
        )
        self.assertEqual(decision, "deny")
        self.assertIn("-d 192.168.2.10/32 -j DROP", rules)
        with self.assertRaises(RuntimeError):
            policy.verify(chain, ["-P FORWARD ACCEPT"])

    def test_ethernet_codec(self):
        a, b = Mac(1), Mac(2)
        src, dst = IPv4Address("192.168.1.1"), IPv4Address("192.168.1.2")
        for body in (
            Arp(1, a, src, b, dst),
            Ipv4(src, dst, 1, Icmp(8, 0, 3, 4, 33), 127, 500),
        ):
            frame = Frame(b, a, 0x806 if isinstance(body, Arp) else 0x800, body)
            raw = wire.encode(frame)
            self.assertEqual(wire.decode(raw), frame)
            self.assertIsNone(wire.decode(raw[:39]))
            for vlan in (1, 10, 4094):
                tagged = replace(frame, vlan=vlan)
                data = wire.encode(tagged)
                self.assertEqual(data[12:16], struct.pack("!HH", 0x8100, vlan))
                self.assertEqual(wire.decode(data), tagged)
                self.assertIsNone(wire.decode(data[:45]))
                for tci in (0, 4095):
                    self.assertIsNone(
                        wire.decode(data[:14] + struct.pack("!H", tci) + data[16:])
                    )
                self.assertIsNone(wire.decode(data[:12] + data[12:16] + data[12:]))
            for bad in (0, -1, 4095, 4096):
                with self.assertRaises(ValueError):
                    wire.encode(replace(frame, vlan=bad))
        self.assertIsNone(wire.decode(raw[:-1] + b"x"))

    def test_dot1q_both_directions(self):
        for src, dst, a, b in [("PC1", "PC2", 10, 20), ("PC2", "PC1", 20, 10)]:
            report = run(load(str(TRUNK)).to_dict(), src, dst, hybrid=False)
            self.assertTrue(report.ok)
            self.assertTrue(report.info["trunk"])
            self.assertEqual(
                [i["linux"] for i in report.info["ports"]], [f"eth0.{a}", f"eth0.{b}"]
            )
            self.assertEqual([r["delivered"] for r in report.runs], [4, 4, 0, 4])
            for row in report.runs:
                self.assertTrue(row["trace_ok"])
                tags = [h["vlan"] for h in row["trace"]]
                self.assertEqual(
                    tags, ([a] if row["mode"] == "block" else [a, b, b, a]) * 4
                )

    def test_trace_rejects_tag_ttl_and_extra_frames(self):
        report = run(load(str(TRUNK)).to_dict(), hybrid=False)
        path = report.runs[1]["trace"]
        for field, value in [
            ("vlan", 10),
            ("ttl", 128),
            ("direction", "in"),
            ("seq", 3),
            ("mac_src", "00:00:00:00:00:01"),
        ]:
            altered = deepcopy(path)
            altered[1][field] = value
            self.assertFalse(trace.valid(altered, report.info, False))
        self.assertFalse(
            trace.valid(report.runs[2]["trace"] + path[1:2], report.info, True)
        )

    def test_invalid_trunk_does_not_boot_or_pass_as_deny(self):
        for command in ("encapsulation dot1Q 20 native", "encapsulation dot1Q 42"):
            data = load(str(TRUNK)).to_dict()
            ios = data["devices"][0]["ios"]
            ios["running"] = [
                line.replace("encapsulation dot1Q 20", command)
                for line in ios["running"]
            ]
            with patch("fusion.runner.Guest", side_effect=AssertionError):
                if command.endswith("native"):
                    with self.assertRaises(ValueError):
                        run(data)
                else:
                    report = run(data)
                    self.assertFalse(report.ok)
                    self.assertEqual(len(report.runs), 1)

    @unittest.skipUnless(os.environ.get("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_linux_trunk(self):
        report = run(load(str(TRUNK)).to_dict(), "PC2", "PC1")
        self.assertTrue(report.ok)
        self.assertEqual(len({port["carrier"] for port in report.info["ports"]}), 1)
        self.assertEqual([r["replies"] for r in report.runs], [4, 4, 0, 4])
        for row in report.runs[1:]:
            self.assertTrue(row["trace_ok"])
            self.assertIn("-i eth0.20 ", " ".join(row["rules"]))
            for hop in row["trace"]:
                raw = report.frames[hop["number"] - 1][1]
                self.assertEqual(
                    struct.unpack_from("!HH", raw, 12), (0x8100, hop["vlan"])
                )
                self.assertEqual(raw[26], hop["ttl"])
            self.assertEqual(
                [h["vlan"] for h in row["trace"]],
                ([20] if row["mode"] == "block" else [20, 10, 10, 20]) * 4,
            )

    @unittest.skipUnless(os.environ.get("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_native(self):
        report = run(self.data, "PC2", "PC1")
        self.assertTrue(report.ok)
        self.assertEqual([r["replies"] for r in report.runs], [4, 4, 0, 4])
        self.assertTrue(report.info["kernel"])
        for row in report.runs[1:]:
            self.assertEqual(row["hits"], 4)
            self.assertEqual(row["reference"]["replies"], row["replies"])
            self.assertIn("-P FORWARD ACCEPT", row["rules"])
        with tempfile.TemporaryDirectory() as tmp:
            report.export(tmp)
            root = Path(tmp)
            self.assertEqual(
                json.loads((root / "report.json").read_text())["frames"],
                len(report.frames),
            )
            raw = (root / "router.pcap").read_bytes()
            self.assertEqual(struct.unpack_from("<I", raw)[0], 0xA1B2C3D4)
            pos = 24
            decoded = []
            while pos < len(raw):
                _, _, size, original = struct.unpack_from("<IIII", raw, pos)
                self.assertEqual(size, original)
                pos += 16
                decoded.append(wire.decode(raw[pos : pos + size]))
                pos += size
            self.assertEqual(pos, len(raw))
            start, end = report.runs[2]["frame_range"]
            requests = [
                f for f in decoded[start:end] if f and isinstance(f.payload, Ipv4)
            ]
            self.assertEqual(len(requests), 4)
            self.assertTrue(
                all(str(f.dst) == report.info["ports"][0]["mac"] for f in requests)
            )


if __name__ == "__main__":
    unittest.main()
