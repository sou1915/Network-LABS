#!/bin/sh
export PATH=/sbin:/usr/sbin:/bin:/usr/bin:/usr/lib/frr
/bin/busybox --install -s /bin
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
exec </dev/ttyS0 >/dev/ttyS0 2>&1
stty -echo
set -eu
umask 077
node=$(sed -n 's/.*labnode=\([A-Z0-9]*\).*/\1/p' /proc/cmdline)
hostname "$node"
mkdir -p /run/frr /run/charon /tmp
modprobe virtio_pci
modprobe virtio_net
ip link set lo up
for nic in /sys/class/net/eth*; do ip link set "${nic##*/}" up; done
wan=10.255.0
srv=172.16.0.10
fwtables() {
    case "$1" in allow) target=ACCEPT;; block) target=DROP;; *) return 2;; esac
    iptables-legacy-restore <<EOF
*filter
:INPUT ACCEPT [0:0]
:FORWARD DROP [0:0]
:OUTPUT ACCEPT [0:0]
-A FORWARD -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A FORWARD -i eth0.10 -o eth2 -d $srv -p tcp --dport 443 -j ACCEPT
-A FORWARD -i eth0.20 -o eth2 -d $srv -p tcp --dport 443 -j $target
COMMIT
EOF
}
dns_policy() {
    case "$1" in block) answer='local=/games.campus.test/';; allow) answer="address=/games.campus.test/$srv";; *) return 2;; esac
    cat >/run/lab-dns.conf <<EOF
no-resolv
no-hosts
bind-interfaces
listen-address=192.168.10.1
user=nobody
group=nobody
address=/portal.campus.test/$srv
$answer
EOF
    dnsmasq --test --conf-file=/run/lab-dns.conf
    if [ -s /run/lab-dns.pid ]; then
        pid=$(cat /run/lab-dns.pid)
        kill "$pid"
        for i in $(seq 1 40); do [ ! -d "/proc/$pid" ] && break; sleep .05; done
    fi
    dnsmasq --keep-in-foreground --conf-file=/run/lab-dns.conf >/run/lab-dns.log 2>&1 &
    echo $! >/run/lab-dns.pid
    sleep .1
    kill -0 "$(cat /run/lab-dns.pid)"
}
bgp_start() {
    own=$1 other=$2 asn=$3 remote=$4
    cat >/run/frr/bgpd.conf <<EOF
hostname $node
router bgp $asn
 bgp router-id $wan.$own
 no bgp ebgp-requires-policy
 no bgp network import-check
 neighbor $wan.$other remote-as $remote
 neighbor $wan.$other timers 3 9
 address-family ipv4 unicast
EOF
    if [ "$node" = FW1 ]; then
        cat >>/run/frr/bgpd.conf <<EOF
  network 198.51.100.1/32
  network 203.0.113.1/32
  neighbor $wan.$other route-map CAMPUS-OUT out
 exit-address-family
exit
ip prefix-list CAMPUS seq 10 permit 198.51.100.1/32
route-map CAMPUS-OUT permit 10
 match ip address prefix-list CAMPUS
EOF
    fi
    bgpd -d -S -Z -n -f /run/frr/bgpd.conf -i /run/frr/bgpd.pid
}
export_policy() {
    case "$1" in both) cmd='ip prefix-list CAMPUS seq 20 permit 203.0.113.1/32';;
    one) cmd='no ip prefix-list CAMPUS seq 20';; *) return 2;; esac
    if [ "$1" = one ] && ! vtysh -d bgpd -c 'show ip prefix-list CAMPUS' | grep -q 'seq 20'; then return 0; fi
    vtysh -d bgpd -c 'configure terminal' -c "$cmd" -c end -c "clear bgp $wan.2 soft out"
}
vpn_load() {
    # Only the controller generates the short-lived PSK. It is never reported.
    [ "${#1}" -eq 64 ] || return 2
    case "$1" in *[!a-f0-9]*) return 2;; esac
    if [ "$node" = FW1 ]; then own=1; other=2; else own=2; other=1; fi
    cat >/etc/swanctl/campus-lab.conf <<EOF
