"""V1 drafts share a revision across Studio and the product pages."""

import unittest
from http.client import HTTPConnection
from urllib.parse import urlsplit

from .web import Session, server


class EquipmentTest(unittest.TestCase):
    def setUp(self):
        self.session = Session("wan", None, "ospf")
        self.http = server(self.session)
        self.addCleanup(self.http.server_close)

    def query(self, **kwargs):
        return self.session.query({"action": "equipment", **kwargs})

    def test_catalog_and_local_scope(self):
        catalog = self.query()
        self.assertIn("fortigate", catalog)
        names = set()
        for key in catalog:
            data = self.query(model=key)
            self.assertNotIn(data["name"], names)
            names.add(data["name"])
            self.assertEqual(urlsplit(data["url"]).hostname, "127.0.0.1")
        portal = self.session.equipment.portal
        conn = HTTPConnection(portal.host, timeout=3)
        self.addCleanup(conn.close)
        conn.request("GET", "/api/state?node=FW1")
        self.assertEqual(conn.getresponse().status, 401)
        for action in ["observe", "host_command", "open_cli", "browse", "services"]:
            self.assertEqual(self.session.equipment.submit(action, {})[0], 403)
        self.http.server_close()
        self.assertTrue(portal.closed)

    def test_revision_and_identity_transfer(self):
        key = "cisco-isr4331"
        old = self.query(model=key)
        self.assertIsNone(old["ospf"])
        command = (
            "router ospf 1\n router-id 3.3.3.3\n network 10.0.0.0 0.0.0.3 area 0\nend"
        )
        updated = self.query(model=key, revision=old["revision"], text=command)
        self.assertEqual(updated["ospf"], {"area": 0, "router_id": "3.3.3.3"})
        with self.assertRaisesRegex(ValueError, "changé"):
            self.query(model=key, revision=old["revision"], text=command)
        port = self.session.equipment
        status, state = port.submit("state", {"node": old["name"]})
        self.assertEqual(status, 200)
        self.assertEqual(state["config_text"], updated["config"])
        self.assertNotIn("3.3.3.3", self.query(model="juniper-mx204")["config"])
        with self.assertRaises(ValueError):
            self.query(model=key, revision=updated["revision"], text="unknown command")
        self.assertEqual(self.query(model=key), updated)
        self.assertEqual(self.session.serial, 0)
