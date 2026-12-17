"""The sample labs of labs/: up to date with tools/make_samples.py, and working."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

from helpers import FakeInternet

from netlabs.project import load
from netlabs.world.probes import World

ROOT = Path(__file__).resolve().parent.parent


def _generator():
    spec = importlib.util.spec_from_file_location('make_samples', ROOT / 'tools/make_samples.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ping(project, pc: str, address: str) -> str:
    session = project.systems[pc].session()
    reply = session.execute(f'ping {address}')
    project.lab.run_while(lambda: not reply.job.done)
    return reply.job.take()


class SampleTest(unittest.TestCase):
    def test_files_match_the_generator(self):
        samples = _generator().SAMPLES
        self.assertEqual(sorted(samples), sorted(path.name for path in ROOT.glob('labs/*.netlab')))
        for name, build in samples.items():
            with self.subTest(name):
                saved = json.loads((ROOT / 'labs' / name).read_text(encoding='utf-8'))
                self.assertEqual(saved, build().to_dict(), 'run tools/make_samples.py')

    def test_every_sample_opens_without_refused_lines(self):
        for path in ROOT.glob('labs/*.netlab'):
            with self.subTest(path.name):
                project = load(str(path))
                self.assertEqual(project.refused, [])
                self.assertTrue(project.notes)

    def test_what_each_sample_shows(self):
        lab = load(str(ROOT / 'labs/01-deux-pc.netlab'))
        self.assertIn('reçus = 4, perdus = 0', ping(lab, 'PC1', '192.168.1.11'))
        lab = load(str(ROOT / 'labs/02-deux-reseaux.netlab'))
        self.assertIn('reçus = 3, perdus = 1', ping(lab, 'PC1', '192.168.2.10'))
        lab = load(str(ROOT / 'labs/03-vlans-et-routeur.netlab'))
        self.assertIn('Réponse de 192.168.20.10 : octets=32', ping(lab, 'PC1', '192.168.20.10'))
        lab = load(str(ROOT / 'labs/04-exercice-routeur.netlab'))
        self.assertIn('Impossible de joindre l’hôte de destination.',
                      ping(lab, 'PC1', '192.168.2.10'))
        lab = load(str(ROOT / 'labs/05-dhcp.netlab'))
        lab.lab.run(10)
        addresses = [str(lab.devices[name].address) for name in ('PC1', 'PC2')]
        self.assertEqual(addresses, ['192.168.1.10/24', '192.168.1.11/24'])
        self.assertIn('reçus = 4, perdus = 0', ping(lab, 'PC1', '192.168.1.11'))
        lab = load(str(ROOT / 'labs/06-internet.netlab'))
        lab.devices['Internet'].world = World(FakeInternet(), threads=False)
        self.assertIn('reçus = 3, perdus = 1', ping(lab, 'PC1', '8.8.8.8'))
        lab = load(str(ROOT / 'labs/07-vxlan.netlab'))
        self.assertIn('reçus = 4, perdus = 0', ping(lab, 'PC1', '192.168.10.12'))
        lab = load(str(ROOT / 'labs/08-acl.netlab'))
        self.assertIn('Network LABS : 192.168.1.1 refuse ce paquet',
                      ping(lab, 'PC3', '192.168.2.10'))
        self.assertIn('reçus = 3, perdus = 1', ping(lab, 'PC1', '192.168.2.10'))
        lab = load(str(ROOT / 'labs/09-ospf.netlab'))
        self.assertIn('Impossible de joindre le réseau de destination',
                      ping(lab, 'PC1', '192.168.3.10'))  # before OSPF has the routes
        lab.lab.run(70)
        self.assertIn('Réponse de 192.168.3.10 : octets=32', ping(lab, 'PC1', '192.168.3.10'))
        lab = load(str(ROOT / 'labs/10-fortigate.netlab'))
        self.assertIn('reçus = 3, perdus = 1', ping(lab, 'PC1', '10.2.2.10'))  # R1 ARPs
        self.assertEqual(len(lab.devices['FGT1'].firewall.live()), 1)


if __name__ == '__main__':
    unittest.main()
