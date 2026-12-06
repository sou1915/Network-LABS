"""Moving a device on the canvas stays smooth: the grid is a few dozen items (not one per dot), a drag moves the device and
straight « rubber bands » to its neighbours and its Internet cloud (its routed cables step aside until the drop), a lab's
answer arriving mid-drag waits for the drop, and the project the editor holds is validated once per text."""
import os
import unittest


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class CanvasDragTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from network_labs.__main__ import App
        from network_labs.appliances import microvm, topology_edit
        from network_labs.appliances.spec import validate
        self.root = tk.Tk()
        self.root.geometry('1400x880')
        self.window = App(self.root).open_native_lab()
        lab = microvm.router_chain_example('/k', '/d')
        next(n for n in lab['nodes'] if n['name'] == 'R2')['interfaces']['eth2'] = '10.250.0.2/24'
        self.window.load_spec(topology_edit.set_external(validate(lab), 'R2', 'eth2', 'nat', '10.250.0.1/24'))
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def event(self, x, y):
        canvas = self.window.canvas
        return type('Event', (), {'x': x - canvas.canvasx(0), 'y': y - canvas.canvasy(0), 'state': 0})()

    def visible(self, tag):
        canvas = self.window.canvas
        return [item for item in canvas.find_withtag(tag) if canvas.itemcget(item, 'state') != 'hidden']

    def test_the_device_card_counts_one_port_in_the_singular(self):
        window = self.window
        window.nodes.selection_set('VM2')  # a PC: one port, cabled to R1
        window.refresh_overview(next(n for n in window.graph['nodes'] if n['name'] == 'VM2'))
        self.assertTrue(window.selected_details.get().startswith('1 port · 1 câblé · micro-VM'))
        chips = [window.overview_header.itemcget(item, 'text') for item in window.overview_header.find_all()
                 if window.overview_header.type(item) == 'text']
        self.assertIn('1 port', chips)

    def test_the_grid_is_a_few_lines_not_a_canvas_item_per_dot(self):
        canvas = self.window.canvas
        self.assertLess(len(canvas.find_withtag('grid')), 120)
        self.assertLess(len(canvas.find_all()), 400)

    def test_a_drag_moves_rubber_bands_and_the_drop_draws_the_cables_again(self):
        window, canvas = self.window, self.window.canvas
        links = [index for index, (a, b) in enumerate(window.graph['links']) if 'R2' in (a[0], b[0])]
        x, y = [v * window.zoom for v in window.drawn_positions['R2']]
        window.node_pressed(self.event(x, y), 'R2')
        for step in range(1, 6):
            window.drag_node(self.event(x + 10 * step, y + 8 * step))
        self.assertEqual(len(canvas.find_withtag('rubber-band')), len(links) + 1)  # its two cables and its Internet cloud
        for index in links:
            self.assertEqual(self.visible('link:' + str(index)), [])  # the routed cable, its labels and lights step aside
        band = canvas.find_withtag('rubber-band')[0]
        self.assertEqual([round(v) for v in canvas.coords(band)[:2]], [round(x + 50), round(y + 40)])  # it follows the device
        window.draw(window.graph, {'R1': {'status': 'running'}})  # a lab's answer mid-drag: kept for the drop
        self.assertEqual(len(canvas.find_withtag('rubber-band')), len(links) + 1)
        window.drop_node(self.event(x + 50, y + 40))
        self.root.update()
        self.assertEqual(canvas.find_withtag('rubber-band'), ())
        self.assertTrue(all(self.visible('link:' + str(index)) for index in links))
        self.assertEqual(window.states, {'R1': {'status': 'running'}})  # the answer that waited
        self.assertEqual([round(v) for v in window.positions['R2']], [round(x / window.zoom + 50), round(y / window.zoom + 40)])

    def test_the_project_is_validated_once_per_text_and_handed_out_as_a_copy(self):
        from unittest.mock import patch
        window = self.window
        from network_labs.appliances import spec
        with patch('network_labs.appliances.ui.validate', wraps=spec.validate) as validate:
            first, second = window.manifest(), window.manifest()
        self.assertEqual(validate.call_count, 0)  # validated when the project was loaded, not again for the same text
        self.assertEqual(first, second)
        first['nodes'][0]['name'] = 'changed'
        self.assertNotEqual(window.manifest()['nodes'][0]['name'], 'changed')  # a copy: the cache cannot be edited by a caller


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class CanvasCablesTest(unittest.TestCase):
    """Straight cables, port names on demand, captions clear of the devices, and a small lab centred in the view."""
    def setUp(self):
        import tkinter as tk
        from network_labs.__main__ import App
        from network_labs.appliances import microvm
        self.root = tk.Tk()
        self.root.geometry('1400x880')
        self.window = App(self.root).open_native_lab()
        self.window.load_spec(microvm.router_on_a_stick_example('/k', '/d'))
        self.root.update()
        self.window.fit_view()
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def shown(self, tag):
        canvas = self.window.canvas
        return {canvas.itemcget(item, 'text') for item in canvas.find_withtag(tag)
                if canvas.type(item) == 'text' and canvas.itemcget(item, 'state') != 'hidden'}

    def test_zoomed_far_out_only_the_names_stay(self):
        """A docked terminal made tall leaves the drawing about 66 %: the models, addresses and cable captions, at their
        smallest font, would run over each other; they hide (a caption with its pill) and come back when zoomed in."""
        window, canvas = self.window, self.window.canvas
        names = {node['name'] for node in window.graph['nodes']}
        details = self.shown('detail')
        self.assertTrue(details and not details & names, details)  # the models and addresses, a « trunk » caption
        self.assertEqual(self.shown('node') - details, names)
        window.set_zoom(.66)
        self.root.update()
        self.assertEqual(self.shown('node'), names)
        self.assertEqual({canvas.itemcget(item, 'state') for item in canvas.find_withtag('link-caption')}, {'hidden'})
        window.set_zoom(.8)
        self.root.update()
        self.assertEqual(self.shown('detail'), details)

    def test_cables_are_straight(self):
        canvas = self.window.canvas
        lines = [canvas.coords(item) for item in canvas.find_withtag('link') if canvas.type(item) == 'line']
        self.assertEqual(len(lines), len(self.window.graph['links']))
        self.assertTrue(all(len(points) == 4 for points in lines), lines)

    def test_port_names_show_on_demand(self):
        window = self.window
        window.choose_node('VM1')
        self.root.update()
        self.assertEqual(self.shown('port-label'), {'eth0'})  # the selected PC's own port only
        window.choose_node('SW1')
        self.root.update()
        self.assertEqual(self.shown('port-label'), {'eth0', 'eth1', 'eth2'})
        window.hover_link(0)  # the cable under the pointer: both its ends
        a, b = window.graph['links'][0]
        self.assertTrue({a[1], b[1]} <= self.shown('port-label'))
        window.hover_link(None)
        window.choose_node('VM1')
        window.tool_mode.set('cable')  # cabling: every port
        self.assertEqual(len(self.shown('port-label')), len({p for link in window.graph['links'] for _, p in link}))
        window.tool_mode.set('select')
        self.assertEqual(self.shown('port-label'), {'eth0'})
        window.always_port_names.set(True)
        window.show_port_labels()
        self.assertGreater(len(self.shown('port-label')), 1)

    def test_a_caption_keeps_out_of_the_devices(self):
        canvas = self.window.canvas
        caption = next(item for item in canvas.find_withtag('link-caption') if canvas.type(item) == 'text'
                       and 'Trunk' in canvas.itemcget(item, 'text'))
        x1, y1, x2, y2 = canvas.bbox(caption)
        titles = [canvas.bbox(item) for item in canvas.find_withtag('node') if canvas.type(item) == 'text']
        self.assertFalse(any(x1 < b[2] and x2 > b[0] and y1 < b[3] and y2 > b[1] for b in titles))

    def test_a_small_lab_is_centred(self):
        canvas = self.window.canvas
        x1, y1, x2, y2 = canvas.bbox('node')
        view_x = canvas.canvasx(canvas.winfo_width() / 2)
        self.assertLess(abs((x1 + x2) / 2 - view_x), 40)


if __name__ == '__main__':
    unittest.main()
