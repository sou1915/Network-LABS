"""Replay actual FRR captures, independently of the guest console."""

import base64
import struct
import unittest

from netlabs.project import load

from .advertisements import packet_types, routing_packets
from .runner import WAN, run, topology
from .wan import EXTRA, learned
from .web import Session, measure


class ProtocolTest(unittest.TestCase):
    def test_recordings_require_two_advertisers_and_kernel_routes(self):
        ports = topology(load(str(WAN)).to_dict())[3]
        for protocol in EXTRA:
            with self.subTest(protocol=protocol):
                result = measure(WAN, "archive", protocol, False, None, None)
                buf = base64.b64decode(result["pcap"])[24:]
                frames = []
                while buf:
                    size = struct.unpack_from("<I", buf, 8)[0]
                    frames.append((0, buf[16 : 16 + size]))
                    buf = buf[16 + size :]
                report = result["report"]
                info = report["info"]
                self.assertTrue(report["ok"])
                self.assertEqual([r["replies"] for r in report["runs"]], [4, 4, 0, 4])
                self.assertEqual(info["routing"], protocol)
                self.assertEqual(set(info["routes"]), {"R1", "R2"})
                for route in info["routes"].values():
                    self.assertIn(
                        f"via {route['via']} dev eth1 proto {protocol} ", route["route"]
                    )
                self.assertEqual(
                    routing_packets(frames, protocol, ports), info["routing_packets"]
                )
                mac = bytes.fromhex(str(ports[2].port.mac).replace(":", ""))
                with self.assertRaises(RuntimeError):
                    routing_packets(
                        [f for f in frames if f[1][6:12] != mac], protocol, ports
                    )
                # Retain both MACs and the control message types but corrupt one advertised /24.
                corrupted = [
                    (t, raw.replace(bytes([192, 168, 10]), bytes([192, 168, 30])))
                    for t, raw in frames
                ]
                with self.assertRaises(RuntimeError):
                    routing_packets(corrupted, protocol, ports)
                for size in range(25):
                    self.assertEqual(list(packet_types(b"\x00" * size, protocol)), [])

    def test_bgp_must_have_received_a_prefix(self):
        route = "192.168.20.0/24 nhid 6 via 10.0.0.2 dev eth1 proto bgp metric 20"
        for state in ("Active", "(Policy)", "0", "1"):
            peer = f"10.0.0.2 4 65002 8 8 2 0 0 00:00:07 {state} 1 N/A"
            learned_route = learned([route, peer], "192.168.20.0/24", "10.0.0.2", "bgp")
            self.assertEqual(bool(learned_route), state == "1")

    def test_new_modes_restricted_to_wan(self):
        session = Session("wan", None, "ospf")
        for protocol in EXTRA:
            for lab in ("campus", "firewall", "lan", "trunk"):
                with self.assertRaises(ValueError):
                    session.start(
                        {
                            "mode": "linux",
                            "routing": protocol,
                            "lab": lab,
                            "reverse": False,
                        }
                    )
            with self.assertRaises(ValueError):
                run(load(str(WAN)).to_dict(), routing=protocol, firewall=True)
