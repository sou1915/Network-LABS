"""Check Studio's lab selection, read-only recording and job lifecycle."""

import base64
import json
import struct
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from .web import SAMPLES, STATIC, WAN, Session, measure, server


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.session = Session("wan", None, "ospf")
        self.params = {
            "lab": "wan",
            "mode": "simulation",
            "reverse": False,
            "routing": "ospf",
            "action": "start",
        }

    def test_samples_offline(self):
        for name, path in SAMPLES.items():
            with self.subTest(name=name):
                result = measure(
                    path,
                    "simulation",
                    "ospf",
                    True,
                    lambda _: None,
                    threading.Event(),
                    firewall=name == "firewall",
                )
                self.assertEqual(result["report"]["info"]["source"], "PC2")
                self.assertEqual(result["pcap"], "")
                self.assertTrue(result["report"]["ok"])
                self.assertEqual(len(result["nodes"]), len(result["links"]) + 1)
                if name == "campus":
                    self.assertTrue(result["report"]["runs"][2]["control"]["ok"])

    def test_recording_matches_report(self):
        with patch("fusion.web.run", side_effect=AssertionError):
            data = measure(WAN, "archive", "ospf", False, None, None)
        self.assertTrue(data["archived"])
        capture = base64.b64decode(data["pcap"])
        pos = 24
        frames = []
        while pos < len(capture):
            length = struct.unpack_from("<I", capture, pos + 8)[0]
            frames.append(capture[pos + 16 : pos + 16 + length])
            pos += 16 + length
        report = data["report"]
        self.assertEqual(len(frames), report["frames"])
        for message in report["info"]["ospf_packets"]:
            self.assertEqual(frames[message["number"] - 1][23], 89)
        for r in report["runs"][1:]:
            for hop in r["trace"]:
                self.assertEqual(frames[hop["number"] - 1][22], hop["ttl"])
        with self.assertRaises(ValueError):
            measure(WAN, "archive", "static", False, None, None)

    def test_cancel_and_reject_concurrent_job(self):
        def wait(*args, **kwargs):
            self.assertTrue(args[-1].wait(3))
            raise RuntimeError("Interrompu")

        with patch("fusion.web.measure", side_effect=wait):
            job = self.session.query(self.params)
            with self.assertRaises(ValueError):
                self.session.query(self.params)
            self.session.query({**job, "action": "stop"})
            self.session.worker.join(4)
            self.assertEqual(
                self.session.query({**job, "action": "poll"})["error"], "Interrompu"
            )

    def test_parameter_validation(self):
        for change in (
            {"lab": "../wan.netlab"},
            {"mode": "other"},
            {"routing": None},
            {"reverse": "false"},
        ):
            with self.assertRaises(ValueError):
                self.session.query({**self.params, **change})
        self.assertIsNone(self.session.worker)

    def test_local_requests(self):
        with server(self.session) as http:
            thread = threading.Thread(target=http.serve_forever)
            thread.start()
            try:

                def fetch(method, url, headers=None):
                    conn = HTTPConnection(http.host, timeout=3)
                    try:
                        conn.request(
                            method,
                            url,
                            json.dumps({"action": "config"})
                            if method == "POST"
                            else None,
                            headers or {},
                        )
                        res = conn.getresponse()
                        return res.status, res.read()
                    finally:
                        conn.close()

                for path in STATIC:
                    status, body = fetch("GET", path)
                    self.assertEqual(status, 200)
                    self.assertTrue(body)
                    if path == "/":
                        self.assertIn(http.token.encode(), body)
                self.assertEqual(fetch("GET", "/../README.md")[0], 404)
                headers = {"Origin": "http://" + http.host, "X-Studio": http.token}
                for invalid in (
                    {"Origin": "null"},
                    {"X-Studio": ""},
                    {"Host": "other"},
                ):
                    self.assertEqual(
                        fetch("POST", "/api", {**headers, **invalid})[0], 403
                    )
                code, raw = fetch("POST", "/api", headers)
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(raw), self.session.config)
            finally:
                http.shutdown()
                thread.join()
