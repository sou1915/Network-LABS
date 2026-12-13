"""Open exactly the node selected on the graph, backed by one draft per lab."""

import unittest
from urllib.parse import parse_qs, urlsplit

from .web import SAMPLES, Session, server


class AccessTest(unittest.TestCase):
    def setUp(self):
        self.session = Session("wan", None, "ospf")
        self.http = server(self.session)
        self.addCleanup(self.http.server_close)

    def load(self, lab="wan", reverse=False):
        job = self.session.start(
            {"lab": lab, "mode": "simulation", "routing": "ospf", "reverse": reverse}
        )
        self.session.worker.join(5)
        result = self.session.query({"action": "poll", **job})
        self.assertIn("result", result)
        links = self.session.query({"action": "node-links", **job})
        for device in result["result"]["nodes"]:
            name = device["name"]
            url = urlsplit(links[name]["url"])
            self.assertEqual(url.hostname, "127.0.0.1")
            self.assertEqual(parse_qs(url.fragment)["node"], [name])
        return links

    def console(self, name, lab="wan"):
        base = {"action": "console", "lab": lab, "node": name}
        return {**base, "console": self.session.query(base)["console"]}

    def command(self, console, line):
        return self.session.query({**console, "line": line})

    def test_all_profiles_and_traffic(self):
        for lab in SAMPLES:
            with self.subTest(lab=lab):
                links = self.load(lab)
                desk = self.session.desks[lab]
                for name in links:
                    self.assertEqual(desk.submit("state", {"node": name})[0], 200)
                self.assertIn(
                    "192.168.",
                    self.command(self.console("PC1", lab), "ipconfig")["reply"],
                )
                if lab == "firewall":
                    self.assertIn(
                        "FW1",
                        self.command(self.console("FW1", lab), "get system status")[
                            "reply"
                        ],
                    )
                if lab == "campus":
                    sw = self.console("SW1", lab)
                    self.command(sw, "enable")
                    self.assertIn("Fa0/3", self.command(sw, "show vlan brief")["reply"])
                    self.assertIn(
                        "Réponse",
                        self.command(self.console("PC1", lab), "ping 192.168.30.10")[
                            "reply"
                        ],
                    )
        self.http.server_close()
        self.assertTrue(all(d.portal.closed for d in self.session.desks.values()))

    def test_cli_to_gui_and_isolation(self):
        links = self.load(reverse=True)
        r2 = self.console("R2")
        for line in [
            "enable",
            "configure terminal",
            "interface g0/0",
            "ip address 192.168.20.254 255.255.255.0",
            "end",
        ]:
            self.command(r2, line)
        desk = self.session.desks["wan"]
        self.assertIn(
            "192.168.20.254", desk.submit("state", {"node": "R2"})[1]["config_text"]
        )
        self.assertNotIn(
            "192.168.20.254", desk.submit("state", {"node": "R1"})[1]["config_text"]
        )
        self.assertNotEqual(self.load("firewall")["R2"]["url"], links["R2"]["url"])
        self.assertEqual(self.load(), links)
        self.assertIn(
            "192.168.20.254", self.command(r2, "show ip interface brief")["reply"]
        )

    def test_concurrent_edits(self):
        self.load()
        desk = self.session.desks["wan"]
        r1 = self.console("R1")
        self.command(r1, "enable")
        self.command(r1, "configure terminal")
        state = desk.submit("state", {"node": "R1"})[1]
        code, _ = desk.submit(
            "cli",
            {
                "node": "R1",
                "revision": state["revision"],
                "text": "interface g0/0\n ip address 192.168.10.254 255.255.255.0\nend",
            },
        )
        self.assertEqual(code, 200)
        self.assertIn("ignorée", self.command(r1, "interface g0/0")["reply"])
        self.command(r1, "enable")
        self.assertIn(
            "192.168.10.254", self.command(r1, "show ip interface brief")["reply"]
        )

    def test_wrong_node_and_closed_sessions(self):
        self.load()
        session = self.console("R1")
        for changes in [
            {"node": "SW1"},
            {"lab": "lan"},
            {"line": "a\nb"},
            {"line": "a" * 513},
        ]:
            with self.assertRaises(ValueError):
                self.session.query({**session, **changes})
        self.assertTrue(self.session.query({**session, "close": True})["closed"])
        with self.assertRaises(ValueError):
            self.command(session, "enable")
        for command in ["observe", "open_cli", "tftp"]:
            self.assertEqual(
                self.session.desks["wan"].submit(command, {"node": "PC1"})[0], 403
            )