connections {
 campus {
  version = 2
  local_addrs = $wan.$own
  remote_addrs = $wan.$other
  proposals = aes128-sha256-modp2048
  mobike = no
  local {
   auth = psk
   id = site$own
  }
  remote {
   auth = psk
   id = site$other
  }
  children {
   branch {
    local_ts = 172.20.$own.9/32
    remote_ts = 172.20.$other.9/32
    esp_proposals = aes128-sha256
   }
  }
 }
}
secrets {
 ike-campus {
  id-1 = site1
  id-2 = site2
  secret = "$1"
 }
}
EOF
    swanctl --load-all --file /etc/swanctl/campus-lab.conf
}
edge_start() {
    own=$1 other=$2 dev=$3
    ip addr add "$wan.$own/30" dev "$dev"
    ip addr add "172.20.$own.9/32" dev lo
    ip route add "172.20.$other.9/32" via "$wan.$other" src "172.20.$own.9"
    for mod in xfrm_user esp4; do modprobe "$mod"; done
    echo 'frr:x:170:170:FRR:/run/frr:/bin/false' >>/etc/passwd
    echo 'frr:x:170:' >>/etc/group
    echo 'frrvty:x:171:frr' >>/etc/group
    bgp_start "$own" "$other" "$((65000+own))" "$((65000+other))"
    echo 'ipsec:x:172:172:IPsec:/run/charon:/bin/false' >>/etc/passwd
    echo 'ipsec:x:172:' >>/etc/group
    /usr/lib/strongswan/charon >/run/charon.log 2>&1 &
    daemon=$!
    for i in $(seq 1 150); do
        [ ! -S /run/charon.vici ] || return 0
        kill -0 "$daemon" 2>/dev/null || break
        sleep .1
    done
    cat /run/charon.log
    return 1
}
case "$node" in
SW1)
    modprobe bridge
    ip link add br0 type bridge vlan_filtering 1 vlan_default_pvid 0
    ip link set br0 up
    for n in 0 1 2; do ip link set "eth$n" master br0; done
    bridge vlan add dev eth0 vid 10 pvid untagged
    bridge vlan add dev eth1 vid 20 pvid untagged
    for v in 10 20; do bridge vlan add dev eth2 vid "$v"; done;;
FW1)
    modprobe 8021q
    for v in 10 20; do
        ip link add link eth0 name "eth0.$v" type vlan id "$v"
        ip addr add "192.168.$v.1/24" dev "eth0.$v"
        ip link set "eth0.$v" up
    done
    ip addr add 172.16.0.1/24 dev eth2
    for addr in 198.51.100.1 203.0.113.1; do ip addr add "$addr/32" dev lo; done
    fwtables block
    echo 1 >/proc/sys/net/ipv4/ip_forward
    dns_policy block
    edge_start 1 2 eth1;;
R2) edge_start 2 1 eth0;;
PC10|PC20)
    v=${node#PC}
    ip addr add "192.168.$v.10/24" dev eth0
    ip route add default via "192.168.$v.1";;
SRV1)
    ip addr add "$srv/24" dev eth0
    ip route add default via 172.16.0.1
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1 -subj /CN=portal.campus.test -keyout /run/tls.key -out /run/tls.crt >/dev/null 2>&1
    openssl s_server -quiet -accept 443 -cert /run/tls.crt -key /run/tls.key -www >/run/https.log 2>&1 &;;
*) exit 2;;
esac
operate() {
    case "$node:$1" in
    FW1:acl) fwtables "$2";;
    FW1:counters) iptables-legacy -nxvL FORWARD;;
    FW1:dns) dns_policy "$2";;
    FW1:export) export_policy "$2";;
    FW1:key|R2:key) vpn_load "$2";;
    FW1:up) swanctl --initiate --child branch --timeout 20;;
    FW1:down) swanctl --terminate --ike campus --timeout 10;;
    FW1:sa|R2:sa) swanctl --list-sas;;
    FW1:ping) ping -I 172.20.1.9 -c 2 -W 2 172.20.2.9;;
    R2:routes) vtysh -d bgpd -c 'show bgp ipv4 unicast json';;
    R2:peers) vtysh -d bgpd -c 'show bgp ipv4 unicast summary json';;
    PC10:https|PC20:https)
        curl --insecure --noproxy '*' --connect-timeout 2 --max-time 5 -sS -o /dev/null -w 'HTTP %{http_code}\n' "https://$srv/";;
    PC10:lookup)
        case "$2" in games|portal) nslookup -type=A "$2.campus.test" 192.168.10.1;; *) return 2;; esac;;
    SW1:vlans) bridge vlan show;;
    *:boot) cat /proc/sys/kernel/random/boot_id;;
    *) return 2;;
    esac
}
echo "READY $node"
while read -r id op arg; do
    [ -n "$id" ] || continue
    echo "BEGIN $id"
    # Keep errexit inside the operation while retaining the exit code in PID 1.
    set +e
    (set -e; operate "$op" "$arg")
    rc=$?
    set -e
    echo "END $id $rc"
done
