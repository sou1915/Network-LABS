#!/bin/sh
export PATH=/sbin:/usr/sbin:/bin:/usr/bin
/bin/busybox --install -s /bin
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
exec </dev/ttyS0 >/dev/ttyS0 2>&1
stty -echo
set -eu
modprobe virtio_pci
modprobe virtio_net
ip link set lo up
echo 1 >/proc/sys/net/ipv4/ip_forward
echo "BOOT $(uname -r)"
echo FUSION3-BRIDGE-SERVICES-ORDERED-MULTI-SWITCH-LIVE-WAN-OSPF
configure_vlans() {
    vids=""
    for dev in eth0 eth1 eth2; do
        read -r vid
        vids="$vids $vid"
        bridge vlan add dev "$dev" vid "$vid" pvid untagged
        bridge vlan add dev eth3 vid "$vid"
    done
    ip link set br0 up
    bridge -j vlan show
}
read -r count
if [ "$count" = switch ]; then
    hostname SW1
    modprobe bridge
    echo 0 >/proc/sys/net/ipv4/ip_forward
    ip link add br0 type bridge vlan_filtering 1 vlan_default_pvid 0 mcast_snooping 0
    for dev in eth0 eth1 eth2 eth3; do
        ip link set "$dev" master br0
        ip link set "$dev" up
    done
    configure_vlans
    count=0
fi
if [ "$count" = bridge ]; then
    modprobe br_netfilter
    echo 1 >/proc/sys/net/bridge/bridge-nf-call-iptables
    echo 0 >/proc/sys/net/ipv4/ip_forward
    ip link add br0 type bridge mcast_snooping 0
    for dev in eth0 eth1; do
        ip link set "$dev" master br0
        ip link set "$dev" up
    done
    ip link set br0 up
    ip -o link show master br0
    echo "BRIDGE $(cat /proc/sys/net/bridge/bridge-nf-call-iptables)"
    count=0
fi
configure_ports() {
    while [ "$count" -gt 0 ]; do
        read -r parent tag address
        ip link set "$parent" up
        dev=$parent
        if [ "$tag" != 0 ]; then
            modprobe 8021q
            dev="$parent.$tag"
            ip link add link "$parent" name "$dev" type vlan id "$tag"
            ip link set "$dev" up
        fi
        ip address add "$address" dev "$dev"
        count=$((count - 1))
    done
    ip -4 -o address show
}
configure_ports
# All WAN guests have eth0 on the local LAN and eth1 on the transit link.
start_frr() {
    mkdir -p /run/frr /etc/frr /var/log/frr
    echo 'frrvty:x:390:root,frr' >>/etc/group
    echo 'frr:x:391:frr' >>/etc/group
    echo 'frr:x:391:391:FRRouting:/var/run/frr:/bin/false' >>/etc/passwd
    chown frr:frr /run/frr /etc/frr /var/log/frr
    : > /etc/frr/zebra.conf
    : > /etc/frr/vtysh.conf
    /usr/lib/frr/zebra -d -f /etc/frr/zebra.conf
}
start_ospf() {
    start_frr
    cat > /etc/frr/ospfd.conf <<CONFIG
interface eth0
 ip ospf area $area
 ip ospf passive
!
interface eth1
 ip ospf area $area
 ip ospf network point-to-point
 ip ospf hello-interval 1
 ip ospf dead-interval 4
!
router ospf
 ospf router-id $rid
 timers throttle spf 50 100 500
!
CONFIG
    /usr/lib/frr/ospfd -d -f /etc/frr/ospfd.conf
}
start_routing() {
    hostname R$site
    start_frr
    case "$op" in
        bgp)
            cat > /etc/frr/bgpd.conf <<CONFIG
ip prefix-list LOCAL permit $lan
ip prefix-list REMOTE permit $remote_lan
router bgp $local_as
 bgp router-id $rid
 neighbor $peer remote-as $remote_as
 neighbor $peer timers 2 6
 neighbor $peer timers connect 2
 address-family ipv4 unicast
  neighbor $peer prefix-list LOCAL out
  neighbor $peer prefix-list REMOTE in
  network $lan
 exit-address-family
CONFIG
            ;;
        rip)
            cat > /etc/frr/ripd.conf <<CONFIG
router rip
 version 2
 network eth0
 network eth1
 passive-interface eth0
 no passive-interface eth1
CONFIG
            ;;
        isis)
            cat > /etc/frr/isisd.conf <<CONFIG
router isis LAB
 net 49.0001.0000.0000.000$site.00
 is-type level-2-only
 metric-style wide
 lsp-gen-interval 2
 spf-interval 1
!
interface eth0
 ip router isis LAB
 isis circuit-type level-2-only
 isis passive
!
interface eth1
 ip router isis LAB
 isis circuit-type level-2-only
 isis network point-to-point
 isis hello-interval 1
!
CONFIG
            ;;
        eigrp)
            cat > /etc/frr/eigrpd.conf <<CONFIG
router eigrp 100
 eigrp router-id $rid
 network $lan
 network $transit
