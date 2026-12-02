"""Concurrent browser drafts and legacy CLI requests share a single lab policy."""
from http.server import ThreadingHTTPServer
import json
from queue import Queue
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from experiments.node_features.__main__ import serve
from experiments.node_features.lab import DEFAULT


class StudioPolicyTest(unittest.TestCase):
    def test_stale_draft_and_save_preserve_a_cli_edit(self):
        lab = Mock()
        lab.policy = dict(DEFAULT)
        lab.state.side_effect = lambda: {'policy': lab.policy}

        def apply(policy):
            lab.policy = policy
            return lab.state()
        lab.change.side_effect = apply
        servers = Queue()

        def start(address, handler):
            server = ThreadingHTTPServer(address, handler)
            servers.put(server)
            return server

        def post(path, changes, expected=None):
            headers = {'Content-Type': 'application/json'}
            if expected is not None:
                headers['X-Lab-Expected'] = json.dumps(expected)
            req = Request(base + path, data=json.dumps(changes).encode(), headers=headers)
            try:
                with urlopen(req, timeout=5) as reply:
                    return reply.status, json.load(reply)
            except HTTPError as error:
                with error:
                    return error.code, json.load(error)

        with patch('experiments.node_features.__main__.ThreadingHTTPServer', side_effect=start):
            worker = Thread(target=serve, args=(lab, 0), daemon=True)
            worker.start()
            server = servers.get(timeout=5)
            base = f'http://127.0.0.1:{server.server_port}'
            try:
                self.assertEqual(post('/apply', {'dns': 'allow'})[0], 200)
                # An unrelated draft can still apply, and the merged policy keeps the DNS edit.
                code, current = post('/apply', {'acl': 'allow'}, {'acl': DEFAULT['acl']})
                self.assertEqual(code, 200)
                self.assertEqual(current['policy'], {**DEFAULT, 'dns': 'allow', 'acl': 'allow'})
                for path, changes in [('/apply', {'dns': 'block'}), ('/save', {})]:
                    code, result = post(path, changes, {'dns': DEFAULT['dns']})
                    self.assertEqual(code, 409)
                    self.assertEqual(result['state'], current)
                self.assertEqual(lab.change.call_count, 2)
                lab.save.assert_not_called()
            finally:
                server.shutdown()
                worker.join(timeout=5)
