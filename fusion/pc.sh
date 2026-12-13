#!/bin/sh
export PATH=/bin
/bin/busybox --install -s /bin
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
exec </dev/ttyS0 >/dev/ttyS0 2>&1
stty -echo
set -eu
echo "BOOT $(uname -r)"
for module in /drivers/*.ko; do insmod "$module"; done
ip link set lo up
echo FUSION3-PC-LIVE
configure_pc() {
    read -r name address gateway
    hostname "$name"
    ip link set eth0 up
    ip addr add "$address" dev eth0
    ip route add default via "$gateway" dev eth0
    echo "NAME $(hostname)"
    echo "BOOT_ID $(cat /proc/sys/kernel/random/boot_id)"
    echo "MAC $(cat /sys/class/net/eth0/address)"
    grep MemTotal /proc/meminfo
    ip -4 addr show dev eth0
    ip route show
    echo READY
}
configure_pc
while read -r op; do
    case "$op" in
        identity)
            echo "BOOT_ID $(cat /proc/sys/kernel/random/boot_id)"
            echo IDENTIFIED
            ;;
        address)
            ip route del default
            ip addr del "$address" dev eth0
            configure_pc
            ;;
        ping)
            read -r target
            code=0
            ping -c 4 -s 32 -i 0.2 -W 1 "$target" || code=$?
            echo "EXIT $code"
            echo PING_END
            ;;
        received)
            awk '/^Icmp: / { if ($2=="InMsgs") {for(i=2;i<=NF;i++) if($i=="InEchos") col=i} else if(col) print "IN_ECHOS", $col }' /proc/net/snmp
            echo COUNT_END
            ;;
        *) exit 1 ;;
    esac
done
