"""A lab port joined to this computer (NAT to the Internet, or a bridge): the lab file, the checks before start, the
workbench's editing and drawing. The real packets: test_native_integration_external and test_native_microvm_external."""
import os
import unittest

from network_labs.appliances import external, topology_edit, ui_bridge
from network_labs.appliances.microvm import router_chain_example
from network_labs.appliances.spec import validate


def chain():
    lab = router_chain_example('/kernel', '/disk')
    next(n for n in lab['nodes'] if n['name'] == 'R2')['interfaces']['eth2'] = '10.250.0.2/24'
    return validate(lab)


def outside(name, address, peer=None, bridge=None):
    """A namespace standing for what is outside the lab: the Internet (an address of its own, no route back) or a VM
    on the bridge."""
    from network_labs.appliances.runtime import run
    host = name[:12] + 'h'
    run(['ip', 'netns', 'add', name])
    run(['ip', 'link', 'add', host, 'type', 'veth', 'peer', 'name', 'eth0', 'netns', name])
    run(['ip', 'netns', 'exec', name, 'ip', 'address', 'add', address, 'dev', 'eth0'])
    run(['ip', 'netns', 'exec', name, 'ip', 'link', 'set', 'eth0', 'up'])
    if peer:
        run(['ip', 'address', 'add', peer, 'dev', host])
    if bridge:
        run(['ip', 'link', 'set', host, 'master', bridge])
    run(['ip', 'link', 'set', host, 'up'])
    return host


def ours():
    """This feature's iptables rules on this computer."""
    from network_labs.appliances.runtime import run
    return [line for table in ('nat', 'filter') for line in run(['iptables', '-w', '-t', table, '-S']).stdout.splitlines()
            if external.COMMENT in line]


NAT = {'name': 'Internet', 'node': 'R2', 'port': 'eth2', 'mode': 'nat', 'address': '10.250.0.1/24'}


class LabFileTests(unittest.TestCase):
    def test_a_nat_exit_and_a_bridge_exit_validate(self):
        lab = chain()
        lab['nodes'][0]['interfaces']['eth2'] = ''
        lab['external'] = [NAT, {'name': 'VMs', 'node': 'R1', 'port': 'eth2', 'mode': 'bridge', 'bridge': 'virbr0'}]
        self.assertEqual([e['name'] for e in validate(lab)['external']], ['Internet', 'VMs'])
        self.assertNotIn('external', chain())  # absent: existing lab files keep their exact shape

    def test_wrong_exits_are_refused_with_the_reason(self):
        cases = [({'port': 'eth0'}, 'already has a cable'),
                 ({'port': 'eth9'}, 'unknown port'),
                 ({'mode': 'cloud'}, 'mode nat or bridge'),
                 ({'address': '10.250.0.1'}, r'/30 or larger'),
                 ({'address': '10.250.0.0/24'}, 'host address'),
                 ({'address': '10.250.0.2/24'}, "computer's side"),
                 ({'address': 'internet'}, 'gateway address'),
                 ({'bridge': 'br0'}, 'not a bridge'),
                 ({'name': 'R1'}, 'name already used'),
                 ({'mode': 'bridge', 'bridge': 'a bridge'}, 'bridge name')]
        for change, message in cases:
            with self.subTest(change=change):
                lab = chain()
                entry = {**NAT, **change}
                if entry['mode'] == 'bridge':
                    entry.pop('address')
                lab['external'] = [entry]
                with self.assertRaisesRegex(ValueError, message):
                    validate(lab)
        lab = chain()
        lab['nodes'][0]['interfaces']['eth2'] = '10.250.0.9/24'
        lab['external'] = [NAT, {**NAT, 'name': 'Internet2', 'node': 'R1'}]
        with self.assertRaisesRegex(ValueError, 'overlaps another exit'):
            validate(lab)

    def test_a_subnet_already_on_this_computer_is_found_before_start(self):
        lab = chain()
        lab['external'] = [NAT]
        addresses = [{'ifname': 'wlp2s0', 'addr_info': [{'local': '192.168.1.20', 'prefixlen': 24}]}]
        routes = [{'dst': 'default'}, {'dst': '192.168.1.0/24'}, {'dst': '127.0.0.0/8', 'type': 'local'}]
        self.assertEqual(external.host_conflicts(lab, addresses, routes), [])
        docker = routes + [{'dst': '10.250.0.0/16'}]
        self.assertIn('10.250.0.0/24 overlaps 10.250.0.0/16', external.host_conflicts(lab, addresses, docker)[0])


