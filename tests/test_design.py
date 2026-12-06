"""The workbench's sky design: every colour on the white and sky blue palette, the device tiles, and the workbench itself
(built in a separate process, as the application builds it): few buttons, the rest in menus."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from network_labs.appliances import design, studio_art

ROOT = Path(__file__).resolve().parents[1]


def bluish(colour):
    """White, or a colour whose blue leads: the palette has no grey, no green, no red."""
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return colour.lower() == '#ffffff' or blue > red and blue >= green


def luminance(colour):
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in channels]
    return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]


def contrast(a, b):
    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + .05) / (dark + .05)


class ToneTest(unittest.TestCase):
    """Every colour lands on the palette; the studio's colours, made for a dark window, turn around."""
    def test_greys_land_on_the_ramp_and_strong_colours_turn_sky_blue(self):
        self.assertEqual(design.tone('#ffffff', 'surface'), '#ffffff')
        self.assertEqual(design.tone('white', 'surface'), '#ffffff')
        self.assertTrue(bluish(design.tone('#111111', 'ink')))
        self.assertGreater(int(design.tone('#e8e8e8', 'surface')[5:7], 16), 0xf0)  # a light grey: a pale sky
        for strong in ('#2563eb', '#22c55e', '#ef4444', '#087fe9', '#f97316'):
            self.assertEqual(design.tone(strong, 'surface'), design.SKY)
            self.assertEqual(design.tone(strong, 'line'), design.SKY_LIGHT)
        self.assertEqual(design.tone(design.SKY, 'surface'), design.SKY)  # the palette passes unchanged

    def test_the_dark_window_turns_white_and_its_light_text_navy(self):
        self.assertEqual(design.tone(design.DARK['BG'], 'surface'), '#ffffff')
        self.assertGreater(int(design.tone(design.DARK['PANEL'], 'surface')[1:3], 16), 0xf0)
        self.assertLess(int(design.tone(design.DARK['TEXT'], 'ink')[1:3], 16), 0x30)

    def test_light_tints_become_pale_sky(self):
        tinted = design.tone('#e4f0ff', 'surface')
        self.assertTrue(bluish(tinted))
        self.assertGreater(int(tinted[1:3], 16), 0xe0)
        self.assertTrue(bluish(design.tone('#8a98aa', 'ink')))

    def test_widget_options_and_canvas_items_follow(self):
        options = design.convert(('-background', '#FFFFFF', '-foreground', '#172c43', '-padx', 4))
        self.assertEqual(options[1].lower(), '#ffffff')  # white, a palette colour: unchanged
        self.assertLess(int(options[3][1:3], 16), 0x40)  # a dark blue text: navy
        self.assertEqual(options[4:], ('-padx', 4))
        converted = design.convert(('-fill', '#3b82f6', '-outline', '#23364a', '-width', 2), item='rectangle')
        text = design.convert(('-fill', '#dbe7f3'), item='text')
        self.assertEqual(converted[1], design.SKY)
        self.assertEqual(converted[3], design.tone('#23364a', 'line'))
        self.assertLess(int(text[1][1:3], 16), 0x30)

    def test_the_palette_is_white_and_sky_and_reads_well(self):
        self.assertTrue(all(bluish(c) for c in design.COLOURS.values()))
        self.assertTrue(all(bluish(c) for c in design._flat(design.CANVAS.values())))
        self.assertGreaterEqual(contrast(design.NAVY, '#ffffff'), 7)  # text
        self.assertGreaterEqual(contrast(design.SLATE, '#ffffff'), 4.5)  # secondary text
        self.assertGreaterEqual(contrast(design.SKY, '#ffffff'), 4.5)  # white text on the main buttons and tiles
        self.assertGreaterEqual(contrast(design.SKY_LIGHT, design.CANVAS['background']), 3)  # cables on the canvas


