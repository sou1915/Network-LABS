import json
"""Graphical edits use native validation and never mutate their input."""
import copy
import unittest
from network_labs.appliances.spec import example
from network_labs.appliances import topology_edit as edit


class TopologyEditTests(unittest.TestCase):
    def setUp(self):self.spec=example('/tmp/rootfs')

    def test_insert_switch_and_host_then_rewire_and_remove(self):
        original=copy.deepcopy(self.spec)
        draft=edit.disconnect(self.spec,('SW1','eth1'),('PC2','eth0'))
        draft=edit.add_node(draft,name='SW2',role='switch',rootfs='/tmp/rootfs',ports=4)
        draft=edit.add_node(draft,name='PC3',role='host',rootfs='/tmp/rootfs',address='192.0.2.30/24')
        for a,b in [(('SW1','eth1'),('SW2','eth0')),(('SW2','eth1'),('PC2','eth0')),(('SW2','eth2'),('PC3','eth0'))]:draft=edit.connect(draft,a,b)
        self.assertEqual(len(draft['nodes']),5);self.assertEqual(len(draft['links']),4)
        self.assertEqual(edit.free_ports(draft,'SW2'),['eth3'])
        draft=edit.remove_node(draft,'PC3')
        self.assertEqual(edit.free_ports(draft,'SW2'),['eth2','eth3'])
        self.assertEqual(self.spec,original)

    def test_invalid_edits_leave_input_unchanged(self):
        original=copy.deepcopy(self.spec)
        for operation in [
            lambda:edit.connect(self.spec,('PC1','eth0'),('PC2','eth0')),
            lambda:edit.connect(self.spec,('SW1','eth9'),('PC2','eth0')),
            lambda:edit.disconnect(self.spec,('PC1','eth0'),('PC2','eth0')),
            lambda:edit.add_node(self.spec,name='PC1',role='host',rootfs='/tmp/rootfs'),
            lambda:edit.add_node(self.spec,name='PC3',role='switch',rootfs='/tmp/rootfs',address='192.0.2.30/24'),
            lambda:edit.add_node(self.spec,name='PC3',role='host',rootfs='/tmp/rootfs',address='invalid'),
            lambda:edit.add_node(self.spec,name='FW1',role='firewall',rootfs='/tmp/rootfs'),
            lambda:edit.add_node(self.spec,name='PC3',role='host',rootfs='/tmp/rootfs',ports=0),
        ]:
            with self.subTest(operation=operation),self.assertRaises(ValueError):operation()
            self.assertEqual(self.spec,original)
        single=edit.remove_node(edit.remove_node(self.spec,'PC1'),'PC2')
        self.assertEqual(edit.remove_node(single,'SW1')['nodes'],[])  # an empty project is a blank canvas

    def test_a_container_address_is_read_as_typed_and_a_mistake_said_in_french(self):
        for typed in ('192.0.2.30 255.255.255.0', '192.0.2.30/24', ' 192.0.2.30 / 255.255.255.0 '):
            with self.subTest(typed=typed):
                draft = edit.add_node(self.spec, name='PC3', role='host', rootfs='/tmp/rootfs', address=typed)
                self.assertEqual(draft['nodes'][-1]['interfaces'], {'eth0': '192.0.2.30/24'})
        with self.assertRaisesRegex(ValueError, '^192.0.2.30 : il manque le masque'):
            edit.add_node(self.spec, name='PC3', role='host', rootfs='/tmp/rootfs', address='192.0.2.30')
        with self.assertRaisesRegex(ValueError, '^SW2 : les ports d’un switch n’ont pas d’adresse IP ; laisser le champ vide'):
            edit.add_node(self.spec, name='SW2', role='switch', rootfs='/tmp/rootfs', address='192.0.2.40/24')

    def test_extend_full_switch_without_mutating_original_or_renaming_ports(self):
        self.assertEqual(edit.next_port(self.spec,'SW1'),'eth2')
        draft=edit.add_port(self.spec,'SW1','eth2')
        self.assertEqual(edit.free_ports(draft,'SW1'),['eth2'])
        self.assertEqual(draft['nodes'][1]['switchports']['eth2'],{'mode':'access','vlan':1})
        self.assertNotIn('eth2',self.spec['nodes'][1]['interfaces'])
        with self.assertRaises(ValueError):edit.add_port(self.spec,'SW1','eth0')

    def test_a_micro_vm_with_every_port_cabled_says_so(self):
        from network_labs.appliances.microvm import router_chain_example
        with self.assertRaisesRegex(ValueError, 'R1 n’a plus de port libre \\(ses 2 ports sont câblés\\)'):
            edit.next_port(router_chain_example('/k', '/d'), 'R1')
        spec = router_chain_example('/k', '/d')
        for name in ('PC1', 'PC2'):  # a one-port PC: « son seul port », not « ses 1 ports »
            spec = edit.add_microvm_node(spec, name=name, role='host', kernel='/k', disk='/d', ports=1)
        spec = edit.connect(spec, ('PC1', 'eth0'), ('PC2', 'eth0'))
        with self.assertRaisesRegex(ValueError, 'PC1 n’a plus de port libre \\(son seul port est câblé\\)'):
            edit.next_port(spec, 'PC1')

    def test_the_thirteenth_micro_vm_says_how_much_memory_and_what_to_do(self):
        from network_labs.appliances.ui_quick import blank_project
        spec = blank_project('memoire')
        for number in range(1, 13):  # 12 × 128 Mio + 512 Mio of reserve: the 2048 Mio of a new project
            spec = edit.add_microvm_node(spec, name=f'PC{number}', role='host', kernel='/k', disk='/d')
        with self.assertRaisesRegex(ValueError, 'Mémoire du lab dépassée : 13 équipements demandent 1664 Mio, plus 512 Mio '
                                    'de réserve .* budget du lab \\(2048 Mio\\)\\. Retirer un équipement, ou augmenter « budget_mib »'):
            edit.add_microvm_node(spec, name='PC13', role='host', kernel='/k', disk='/d')

    def test_configure_identity_address_gateway_and_admin_atomically(self):
        original=copy.deepcopy(self.spec)
        draft=edit.configure_node(self.spec,'PC2',new_name='CLIENT2',port='eth0',address='192.0.2.22/24',gateway='192.0.2.10',enabled=False)
        node=draft['nodes'][2]
        self.assertEqual(node['name'],'CLIENT2');self.assertEqual(node['interfaces']['eth0'],'192.0.2.22/24')
        self.assertEqual(node['gateway'],'192.0.2.10');self.assertEqual(node['shutdown'],['eth0'])
        self.assertIn([['SW1','eth1'],['CLIENT2','eth0']],draft['links'])
        self.assertEqual(self.spec,original)
        restored=edit.configure_node(draft,'CLIENT2',new_name='CLIENT2',port='eth0',address='192.0.2.22/24',gateway='',enabled=True)
        self.assertNotIn('gateway',restored['nodes'][2]);self.assertEqual(restored['nodes'][2]['shutdown'],[])

    def test_rejected_configuration_never_applies_partial_name_or_links(self):
        original=copy.deepcopy(self.spec)
        defaults=dict(new_name='CLIENT2',port='eth0',address='192.0.2.22/24',gateway='',enabled=True)
        for fault in ({'address':'invalid'},{'gateway':'198.51.100.1'},{'new_name':'PC1'},{'port':'eth9'},{'enabled':1}):
            with self.subTest(fault=fault),self.assertRaises(ValueError):edit.configure_node(self.spec,'PC2',**{**defaults,**fault})
            self.assertEqual(self.spec,original)
        with self.assertRaises(ValueError):edit.configure_node(self.spec,'SW1',**defaults)
        scripted=copy.deepcopy(self.spec);scripted['nodes'][0]['startup']=[['/bin/echo','ref=PC2']]
        before=copy.deepcopy(scripted)
        with self.assertRaises(ValueError):edit.configure_node(scripted,'PC2',**defaults)
        self.assertEqual(scripted,before)


