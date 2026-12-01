"""Pack signed Alpine APK payloads directly into a guest image without root."""
import gzip
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import tarfile
import tempfile


def payloads(packages):
    entries = {}
    hardlinks = {}
    kernel = None
    for apk in sorted(packages.glob('*.apk')):
        with tarfile.open(apk, 'r:gz', ignore_zeros=True) as tar:
            for member in tar:
                name = PurePosixPath(member.name)
                if not name.parts or name.parts[0].startswith('.'):
                    continue
                if name.is_absolute() or '..' in name.parts:
                    raise ValueError(f'Invalid guest path in {apk.name}')
                if name.parts[0] == 'boot':
                    if name.as_posix() == 'boot/vmlinuz-virt':
                        kernel = tar.extractfile(member).read()
                    continue
                path = name.as_posix()
                if member.isdir():
                    entries[path] = stat.S_IFDIR | member.mode, b''
                elif member.isreg():
                    entries[path] = stat.S_IFREG | member.mode, tar.extractfile(member).read()
                elif member.issym():
                    entries[path] = stat.S_IFLNK | 0o777, os.fsencode(member.linkname)
                elif member.islnk():
                    hardlinks[path] = member.linkname
    for name, source in hardlinks.items():
        entries[name] = entries[source]
    if not kernel:
        raise ValueError('linux-virt kernel missing from Alpine packages')
    # Device nodes are provided by devtmpfs at boot.
    for name in ('dev', 'sys', 'proc', 'run', 'tmp'):
        entries.setdefault(name, (stat.S_IFDIR | 0o755, b''))
    entries['init'] = 0o100755, Path(__file__).with_name('guest.sh').read_bytes()
    return kernel, entries


def build(packages, output):
    kernel, entries = payloads(packages)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        target = Path(tmp)
        with gzip.open(target / 'initrd.gz', 'wb', compresslevel=1) as archive:
            for inode, (name, (mode, data)) in enumerate([*sorted(entries.items()), ('TRAILER!!!', (0, b''))], 1):
                filename = os.fsencode(name) + b'\0'
                fields = (inode, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(filename), 0)
                header = b'070701' + ''.join(f'{n:08x}' for n in fields).encode() + filename
                archive.write(header + b'\0' * (-len(header) % 4))
                archive.write(data + b'\0' * (-len(data) % 4))
        (target / 'vmlinuz').write_bytes(kernel)
        for name in ('vmlinuz', 'initrd.gz'):
            os.replace(target / name, output / name)


if __name__ == '__main__':
    build(Path(sys.argv[1]), Path(sys.argv[2]))
