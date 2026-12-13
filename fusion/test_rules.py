"""Ordered service rules, including verification against the archived Linux run."""

import base64
import json
import struct
import unittest
from pathlib import Path

from .services import crossings, plan, read_chain, validate_policy
from .web import WAN, Session, measure


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(
            Path(__file__).with_name("example-policy.json").read_text()
        )
        self.params = {
            "lab": "firewall",
            "mode": "linux",
            "routing": "ospf",
            "reverse": False,
            "policy": self.doc,
        }

    def test_invalid_before_launch(self):
        session = Session("firewall", None, "ospf")
        for change in (
            {"lab": "wan"},
            {"mode": "archive"},
            {"mode": "simulation"},
            {"profile": "dns"},
            {"policy": None},
        ):
            with self.assertRaises(ValueError):
                session.start({**self.params, **change})
        self.assertIsNone(session.worker)

    def test_invalid_policy(self):
        rule = self.doc["rules"][0]
        for bad in (
            None,
            [],
            {},
            {**self.doc, "default": "allow"},
            {**self.doc, "other": None},
            {**self.doc, "rules": [rule] * 13},
            *(
                {**self.doc, "rules": [{**rule, **edit}]}
                for edit in (
                    {"enabled": 1},
                    {"action": "reject"},
                    {"service": "other"},
                    {"port": 53},
                )
            ),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_policy(bad)
        self.assertEqual(len(plan("custom", {**self.doc, "rules": [rule] * 12})), 14)

    def test_priority_disable_and_fallback(self):
        self.doc["rules"][1]["enabled"] = False
        self.assertEqual(
            plan("custom", self.doc),
            [
                ("dns", "accept", 1),
                ("http", "accept", 3),
                ("http", "drop", 0),
                ("dns", "drop", 0),
            ],
        )
        self.doc["rules"] = []
        self.assertEqual(
            plan("custom", self.doc), [("http", "drop", 0), ("dns", "drop", 0)]
        )
        self.doc["default"] = "accept"
        self.assertEqual(plan("custom", self.doc), plan("open"))

    def test_example_capture(self):
        result = measure(WAN, "example", "ospf", False, None, None, firewall=True)
        self.assertTrue(result["archived"])
        report = result["report"]
        self.assertTrue(report["ok"])
        info = report["info"]
        svc = info["services"]
        self.assertEqual(svc["policy"], self.doc)
        self.assertEqual(
            [s["profile"] for s in svc["stages"]], ["open", "custom", "restore"]
        )
        stage = svc["stages"][1]
        lines = [
            "table bridge fusion {",
            "chain services {",
            "type filter hook forward priority -100; policy accept;",
            *(entry["rule"] for entry in stage["chain"]),
            "}",
            "}",
        ]
        args = (svc["client"], svc["server"], plan("custom", self.doc))
        effective, chain = read_chain(lines, *args)
        self.assertEqual(chain, stage["chain"])
        self.assertEqual(
            [r["masked"] for r in chain], [False, False, True, True, True, True]
        )
        self.assertEqual(effective["dns"]["index"], 1)
        self.assertEqual(effective["http"]["index"], 2)
        raw = base64.b64decode(result["pcap"])
        frames = []
        offset = 24
        while offset < len(raw):
            size = struct.unpack_from("<I", raw, offset + 8)[0]
            offset += 16
            frames.append((0, raw[offset : offset + size]))
            offset += size
        self.assertEqual(len(frames), report["frames"])
        forwarded = {int(k): v for k, v in info["firewall"]["forwarded"].items()}
        start, end = stage["frame_range"]
        found = crossings(frames[:end], start, forwarded, *args[:2])
        for name in ("http", "dns"):
            self.assertEqual(len(found[name]["incoming"]), effective[name]["packets"])
            self.assertTrue(found[name]["incoming"])
            self.assertEqual(bool(found[name]["responses"]), name == "dns")
            self.assertEqual(bool(found[name]["outgoing"]), name == "dns")
        changed = lines.copy()
        changed[6] = changed[6].replace("packets 0", "packets 1")
        with self.assertRaisesRegex(RuntimeError, "masquée"):
            read_chain(changed, *args)
        self.doc["rules"].reverse()
        with self.assertRaises(RuntimeError):
            read_chain(lines, *args[:2], plan("custom", self.doc))
