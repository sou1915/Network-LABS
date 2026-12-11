"""The IPv4 settings typed in the PC form. As in Windows' dialog the subnet mask is typed in
dotted form; when it is left empty, the form offers the mask of the address's class."""

from __future__ import annotations

from ipaddress import IPv4Address, IPv4Interface, IPv4Network

FIELDS = ('address', 'mask', 'gateway', 'dns')


class FormError(ValueError):
    """A value the form cannot use; `code` says which (see PC_ERRORS)."""

    def __init__(self, code: str, **data) -> None:
        super().__init__(code)
        self.code = code
        self.data = data


def read_settings(values: dict[str, str]):
    """The address, gateway and DNS server typed in VALUES (each None when left empty)."""
    text = {key: values.get(key, '').strip() for key in FIELDS}
    address = None
    if text['address']:
        ip = _address(text['address'], 'address')
        if not text['mask']:
            raise FormError('mask-missing')
        address = IPv4Interface(f'{ip}/{_prefix(text["mask"])}')
    gateway = _address(text['gateway'], 'gateway') if text['gateway'] else None
    dns = _address(text['dns'], 'dns') if text['dns'] else None
    return address, gateway, dns


def _prefix(text: str) -> int:
    """The prefix length of a dotted subnet mask (Windows takes no other form)."""
    try:
        mask = IPv4Address(text)
        prefix = IPv4Network(f'0.0.0.0/{text}').prefixlen
    except ValueError:
        raise FormError('mask', value=text) from None
    if IPv4Network(f'0.0.0.0/{prefix}').netmask != mask:
        raise FormError('mask', value=text)  # 0.0.0.255 is a wildcard, not a mask
    return prefix


def _address(text: str, field: str) -> IPv4Address:
    try:
        return IPv4Address(text)
    except ValueError:
        raise FormError(field, value=text) from None


def classful_mask(text: str) -> str:
    """The mask of the class (A, B or C) of the address in TEXT; '' for any other address."""
    try:
        first = IPv4Address(text.strip()).packed[0]
    except ValueError:
        return ''
    if 1 <= first <= 126:
        return '255.0.0.0'
    if 128 <= first <= 191:
        return '255.255.0.0'
    if 192 <= first <= 223:
        return '255.255.255.0'
    return ''
