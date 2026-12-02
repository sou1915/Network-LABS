"""The release notes as GitHub shows them on a release page: links that point into the repository at the release's tag.

A release page has no folder, so a link written for the file in docs/ (« [STATUS.md](STATUS.md) »,
« [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) ») leads nowhere there. Each relative link becomes
https://github.com/OWNER/REPO/blob/TAG/PATH (images: /raw/), resolved from the notes file's folder; full URLs, mail
links and anchors in the page stay as they are.

Usage: python3 tools/release_notes.py NOTES.md OWNER/REPO TAG   (prints the notes to standard output)
"""
import posixpath
import re
import sys

LINK = re.compile(r'(!?)\[([^\]]*)\]\(([^)\s]+)((?:\s+"[^"]*")?)\)')


def absolute(text, notes_path, repository, tag):
    folder = posixpath.dirname(notes_path)

    def replace(match):
        image, label, target, title = match.groups()
        if re.match(r'[a-z][a-z0-9+.-]*:', target, re.I) or target.startswith(('#', '/')):
            return match.group(0)  # a full URL, a mail link, an anchor on the page, a path from the site's root
        path, _, anchor = target.partition('#')
        resolved = posixpath.normpath(posixpath.join(folder, path))
        if resolved.startswith('..'):
            return match.group(0)  # outside the repository: left alone
        kind = 'raw' if image else 'blob'
        url = f'https://github.com/{repository}/{kind}/{tag}/{resolved}' + (f'#{anchor}' if anchor else '')
        return f'{image}[{label}]({url}{title})'
    return LINK.sub(replace, text)


def main(arguments):
    if len(arguments) != 3:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    notes, repository, tag = arguments
    with open(notes, encoding='utf-8') as source:
        sys.stdout.write(absolute(source.read(), notes, repository, tag))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