class MicroVMDraftTests(unittest.TestCase):
    """Adding Firecracker nodes to a draft, and the GUI state read from a micro-VM status report."""

    def lab(self):
        from network_labs.appliances.microvm import example
        return example('/kernel', '/disk')

    def test_each_role_and_dhcp_host_validate(self):
        spec = self.lab()
        spec = edit.add_microvm_node(spec, name='R9', role='router', kernel='/kernel', disk='/disk', ports=2,
                                     addresses='10.9.0.1/24, 10.9.1.1/24')
        spec = edit.add_microvm_node(spec, name='FW9', role='firewall', kernel='/kernel', disk='/disk', ports=2,
                                     addresses='10.8.0.1/24,10.8.1.1/24')
        spec = edit.add_microvm_node(spec, name='SW9', role='switch', kernel='/kernel', disk='/disk', ports=3, addresses='ignored')
        spec = edit.add_microvm_node(spec, name='PC9', role='host', kernel='/kernel', disk='/disk', addresses='dhcp')
        nodes = {n['name']: n for n in spec['nodes']}
        self.assertEqual(nodes['R9']['interfaces'], {'eth0': '10.9.0.1/24', 'eth1': '10.9.1.1/24'})
        self.assertEqual(nodes['FW9']['firewall']['default'], 'drop')
        self.assertEqual(nodes['SW9']['interfaces'], {'eth0': '', 'eth1': '', 'eth2': ''})
        self.assertEqual((nodes['PC9']['interfaces'], nodes['PC9']['dhcp_clients']), ({'eth0': ''}, ['eth0']))
        self.assertTrue(all(n['runtime'] == 'firecracker' for n in spec['nodes']))

    def test_bad_drafts_are_refused_and_input_is_unchanged(self):
        spec = self.lab()
        before = json.dumps(spec, sort_keys=True)
        bad = [dict(role='router', ports=2, addresses='10.9.0.1/24'), dict(role='router', ports=17, addresses=''),
               dict(role='router', ports=2, addresses='dhcp'), dict(role='host', ports=2, addresses='dhcp'),
               dict(role='server', ports=1, addresses='10.9.0.1/24'), dict(role='router', ports=1, addresses='')]
        for case in bad:
            with self.subTest(case=case), self.assertRaises(ValueError):
                edit.add_microvm_node(spec, name='X1', kernel='/kernel', disk='/disk', **case)
        self.assertEqual(json.dumps(spec, sort_keys=True), before)

    def test_the_forms_address_is_read_as_typed_and_a_mistake_said_in_french(self):
        spec = edit.add_microvm_node(self.lab(), name='PC9', role='host', kernel='/kernel', disk='/disk', addresses='10.9.0.10/24')
        configure = lambda address, gateway='': edit.configure_node(spec, 'PC9', new_name='PC9', port='eth0', address=address,
                                                                    gateway=gateway, enabled=True)
        for typed in ('10.9.0.10 255.255.255.0', ' 10.9.0.10 / 24 ', '10.9.0.10/255.255.255.0'):
            with self.subTest(typed=typed):
                self.assertEqual(next(n for n in configure(typed)['nodes'] if n['name'] == 'PC9')['interfaces']['eth0'], '10.9.0.10/24')
        for address, gateway, said in (
                ('10.9.0.10', '', '10.9.0.10 : il manque le masque. Écrire par exemple 10.9.0.10/24'),  # not a lone /32
                ('300.1.1.1/24', '', 'Adresse « 300.1.1.1 » : pas une adresse IPv4.'),
                ('10.9.0.10/33', '', '« 33 » : pas un masque.'), ('10.9.0.10/24', 'x', 'Passerelle « x » : pas une adresse IPv4.'),
                ('10.9.0.0/24', '', 'PC9 : 10.9.0.0 est l’adresse du réseau 10.9.0.0/24, pas celle d’un équipement : prendre '
                                    'une adresse de 10.9.0.1 à 10.9.0.254.'),
                ('10.9.0.255/24', '', 'PC9 : 10.9.0.255 est l’adresse de diffusion du réseau 10.9.0.0/24'),
                ('127.0.0.2/8', '', 'PC9 : 127.0.0.2 est une adresse de boucle locale'),
                ('224.0.0.9/24', '', 'PC9 : 224.0.0.9 est une adresse de multidiffusion'),
                ('10.9.0.10/24', '192.168.1.1', 'PC9 : la passerelle 192.168.1.1 n’est dans le réseau d’aucun de ses ports (10.9.0.0/24)'),
                ('10.9.0.10/24', '10.9.0.255', 'PC9 : la passerelle 10.9.0.255 est l’adresse de diffusion du réseau 10.9.0.0/24')):
            with self.subTest(address=address, gateway=gateway):
                with self.assertRaises(ValueError) as caught:
                    configure(address, gateway)
                self.assertTrue(str(caught.exception).startswith(said), str(caught.exception))
        with self.assertRaisesRegex(ValueError, '^10.9.1.1 : il manque le masque'):
            edit.add_microvm_node(spec, name='R9', role='router', kernel='/kernel', disk='/disk', ports=2,
                                  addresses='10.9.1.1, 10.9.2.1/24')
        # Linux takes a gateway that is the PC's own address: so does the lab, and its ping fails as it would there.
        from network_labs.appliances.network_model import Model
        mistaken = configure('10.9.0.10/24', '10.9.0.10')
        self.assertEqual(next(n for n in mistaken['nodes'] if n['name'] == 'PC9')['gateway'], '10.9.0.10')
        self.assertFalse(Model(mistaken).ping('PC9', '198.51.100.1')[0])

    def test_status_maps_micro_vms_by_their_vmm_and_containers_by_their_state(self):
        from network_labs.appliances.ui_bridge import observed_states
        status = {'nodes': [
                            {'name': 'VM1', 'runtime': 'firecracker', 'vmm_alive': True, 'vmm_memory_bytes': 64 << 20},
                            {'name': 'VM2', 'runtime': 'firecracker', 'vmm_alive': False},
                            {'name': 'PC1', 'runtime': 'oci', 'state': {'status': 'running'}, 'memory_current_bytes': 1},
                            {'name': 'PC2', 'runtime': 'oci', 'state': None}]}
        self.assertEqual(observed_states(status), {
            'VM1': {'status': 'running', 'memory': 64 << 20}, 'VM2': {'status': 'stopped', 'memory': None},
            'PC1': {'status': 'running', 'memory': 1}, 'PC2': {'status': 'invité non vérifié', 'memory': None}})
