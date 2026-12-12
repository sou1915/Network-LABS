"""Real probes on Windows, through IcmpSendEcho (iphlpapi.dll), as Windows's own ping and
tracert send them: no administrator rights needed. The reply's Status says what came back,
and its Address who sent it (the destination, or the router where the TTL ran out)."""

from __future__ import annotations

import ctypes
import socket
import struct
import sys
from ctypes import wintypes
from ipaddress import IPv4Address

from .probes import (ERROR, EXCEEDED, REPLY, TIMEOUT, UNREACHABLE, Answer, Prober,
                     echo_request)

# IP_STATUS values (ipexport.h)
STATUS = {
    0: (REPLY, 0),  # IP_SUCCESS
    11002: (UNREACHABLE, 0),  # IP_DEST_NET_UNREACHABLE
    11003: (UNREACHABLE, 1),  # IP_DEST_HOST_UNREACHABLE
    11004: (UNREACHABLE, 2),  # IP_DEST_PROT_UNREACHABLE
    11005: (UNREACHABLE, 3),  # IP_DEST_PORT_UNREACHABLE
    11010: (TIMEOUT, 0),  # IP_REQ_TIMED_OUT
    11013: (EXCEEDED, 0),  # IP_TTL_EXPIRED_TRANSIT
    11014: (EXCEEDED, 1),  # IP_TTL_EXPIRED_REASSEM
}


class IpOptionInformation(ctypes.Structure):
    _fields_ = [('Ttl', ctypes.c_ubyte), ('Tos', ctypes.c_ubyte), ('Flags', ctypes.c_ubyte),
                ('OptionsSize', ctypes.c_ubyte), ('OptionsData', ctypes.c_void_p)]


class IcmpEchoReply(ctypes.Structure):
    _fields_ = [('Address', ctypes.c_uint32), ('Status', ctypes.c_uint32),
                ('RoundTripTime', ctypes.c_uint32), ('DataSize', ctypes.c_uint16),
                ('Reserved', ctypes.c_uint16), ('Data', ctypes.c_void_p),
                ('Options', IpOptionInformation)]


def _library():
    library = ctypes.WinDLL('iphlpapi.dll', use_last_error=True)
    library.IcmpCreateFile.restype = wintypes.HANDLE
    library.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
    library.IcmpSendEcho.restype = wintypes.DWORD
    library.IcmpSendEcho.argtypes = [wintypes.HANDLE, ctypes.c_uint32, ctypes.c_void_p,
                                     wintypes.WORD, ctypes.POINTER(IpOptionInformation),
                                     ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
    return library


class IcmpApi(Prober):
    name = 'IcmpSendEcho (Windows)'

    def missing(self) -> str | None:
        if sys.platform != 'win32':
            return 'Windows seulement'
        try:
            library = _library()
        except OSError as error:
            return str(error)
        handle = library.IcmpCreateFile()
        if not handle or handle == wintypes.HANDLE(-1).value:
            return f'IcmpCreateFile : erreur {ctypes.get_last_error()}'
        library.IcmpCloseHandle(handle)
        return None

    def echo(self, dst, ttl, size, timeout) -> Answer:
        library = _library()
        handle = library.IcmpCreateFile()
        if not handle or handle == wintypes.HANDLE(-1).value:
            return Answer(ERROR, reason=f'IcmpCreateFile : erreur {ctypes.get_last_error()}')
        try:
            data = echo_request(0, 0, size)[8:]
            options = IpOptionInformation(Ttl=ttl)
            room = ctypes.sizeof(IcmpEchoReply) + size + 8 + 64
            buffer = ctypes.create_string_buffer(room)
            address = struct.unpack('<I', socket.inet_aton(str(dst)))[0]
            count = library.IcmpSendEcho(handle, address, data, size, ctypes.byref(options),
                                         buffer, room, max(1, round(timeout * 1000)))
            failure = ctypes.get_last_error() if count == 0 else 0
            reply = IcmpEchoReply.from_buffer_copy(buffer.raw[:ctypes.sizeof(IcmpEchoReply)])
            return read_reply(reply, count, failure)
        finally:
            library.IcmpCloseHandle(handle)


def read_reply(reply: IcmpEchoReply, count: int, failure: int) -> Answer:
    """What IcmpSendEcho brought back: COUNT replies, or none and the error FAILURE (the
    reply may still say who sent an error)."""
    status = reply.Status if count or reply.Address else failure
    kind, code = STATUS.get(status, (ERROR, 0))
    if kind == TIMEOUT:
        return Answer(TIMEOUT)
    if kind == ERROR:
        return Answer(ERROR, reason=f'IcmpSendEcho : état {status}')
    if not reply.Address:
        return Answer(TIMEOUT)
    source = IPv4Address(struct.pack('<I', reply.Address))
    return Answer(kind, source, reply.RoundTripTime / 1000, reply.Options.Ttl, code)
