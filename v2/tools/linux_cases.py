"""The commands tools/capture_linux.py runs on the PC of its lab, with a fixed address
(netplan: 192.168.1.10/24, gateway 192.168.1.1, DNS server 192.168.1.53): (name, command).
A name of None marks a step whose output is not kept.

The router's ICMP rate limit (icmp_ratelimit, 1 s per message after a burst) would drop
some of its answers to probes sent close together: a rest comes between the tracepaths.
The router drops 10.7.0.0/16 without a word (a blackhole route).
"""

STATIC = [
    ('ip_a', 'ip a'), ('ip_addr_show_dev', 'ip addr show dev enp1s0'),
    ('ip_4_a', 'ip -4 a'), ('ip_br_a', 'ip -br a'), ('ip_link', 'ip link'),
    ('ip_br_link', 'ip -br link'), ('ip_r', 'ip r'), ('ip_neigh_empty', 'ip neigh'),
    ('ping_gw', 'ping -c 2 192.168.1.1'), ('ip_neigh_gw', 'ip neigh'),
    ('ping_far', 'ping -c 2 10.2.2.10'),
    ('ip_route_get', 'ip route get 10.2.2.10'),
    ('ping_no_host', 'ping -c 2 192.168.1.99'), ('ip_neigh_failed', 'ip neigh'),
    ('ping_no_net', 'ping -c 2 10.9.9.9'), ('ping_loopback', 'ping -c 1 127.0.0.1'),
    ('ping_self', 'ping -c 1 192.168.1.10'), ('ping_name', 'ping -c 1 pc2.lab.test'),
    ('ping_gateway_name', 'ping -c 1 _gateway'),
    ('ping_nxdomain', 'ping -c 1 nosuch.lab.test'),
    ('tracepath_far', 'tracepath 10.2.2.10'), (None, 'sleep 7'),
    ('tracepath_n', 'tracepath -n 10.2.2.10'), (None, 'sleep 7'),
    ('tracepath_gw', 'tracepath 192.168.1.1'), ('ping_usage', 'ping'),
    ('tracepath_usage', 'tracepath'), ('ip_help', 'ip help'), ('ip_unknown', 'ip foo'),
    ('ip_addr_unknown', 'ip addr foo'), ('ip_no_device', 'ip addr show dev eth9'),
    ('addr_exists', 'ip addr add 192.168.1.10/24 dev enp1s0'),
    ('addr_no_device', 'ip addr add 192.168.1.20/24 dev eth9'),
    ('addr_bad', 'ip addr add 300.1.1.1/24 dev enp1s0'),
    ('addr_del_missing', 'ip addr del 192.168.1.99/24 dev enp1s0'),
    ('route_exists', 'ip route add default via 192.168.1.1'),
    ('route_bad_gateway', 'ip route add 10.9.0.0/16 via 172.16.0.1'),
    ('route_del_missing', 'ip route del 10.9.9.0/24'),
    ('link_no_device', 'ip link set eth9 up'),
    (None, 'ip route add 10.9.0.0/16 via 192.168.1.1'), ('ip_r_added', 'ip r'),
    (None, 'ip route del 10.9.0.0/16'),
]

# routes with a metric; `ip route get` on the subnet and to the PC itself; probes that end
# otherwise (no ARP answer, a network the router does not know, one it drops)
MORE = [
    (None, 'ip route add 10.6.0.0/16 via 192.168.1.1 metric 50'),
    (None, 'ip route add 10.5.0.0/16 dev enp1s0'), ('ip_r_metric', 'ip r'),
    (None, 'ip route del 10.6.0.0/16; ip route del 10.5.0.0/16'),
    ('route_get_link', 'ip route get 192.168.1.1'),
    ('route_get_self', 'ip route get 192.168.1.10'), ('ip_n_dev', 'ip n show dev enp1s0'),
    ('ping_lost', 'ping -c 2 10.7.7.7'), (None, 'sleep 7'),
    ('tracepath_no_host', 'tracepath -n 192.168.1.99'), (None, 'sleep 7'),
    ('tracepath_no_net', 'tracepath 10.9.9.9'), (None, 'sleep 7'),
    ('tracepath_lost', 'tracepath -n -m 3 10.7.7.7'), (None, 'sleep 7'),
    ('tracepath_loopback', 'tracepath -n 127.0.0.1'), ('tracepath_self', 'tracepath 192.168.1.10'),
    ('ping_ttl', 'ping -c 1 -t 1 10.2.2.10'), ('ping_small', 'ping -c 1 -s 8 192.168.1.1'),
    ('ping_quiet', 'ping -c 2 -q 192.168.1.1'), ('ping_localhost', 'ping -c 1 localhost'),
    ('hostname', 'hostname'), ('hostname_i', 'hostname -I'),
]

# what `ip` says of a line it cannot take
ERRORS = [
    ('addr_no_dev', 'ip addr add 1.2.3.4/24'),
    ('addr_garbage', 'ip addr add 192.168.1.30/24 dev enp1s0 foo'),
    ('addr_wildcard', 'ip addr add 192.168.1.50 dev enp1s0; ip addr del 192.168.1.50 dev enp1s0'),
    ('route_bad_prefix', 'ip route add 300.0.0.0/8 via 192.168.1.1'),
    ('route_bad_via', 'ip route add 10.0.0.0/8 via 300.1.1.1'),
    ('route_no_device', 'ip route add 10.0.0.0/8 dev eth9'),
    ('route_nothing', 'ip route add 10.0.0.0/8'),
    ('route_garbage', 'ip route add 10.0.0.0/8 via 192.168.1.1 foo'),
    ('route_metric_missing', 'ip route add 10.0.0.0/8 via 192.168.1.1 metric'),
    ('route_metric_bad', 'ip route add 10.0.0.0/8 via 192.168.1.1 metric x'),
    ('route_unknown', 'ip route foo'), ('link_unknown', 'ip link foo'),
    ('neigh_unknown', 'ip neigh foo'), ('link_garbage', 'ip link set enp1s0 foo'),
    ('neigh_no_device', 'ip neigh show dev eth9'), ('link_show_no_device', 'ip link show eth9'),
    ('route_get_bad', 'ip route get 300.1.1.1'), ('route_get_nothing', 'ip route get'),
    ('route_show_bad', 'ip route show foo'), ('ip_option', 'ip -x a'),
    ('ip_4_br_a', 'ip -4 -br a'),
]

AS_USER = [
    ('user_addr_add', 'ip addr add 192.168.1.20/24 dev enp1s0'),
    ('user_link_down', 'ip link set enp1s0 down'),
    ('user_route_add', 'ip route add 10.9.0.0/16 via 192.168.1.1'),
    ('user_route_del', 'ip route del default'),
    ('user_flush', 'ip addr flush dev enp1s0'),
    ('user_ping', 'ping -c 1 192.168.1.1'),
    ('user_route_get', 'ip route get 10.2.2.10'),
    ('user_hostname_set', 'hostname foo'), ('whoami', 'whoami'),
]
