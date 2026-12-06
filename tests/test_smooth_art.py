"""Smooth drawing (smooth_art): on Linux Tk draws a canvas's lines, ovals and polygons with stepped edges, so the device
tiles, their icons and lights, the rail and tool icons and the rounded boxes are antialiased pictures, made in pure Python
at the size the zoom asks for, in the colours the window's design gives the shapes they stand for."""
import os
import struct
import unittest
from unittest.mock import patch
import zlib

from network_labs.appliances import smooth_art

SKYISH = (0., .5, 1.)
WHITE = (1., 1., 1.)


def pixels(png):
    """The RGBA pixels of a smooth_art PNG, row by row."""
    width, height = struct.unpack('!2I', png[16:24])
    data, position = b'', 8
    while position < len(png):
        length, kind = struct.unpack('!I', png[position:position + 4])[0], png[position + 4:position + 8]
        if kind == b'IDAT':
            data += png[position + 8:position + 8 + length]
        position += 12 + length
    rows, stride = zlib.decompress(data), 1 + 4 * width
    return [[tuple(rows[y * stride + 1 + 4 * x:y * stride + 5 + 4 * x]) for x in range(width)] for y in range(height)]


class PictureTest(unittest.TestCase):
    def test_a_rounded_rectangle_is_solid_inside_sharp_on_its_sides_and_soft_at_its_corners(self):
        png, width, height, x, y = smooth_art.render([('rect', (-20., -10., 20., 10., 6.), SKYISH, None, 0., ())])
        grid = pixels(png)
        self.assertEqual(grid[y][x], (0, 128, 255, 255))  # the middle: the fill itself
        self.assertEqual(grid[y][x - 20][3], 255)  # a side on a whole unit: whole pixels, no soft edge
        self.assertEqual(grid[y][x - 21][3], 0)
        corner = [grid[y - 10 + i][x - 20 + i][3] for i in range(4)]
        self.assertTrue(any(0 < alpha < 255 for alpha in corner), corner)  # the corner's curve: partly covered pixels

    def test_the_picture_is_made_at_the_zoom(self):
        shape = [('oval', (-8., -8., 8., 8.), SKYISH, None, 0., ())]
        normal, zoomed = smooth_art.render(shape, 1.), smooth_art.render(shape, 1.75)
        self.assertEqual(zoomed[1] - 4, round(1.75 * (normal[1] - 4)))  # (two pixels of room on each side)

    def test_a_fill_and_its_outline_meet_without_a_seam(self):
        png, width, height, x, y = smooth_art.render([('oval', (-10., -10., 10., 10.), SKYISH, WHITE, 2., ())])
        grid = pixels(png)
        inside = [grid[y + dy][x + dx][3] for dy in range(-8, 8) for dx in range(-8, 8) if (dx + .5) ** 2 + (dy + .5) ** 2 < 81]
        self.assertEqual(set(inside), {255})  # opaque up to the outline: the background never shows between the two

    def test_a_level_line_covers_whole_pixels(self):
        png, width, height, x, y = smooth_art.render([('line', (-10., .3, 10., .3), None, WHITE, 1., ())])
        column = [row[x][3] for row in pixels(png)]
        self.assertEqual(sorted(column)[-2:], [0, 255])  # one row, whole: hinted onto the pixel grid as fonts are
        self.assertEqual(column[y], 255)

    def test_a_one_pixel_outline_stays_one_sharp_pixel(self):
        png, width, height = smooth_art.box_picture(40, 12, 3., SKYISH, WHITE, 1.)
        grid = pixels(png)
        self.assertEqual(grid[0][20], (255, 255, 255, 255))  # the outline, inside the box's edge
        self.assertEqual(grid[1][20], (0, 128, 255, 255))  # then the fill: no blend between them
        self.assertEqual(grid[6][0], (255, 255, 255, 255))
        self.assertTrue(0 < grid[0][1][3] < 255)  # a corner, soft

    def test_tk_corners_become_the_matching_circle(self):
        # Tk's smooth corner: the parabola (-r/2, 0) -> (0, 0) -> (0, r/2) around the corner (0, 0); halfway it lies r/8
        # in from each side, where the circle of radius TK_CORNER r, tangent to both sides, passes.
        r = 16
        halfway = tuple(.25 * a + .5 * c + .25 * b for a, c, b in zip((-r / 2, 0), (0, 0), (0, r / 2)))
        self.assertEqual(halfway, (-r / 8, r / 8))
        self.assertAlmostEqual(r / 8, smooth_art.TK_CORNER * r * (1 - .5 ** .5), places=9)

    def test_arrow_heads_are_tks(self):
        # tkCanvLine.c with width 2 and shape (8, 10, 3): the tip stays, the line stops inside the head.
        head, points = smooth_art._arrow_head([0., 0., 100., 0.], 'last', 2., (8, 10, 3))
        self.assertEqual(head[:2], (100., 0.))
        self.assertAlmostEqual(head[3], -(3.001 + 1), places=3)  # the head's half width: shape C plus half the line
        self.assertLess(points[-2], 100)
        self.assertGreater(points[-2], 100 - 10)


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class CanvasTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.canvas = tk.Canvas(self.root, width=600, height=400, bg='#ffffff')

    def tearDown(self):
        self.root.destroy()

    def images(self, tag='all'):
        return [item for item in self.canvas.find_withtag(tag) if self.canvas.type(item) == 'image']

    def test_a_tile_is_two_pictures_its_glow_apart(self):
        from network_labs.appliances import studio_art
        studio_art.tile(self.canvas, 'router', 100, 100, 56, 'running', tags=('node', 'node:R1'))
        self.assertEqual(len(self.images()), 2)
        self.assertEqual(len(self.images('glow')), 1)  # the workbench lowers it under the cables
        self.assertEqual(len(self.images('node:R1')), 2)  # a drag moves both
        self.assertEqual(self.canvas.find_all(), tuple(self.images()))  # nothing else: no stepped shapes left

    def test_a_tile_follows_the_zoom(self):
        from network_labs.appliances import studio_art
        studio_art.tile(self.canvas, 'switch', 100, 100, 56, 'stopped', tags=('one',))
        studio_art.tile(self.canvas, 'switch', 100, 100, 56, 'stopped', tags=('two',), scale=1.5)
        one, two = (self.canvas.bbox(self.images(tag)[-1]) for tag in ('one', 'two'))
        self.assertAlmostEqual((two[2] - two[0]) / (one[2] - one[0]), 1.5, delta=.08)

    def test_icons_are_pictures(self):
        from network_labs.appliances import studio_art
        for name in ('topology', 'flag', 'gear', 'cable', 'trash', 'fit', 'refresh', 'search', 'minus', 'plus'):
            with self.subTest(icon=name):
                before = len(self.images())
                studio_art.icon(self.canvas, name, 50, 50, 24, '#2f5f86')
                self.assertEqual(len(self.images()), before + 1)

    def test_a_shape_it_cannot_draw_is_drawn_by_the_canvas(self):
        from network_labs.appliances import studio_art
        drawn = studio_art.pictures(self.canvas, lambda target: target.create_text(0, 0, text='x'), 10, 10, 1., [((), None)])
        self.assertFalse(drawn)
        self.assertEqual(self.canvas.find_all(), ())  # nothing half drawn: the caller draws it as before

    def test_a_box_is_a_picture_a_large_one_pieces_a_dashed_one_a_polygon(self):
        from network_labs.appliances.soft_widgets import rounded_box
        small = rounded_box(self.canvas, 1, 1, 120, 40, r=10, fill='#132131', outline='#23364a')
        self.assertEqual(self.canvas.type(small), 'image')
        large = rounded_box(self.canvas, 1, 1, 590, 390, r=12, fill='#ffffff', outline='#23364a')
        self.assertTrue(str(large).startswith('smooth-box-'))
        kinds = sorted(self.canvas.type(item) for item in self.canvas.find_withtag(large))
        self.assertEqual(kinds, ['image'] * 4 + ['line'] * 4 + ['rectangle'] * 2)  # corners, sides, middle
        dashed = rounded_box(self.canvas, 1, 1, 120, 40, r=10, fill='', outline='#23364a', dash=(3, 2))
        self.assertEqual(self.canvas.type(dashed), 'polygon')  # dashes: Tk's own
        hidden = rounded_box(self.canvas, 1, 1, 120, 40, r=10, fill='', outline='')
        self.assertEqual(self.canvas.type(hidden), 'polygon')  # an invisible hit box stays a shape

    def test_a_box_takes_new_colours(self):
        from network_labs.appliances.soft_widgets import rounded_box
        item = rounded_box(self.canvas, 1, 1, 120, 40, r=10, fill='#ffffff', outline='#bcdcf3', tags=('card-face',))
        before = self.canvas.itemcget(item, 'image')
        smooth_art.recolour(self.canvas, 'card-face', fill='#eef6fd', outline='#7fb2e8')
        self.assertNotEqual(self.canvas.itemcget(item, 'image'), before)

    def test_colours_follow_the_window_design(self):
        from network_labs.appliances import design
        with patch.object(self.tk.Misc, '_studio_options', object(), create=True):  # as under design.install
            png, width, height = smooth_art.box_picture(40, 20, 4., smooth_art.rgb(self.canvas, '#132131'), None, 0.)
        expected = design.tone('#132131', 'surface')
        self.assertEqual('#%02x%02x%02x' % pixels(png)[10][20][:3], expected)


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from network_labs.__main__ import App
        from network_labs.appliances import microvm
        from network_labs.appliances.spec import validate
        self.root = tk.Tk()
        self.root.geometry('1400x880')
        self.window = App(self.root).open_native_lab()
        self.window.load_spec(validate(microvm.router_chain_example('/k', '/d')))
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def widths(self):
        """The width of the first picture under each tag (a tile's glow, a cable's end, a port's name chip)."""
        canvas, widths = self.window.canvas, {}
        for tag in ('node:R1', 'link-end', 'port-label-bg'):
            item = next(item for item in canvas.find_withtag(tag) if canvas.type(item) == 'image')
            widths[tag] = int(canvas.tk.call('image', 'width', canvas.itemcget(item, 'image')))
        return widths

    def test_every_picture_on_the_drawing_is_made_at_the_zoom(self):
        window = self.window
        window.set_zoom(1.)
        normal = self.widths()
        window.set_zoom(1.5)
        zoomed = self.widths()
        for tag, width in normal.items():
            with self.subTest(tag=tag):  # canvas.scale moves a picture but never resizes it: each is made again
                self.assertGreater(zoomed[tag], 1.2 * width)

    def test_a_device_under_the_pointer_gets_a_ring_that_lets_the_pointer_through(self):
        window, canvas = self.window, self.window.canvas
        name = next(n for n in window.node_shapes if n not in window.nodes.selection())
        window.hover_node(name, True)
        ring = canvas.find_withtag('ring:' + name)
        self.assertEqual(len(ring), 1)
        self.assertEqual(canvas.itemcget(ring[0], 'state'), 'disabled')
        self.assertIn('node:' + name, canvas.gettags(ring[0]))  # it moves with the device
        window.hover_node(name, False)
        self.assertEqual(canvas.find_withtag('ring:' + name), ())


if __name__ == '__main__':
    unittest.main()
