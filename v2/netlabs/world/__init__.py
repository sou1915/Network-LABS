"""This computer's own way to the real Internet, for the lab's Internet node.

A prober sends one real echo request (or one UDP probe) with the TTL the lab asks for, and
says what came back: the echo reply, a router's time exceeded, a destination unreachable, or
nothing in time. Each operating system needs its own way to do it without administrator
rights; `probes.best()` picks the one that works here.
"""
