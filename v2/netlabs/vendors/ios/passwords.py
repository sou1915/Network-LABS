"""How IOS stores passwords: type 5 (MD5-crypt) for `enable secret`, type 7 under
`service password-encryption`."""

from __future__ import annotations

import hashlib
import re
import random

_ITOA64 = './0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
_TYPE7_KEY = b'dsfd;kfoA,.iyewrkldJKDHSUBsgvca69834ncxv9873254k;fg87'


def md5_crypt(password: str, salt: str) -> str:
    """The FreeBSD MD5 crypt that IOS uses for type 5: $1$salt$hash."""
    secret, salt_bytes, magic = password.encode(), salt.encode()[:8], b'$1$'
    alternate = hashlib.md5(secret + salt_bytes + secret).digest()
    material = secret + magic + salt_bytes
    for left in range(len(secret), 0, -16):
        material += alternate[:min(16, left)]
    length = len(secret)
    while length:
        material += b'\0' if length & 1 else secret[:1]
        length >>= 1
    digest = hashlib.md5(material).digest()
    for round_ in range(1000):
        step = secret if round_ & 1 else digest
        if round_ % 3:
            step += salt_bytes
        if round_ % 7:
            step += secret
        step += digest if round_ & 1 else secret
        digest = hashlib.md5(step).digest()
    encoded = ''
    for a, b, c in ((0, 6, 12), (1, 7, 13), (2, 8, 14), (3, 9, 15), (4, 10, 5)):
        encoded += _to64(digest[a] << 16 | digest[b] << 8 | digest[c], 4)
    encoded += _to64(digest[11], 2)
    return f'$1${salt}${encoded}'


def _to64(value: int, count: int) -> str:
    text = ''
    for _ in range(count):
        text += _ITOA64[value & 0x3F]
        value >>= 6
    return text


def type5(password: str, rng: random.Random) -> str:
    salt = ''.join(rng.choice(_ITOA64) for _ in range(4))
    return md5_crypt(password, salt)


def check_type5(password: str, hashed: str) -> bool:
    salt = hashed.split('$')[2]
    return md5_crypt(password, salt) == hashed


def type7(password: str, seed: int) -> str:
    """Cisco's reversible type 7: a two-digit seed, then each byte XOR the fixed key, in hex."""
    out = f'{seed:02d}'
    for index, byte in enumerate(password.encode()):
        out += f'{byte ^ _TYPE7_KEY[(seed + index) % len(_TYPE7_KEY)]:02X}'
    return out


def reveal7(encoded: str) -> str:
    seed = int(encoded[:2])
    data = bytes.fromhex(encoded[2:])
    key = _TYPE7_KEY
    return bytes(b ^ key[(seed + i) % len(key)] for i, b in enumerate(data)).decode()


_TYPE5 = re.compile(r'\$1\$[./0-9A-Za-z]{1,8}\$[./0-9A-Za-z]{22}')
_TYPE7 = re.compile(r'(0\d|1[0-5])([0-9A-Fa-f]{2})*')


def is_type5(text: str) -> bool:
    """Whether TEXT is an MD5-crypt hash IOS takes after `enable secret 5`."""
    return _TYPE5.fullmatch(text) is not None


def is_type7(text: str) -> bool:
    """Whether TEXT is type 7 text IOS can read back."""
    if _TYPE7.fullmatch(text) is None:
        return False
    try:
        reveal7(text)
    except UnicodeDecodeError:
        return False
    return True
