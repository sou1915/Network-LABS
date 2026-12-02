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


if __name__ == '__main__':
    unittest.main()
