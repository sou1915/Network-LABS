"""Whether this computer can open an IPv6 loopback socket. Some containers have no IPv6 at all ("Address family not
supported by protocol"): the tests that open a real IPv6 socket skip there, with the reason, instead of erroring."""
import socket


def available():
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as probe:
            probe.bind(('::1', 0))
        return True
    except OSError:
        return False


IPV6 = available()
NO_IPV6 = 'no IPv6 on this computer (a container without it); the test opens a real IPv6 socket'
