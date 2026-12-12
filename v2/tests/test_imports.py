"""Every module imports on its own, whatever came before it.

A cycle between modules breaks only the import that enters it from the wrong side: the app
once failed to start that way while the tests, importing in another order, passed.
"""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# run in a fresh interpreter: each module imported after forgetting every module of the lab
SCRIPT = '''
import importlib, sys
for name in sys.argv[1:]:
    for loaded in [key for key in sys.modules if key.split('.')[0] == 'netlabs']:
        del sys.modules[loaded]
    try:
        importlib.import_module(name)
    except Exception as error:
        print(f'{name}: {error!r}')
'''


def modules() -> list[str]:
    names = []
    for path in sorted((ROOT / 'netlabs').rglob('*.py')):
        parts = path.relative_to(ROOT).with_suffix('').parts
        if parts[-1] == '__main__':  # it starts the app
            continue
        names.append('.'.join(parts[:-1] if parts[-1] == '__init__' else parts))
    return names


class ImportTest(unittest.TestCase):
    def test_every_module_imports_alone(self):
        names = modules()
        if importlib.util.find_spec('_tkinter') is None:  # a Python without Tk
            names = [name for name in names if not name.startswith('netlabs.ui')]
        run = subprocess.run([sys.executable, '-c', SCRIPT, *names], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual((run.returncode, run.stderr), (0, ''))
        self.assertEqual(run.stdout, '')


if __name__ == '__main__':
    unittest.main()
