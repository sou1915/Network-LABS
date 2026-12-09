"""The review check reads the lines a change adds where they are on disk, committed or not."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import check_added_lines  # noqa: E402


class AddedLinesTest(unittest.TestCase):
    def test_lines_added_on_disk_are_numbered_as_on_disk_after_a_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            git = lambda *words: subprocess.run(['git', '-C', folder, '-c', 'user.name=t', '-c', 'user.email=t@t', *words],
                                                check=True, capture_output=True)
            source = Path(folder, 'lab.py')
            source.write_text('def old():\n    if True: return 1\n')
            git('init', '-q', '-b', 'main')
            git('add', 'lab.py')
            git('commit', '-q', '-m', 'base')
            git('checkout', '-q', '-b', 'work')
            source.write_text('def old():\n    if True: return 1\n\n\ndef new():\n    return 2\n')
            git('commit', '-q', '-am', 'new')
            # Not committed yet: three lines above the committed ones move them down.
            source.write_text('def first():\n    return 0\n\n\n' + source.read_text())
            here = Path.cwd()
            try:
                os.chdir(folder)
                added = check_added_lines.added_lines('main')
            finally:
                os.chdir(here)
            self.assertEqual(added, {'lab.py': {1, 2, 3, 4, 7, 8, 9, 10}})
            self.assertEqual(check_added_lines.problems(source.read_text(), added['lab.py']), [])


if __name__ == '__main__':
    unittest.main()