CONFIG
            ;;
        *) exit 1 ;;
    esac
    daemon=${op}d
    if [ "$op" = rip ]; then
        /usr/lib/frr/mgmtd -d
        /usr/lib/frr/ripd -d
        sleep 1
        vtysh -f /etc/frr/ripd.conf
    elif [ "$op" = isis ]; then
        /usr/lib/frr/isisd -d -f /dev/null
        sleep 1
        vtysh -f /etc/frr/isisd.conf
    else
        /usr/lib/frr/"$daemon" -d -f "/etc/frr/$daemon.conf"
    fi
}
echo READY
while read -r op; do
    case "$op" in
        identity)
            echo "BOOT_ID $(cat /proc/sys/kernel/random/boot_id)"
            echo IDENTIFIED
            ;;
        retag)
            for dev in /sys/class/net/eth0.*; do
                ip link del "${dev##*/}"
            done
            read -r count
            configure_ports
            echo READY
            ;;
        revlans)
            set -- $vids
            for dev in eth0 eth1 eth2; do
                bridge vlan del dev "$dev" vid "$1"
                bridge vlan del dev eth3 vid "$1"
                shift
            done
            configure_vlans
            echo READY
            ;;
        ospf|ospf-plan)
            if [ "$op" = ospf-plan ]; then
                read -r rid area
            else
                rid=$(ip -4 -o address show dev eth1 | awk '{print $4}' | cut -d/ -f1)
                area=0
            fi
            start_ospf
            echo STARTED
            ;;
        bgp|rip|isis|eigrp)
            read -r site rid peer local_as remote_as lan transit remote_lan
            start_routing
            echo STARTED
            ;;
        route)
            read -r subnet nexthop
            ip route add "$subnet" via "$nexthop" dev eth1 proto static
            echo INSTALLED
            ;;
        status)
            ip -4 route show
            if [ -e /run/frr/ospfd.vty ]; then
                vtysh -d ospfd -c 'show ip ospf neighbor' || true
            fi
            case "${daemon:-}" in
                bgpd) vtysh -d bgpd -c 'show bgp ipv4 unicast summary' || true ;;
                ripd) vtysh -d ripd -c 'show ip rip' || true ;;
                isisd) vtysh -d isisd -c 'show isis neighbor' || true ;;
                eigrpd) vtysh -d eigrpd -c 'show ip eigrp neighbors' || true ;;
            esac
            echo STATUS
            ;;
        endpoint)
            read -r role address
            # Linux endpoints live in separate namespaces in the router guests.
            # A /32 peer route gives each endpoint an address in the advertised LAN.
            modprobe veth
            mkdir -p /run/netns
            ip netns add lab
            ip link add svc0 type veth peer name client0
            ip link set client0 netns lab
            ip addr add 169.254.99.1 peer "$address/32" dev svc0
            ip link set svc0 up
            ip -n lab link set lo up
            ip -n lab addr add "$address" peer 169.254.99.1/32 dev client0
            ip -n lab link set client0 up
            ip -n lab route add default via 169.254.99.1
            if [ "$role" = server ]; then
                mkdir -p /srv/lab
                echo "FUSION-HTTP-OK" > /srv/lab/index.html
                ip netns exec lab darkhttpd /srv/lab --addr "$address" --port 8080 --daemon
                ip netns exec lab dnsmasq --user=root --group=root --conf-file=/dev/null \
                    --bind-interfaces --listen-address="$address" --no-hosts --no-resolv \
                    --address="/portal.test/$address" --pid-file=/run/lab-dns.pid
            fi
            ip -n lab -4 -o address show dev client0
            echo ENDPOINT
            ;;
        endpoint-status)
            ip -n lab -4 -o address show dev client0
            echo ENDPOINT
            ;;
        services|services-reverse)
            ingress=eth0
            if [ "$op" = services-reverse ]; then ingress=eth1; fi
            read -r source target
            # Install the ordered service chain in one transaction on the private bridge.
            cat > /run/services.nft <<'RULES'
add table bridge fusion
flush table bridge fusion
add chain bridge fusion services { type filter hook forward priority -100; policy accept; }
RULES
            while read -r service verdict; do
                case "$service" in
                    http) match="tcp dport 8080" ;;
                    dns) match="udp dport 53" ;;
                    commit) break ;;
                    *) exit 1 ;;
                esac
                case "$verdict" in accept|drop) ;; *) exit 1 ;; esac
                echo "add rule bridge fusion services iifname \"$ingress\" ip saddr $source ip daddr $target $match counter $verdict" >> /run/services.nft
            done
            nft -f /run/services.nft
            nft -nn list chain bridge fusion services
            echo SERVICES
            ;;
        stats)
            nft -nn list chain bridge fusion services
            echo STATS
            ;;
        request)
            read -r target
            code=0
            body=$(ip netns exec lab curl -4 -fsS --max-time 2 "http://$target:8080/") || code=$?
            echo "HTTP $code $body"
            code=0
            answer=$(ip netns exec lab dig -4 "@$target" portal.test. A +notcp +noedns +tries=1 +time=2 +short) || code=$?
            echo "DNS $code $answer"
            echo REQUEST
            ;;
        policy)
            while read -r line; do
                echo "$line"
                [ "$line" != COMMIT ] || break
            done > /run/forward
            iptables-legacy-restore < /run/forward
            iptables-legacy -S FORWARD
            echo APPLIED
            ;;
        switching)
            bridge -j fdb show br br0 dynamic
            echo LEARNED
            ;;
        counters)
            iptables-legacy -nvxL FORWARD
            echo COUNTED
            ;;
        *) exit 1 ;;
    esac
done
