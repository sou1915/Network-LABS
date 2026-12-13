"""Validate nftables counters and application responses against the actual capture."""

import json
import struct
import unittest
from pathlib import Path

from .runner import Report
from .services import crossings, evaluate, policy
from .web import Session


class ServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(__file__).resolve().parents[1] / "evidence/firewall"
        report = json.loads((folder / "report.json").read_text())
        cls.info = report["info"]
        cls.lab = cls.info["services"]
        cls.forwarded = {
            int(k): v for k, v in cls.info["firewall"]["forwarded"].items()
        }
        cls.frames = []
        with (folder / "router.pcap").open("rb") as capture:
            capture.read(24)
            while header := capture.read(16):
                size = struct.unpack_from("<I", header, 8)[0]
                cls.frames.append((0, capture.read(size)))

    def test_five_stages_reconciled_with_capture(self):
        expected = {
            "open": (True, True),
            "http": (False, True),
            "dns": (True, False),
            "both": (False, False),
            "restore": (True, True),
        }
        self.assertEqual([s["profile"] for s in self.lab["stages"]], list(expected))
        for row in self.lab["stages"]:
            start, end = row["frame_range"]
            found = crossings(
                self.frames[:end],
                start,
                self.forwarded,
                self.lab["client"],
                self.lab["server"],
            )
            self.assertEqual(set(row["routes"]), set(self.info["routers"]))
            self.assertEqual(
                (row["http"]["received"], row["dns"]["received"]),
                expected[row["profile"]],
            )
            for name, seen in found.items():
                check = row[name]
                self.assertTrue(check["ok"])
                for key in seen:
                    self.assertEqual(check[key], seen[key])
                audit = evaluate(
                    name,
                    self.lab["server"],
                    [check["output"]],
                    check,
                    seen,
                    self.frames,
                )
                self.assertTrue(audit["ok"])

    def test_timeout_does_not_prove_block(self):
        counter = {"packets": 1, "bytes": 57, "verdict": "drop"}
        observed = {"incoming": [1], "outgoing": [], "responses": []}
        lines = ["HTTP 28"]
        for bad in (
            {"incoming": []},
            {"incoming": [1, 2]},
            {"outgoing": [2]},
            {"responses": [3]},
        ):
            self.assertFalse(
                evaluate("http", "", lines, counter, {**observed, **bad}, [])["ok"]
            )
        self.assertFalse(evaluate("http", "", ["HTTP 7"], counter, observed, [])["ok"])

    def test_modified_frame_or_unexpected_answer(self):
        http = self.lab["stages"][0]["http"]
        for body in ("HTTP 0 WRONG", http["output"]):
            frames = list(self.frames)
            if body == http["output"]:
                frames[http["outgoing"][0] - 1] = (0, b"wrong")
            self.assertFalse(evaluate("http", "", [body], http, http, frames)["ok"])

    def test_reject_altered_rules(self):
        row = self.lab["stages"][1]
        lines = [
            "table bridge fusion {",
            "chain services {",
            "type filter hook forward priority -100; policy accept;",
            row["http"]["rule"],
            row["dns"]["rule"],
            "}",
            "}",
        ]
        args = (self.lab["client"], self.lab["server"], "http")
        self.assertEqual(
            policy(lines, *args)["http"]["packets"], row["http"]["packets"]
        )
        for wrong in ("eth0", "8080", "drop", args[0]):
            changed = lines.copy()
            changed[3] = changed[3].replace(wrong, "unexpected")
            with self.assertRaises(RuntimeError):
                policy(changed, *args)

    def test_profile_is_limited_to_linux_firewall(self):
        session = Session("firewall", None, "ospf")
        request = {
            "mode": "linux",
            "lab": "firewall",
            "profile": "dns",
            "reverse": False,
            "routing": "ospf",
        }
        for changes in (
            {"lab": "wan"},
            {"mode": "archive"},
            {"profile": "custom"},
            {"mode": "simulation"},
        ):
            with self.assertRaises(ValueError):
                session.start({**request, **changes})
        self.assertIsNone(session.worker)

    def test_failed_services_fail_overall_report(self):
        self.assertFalse(Report({"services": {"ok": False}}, [{"ok": True}]).ok)