class TileTest(unittest.TestCase):
    def test_server_tiles_for_server_models_dmz_hosts_and_srv_names(self):
        models = {'srv': {'presentation': 'server'}, 'pc': {'presentation': 'host'}}
        self.assertEqual(studio_art.kind_of({'name': 'A', 'role': 'host', 'model': 'srv'}, models=models), 'server')
        self.assertEqual(studio_art.kind_of({'name': 'B', 'role': 'host', 'model': 'pc'}, dmz={'B'}, models=models), 'server')
        self.assertEqual(studio_art.kind_of({'name': 'srv2', 'role': 'host'}), 'server')
        self.assertEqual(studio_art.kind_of({'name': 'PC1', 'role': 'host', 'model': 'pc'}, models=models), 'host')
        self.assertEqual(studio_art.kind_of({'name': 'R1', 'role': 'router'}), 'router')


MONO_WORKBENCH = r'''
import json, tkinter as tk
from types import SimpleNamespace
from network_labs.appliances.spec import example
from network_labs.appliances.ui import ApplianceWindow
root = tk.Tk()
root.geometry('1400x880')
window = ApplianceWindow(SimpleNamespace(root=root, pause=lambda: None), embedded=True)
window.load_spec(example('/tmp/rootfs'))
root.update()
report = {'panes': len(window.content.panes()),  # the library is gone: the topology and log column, then the device panel
          'library_hidden': [str(p) for p in window.content.master.panes()] == [str(window.content), str(window.device_panel)],
          'tiles': len(window.canvas.find_withtag('glow')) > 0}
names = [n['name'] for n in window.graph['nodes']]
window.draw(window.graph, {name: {'status': 'running'} for name in names})
root.update()
report['chip'] = window.studio_chip.cget('text')
report['button'] = (window.start_button.cget('text'), str(window.start_button.cget('style')))
canvas = window.canvas
colours = set()
for item in canvas.find_all():
    for option in ('fill', 'outline'):
        try:
            value = canvas.itemcget(item, option)
        except tk.TclError:
            continue
        if value.startswith('#'):
            colours.add(value.lower())


def opaque(png):
    """The colours of a picture's opaque pixels (smooth_art's PNG: RGBA rows, no filter)."""
    import struct, zlib
    width, height = struct.unpack('!2I', png[16:24])
    data, position = b'', 8
    while position < len(png):
        length, kind = struct.unpack('!I', png[position:position + 4])[0], png[position + 4:position + 8]
        data += png[position + 8:position + 8 + length] if kind == b'IDAT' else b''
        position += 12 + length
    rows, stride = zlib.decompress(data), 1 + 4 * width
    return {'#%02x%02x%02x' % tuple(rows[y * stride + 1 + 4 * x:y * stride + 4 + 4 * x]) for y in range(height)
            for x in range(width) if rows[y * stride + 4 + 4 * x] == 255}


pictures = {str(image): png for png, image in canvas.__dict__.get('_smooth_images', {}).items()}
shown = [pictures[str(canvas.itemcget(item, 'image'))] for item in canvas.find_all() if canvas.type(item) == 'image'
         and str(canvas.itemcget(item, 'image')) in pictures]
report['pictures'] = len(shown)  # the tiles, the lights, the chips: smooth pictures
for png in shown:
    colours |= opaque(png)
report.update(canvas=canvas.cget('background'), panel=window.device_panel.cget('background'), colours=sorted(colours),
              rail=sorted(window.rail_buttons), tools=[tool[0] for tool in window.TOOLS],
              actions=[str(w.cget('text')) for w in window.overview_actions['cli'].master.grid_slaves(row=0)][::-1],
              tab_strip=window.device_tabs.cget('style'), device_list=window.nodes.winfo_ismapped())
window.draw(window.graph, {})
report['button_stopped'] = window.start_button.cget('text')
window.toggle_log()
report['log_panes'] = len(window.content.panes())
window.choose_mode('live')
root.update()
report['dock_in_live'] = window.device_dock.winfo_ismapped()
window.choose_mode('design')
root.update()
report['dock_in_design'] = window.device_dock.winfo_ismapped()
report['log_after_design'] = window.log_shown
window.show_dock_category('Switches')
report['switch_cards'] = len(window.dock_strip.find_withtag('card0-face'))
window.dock_search.set('zzz-nothing')
report['search_empty'] = len(window.dock_strip.find_withtag('card0'))
window.dock_search.set('')
window.tool_mode.set('cable')
report['tool_bar'] = window.tool_bar.winfo_ismapped()
window.tabs.select(window.missions_tab)
root.update()
report['page'] = window.studio_page.get()
report['missions_active'] = window.rail_buttons['missions'].active
window.device_tabs.select(window.config_panel)
root.update()
report['back_shown'] = window.device_back.winfo_ismapped()
report['page_with_form'] = window.studio_page.get()  # the device panel shows beside the canvas only
window.device_tabs.select(window.device_tabs.tabs()[0])
root.update()
report['back_after'] = window.device_back.winfo_ismapped()
print('REPORT ' + json.dumps(report))
root.destroy()
'''


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI requires X display')
class WorkbenchTest(unittest.TestCase):
    def test_the_workbench_in_sky_blue_with_few_buttons(self):
        environment = dict(os.environ, PYTHONPATH=str(ROOT))
        result = subprocess.run([sys.executable, '-c', MONO_WORKBENCH], cwd=ROOT, env=environment, capture_output=True, text=True,
                                timeout=120)
        line = next((l for l in result.stdout.splitlines() if l.startswith('REPORT ')), None)
        self.assertIsNotNone(line, result.stderr[-3000:])
        report = json.loads(line[7:])
        self.assertEqual(report['rail'], ['missions', 'topology'])  # two pages; the JSON editor and tools are in ⚙
        self.assertEqual(report['tools'], ['cable', 'delete', 'fit'])  # Escape ends a cable, the wheel zooms
        self.assertEqual(report['actions'], ['⌨  Terminal', '↗  Gestion web', '⋯'])  # the rest of a device's actions: « ⋯ »
        self.assertEqual(report['tab_strip'], 'Calm.TNotebook')  # no tab strip on the device panel
        self.assertFalse(report['device_list'])  # the canvas shows the devices
        self.assertTrue(report['back_shown'])  # a form opened from « ⋯ »: a way back to the overview
        self.assertEqual(report['page_with_form'], '/  Topologie')  # opened from another page: back to the canvas
        self.assertFalse(report['back_after'])
        self.assertEqual(report['panes'], 1)  # the log is hidden until asked
        self.assertTrue(report['library_hidden'])  # the device dock replaces the library
        self.assertTrue(report['tiles'])
        self.assertTrue(report['chip'].startswith('●  En marche'))
        self.assertEqual(report['button'], ['■  Arrêter le lab', 'Studio.Stop.TButton'])
        self.assertEqual(report['button_stopped'], '▶  Démarrer le lab')
        self.assertEqual(report['log_panes'], 2)
        self.assertFalse(report['dock_in_live'])
        self.assertTrue(report['dock_in_design'])
        self.assertFalse(report['log_after_design'])
        self.assertEqual(report['switch_cards'], 1)
        self.assertEqual(report['search_empty'], 0)
        self.assertTrue(report['tool_bar'])
        self.assertEqual(report['page'], '/  Scénarios')
        self.assertTrue(report['missions_active'])
        self.assertEqual(report['canvas'], design.CANVAS['background'])
        self.assertEqual(report['panel'], '#ffffff')
        self.assertGreater(report['pictures'], 8)  # drawn smooth (smooth_art), the tiles' colours read from their pixels
        self.assertIn(design.SKY, report['colours'])  # sky blue tiles
        self.assertIn(design.SKY_LIGHT, report['colours'])  # and cables
        self.assertTrue(all(bluish(c) for c in report['colours']), report['colours'])  # no grey, green or red


if __name__ == '__main__':
    unittest.main()