class EditingTests(unittest.TestCase):
    def test_an_exit_takes_a_free_port_follows_renames_and_leaves_with_its_device(self):
        lab = chain()
        lab = topology_edit.set_external(lab, 'R2', 'eth2', 'nat', topology_edit.next_nat_address(lab))
        self.assertEqual(lab['external'], [NAT])
        self.assertNotIn('eth2', topology_edit.free_ports(lab, 'R2'))
        self.assertEqual(topology_edit.next_nat_address(lab), '10.251.0.1/24')
        renamed = topology_edit.configure_node(lab, 'R2', new_name='EDGE', port='eth0', address='203.0.113.2/30',
                                               gateway='', enabled=True)
        self.assertEqual(renamed['external'][0]['node'], 'EDGE')
        self.assertNotIn('external', topology_edit.remove_node(renamed, 'EDGE'))  # an empty list is dropped too
        bridged = topology_edit.set_external(lab, 'R2', 'eth2', 'bridge', 'nlbr0')  # replaces the NAT exit
        self.assertEqual(bridged['external'], [{'name': 'Pont', 'node': 'R2', 'port': 'eth2', 'mode': 'bridge', 'bridge': 'nlbr0'}])
        self.assertNotIn('external', topology_edit.remove_external(bridged, 'R2', 'eth2'))
        with self.assertRaisesRegex(ValueError, 'Aucune sortie'):
            topology_edit.remove_external(bridged, 'R2', 'eth0')

    def test_a_pc_on_the_internet_exit_takes_dhcp_and_the_exit_as_dns(self):
        from network_labs.appliances.guest_services import resolver
        from network_labs.appliances.network_model import Model
        from network_labs.appliances.ui_quick import blank_project
        spec = topology_edit.add_microvm_node(blank_project(), name='PC1', role='host', kernel='/k', disk='/d', ports=1,
                                              model='windows-11', addresses='192.168.1.10/24')
        spec['nodes'][0]['gateway'] = '192.168.1.1'
        spec = topology_edit.set_external(validate(spec), 'PC1', 'eth0', 'nat', '10.250.0.1/24')
        pc = spec['nodes'][0]
        self.assertEqual((pc['interfaces'], pc['dhcp_clients'], pc.get('gateway')), ({'eth0': ''}, ['eth0'], None))
        lease, router = Model(spec).leases[('PC1', 'eth0')]
        self.assertEqual((str(lease), str(router)), ('10.250.0.100/24', '10.250.0.1'))  # the exit's first address, as a box
        self.assertEqual(resolver(spec, pc), '10.250.0.1')
        pc['resolvers'] = ['1.1.1.1']
        self.assertEqual(resolver(spec, pc), '1.1.1.1')  # a DNS server set by hand wins over the lease's, as on Windows

    def test_dhcp_ranges_keep_clear_of_the_gateway(self):
        cases = {'10.250.0.1/24': ('10.250.0.100', '10.250.0.199'), '10.250.0.150/24': ('10.250.0.151', '10.250.0.250'),
                 '192.168.5.1/28': ('192.168.5.8', '192.168.5.14'), '10.0.0.1/16': ('10.0.0.100', '10.0.0.199')}
        for gateway, expected in cases.items():
            self.assertEqual(tuple(str(a) for a in external.dhcp_range(gateway)), expected, gateway)

    def test_the_workbench_draws_exits_from_the_public_topology(self):
        lab = topology_edit.set_external(chain(), 'R2', 'eth2', 'nat', '10.250.0.1/24')
        graph = ui_bridge.public_topology(lab)
        self.assertEqual(graph['external'], [NAT])
        self.assertIs(ui_bridge.validate_topology(graph), graph)
        self.assertNotIn('external', ui_bridge.public_topology(chain()))
        graph['external'][0]['port'] = 'eth7'
        with self.assertRaisesRegex(ValueError, 'exit'):
            ui_bridge.validate_topology(graph)


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class DialogTests(unittest.TestCase):
    def test_the_dialog_adds_and_removes_an_exit_and_the_canvas_draws_its_cloud(self):
        import tkinter as tk
        from network_labs.__main__ import App
        root = tk.Tk()
        try:
            window = App(root).open_native_lab()
            window.load_spec(chain())
            root.update()
            window.external_dialog('R2').apply()
            root.update()
            self.assertEqual(window.editing_spec()['external'], [NAT])
            self.assertTrue(window.canvas.find_withtag('exit:R2:eth2'))
            window.choose_node('R2')
            root.update()
            peers = [window.overview_ports.item(i, 'values')[1] for i in window.overview_ports.get_children()]
            self.assertIn('🌐 Internet · NAT', peers)
            window.external_dialog('R2').remove()
            root.update()
            self.assertNotIn('external', window.editing_spec())
            self.assertFalse(window.canvas.find_withtag('exit:R2:eth2'))
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
