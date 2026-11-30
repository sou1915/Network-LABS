"""Build the experiment's private guest image and transfer node disks."""
import errno
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess

from network_labs.appliances.guest_image import INIT, build


# The host sends one line on the private serial console after boot or resume.
# Leave both ports down until the clone has its own hostname and port MACs.
BOOTSTRAP = """set +x
/bin/busybox sync
exec 3</dev/ttyS0
echo NL_COW_WAITING
read -r name mac0 mac1 nonce <&3
exec 3<&-
/bin/busybox hostname "$name"
/bin/busybox ip link set eth0 address "$mac0"
/bin/busybox ip link set eth1 address "$mac1"
printf '%s' "$nonce" > /dev/urandom
printf '%s %s %s\\n' "$name" "$mac0" "$mac1" > /etc/cow-identity
/bin/busybox sync
exec /bin/busybox init
"""


def image(busybox, directory):
    disk = directory / 'base.ext4'
    build(busybox, disk, with_agent=True)
    init = directory / 'cow-init'
    init.write_text(INIT.removesuffix('exec /bin/busybox init\n') + BOOTSTRAP)
    init.chmod(0o755)
    result = subprocess.run(['debugfs', '-w', '-R', 'write cow-init /sbin/cow-init', disk],
                            cwd=directory, capture_output=True, check=True)
    actual = subprocess.check_output(['debugfs', '-R', 'cat /sbin/cow-init', disk], stderr=subprocess.DEVNULL)
    if actual != init.read_bytes():
        raise RuntimeError(f'Guest bootstrap installation failed: {result.stderr!r}')
    return disk


def private_disk(source, target):
    """Create a distinct inode, even when the filesystem lacks reflinks."""
    with source.open('rb') as src, target.open('xb') as dst:
        try:
            fcntl.ioctl(dst, 0x40049409, src.fileno())  # Linux FICLONE
            return 'reflink'
        except OSError as error:
            if error.errno not in (errno.EOPNOTSUPP, errno.EXDEV, errno.ENOTTY, errno.EINVAL):
                raise
        shutil.copyfileobj(src, dst)
    return 'copy'


def digest(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def pss_kib(pid, proc=Path('/proc')):
    fields = (proc / str(pid) / 'smaps_rollup').read_text().splitlines()
    return next(int(line.split()[1]) for line in fields if line.startswith('Pss:'))


def snapshot_mapping(pid, memory):
    """Identify this exact backing inode in the running VMM and its mapping mode."""
    info = memory.stat()
    mapped_kib = shared_kib = 0
    matched = False
    for line in (Path('/proc') / str(pid) / 'smaps').read_text().splitlines():
        if re.match(r'^[0-9a-f]+-', line):
            _, perms, _, device, inode, *_ = line.split()
            major, minor = (int(n, 16) for n in device.split(':'))
            matched = int(inode) == info.st_ino and os.makedev(major, minor) == info.st_dev
            if matched and perms != 'rw-p':
                raise RuntimeError(f'Unexpected snapshot memory permissions: {perms}')
        elif matched:
            field, *values = line.split()
            if field == 'Size:':
                mapped_kib += int(values[0])
            elif field in ('Shared_Clean:', 'Shared_Dirty:'):
                shared_kib += int(values[0])
    if mapped_kib * 1024 != info.st_size:
        raise RuntimeError('VMM does not privately map the complete snapshot memory file')
    return {'mapped_kib': mapped_kib, 'resident_shared_kib': shared_kib}
