"""From a topology draft to the measured data plane."""

import os
import unittest

from .web import Session, server


class AddressingTest(unittest.TestCase):
    def setUp(self):
        self.session = Session("wan", None, "bgp")
        self.addCleanup(server(self.session).server_close)
        self.open("wan")

    def measure(self, mode="simulation", reverse=False, **params):
        job = self.session.start(
            dict(
                lab=self.lab,
                mode=mode,
                routing="bgp" if self.lab == "wan" else "ospf",
                reverse=reverse,
                **params,
            )
        )
        self.session.worker.join(180)
        state = self.session.query({"action": "poll", **job})
        self.assertIn("result", state, state.get("error"))
        self.session.query({"action": "node-links", **job})
        return state["result"]["report"]

    def open(self, lab):
        self.lab = lab
        self.measure()
        self.desk = self.session.desks[lab]

    def preview(self):
        return self.session.query({"action": "ipv4-preview", "lab": self.lab})

    def edit(self, action, node, **data):
        revision = self.desk.submit("state", {"node": node})[1]["revision"]
        status, reply = self.desk.submit(
            action, dict(node=node, revision=revision, **data)
        )
        self.assertEqual(status, 200, str(reply)[:250])

    def router(self, ip, port=0):
        self.edit(
            "cli",
            "R1" if self.lab == "lan" else "R2",
            text=f"interface g0/{port}\n ip address {ip} 255.255.255.0\nend",
        )

    def pc(self, ip, gateway):
        self.edit(
            "host_ip",
            "PC2",
            port="eth0",
            mode="static",
            address=ip + "/24",
            gateway=gateway,
        )

    def test_review_and_replay(self):
        self.router("192.168.20.254")
        before = self.desk.manifest()
        plan = self.preview()
        self.assertTrue(plan["changed"])
        self.assertEqual(plan["links"][1]["previous_gateway"], "192.168.20.1")
        self.assertEqual(before, self.desk.spec)
        self.assertNotIn("ipv4", self.measure()["info"])
        self.router("192.168.20.253")
        with self.assertRaisesRegex(ValueError, "brouillon a changé"):
            self.measure(draft_revision=plan["revision"])
        self.assertIsNone(self.desk.plan)
        self.measure(draft_revision=self.preview()["revision"])
        self.assertFalse(self.preview()["changed"])
        self.assertEqual(
            next(n for n in self.desk.spec["nodes"] if n["name"] == "PC2")["gateway"],
            "192.168.20.253",
        )
        self.assertNotIn("ipv4", self.measure("archive")["info"])
        self.assertEqual(
            self.measure(reverse=True)["info"]["ipv4"][1]["gateway"], "192.168.20.253"
        )

    def test_conflicts(self):
        self.router("192.168.20.10")
        with self.assertRaisesRegex(ValueError, "même adresse"):
            self.preview()
        self.router("192.168.10.254")
        with self.assertRaisesRegex(ValueError, "même réseau"):
            self.preview()
        self.pc("192.168.10.11", "192.168.10.254")
        with self.assertRaisesRegex(ValueError, "chevauchement"):
            self.preview()
        self.open("firewall")
        self.router("192.168.20.100")
        with self.assertRaisesRegex(ValueError, "réservée"):
            self.preview()

    def test_preserve_manual_gateway_and_transit(self):
        self.pc("192.168.20.10", "192.168.20.9")
        self.router("192.168.20.254")
        with self.assertRaisesRegex(ValueError, "passerelle"):
            self.preview()
        self.router("10.0.0.2", 1)
        with self.assertRaisesRegex(ValueError, "transit"):
            self.preview()

    def test_lan_second_interface(self):
        self.open("lan")
        self.router("192.168.2.254", 1)
        report = self.measure(draft_revision=self.preview()["revision"])
        self.assertTrue(report["ok"])
        self.assertIn(
            "192.168.2.254/24", [p["address"] for p in report["info"]["ports"]]
        )

    def renumber(self):
        self.router("192.168.77.254")
        self.pc("192.168.77.10", "192.168.77.254")
        plan = self.preview()
        self.assertEqual(plan["links"][1]["previous_gateway"], "192.168.20.1")
        report = self.measure(draft_revision=plan["revision"], reverse=True)
        self.assertTrue(report["ok"])
        self.assertEqual(report["info"]["src"], "192.168.77.10")
        r1 = next(n for n in self.desk.spec["nodes"] if n["name"] == "R1")
        self.assertEqual(r1["guest_network"]["routes"][0]["network"], "192.168.77.0/24")

    def test_renumber(self):
        self.renumber()

    @unittest.skipUnless(os.environ.get("FUSION_NATIVE") == "1", "QEMU disabled")
    def test_linux_bgp(self):
        self.renumber()
        report = self.measure("linux", reverse=True)
        self.assertTrue(report["ok"])
        self.assertEqual([r["replies"] for r in report["runs"]], [4, 4, 0, 4])
        info = report["info"]
        self.assertIn("192.168.77.254/24", " ".join(info["linux_addresses"]["R2"]))
        self.assertIn(
            "192.168.77.0/24", [p.get("prefix") for p in info["routing_packets"]]
        )
