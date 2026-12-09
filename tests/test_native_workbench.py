"""Native GUI provenance/private transport and display behavior."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from network_labs.appliances import ui_bridge as bridge
from network_labs.appliances.spec import example


class BridgeTests(unittest.TestCase):
    def request(self,action='status'):
        return {'id':'a'*32,'owner_uid':os.geteuid(),'action':action,'target':'gui-lab','lab':'gui-lab','node':None,'destination':None}

    def test_private_results_reject_stale_context_and_public_permissions(self):
        request=self.request()
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'result.json';value={'id':request['id'],'action':'status','lab':'gui-lab','response':{'ok':False,'error':'test'}}
            bridge.private_json(path,value);self.assertEqual(path.stat().st_mode&0o777,0o600)
            self.assertFalse(bridge.read_result(path,request)['ok'])
            value['id']='b'*32;bridge.private_json(path,value)
            with self.assertRaises(ValueError):bridge.read_result(path,request)
            value['id']=request['id'];bridge.private_json(path,value);path.chmod(0o644)
            with self.assertRaises(ValueError):bridge.read_result(path,request)

    @patch.object(bridge,'start_consoles',new=Mock(return_value=True))  # no console server for a pretend lab
    def test_sudo_auth_uses_terminal_then_typed_argv_without_shell_or_password_capture(self):
        request=self.request('start');request['target']='/tmp/lab with spaces;$(literal).json'
        graph=bridge.public_topology(example('/rootfs'));graph['name']='gui-lab'
        payload={'ok':True,'lab':'gui-lab','action':'start','data':{},'topology':graph}
        with patch.object(bridge.subprocess,'run',side_effect=[subprocess.CompletedProcess([],0),subprocess.CompletedProcess([],0,json.dumps(payload),'')]) as run:
            self.assertTrue(bridge.execute_request(request)['ok'])
        self.assertEqual(run.call_args_list[0].args[0],['sudo','-v']);self.assertEqual(run.call_args_list[0].kwargs,{})
        argv=run.call_args_list[1].args[0];self.assertEqual(argv[:2],['sudo','-n']);self.assertEqual(argv[-1],request['target'])
        self.assertNotIn('shell',run.call_args_list[1].kwargs)

    def test_denied_auth_never_calls_backend_and_malformed_reply_never_claims_success(self):
        with patch.object(bridge.subprocess,'run',return_value=subprocess.CompletedProcess([],1)) as run:
            self.assertFalse(bridge.execute_request(self.request())['ok']);self.assertEqual(run.call_count,1)
        for output in ('not JSON',json.dumps({'ok':True,'action':'status','lab':'another-lab'})):
            with patch.object(bridge.subprocess,'run',side_effect=[subprocess.CompletedProcess([],0),subprocess.CompletedProcess([],0,output,'')]):
                result=bridge.execute_request(self.request())
            self.assertFalse(result['ok']);self.assertTrue(result['uncertain'])

    def test_operation_and_owner_allowlist_refuse_before_subprocess(self):
        for fault in ({'action':'exec'},{'owner_uid':os.geteuid()+1},{'lab':'bad;name'},{'node':'PC1'},{'target':'other-lab'}):
            request={**self.request(),**fault}
            with patch.object(bridge.subprocess,'run') as run,self.assertRaises(ValueError):bridge.execute_request(request)
            run.assert_not_called()

    def test_backend_topology_omits_assets_credentials_and_model_state(self):
        spec=example('/rootfs');spec['name']='gui-lab';spec['nodes'][0]['private_test']='secret-not-for-topology'
        manager=Mock();manager.locked.return_value=nullcontext(manager);manager.read.return_value={'spec':spec}
        manager.status.return_value={'name':'gui-lab','phase':'running','nodes':[]}
        with patch('network_labs.appliances.runtime.Manager',return_value=manager):result=bridge.backend('status','gui-lab')
        self.assertEqual(len(result['topology']['nodes']),3);self.assertEqual(len(result['topology']['links']),2)
        self.assertNotIn('rootfs',json.dumps(result['topology']));self.assertNotIn('secret-not-for-topology',json.dumps(result))
        manager.start.assert_not_called();manager.stop.assert_not_called()

    def test_start_resumes_a_running_lab_or_clears_one_that_stopped(self):
        """A lab recorded by an earlier session (app closed without ■ Arrêter, or a stop that failed) no longer blocks
        ▶ Démarrer with « Lab state already exists »: still running, it is shown as it is; nothing running, what it left is
        cleared and the lab starts afresh."""
        spec=example('/rootfs')
        spec['name']='gui-lab'
        with tempfile.TemporaryDirectory() as folder:
            snapshot=Path(folder)/'manifest.json'
            snapshot.write_text(json.dumps(spec))
            for recorded,running,started,stopped,resumed in ((False,[],True,False,False),(True,[],True,True,False),
                                                             (True,['PC1'],False,False,True)):
                with self.subTest(recorded=recorded,running=running):
                    manager=Mock()
                    manager.locked.return_value=nullcontext(manager)
                    manager.read.return_value={'spec':spec}
                    manager.directory.exists.return_value=recorded
                    manager.running_nodes.return_value=running
                    manager.status.return_value={'name':'gui-lab','phase':'running','nodes':[]}
                    with patch('network_labs.appliances.runtime.Manager',return_value=manager):
                        result=bridge.backend('start',str(snapshot))
                    self.assertTrue(result['ok'])
                    self.assertEqual((manager.start.called,manager.stop.called),(started,stopped))
                    self.assertEqual(result['data'].get('resumed',False),resumed)
                    if stopped:  # cleared first, then started
                        self.assertLess([c[0] for c in manager.method_calls].index('stop'),
                                        [c[0] for c in manager.method_calls].index('start'))

    def test_bad_topology_is_rejected_before_replacing_view(self):
        graph=bridge.public_topology(example('/rootfs'));self.assertIs(bridge.validate_topology(graph),graph)
        for fault in ({'nodes':[]},{'links':[[['missing','eth0'],['PC1','eth0']]]},{'nodes':[{'name':'PC1','role':'host','runtime':'oci','interfaces':{},'rootfs':'private'}]}):
            with self.subTest(fault=fault),self.assertRaises(ValueError):bridge.validate_topology({**graph,**fault})


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class LogBesideDevicePanelTest(unittest.TestCase):
    def test_the_results_log_never_covers_the_device_controls(self):
        """The log opens under the topology only: the device panel keeps its full height and its buttons."""
        import time
        import tkinter as tk
        from network_labs.__main__ import App
        root = tk.Tk()
        self.addCleanup(root.destroy)
        from network_labs.appliances.campus import campus_example
        app = App(root)
        root.geometry('1280x720+0+0')  # after App(), which sizes the window to the screen
        window = app.open_native_lab()
        small = example('/tmp/rootfs')
        window.load_spec(campus_example(small['nodes'][0]['rootfs'], small['name']))  # ten devices: the lists are long

        def settle():
            for _ in range(40):
                root.update()
                time.sleep(.02)
        settle()
        window.choose_node('PC1')
        for shown in (False, True):
            window.toggle_log(shown)
            settle()
            button = window.verify_button
            self.assertTrue(button.winfo_viewable(), shown)
            self.assertLessEqual(button.winfo_rooty() + button.winfo_height(), window.window.winfo_rooty() + window.window.winfo_height())
        self.assertTrue(window.lower.winfo_ismapped())
        self.assertLessEqual(window.lower.winfo_rootx() + window.lower.winfo_width(), window.device_panel.winfo_rootx())


@unittest.skipUnless(os.environ.get('DISPLAY'),'GUI requires X display')
class WorkbenchGUITests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from network_labs.appliances.ui import ApplianceWindow
        self.root=tk.Tk();self.root.withdraw();self.window=ApplianceWindow(SimpleNamespace(root=self.root));self.window.load_spec(example('/tmp/rootfs'));self.errors=[]
        self.root.report_callback_exception=lambda *error:self.errors.append(str(error))
        self.root.update()

    def tearDown(self):
        self.root.destroy();self.assertEqual(self.errors,[])

    def test_declared_topology_is_unobserved_until_real_result_and_stop_requires_confirmation(self):
        window=self.window;self.assertEqual(len(window.node_shapes),3);self.assertEqual(len(window.canvas.find_withtag('link')),2)
        self.assertTrue(all(n['values'][1]=='non observé' for n in (window.nodes.item(i) for i in window.nodes.get_children())))
        graph=bridge.public_topology(example('/rootfs'))
        lab=graph['name']
        response={'ok':True,'lab':lab,'action':'status','topology':graph,'data':{'name':lab,'phase':'running','nodes':[{'name':n['name'],'state':{'status':'running'},'memory_current_bytes':1048576} for n in graph['nodes']]}}
        window.apply_response(response,{'lab':lab,'action':'status'});self.root.update()
        self.assertTrue(all(n['values'][1]=='en marche' for n in (window.nodes.item(i) for i in window.nodes.get_children())))
        with self.assertRaises(ValueError):window.apply_response({**response,'lab':'wrong-lab'},{'lab':lab,'action':'status'})
        window.apply_response({'ok':False,'error':'Root result unconfirmed'},{'lab':lab,'action':'stop'})
        self.assertTrue(all(n['values'][1]=='non observé' for n in (window.nodes.item(i) for i in window.nodes.get_children())))

    def test_launch_uses_private_snapshot_and_correlated_async_result(self):
        window=self.window
        with tempfile.TemporaryDirectory() as directory,patch('network_labs.appliances.ui.launch_terminal',return_value=Mock()) as launch:
            window.path=Path(directory)/'canonical.json';self.assertTrue(window.launch('start'))
            pending=window.pending;request=pending['request'];self.assertNotEqual(request['target'],str(window.path))
            self.assertEqual(Path(request['target']).stat().st_mode&0o777,0o600);self.assertEqual(window.path.stat().st_mode&0o777,0o600)
            self.assertNotIn('sudo',launch.call_args.args[0]);self.assertEqual(window.editor.cget('state'),'disabled')
            bridge.private_json(Path(pending['directory'].name)/'result.json',{'id':request['id'],'action':'start','lab':request['lab'],'response':{'ok':False,'error':'Cancelled auth'}})
            window.poll_result();self.root.update();self.assertIsNone(window.pending)
            self.assertIn('Cancelled auth',window.note.get());self.assertEqual(window.editor.cget('state'),'normal')

    def test_search_redraw_and_backend_events_keep_real_results(self):
        window=self.window
        window.search.set('PC1');self.root.update()
        self.assertEqual(window.library.get_children(),('PC1',))
        self.assertTrue(window.project_list_open)
        window.draw(window.graph);self.root.update()
        self.assertEqual(window.library.get_children(),('PC1',))
        window.search.set('');self.root.update()
        self.assertEqual(len(window.library.get_children()),3)
        window.apply_response({'ok':False,'error':'Authentication canceled'}, {'lab':window.view_lab,'action':'start'})
        self.assertEqual(len(window.activity.get_children()),1)
        self.assertIn('Authentication canceled',str(window.activity.item(window.activity.get_children()[0])['values']))
        self.assertIs(window.output_tab.master,window.dock)

    def test_micro_vm_nodes_are_added_from_the_dialog_and_capture_but_never_console(self):
        import tkinter as tk
        from network_labs.appliances.ui_bridge import public_topology
        window = self.window

        def dialog():
            return [w for w in window.window.winfo_children() if isinstance(w, tk.Toplevel)][-1]

        def button(win, text):
            widgets = [w for f in win.winfo_children() for w in f.winfo_children()]
            return next(w for w in widgets if 'text' in w.keys() and w.cget('text') == text)

        window.add_device_dialog('router')
        win = dialog()
        form = win.winfo_children()[0]
        entries = [(0, 'R7'), (3, '2'), (4, '10.7.0.1/24,10.7.1.1/24'), (5, 'firecracker'),
                   (6, '/assets/vmlinux'), (7, '/assets/guest.ext4')]
        for row, value in entries:
            field = form.grid_slaves(row=row, column=1)[0]
            if row == 5:
                field.set(value)
            else:
                field.delete(0, 'end')
                field.insert(0, value)
        button(win, 'Ajouter au brouillon').invoke()
        self.root.update()
        router = next(n for n in window.manifest()['nodes'] if n['name'] == 'R7')
        self.assertEqual((router['runtime'], router['role'], router['interfaces']),
                         ('firecracker', 'router', {'eth0': '10.7.0.1/24', 'eth1': '10.7.1.1/24'}))
        window.draw(public_topology(window.manifest()), {'R7': {'status': 'running'}})
        self.root.update()
        window.choose_node('R7')
        self.root.update()
        # A running micro-VM opens its own vendor-style terminal (guest_console), never a Linux shell.
        self.assertNotIn('disabled', window.console_button.state())
        self.assertIn('R7', window.console_button.cget('text'))
        self.assertNotIn('disabled', window.capture_button.state())
        self.assertEqual(list(window.capture_ports.cget('values')), ['eth0', 'eth1'])
        with patch('network_labs.appliances.ui.launch_terminal') as launch:
            self.assertTrue(window.open_console())
        self.assertEqual(launch.call_args.args[0][-3:], [window.view_lab, 'R7', 'guest'])

    def test_packet_tracer_style_blank_project_one_click_devices_two_click_cable_and_dialog_free_save(self):
        from network_labs.appliances import progress, ui_quick
        window = self.window
        # An empty projects folder: one the app already used holds mon-lab.json, and new() would name this one mon-lab-2.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        empty = patch.object(ui_quick, 'projects_dir', return_value=Path(folder.name))
        empty.start()
        self.addCleanup(empty.stop)
        self.assertTrue(window.new())
        self.root.update()
        self.assertEqual(window.manifest()['nodes'], [])
        self.assertTrue(window.canvas.find_withtag('hint'))  # the blank canvas says how to begin
        paths = {'missions': {}, 'paths': {'kernel': '/assets/vmlinux', 'disk': '/assets/guest.ext4'}, 'seen': []}
        with patch.object(progress, 'load', return_value=paths):
            self.assertEqual(window.quick_add('router', 'cisco-isr4331', at=(200, 200)), 'R1')
            self.assertEqual(window.quick_add('router', 'juniper-mx204'), 'R2')
            self.assertEqual(window.quick_add('host'), 'PC1')
        self.root.update()
        nodes = {n['name']: n for n in window.manifest()['nodes']}
        self.assertEqual(nodes['R1']['interfaces'], {'eth0': '', 'eth1': '', 'eth2': ''})  # the ISR's three ports, unconfigured
        self.assertEqual(nodes['R1']['shutdown'], ['eth0', 'eth1', 'eth2'])  # and shut, until « no shutdown »
        self.assertEqual(nodes['PC1'].get('shutdown', []), [])
        self.assertEqual((nodes['R1']['runtime'], nodes['R1']['kernel']), ('firecracker', '/assets/vmlinux'))
        self.assertEqual(window.positions['R1'], (200, 200))
        window.set_edit_mode('cable')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'R1')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'R2')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'PC1')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'R1')
        self.root.update()
        self.assertEqual(window.manifest()['links'], [[['R1', 'eth0'], ['R2', 'eth0']], [['PC1', 'eth0'], ['R1', 'eth1']]])
        self.assertIn('gi0/0/1', window.note.get())  # the vendor's port name
        with tempfile.TemporaryDirectory() as directory, patch.object(ui_quick, 'projects_dir', return_value=Path(directory)):
            self.assertTrue(window.save())  # never saved: the projects folder, no file dialog
            self.assertTrue((Path(directory) / 'mon-lab.json').is_file())
        with patch.object(progress, 'load', return_value={'missions': {}, 'paths': {}, 'seen': []}), \
                patch('tkinter.messagebox.askyesno', return_value=False) as ask:
            window.new()
            self.assertIsNone(window.quick_add('router'))  # nothing prepared: offered to prepare the computer
            ask.assert_called_once()

    def test_double_click_opens_the_devices_cli_inside_the_workbench(self):
        from network_labs.appliances.microvm import bgp_example
        from network_labs.appliances import console_server
        window = self.window
        spec = bgp_example('/assets/vmlinux', '/assets/guest.ext4')
        window.load_spec(spec)
        window.draw(bridge.public_topology(spec), {n['name']: {'status': 'running'} for n in spec['nodes']})
        window.view_lab = spec['name']
        self.root.update()
        replies = {'open': {'ok': True, 'prompt': 'R1> ', 'banner': 'R1 · Cisco IOS.'}, 'close': {'ok': True}}
        with patch.object(console_server, 'available', return_value=True), \
                patch.object(console_server, 'request', side_effect=lambda lab, payload: replies[payload['op']]):
            cli = window.device_double_click('R1') and window.cli_windows['R1']
            self.root.update()
            self.assertEqual((window.console_dock.current, window.console_dock.title('cli:R1')), ('cli:R1', 'R1'))  # a tab
            self.assertEqual(cli.window.winfo_toplevel(), window.window.winfo_toplevel())  # inside the workbench
            self.assertIs(window.open_cli('R1'), cli)  # one window per device
            with patch('network_labs.appliances.ui.launch_terminal') as terminal:
                self.assertTrue(window.open_console())  # the CLI tab's button opens the same window, no xterm
                terminal.assert_not_called()
            cli.close()
        with patch.object(console_server, 'available', return_value=False), \
                patch('tkinter.messagebox.askyesno', return_value=True), patch.object(window, 'launch') as launch:
            self.assertIsNone(window.open_cli('R2'))  # a lab started before this version: one password to enable them
            launch.assert_called_once_with('consoles')

    def test_double_click_a_stopped_device_and_type_its_configuration_straight_away(self):
        from network_labs.appliances import progress
        window = self.window
        window.new()
        paths = {'missions': {}, 'paths': {'kernel': '/assets/vmlinux', 'disk': '/assets/guest.ext4'}, 'seen': []}
        with patch.object(progress, 'load', return_value=paths):
            window.quick_add('router', 'cisco-isr4331')
            window.quick_add('host')
        window.set_edit_mode('cable')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'R1')
        window.node_pressed(SimpleNamespace(x=0, y=0), 'PC1')
        window.set_edit_mode(None)
        self.root.update()

        def type_lines(cli, *lines):
            for line in lines:
                cli.set_typed(line)
                cli.submit()
            self.root.update()
        router = window.device_double_click('R1') and window.cli_windows['R1']
        self.assertTrue(router.synchronous)  # the lab is stopped: the CLI works on the project
        router.submit()  # Press RETURN to get started!
        type_lines(router, 'en', 'conf t', 'int g0/0/0', 'ip add 192.168.1.1 255.255.255.0', 'no shut', 'end')
        text = router.text.get('1.0', 'end')
        self.assertIn('%LINK-5-CHANGED: Interface GigabitEthernet0/0/0, changed state to up', text)
        r1 = next(n for n in window.manifest()['nodes'] if n['name'] == 'R1')
        self.assertEqual((r1['interfaces']['eth0'], r1['shutdown']), ('192.168.1.1/24', ['eth1', 'eth2']))  # in the project
        pc = window.open_cli('PC1')
        pc.submit()
        type_lines(pc, 'ip addr add 192.168.1.10/24 dev eth0', 'ip route add default via 192.168.1.1', 'ping 192.168.1.1')
        self.assertIn('4 packets received', pc.text.get('1.0', 'end'))  # the network model's answer
        window.mark_saved()
        type_lines(router, 'conf t', 'int g0/0/1', 'ip add 10.0.0.1 255.255.255.252', 'end')
        self.assertTrue(window.unsaved())  # typed in the CLI: the project changed, closing will ask to save it
        router.close()
        pc.close()

    def test_unsaved_changes_are_asked_about_before_another_project_or_closing(self):
        from network_labs.appliances import progress, ui_quick
        window = self.window
        self.assertFalse(window.unsaved())  # as opened
        for mode in ('simulate', 'design'):
            window.choose_mode(mode)
        window.reset_view()
        self.root.update()
        self.assertFalse(window.unsaved())  # looking around (modes, zoom, the automatic layout) changes nothing
        paths = {'missions': {}, 'paths': {'kernel': '/assets/vmlinux', 'disk': '/assets/guest.ext4'}, 'seen': []}
        with patch.object(progress, 'load', return_value=paths):
            window.quick_add('host')
        count = len(window.manifest()['nodes'])
        self.assertTrue(window.unsaved())
        with patch('tkinter.messagebox.askyesnocancel', return_value=None) as ask:  # Annuler
            self.assertFalse(window.new())
            window.request_close()
        self.assertEqual(ask.call_count, 2)
        self.assertTrue(window.window.winfo_exists())
        self.assertEqual(len(window.manifest()['nodes']), count)  # nothing replaced
        with tempfile.TemporaryDirectory() as directory, patch.object(ui_quick, 'projects_dir', return_value=Path(directory)), \
                patch('tkinter.messagebox.askyesnocancel', return_value=True):  # Oui: saved, then it may go
            self.assertTrue(window.keep_or_save('quitter'))
            self.assertEqual([p.name for p in Path(directory).iterdir()], [window.manifest()['name'] + '.json'])
        self.assertFalse(window.unsaved())
        with patch('tkinter.messagebox.askyesnocancel') as ask:
            window.request_close()  # nothing left to save: it closes without a question
        ask.assert_not_called()
        self.assertFalse(window.window.winfo_exists())

    def test_fitting_the_view_keeps_every_device_clear_of_the_next_step_card(self):
        """On a laptop screen too, « Ajuster » puts the lab above or beside the « what next » card, never under it."""
        window, canvas = self.window, self.window.canvas
        for size in ('1280x690', '1366x740', '1600x900'):
            with self.subTest(size=size):
                window.window.geometry(size)
                self.root.update()
                window.guide.refresh()
                window.fit_view()
                self.root.update()
                card = window.guide.card
                self.assertEqual(card.winfo_manager(), 'place')  # the example lab is not started: the card says so
                cx1, cy1 = card.winfo_x() - canvas.winfo_x(), card.winfo_y() - canvas.winfo_y()
                cx2, cy2 = cx1 + card.winfo_width(), cy1 + card.winfo_height()
                left, top = canvas.canvasx(0), canvas.canvasy(0)
                for item in canvas.find_withtag('node'):
                    x1, y1, x2, y2 = canvas.bbox(item)
                    x1, x2, y1, y2 = x1 - left, x2 - left, y1 - top, y2 - top
                    self.assertFalse(x1 < cx2 and x2 > cx1 and y1 < cy2 and y2 > cy1, (canvas.gettags(item), size))
                    self.assertTrue(0 <= x1 and x2 <= canvas.winfo_width() and 0 <= y1 and y2 <= canvas.winfo_height())

    def test_the_mode_switch_never_covers_the_project_name_or_the_lab_state(self):
        """On a 1024×768 screen the window is 960 pixels wide: the switch moves into the room between the name and the
        state; with room enough it stays in the middle of the bar."""
        window = self.window
        for size in ('960x600', '1024x600', '1366x740'):
            with self.subTest(size=size):
                window.window.geometry(size)
                self.root.update()
                modes, title, chip = window.modes, window.studio_title, window.studio_chip
                self.assertGreaterEqual(modes.winfo_x(), title.winfo_x() + title.winfo_width(), size)
                self.assertLessEqual(modes.winfo_x() + modes.winfo_width(), chip.winfo_x(), size)
        self.assertAlmostEqual(modes.winfo_x() + modes.winfo_width() / 2, modes.master.winfo_width() / 2, delta=1)
        lab = example('/tmp/rootfs')
        lab['name'] = 'atelier-reseau-campus-batiment-b'  # 32 characters, the longest name a lab takes
        window.load_spec(lab)
        window.window.geometry('960x600')
        self.root.update()
        self.assertTrue(title.cget('text').endswith('…'), title.cget('text'))  # the name gives way to the switch
        shown = []
        with patch.object(window.tips, 'later', lambda widget, text, x, y: shown.append(text)):
            title.event_generate('<Enter>')
        self.assertEqual(shown, [window.project_title.get()])  # under the pointer, the whole name
        self.assertGreaterEqual(modes.winfo_x(), title.winfo_x() + title.winfo_width())
        self.assertLessEqual(modes.winfo_x() + modes.winfo_width(), chip.winfo_x())
        window.window.geometry('1600x900')
        self.root.update()
        self.assertEqual(title.cget('text'), window.project_title.get())  # room enough: the whole name

    def test_a_narrow_window_keeps_the_hint_the_next_step_card_and_the_simulation_buttons_in_sight(self):
        """960 pixels wide (a 1024×768 screen): the blank canvas's hint wraps in the middle of what is seen, the next-step
        card stays beside the drawing tools, and the docked simulation keeps « Ajouter le ping » and its step buttons."""
        from network_labs.appliances.ui_quick import blank_project
        window, canvas = self.window, self.window.canvas
        window.load_spec(blank_project())
        for size, narrow in (('960x600', True), ('1366x740', False)):
            with self.subTest(size=size):
                window.window.geometry(size)
                self.root.update()
                window.draw(window.graph, window.states)  # as the canvas's own resize does
                window.guide.refresh()
                self.root.update()
                x1, y1, x2, y2 = canvas.bbox('hint')
                left = canvas.canvasx(0)
                self.assertTrue(0 <= x1 - left and x2 - left <= canvas.winfo_width(), (x1 - left, x2 - left, canvas.winfo_width()))
                card, tools = window.guide.card, window.tool_bar
                self.assertEqual(card.winfo_manager(), 'place')
                self.assertGreaterEqual(card.winfo_x(), tools.winfo_x() + tools.winfo_width())  # beside the tools, not over
                self.assertLessEqual(card.winfo_x() + card.winfo_width(), card.master.winfo_width())
        window.window.geometry('960x600')
        window.open_simulation()
        self.root.update()
        simulation = window.simulation
        add = next(w for w in simulation.destination.master.winfo_children() if str(w.cget('text') if 'text' in w.keys() else '')
                   .endswith('Ajouter le ping'))
        self.assertLessEqual(add.winfo_x() + add.winfo_width(), add.master.winfo_width())  # in sight
        self.assertTrue(simulation.narrow)
        self.assertEqual(str(simulation.back.cget('text')), '◀')  # the step buttons by their symbol
        controls = simulation.reset.master
        self.assertLessEqual(simulation.reset.winfo_x() + simulation.reset.winfo_width(), controls.winfo_width())
        window.window.geometry('1600x900')
        self.root.update()
        self.assertFalse(simulation.narrow)
        self.assertEqual(str(simulation.back.cget('text')), '◀  Retour')

    def test_a_narrow_log_shows_its_events_as_a_tab_and_wraps_what_it_says_when_empty(self):
        """« Lab en direct » in a 960-pixel window: the events become the log's third tab (side by side, both columns were
        too thin to read) and the empty log's sentence wraps instead of running off; with room, the events' own column."""
        window = self.window
        window.choose_mode('live')
        window.write_output('', {}, 'Diagnostic réseau')  # what an empty log says
        for size, narrow in (('960x600', True), ('1600x900', False), ('960x600', True)):
            with self.subTest(size=size):
                window.window.geometry(size)
                self.root.update()
                tabs = [window.dock.tab(tab, 'text') for tab in window.dock.tabs()]
                self.assertEqual('Événements' in tabs, narrow, tabs)
                self.assertEqual(str(window.activity_book) in [str(pane) for pane in window.lower.panes()], not narrow)
                window.dock.select(window.output_tab)
                self.root.update()
                output = window.output
                for line in range(1, int(output.index('end-1c').split('.')[0]) + 1):
                    if output.get(f'{line}.0', f'{line}.end'):  # each line's last character in sight
                        self.assertIsNotNone(output.bbox(f'{line}.end -1c'), (size, line))
        window.dock.select(window.activity_card)
        self.root.update()
        self.assertTrue(window.activity.winfo_ismapped())  # the events, a click away
        window.choose_mode('design')

    def test_the_port_table_lists_as_many_ports_as_the_panel_holds(self):
        """A 16-port switch: far more than the six rows the table used to stop at, and the panel's note stays below."""
        from network_labs.appliances import progress
        from network_labs.appliances.ui_quick import blank_project
        window = self.window
        window.window.geometry('1366x740')
        window.load_spec(blank_project())
        paths = {'missions': {}, 'paths': {'kernel': '/assets/vmlinux', 'disk': '/assets/guest.ext4'}, 'seen': []}
        with patch.object(progress, 'load', return_value=paths):
            window.quick_add('switch', 'huawei-s5700')
        self.root.update()
        table, note = window.overview_ports, window.note_label
        self.assertEqual(len(table.get_children()), 16)
        row = int(self.root.tk.call('ttk::style', 'lookup', 'Native.Treeview', '-rowheight') or 20)
        self.assertGreaterEqual(table.winfo_height(), 12 * row)
        self.assertTrue(note.winfo_ismapped())
        self.assertLessEqual(table.winfo_y() + table.winfo_height(), note.winfo_y())

    def test_another_project_closes_the_previous_projects_terminals_and_the_cli_button_opens_the_docked_cli(self):
        from network_labs.appliances import progress, ui
        from network_labs.appliances.ui_quick import blank_project
        window = self.window
        window.choose_node('PC1')  # an OCI node: its Linux shell, as before
        self.assertEqual(window.console_note.cget('text'), ui.OCI_CONSOLE_NOTE)
        window.load_spec(blank_project())
        paths = {'missions': {}, 'paths': {'kernel': '/assets/vmlinux', 'disk': '/assets/guest.ext4'}, 'seen': []}
        with patch.object(progress, 'load', return_value=paths):
            window.quick_add('router', 'cisco-isr4331')
        self.root.update()
        window.choose_node('R1')
        self.assertNotIn('disabled', window.console_button.state())  # a stopped micro-VM: its CLI, on the project
        self.assertEqual(window.console_note.cget('text'), ui.GUEST_CONSOLE_NOTE)
        with patch('network_labs.appliances.ui.launch_terminal') as launch:
            self.assertTrue(window.open_node_terminal())
            launch.assert_not_called()  # no xterm: a tab under the drawing
        router = window.cli_windows['R1']
        window.open_simulation()
        self.root.update()
        self.assertEqual(sorted(window.console_dock.pages), ['cli:R1', 'simulation'])
        window.load_spec(blank_project())  # another project: its devices are not these
        self.root.update()
        self.assertEqual((window.console_dock.pages, window.cli_windows), ({}, {}))
        self.assertFalse(router.window.winfo_exists())
        self.assertFalse(window.console_dock.shown())

    def test_an_open_terminal_follows_its_device_when_the_lab_starts_and_stops(self):
        """Opened on the stopped lab, R1's terminal types into the project. Once the lab runs, the same tab talks to the
        micro-VM (not the project); once it stops, to the project again. The panel keeps its size and tab throughout."""
        import tkinter as tk
        from network_labs.appliances import console_server, progress
        from network_labs.appliances.ui_quick import blank_project
        window = self.window

        def chips(cli):
            found, todo = [], [cli.window]
            while todo:
                widget = todo.pop()
                todo.extend(widget.winfo_children())
                if isinstance(widget, tk.Label):
                    found.append(widget.cget('text'))
            return found
        window.load_spec(blank_project())
        paths = {'missions': {}, 'paths': {'kernel': '/assets/vmlinux', 'disk': '/assets/guest.ext4'}, 'seen': []}
        with patch.object(progress, 'load', return_value=paths):
            window.quick_add('router', 'cisco-isr4331')
        self.root.update()
        project = window.open_cli('R1')
        self.assertFalse(project.live)
        self.assertIn('○ lab arrêté · projet', chips(project))
        dock = window.console_dock
        tab = dock.pages['cli:R1'][1]
        dock.resize('tall')
        graph = bridge.public_topology(window.manifest())
        lab = graph['name']
        started = {'ok': True, 'lab': lab, 'action': 'start', 'topology': graph, 'consoles': True,
                   'data': {'name': lab, 'phase': 'running', 'nodes': [{'name': 'R1', 'state': {'status': 'running'}}]}}
        with patch.object(console_server, 'available', return_value=True):
            window.apply_response(started, {'lab': lab, 'action': 'start'})
        self.root.update()
        live = window.cli_windows['R1']
        self.assertTrue(live.live)
        self.assertFalse(project.window.winfo_exists())
        self.assertIn('● équipement en marche', chips(live))
        self.assertTrue(live.window.winfo_ismapped())  # in the same tab, in front
        self.assertEqual((dock.pages['cli:R1'][1], dock.size, list(dock.pages)), (tab, 'tall', ['cli:R1']))
        self.assertTrue(window.note.get().startswith('Lab démarré · double-clic'))  # not overwritten by a plain « done »
        with patch.object(console_server, 'request', return_value={'ok': True}) as request:
            live.request({'op': 'ping'})
        request.assert_called_once_with(lab, {'op': 'ping'})  # the lab's console server, not the project
        stopped = {'ok': True, 'lab': lab, 'action': 'stop', 'topology': graph, 'data': {'stopped': lab}}
        with patch.object(console_server, 'request', side_effect=FileNotFoundError):  # the server left with the lab
            window.apply_response(stopped, {'lab': lab, 'action': 'stop'})
        self.root.update()
        back = window.cli_windows['R1']
        self.assertFalse(back.live)
        self.assertFalse(live.window.winfo_exists())
        self.assertEqual((dock.pages['cli:R1'][1], dock.size), (tab, 'tall'))
        self.assertEqual(window.note.get(), 'Lab arrêté · ' + lab)
        with patch.object(console_server, 'available', return_value=False):  # a lab whose terminals are not served
            window.apply_response(started, {'lab': lab, 'action': 'start'})
        self.root.update()
        self.assertNotIn('R1', window.cli_windows)  # closed, rather than edit the project of a running lab
        self.assertFalse(dock.shown())
        self.assertTrue(window.note.get().startswith('Terminal de R1 fermé'))

    def test_command_catalogue_window_lists_the_nodes_commands_and_copies_an_example(self):
        from network_labs.appliances.microvm import bgp_example
        window = self.window
        window.load_spec(bgp_example('/assets/vmlinux', '/assets/guest.ext4'))
        self.root.update()
        window.choose_node('R2')
        self.root.update()
        self.assertNotIn('disabled', window.catalogue_button.state())  # before the lab runs, to prepare
        catalogue = window.open_catalogue()
        self.root.update()
        self.assertIn('Junos', catalogue.window.title())
        catalogue.query.set('bgp neighbor')
        self.root.update()
        rows = [catalogue.table.item(i)['values'][1] for i in catalogue.table.get_children()]
        self.assertTrue(rows and all('neighbor' in row for row in rows))
        catalogue.query.set('')
        catalogue.topic.set('Interfaces')
        catalogue.fill()
        self.root.update()
        self.assertIn('set interfaces xe-0/0/0 unit 0 family inet address', catalogue.copy())
        self.assertEqual(self.root.clipboard_get(), catalogue.copy())
        catalogue.window.geometry('640x420')  # its smallest: the list and the example shrink, « Copier l’exemple » stays
        self.root.update()
        button = catalogue.copy_button
        self.assertTrue(button.winfo_ismapped())
        self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                             catalogue.window.winfo_rooty() + catalogue.window.winfo_height())
        from tkinter import font as tkfont
        line = tkfont.Font(font=catalogue.example['font']).metrics('linespace')
        self.assertGreaterEqual(catalogue.example.winfo_height(), 3 * line)  # the example still reads, the list gave way
        self.assertGreaterEqual(catalogue.table.winfo_height(), 3 * 26)  # and the list keeps its heading and two rows
        catalogue.window.destroy()

    def test_firewall_policy_is_applied_to_the_running_lab_from_a_private_snapshot(self):
        from network_labs.appliances.microvm import firewall_example
        window = self.window
        spec = firewall_example('/assets/vmlinux', '/assets/guest.ext4')
        window.load_spec(spec)
        self.root.update()
        window.choose_node('FW1')
        self.root.update()
        self.assertIn('disabled', window.firewall_live.state())  # Not running yet: nothing to change live.
        window.draw(bridge.public_topology(spec), {name: {'status': 'running'} for name in ('FW1', 'VM2', 'VM3')})
        window.view_lab = spec['name']
        window.choose_node('FW1')
        window.load_config(force=True)
        self.root.update()
        self.assertNotIn('disabled', window.firewall_live.state())
        with tempfile.TemporaryDirectory() as directory, patch('network_labs.appliances.ui.launch_terminal', return_value=Mock()):
            window.path = Path(directory) / 'canonical.json'
            self.assertTrue(window.launch('firewall'))
            request = window.pending['request']
            self.assertEqual((request['action'], request['node'], request['lab']), ('firewall', 'FW1', spec['name']))
            snapshot = json.loads(Path(request['target']).read_text())
            self.assertEqual(snapshot['nodes'][0]['firewall'], spec['nodes'][0]['firewall'])
            window.pending['directory'].cleanup()
            window.pending = None
            window.busy(False)
        window.choose_node('VM2')
        self.root.update()
        self.assertIn('disabled', window.firewall_live.state())

    def test_graphical_edit_click_drag_and_pending_or_mismatched_view_guards(self):
        from network_labs.appliances import topology_edit as edit
        window=self.window
        window.guide.put_away()  # the fitted view at 100 %: drags move devices pixel for pixel
        spec=window.manifest()
        window.commit_edit(edit.add_node(spec,name='SW2',role='switch',rootfs='/tmp/rootfs',ports=4))
        self.root.update()
        self.assertIn('SW2',window.node_shapes)
        self.assertFalse(window.states)
        window.set_edit_mode('cable')
        with patch.object(window,'connect_dialog') as connect,patch.object(window,'auto_connect') as auto:
            window.node_pressed(SimpleNamespace(x=10,y=10),'SW1')
            window.node_pressed(SimpleNamespace(x=30,y=30),'SW2')  # a plain click: the first free ports, no dialog
            auto.assert_called_once_with('SW1','SW2')
            connect.assert_not_called()
            window.node_pressed(SimpleNamespace(x=10,y=10),'SW1')
            window.node_pressed(SimpleNamespace(x=30,y=30,state=4),'SW2')  # Ctrl-click: choose the ports
            connect.assert_called_once_with('SW1','SW2')
        window.set_edit_mode(None);before=window.drawn_positions['SW2']
        window.node_pressed(SimpleNamespace(x=100,y=100),'SW2')
        window.drag_node(SimpleNamespace(x=140,y=130));window.drop_node(SimpleNamespace())
        self.assertAlmostEqual(window.positions['SW2'][0],before[0]+40)
        self.assertAlmostEqual(window.positions['SW2'][1],before[1]+30)
        window.pending={'test':True}
        try:
            with self.assertRaises(ValueError):window.editing_spec()
        finally:window.pending=None
        window.editor.insert('1.0','invalid')
        with self.assertRaises(ValueError):window.editing_spec()
        window.editor.delete('1.0','end');window.editor.insert('1.0',json.dumps(spec))
        with self.assertRaises(ValueError):window.editing_spec()

    def test_add_and_connect_forms_apply_validated_draft(self):
        import tkinter as tk
        window=self.window
        def dialog():return [w for w in window.window.winfo_children() if isinstance(w,tk.Toplevel)][-1]
        def button(win,text):
            return next(w for f in win.winfo_children() for w in f.winfo_children() if 'text' in w.keys() and w.cget('text')==text)
        window.add_device_dialog();win=dialog();form=win.winfo_children()[0]
        for row,value in [(0,'SW2'),(1,'switch'),(3,'4')]:
            field=form.grid_slaves(row=row,column=1)[0]
            if row==1:field.set(value)
            else:field.delete(0,'end');field.insert(0,value)
        button(win,'Ajouter au brouillon').invoke();self.root.update()
        self.assertEqual(len(window.manifest()['nodes']),4)
        window.remove_cable(('SW1','eth1'),('PC2','eth0'))
        window.connect_dialog('SW1','SW2');win=dialog();button(win,'Connecter au brouillon').invoke();self.root.update()
        self.assertIn([['SW1','eth1'],['SW2','eth0']],window.manifest()['links'])

        window.connect_dialog('SW1','SW2');win=dialog()
        with patch.object(window,'error') as error:button(win,'Connecter au brouillon').invoke()
        error.assert_called_once();self.assertNotIn('eth2',window.manifest()['nodes'][1]['interfaces']);win.destroy()
        from network_labs.appliances import topology_edit as edit
        window.commit_edit(edit.add_node(window.manifest(),name='PC3',role='host',rootfs='/tmp/rootfs'))
        window.connect_dialog('SW1','PC3');win=dialog();button(win,'Connecter au brouillon').invoke();self.root.update()
        self.assertIn([['SW1','eth2'],['PC3','eth0']],window.manifest()['links'])
        window.add_device_dialog()
        win = dialog()
        ports = win.winfo_children()[0].grid_slaves(row=3, column=1)[0]
        ports.delete(0, 'end')
        ports.insert(0, 'deux')
        before = window.manifest()
        with patch.object(window, 'error') as error:
            button(win, 'Ajouter au brouillon').invoke()
        self.assertEqual(str(error.call_args.args[0]), 'Ports « deux » : un nombre entier, de 1 à 16.')
        self.assertEqual(window.manifest(), before)
        win.destroy()

    def test_device_form_invalid_stale_and_successful_apply(self):
        window=self.window;window.choose_node('PC2');self.root.update();window.load_config(force=True)
        original=window.manifest()
        window.config_vars['name'].set('CLIENT2');window.config_vars['address'].set('invalid')
        self.assertFalse(window.apply_config());self.assertEqual(window.manifest(),original)
        window.config_vars['address'].set('192.0.2.22/24');window.config_vars['gateway'].set('192.0.2.10')
        self.assertTrue(window.apply_config());self.root.update()
        self.assertIn('CLIENT2',window.node_shapes);self.assertIn('CLIENT2',str(window.manifest()['links']))
        self.assertEqual(window.config_vars['address'].get(),'192.0.2.22/24')
        # A new valid JSON change with identical public topology still makes
        # the old form stale; no metadata is overwritten by an old draft.
        changed=window.manifest();changed['nodes'][0]['memory_mib']=80
        window.editor.delete('1.0','end');window.editor.insert('1.0',json.dumps(changed))
        self.assertFalse(window.apply_config());self.assertEqual(window.manifest()['nodes'][0]['memory_mib'],80)
        self.assertIn('Recharger',window.config_message.get())
        window.load_config(force=True);window.pending={'test':True}
        try:self.assertFalse(window.apply_config())
        finally:window.pending=None

    def test_viewport_gestures_preserve_draft_and_scale_drag_coordinates(self):
        window=self.window
        original=window.manifest()
        window.canvas.focus_set()
        window.guide.put_away()  # the whole canvas for the lab: « reset » comes back to 100 %
        self.root.update()
        with patch('network_labs.appliances.ui.launch_terminal') as launch:
            window.canvas.event_generate('<MouseWheel>',x=200,y=150,delta=120);self.root.update()
            self.assertGreater(window.zoom,1)
            before=window.canvas.xview()
            window.canvas.event_generate('<ButtonPress-2>',x=250,y=150)
            window.canvas.event_generate('<B2-Motion>',x=150,y=120)
            window.canvas.event_generate('<ButtonRelease-2>',x=150,y=120);self.root.update()
            self.assertFalse(window.panning);self.assertNotEqual(window.canvas.xview(),before)
            self.assertEqual(window.manifest(),original);self.assertFalse(window.positions)
            window.reset_view();self.root.update();self.assertEqual(window.zoom,1.)
            window.node_pressed(SimpleNamespace(x=100,y=100,state=0),'PC1');window.drop_node(SimpleNamespace())
            self.assertFalse(window.positions,'A click without dragging must not move a node')
            window.set_zoom(1.5);self.root.update();before=window.drawn_positions['PC1']
            window.node_pressed(SimpleNamespace(x=100,y=100,state=0),'PC1')
            window.drag_node(SimpleNamespace(x=160,y=145));window.drop_node(SimpleNamespace())
            self.assertAlmostEqual(window.positions['PC1'][0],before[0]+40)
            self.assertAlmostEqual(window.positions['PC1'][1],before[1]+30)
            self.assertEqual(window.manifest(),original)
            launch.assert_not_called()

    def test_hover_and_double_click_open_real_configuration_without_editing(self):
        window=self.window;original=window.manifest();window.choose_node('SW1');self.root.update()
        x,y=window.drawn_positions['PC1']
        x-=window.canvas.canvasx(0)
        y-=window.canvas.canvasy(0)
        window.canvas.event_generate('<Motion>',warp=True,x=round(x),y=round(y))
        self.root.update()
        self.assertEqual(window.nodes.selection(),('SW1',),'Hover must not replace the selected form')
        ring=window.canvas.find_withtag('ring:PC1')  # its outline: a smooth ring, which lets the pointer through
        self.assertEqual(len(ring),1)
        self.assertEqual(window.canvas.itemcget(ring[0],'state'),'disabled')
        window.device_tabs.select(window.device_tabs.tabs()[0])
        for kind,stamp in [('<ButtonPress-1>',1000),('<ButtonRelease-1>',1010),('<ButtonPress-1>',1100),('<ButtonRelease-1>',1110)]:
            window.canvas.event_generate(kind,x=round(x),y=round(y),time=stamp)
            self.root.update()
        self.assertEqual(window.device_tabs.select(),str(window.config_panel))
        self.assertEqual(window.nodes.selection(),('PC1',));self.assertEqual(window.manifest(),original)


    def test_web_apply_synchronizes_real_native_form_without_backend_launch(self):
        from network_labs.appliances.web_management import NativeDeviceAPI
        window=self.window;api=NativeDeviceAPI(window);state=api.dispatch('state',{'node':'PC1'})
        with patch('network_labs.appliances.ui.launch_terminal') as launch:
            api.dispatch('apply',{'node':'PC1','revision':state['revision'],'name':'BROWSER1','port':'eth0','address':'192.168.10.44/24','gateway':'192.168.10.1','enabled':True})
            self.root.update();self.assertEqual(window.nodes.selection(),('BROWSER1',))
            self.assertEqual(window.config_vars['address'].get(),'192.168.10.44/24')
            self.assertEqual(window.config_vars['name'].get(),'BROWSER1');launch.assert_not_called()

    def test_access_security_template_creates_only_unobserved_access_ports(self):
        from network_labs.appliances import ui, ui_project
        with patch.object(ui.filedialog, 'askdirectory', return_value='/tmp/rootfs'), \
                patch.object(ui_project.simpledialog, 'askstring', return_value='Secure-access'), patch.object(ui,
                                                                                                               'launch_terminal') as launch:
            self.assertTrue(self.window.new_campus(security=True));self.root.update()
            spec=self.window.manifest();self.assertEqual(spec['name'],'Secure-access');self.assertEqual(len(spec['nodes']),5)
            switch=next(n for n in spec['nodes'] if n['role']=='switch')
            self.assertTrue(all(p=={'mode':'access','vlan':10} for p in switch['switchports'].values()))
            self.assertFalse(self.window.states)
            launch.assert_not_called()

    def test_native_console_requires_observed_oci_and_keeps_draft(self):
        from network_labs.appliances import ui
        window=self.window;window.choose_node('PC1');original=window.manifest()
        with patch.object(ui,'launch_terminal') as launch,patch.object(window,'error'):
            self.assertFalse(window.open_console())
            launch.assert_not_called()
            window.states={'PC1':{'status':'running'}};window.select_node()
            self.assertTrue(window.open_console())
            self.assertEqual(launch.call_args.args[0][-3:],[window.view_lab,'PC1','oci'])
            self.assertEqual(window.manifest(),original)
            window.pending={'action':'stop'};self.assertFalse(window.open_console());window.pending=None
            window.view_lab='foreign';self.assertFalse(window.open_console())
        window.load_spec(original);window.choose_node('PC1');window.device_tabs.select(window.console_panel)
        window.activity.delete(*window.activity.get_children());self.root.update()
        self.assertIn('disabled',window.console_button.state())
        if os.environ.get('NETWORK_LABS_GUI_SCREENSHOTS')=='1':
            from PIL import ImageGrab
            w=window.window
            ImageGrab.grab(bbox=(w.winfo_rootx(),w.winfo_rooty(),w.winfo_rootx()+w.winfo_width(),w.winfo_rooty()+w.winfo_height())).save('/tmp/native-console-local.png')

    def test_native_capture_form_bounds_selection_and_clean_preview(self):
        from network_labs.appliances import ui
        window=self.window;window.choose_node('PC1');original=window.manifest()
        with tempfile.TemporaryDirectory() as folder,patch.object(ui,'launch_terminal') as launch,patch.object(window,'error'),patch.object(ui.filedialog,'asksaveasfilename',return_value=str(Path(folder)/'capture.pcap')) as choose:
            self.assertFalse(window.open_capture());choose.assert_not_called()
            window.states={'PC1':{'status':'running'}};window.select_node()
            window.capture_seconds.set('61');self.assertFalse(window.open_capture());choose.assert_not_called()
            window.capture_seconds.set('3');window.capture_filter.set('icmp')
            self.assertTrue(window.open_capture());self.assertEqual(launch.call_args.args[0][-7:],[window.view_lab,'PC1','eth0',str(Path(folder)/'capture.pcap'),'3','1000','icmp'])
            self.assertEqual(window.manifest(),original)
            window.capture_interface.set('host0');self.assertFalse(window.open_capture())
            window.pending={'action':'stop'};self.assertFalse(window.open_capture());window.pending=None
        window.load_spec(original);window.choose_node('PC1');window.device_tabs.select(window.capture_panel)
        window.activity.delete(*window.activity.get_children());self.root.update()
        self.assertIn('disabled',window.capture_button.state())
        if os.environ.get('NETWORK_LABS_GUI_SCREENSHOTS')=='1':
            from PIL import ImageGrab
            w=window.window
            ImageGrab.grab(bbox=(w.winfo_rootx(),w.winfo_rooty(),w.winfo_rootx()+w.winfo_width(),w.winfo_rooty()+w.winfo_height())).save('/tmp/native-capture-local.png')
