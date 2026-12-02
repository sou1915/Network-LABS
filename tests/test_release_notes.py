"""Release notes on a GitHub release page: relative links point into the repository at the release's tag."""
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from release_notes import LINK, absolute  # noqa: E402

REPO, TAG = 'owner/repo', 'v1.0.0'


class ReleaseNotesTest(unittest.TestCase):
    def test_relative_links_resolve_from_the_notes_folder(self):
        text = 'Status: [STATUS.md](STATUS.md). Licences: [notices](../THIRD_PARTY_NOTICES.md), [lan](LAN.md#vlans).'
        self.assertEqual(absolute(text, 'docs/RELEASE_NOTES_1.0.md', REPO, TAG),
                         'Status: [STATUS.md](https://github.com/owner/repo/blob/v1.0.0/docs/STATUS.md). '
                         'Licences: [notices](https://github.com/owner/repo/blob/v1.0.0/THIRD_PARTY_NOTICES.md), '
                         '[lan](https://github.com/owner/repo/blob/v1.0.0/docs/LAN.md#vlans).')

    def test_images_use_the_raw_file(self):
        self.assertEqual(absolute('![plan](img/plan.png "Le plan")', 'docs/N.md', REPO, TAG),
                         '![plan](https://github.com/owner/repo/raw/v1.0.0/docs/img/plan.png "Le plan")')

    def test_urls_anchors_and_paths_outside_stay(self):
        text = ('[site](https://example.com/a) [mail](mailto:a@example.com) [haut](#licence) [racine](/docs/x.md) '
                '[dehors](../../x.md)')
        self.assertEqual(absolute(text, 'docs/N.md', REPO, TAG), text)

    def test_the_real_notes_have_no_relative_link_left(self):
        root = Path(__file__).resolve().parents[1]
        for notes in sorted((root / 'docs').glob('RELEASE_NOTES_*.md')):
            result = subprocess.run([sys.executable, str(root / 'tools' / 'release_notes.py'),
                                     str(notes.relative_to(root)), REPO, TAG], cwd=root, capture_output=True,
                                    text=True, check=True).stdout
            targets = [m.group(3) for m in LINK.finditer(result)]
            self.assertTrue(targets, notes.name)
            self.assertTrue(all(t.startswith(('https://', 'http://', 'mailto:', '#')) for t in targets), targets)
            for target in targets:
                prefix = f'https://github.com/{REPO}/blob/{TAG}/'
                if target.startswith(prefix):  # each link names a file that exists in the repository
                    self.assertTrue((root / target[len(prefix):].split('#')[0]).exists(), target)


if __name__ == '__main__':
    unittest.main()
