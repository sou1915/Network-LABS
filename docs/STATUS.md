# Network LABS — current status

This is the one place that says what works **now**. Update it in the same commit
as any feature change. The dated development log is kept unchanged in
[history/CODEX_HANDOFF.md](history/CODEX_HANDOFF.md); older planning estimates are in
[PROJECT_STATUS.md](PROJECT_STATUS.md). The first-release scope is
[RELEASE_1.md](RELEASE_1.md).

Last updated: 2026-12-07.

## Target

One Linux micro-VM (Firecracker) per network node, real packets between them,
device-style configuration from the GUI, CLI and web pages. See
[PROJECT_VISION.md](PROJECT_VISION.md). **New features target micro-VMs only**;
the container (OCI) runtime is kept working and fixed, but not extended.

## Runtimes

| Runtime | Role today | State |
| --- | --- | --- |
| Micro-VM (Firecracker, KVM) | Target runtime | Host, router, firewall, switch and DHCP guests work; see below |
| Container (OCI/crun) | Existing LAN feature set | Broad LAN coverage; maintenance only |
| Educational canvas / Wasm | Teaching views | Separate engine; not the native fabric |

## Micro-VM guests — what works

Each item has a real-KVM acceptance test in `tests/test_native_microvm*.py`,
run by the manual `microvm-kvm` CI job under the Firecracker jailer and with
the direct launch.

| Feature | Lab example (`microvm-example ...`) | Notes |
| --- | --- | --- |
| Host guests, 1–16 ports, static addresses and routes | default, `--multinic` | Save captures live addresses/routes; cold restore replays them |
| Router guest, IPv4 forwarding | `--router`, `--router-chain`, `--router-quad` | Up to sixteen ports; static routes through any port |
| Firewall guest, stateful IPv4 filtering | `--firewall` | iptables in the guest; installed and read back before forwarding |
| Firewall NAT (masquerade, SNAT, DNAT) | `--firewall-nat` | Source NAT matches the outbound port only |
| Live firewall policy change | — (`firewall LAB NODE --file`) | Rebuilt with forwarding paused; rollback and `recover` |
| eBGP on router guests (FRR zebra + bgpd in the guest) | `--bgp` | Image built `microvm-rootfs --with-routing` (BIRD and FRR); one-hop eBGP, up to 4 peers and 8 networks; networks announced only when held exactly (FRR's import check); not yet with OSPF on the same router |
| IOS extended access lists on router guests, inbound | — (mission « Filtrer le Wi-Fi invités ») | Compiled into the guest forward chain (image with iptables); entries in order, implicit deny, stateless; live with the routing change |
| Node terminal on micro-VMs | — (CLI tab › « Terminal », a double-click, or `node-console LAB NODE`; a stopped lab's terminal works on the project) | One sudo; vendor prompt and modes (enable / configure terminal … end, system-view … return, configure … commit), show, ping with each vendor's options (IOS / EOS `repeat N`, Junos `count N` `rapid`, VRP `-c N`, RouterOS `count=N`, PAN-OS `ping count N host X`), configuration applied live; VRP runs `display`, `ping` and `tracert` from any view, RouterOS takes root commands without the slash (`ping …`, `ip address print`); hosts get ping, ip addr, ip route. Each vendor's pager (IOS « --More-- », Junos « ---(more)--- », VRP « ---- More ---- ») and prompt spacing (`admin@R2> show`, `<R1>display`). Typed requests only, no guest shell |
| Command catalogue per node | — (« 📖 Catalogue de commandes » under the terminal button; « ? », « MOT ? », « help SUJET », Tab in the terminal) | Every command the node's terminal accepts for its vendor and role (IOS, EOS, VRP, Junos, PAN-OS, FortiOS, RouterOS, host shell): mode, syntax, role, example written with the node's own ports and addresses. Tests apply every example through the vendor parser and check every show command. Sub-mode prompts (R1(config-if)#, [R1-ospf-1-area-0.0.0.0]) |
| Packet Tracer-style workflow | Library click/drag adds a micro-VM (setup's kernel and disk, model's ports, unnumbered); cable tool joins first free ports (Ctrl for the dialog); blank new project; Start saves to the projects folder; double-click opens the terminal | Unnumbered ports allowed on micro-VMs; port addresses change live (IOS `ip address`, host `ip addr add/del`, `ip route add/del`); IOS abbreviations and port-name forms; `do`; a block applies at `exit` and before `do`. Real-KVM test `test_native_microvm_quick` configures unaddressed guests only from their terminals |
| In-app CLI | Double-click a running micro-VM, or the CLI tab's terminal button: a CLI window per device inside the workbench | console_server.py: one root server per lab, started by the bridge after start/status with the sudo just given (« consoles » re-activates it), Unix socket 0600 owned by the user and SO_PEERCRED-checked, typed Console lines only (no shell), sessions per window, leaves with the lab. Window: history, Tab, IOS-style « ? ». OCI nodes keep their Linux shell in a terminal emulator |
| IOS as in Packet Tracer | CLI window: Press RETURN, typed after the prompt, `?` next words / `<cr>`, Tab, Ctrl+Z, `--More--` (space a page, Return a line, any other key, Ctrl+Z and the arrows included, ends the listing; at `Password:` a `?` is part of the password and the arrows show no past command) | Real port `shutdown` on micro-VMs (link down, routes re-added on `no shutdown`, model and read-back aware); new routers start shut; each IOS line applied at once onto the block since `conf t` (an incomplete block waits, and the lines after it apply meanwhile; one still refused at `end` is dropped with `% Bloc ignoré : …`); a line a sub-mode refuses runs in global configuration, as IOS leaves the sub-mode (`ntp master 3` under `interface`); a dotted address beyond 255 gets the caret (`ip host`, `ip name-server`, `ntp server`); `ip address` refuses as IOS does, in its words: a network's own address or broadcast (`Bad mask /24 for address 192.168.1.0`), a mask with gaps (`Bad mask 0xFFFFFFC4 for address …`), 0.x, 127.x, multicast and above (`Not a valid host address - 127.0.0.1`); `secondary` is said to be refused (one address per port), the port keeps its own; IOS errors with `^`, `% Incomplete command.`, ambiguity, unknown EXEC words; `%LINK`/`%LINEPROTO`/`%SYS` messages; `wr`, `copy run start`; `show running-config` and `show ip interface brief` as IOS prints them (full port names, administratively down) |
| CLI before the lab runs | Double-click any micro-VM device, lab stopped: the same CLI on the project (header says so) | draft_lab.DraftLab stands in for the running lab: configuration lines change the device in the project (applied at Start), show is computed from the configuration and the network model (addresses, shut ports, static/OSPF/BGP routes, VLANs, OSPF neighbours, BGP sessions), ping is the model's verdict. Nothing touches a micro-VM |
| CCNA IOS command set | Every Cisco device's CLI | ios_store.py keeps ~60 CCNA configuration commands IOS takes (global, interface, line con/vty, router rip/eigrp blocks) in node['cli_config'] and shows them where IOS does; effects: hostname (prompt), banner motd, enable secret/password and console login (asked, three tries), service password-encryption (real type 7: the passwords there and the ones typed while it is on take the type 7 form, which `no service password-encryption` keeps, as on IOS; a `7` value that is not type 7 is refused, and `?` lists `0`, `7` and the password), description; stored only (said in the catalogue): NTP, logging, SNMP, portfast, VTP, IPv6. Numbered ACLs (standard and extended) filter for real; interface range; VLANs 1 to 4094 (`switchport access vlan 0` gets the caret, `no vlan 1` and 1002-1005 `Default VLAN N may not be deleted.`, VLAN 1's name stays), `switchport trunk allowed vlan [add|remove|except] LIST|all|none` written back in ranges (`10-14,16-20`); ios_exec.py: show version, cdp neighbors, interfaces, startup-config, `show running-config interface P`, history, clock, users, privilege, ip protocols, interfaces trunk; copy run start / wr / erase startup-config; output filters include, exclude, begin, section |
| IOS RIP and PAT for real | router rip / version / network / passive-interface; ip nat inside/outside + ip nat inside source list N interface X overload | rip.py: classful networks select the RIP ports, passive ports announced without updates, version 2 by default; the guest agent's RIP_RENDER/START/STOP/SHOW run BIRD 2 RIP (not with OSPF on the same router), routes shown as R [120/hops]; the network model computes them by hop count. ios_nat.py compiles PAT into masquerade entries of the router's guest firewall (only with inside and outside ports marked, as IOS), show ip nat translations/statistics from the guest's conntrack. Real-KVM tests: test_native_microvm_rip_ios, test_native_microvm_nat_ios. Static NAT (`ip nat inside source static L G`: DNAT and SNAT on each outside port; R1 holds G as a /32 on the outside port so it answers ARP, never saved in the profile) and pools (`ip nat pool`, `… list N pool P [overload]`: SNAT to the pool's first address with overload, to the range without; 16 addresses at most) run too: test_native_microvm_static_nat_ios |
| Live routing change (static routes, gateway, OSPF) | — (CLI tab › « ⚡ Appliquer au lab en marche ») | Only what differs changes; BIRD restarts if OSPF changed; read back, rolled back on failure |
| Firewall sessions view | — (`sessions LAB NODE`) | Read-only; `clear-sessions` refused on guests |
| Switch guest, one untagged VLAN | `--switch` | 2–16 unnumbered ports bridged in the guest; runs on any guest kernel |
| Switch guest VLANs: access and trunk ports | `--switch-vlans` | Bridge VLAN filtering in the guest; needs the Network LABS kernel (`tools/guest_kernel`) (`setup --download` fetches it) |
| IOS DHCP relay (`ip helper-address`) | — (R1 LAN port `ip helper-address 10.0.12.2`; R2 `ip dhcp pool` with the remote LAN's `network`) | dnsmasq relays (the agent's `--dhcp-relay` mode writes its configuration from the helper ports' addresses and restarts it when one changes; bind-dynamic, so it shares port 67 with the router's own udhcpd pools): giaddr set to the helper port's address, sent to the server through the kernel's routes, the reply back out of the port; started at boot and live. A pool whose network is on none of the server's ports is a relayed pool (`dhcp_server.network`), served on the port toward that LAN (static route, else the only OSPF/RIP port). `show ip dhcp binding` from the guest's lease file. One server per relay router. The relayed pool itself is set before ▶ (the DHCP server does not change live). Real-KVM test `test_native_microvm_relay_ios` |
| Static routes through a port, proxy ARP | — (IOS `ip route NET MASK PORT`, `no ip proxy-arp` / `ip proxy-arp` on a port) | The route goes into the guest as `ip route add NET dev ethN` (kept as the IOS line); Cisco routers' ports answer ARP by proxy (IOS's default; Linux, Juniper and others keep it off), only for addresses reached through another port; the network model does the same, so a host with a too-wide mask behaves as on IOS. Real-KVM test `test_native_microvm_port_route_ios` |
| Model mode on Windows and macOS | `python -m network_labs` (`py -m network_labs`), no KVM: the workbench, every CLI window, show / ping / traceroute and ✉ Simulation on the network model; the status line says « Mode modèle » | Linux-only modules (fcntl, termios, pty, resource) are imported where labs run, or guarded; os.sysconf and Unix / vsock sockets are only touched by running labs. platform_support.blocker(): ▶ Démarrer explains model mode instead of opening a sudo terminal (also on a Linux without KVM for a micro-VM lab; containers need no KVM). test_model_mode runs the lab's CLI, ping and simulation in an interpreter without those modules. Not yet tried on a real Windows or macOS machine (fonts and window sizes may differ) |
| Port security and BPDU guard on switch micro-VMs | — (switch terminal on an access port: `switchport port-security`, `… maximum N`, `… mac-address sticky`, `… mac-address H.H.H`, `… violation shutdown|restrict|protect`, `spanning-tree bpduguard enable`; `show port-security [interface PORT | address]`, `show interfaces status`) | port_guard.policy() reads the IOS lines kept on each port; the agent's --port-guard mode watches the guarded ports' incoming frames (AF_PACKET): an address beyond the maximum is a violation — shutdown takes the port's link down (err-disabled) until « shutdown » then « no shutdown », restrict and protect pin the address as local on the bridge so nothing is forwarded to it (the PC gets no replies), the port stays up; a BPDU on a BPDU-guard port err-disables it. State in /run/port-guard (an err-disabled port stays so across guard restarts), read back by check_switch. IOS checks: access ports only (« Command rejected: … is a dynamic port »), maximum 1..8 and not below the configured addresses; a secured port stays an access port out of any EtherChannel (`switchport mode trunk` and `channel-group` are refused, with the lab's note, until its port-security lines are removed). A stopped lab computes the same outcome from the cables (fixed MACs; BPDUs from a neighbour switch running STP). Learned sticky addresses show in show port-security address, not yet written into the running-config; PortFast stays stored (the guest bridge has none). Real-KVM test `test_native_microvm_port_security` |
| VRRP on router micro-VMs | — (router terminal on a LAN port or subinterface: `vrrp N ip A.B.C.D`, `… priority N`, `[no] vrrp N preempt`, `… timers advertise S`, `… authentication text W`, `… description TEXT`, `[no] vrrp N shutdown`, `no vrrp N`; `show vrrp`, `show vrrp brief`) | vrrp.groups() reads the vrrp lines kept on each port; keepalived speaks VRRP version 2 for real (RFC 3768: IP protocol 112 to 224.0.0.18, TTL 255, text authentication), the agent's --vrrp mode writing its configuration and reading its state back (its data dump) for `show vrrp`: Initialize, Backup, Master; the highest priority then highest address wins, the router whose own port address is the virtual one owns it (priority 255); the master sends adverts every interval from the virtual MAC 0000.5e00.01NN and holds the virtual address on a macvlan device (keepalived's use_vmac; the port itself does not answer ARP for it, arp_ignore), a backup takes over after the master down interval (3 × advert + (256 − priority)/256) or after the skew alone when the master resigns with priority 0; preemption on by default. A change reloads keepalived (SIGHUP): the groups keep their state. A stopped lab elects from the cables. IOS checks: group 1..255, priority 1..254, address in the port's subnet, advert 1..255 s, text authentication only (ASCII, no " or \\: keepalived's configuration quotes it), one address per group. Not yet: VRRPv3, vrrp track, other vendors' syntax. Test `test_vrrp` (two agents with their keepalived and a PC in network namespaces) |
| HSRP on router micro-VMs | — (router terminal on a LAN port or subinterface: `standby [N] ip A.B.C.D`, `… priority N`, `… preempt`, `… timers HELLO HOLD`, `… authentication TEXT`, `standby version 1|2`, `no standby [N] …`; `show standby`, `show standby brief`) | hsrp.groups() reads the standby lines kept on each port; the agent's --hsrp mode speaks HSRP for real (version 1: UDP 1985 to 224.0.0.2; version 2: 224.0.0.102, TLVs): Listen for a hold time, Speak, Standby, Active; highest priority then highest address wins, preempt takes over by a coup, a resign hands over at once, the standby takes over when the active falls silent for the hold time. The active router holds the virtual address on a macvlan device with the group's virtual MAC (0000.0c07.acNN, v2 0000.0c9f.fNNN) and sends a gratuitous ARP, so the hosts keep their gateway MAC across a failover (the port itself answers no ARP for it); a kernel without macvlan holds the address on the port. A configuration change hands the groups to a new speaker in their state. IOS checks: address in the port's subnet and not its own, priority 0..255, group 0..255 (4095 in version 2), hold above hello, text authentication only. A stopped lab elects from the cables (priority, then address), so ping and show standby see it. Not yet: standby track, learning the address from the active router, HSRP on Layer 3 switch SVIs. Real-KVM test `test_native_microvm_hsrp` (Network LABS kernel, CONFIG_MACVLAN) |
| Workbench drawing and device web pages | — (open a project; device panel « Aperçu » and « GUI »; « Gestion web » of any device) | workspace_art.auto_layout lays each cabled group out as a tree, groups side by side, hosts cabled only to each other (two PCs on one cable) in a row, devices without a cable in a row below; the view zooms to fit; positions are saved in the project (spec layout). The « Aperçu » tab shows the device band, quick actions and each port with its cable peer. Web pages: FortiGate face with a Status dashboard; native_vendor.js gives ASA (ASDM tabs), pfSense (top menus), Palo Alto (PAN-OS tabs) and the other firewalls their menus and terms, a dashboard, an interface editor and the rule / NAT lists (editing in the lab's rule editors); hosts get a desktop (Configuration IP: DHCP or static into the project and, lab running, typed in the PC's console; Invite de commandes; Informations réseau). Tests `test_workbench_polish` |
| EtherChannel on switch micro-VMs | — (switch terminal: `channel-group N mode active|passive` on ports or an `interface range`, `interface port-channel N` + switchport lines, `no channel-group`, `no interface port-channel N`, `show etherchannel summary`) | port_channels on switch micro-VMs (bond1..bond8, LACP active/passive, members added one line at a time). The guest kernel (Network LABS fragment: CONFIG_BONDING) builds an 802.3ad bond per bundle (fast LACP, miimon 100, layer2+3 hashing; members set to 1000/full first, since virtio reports no duplex and 802.3ad runs LACP on full-duplex ports only), bridged as one port; LACP is exchanged for real (the cables pass every frame). etherchannel.partners() gives the same outcome for a stopped lab (formed when every member's cable leads to one bundle whose members all lead back, one end active); spanning tree, the model, the simulation and the MAC table see a bundle as one port (IOS costs 12 for two FastEthernet, 3 for two GigabitEthernet). Bundles are built at ▶ Démarrer (a channel-group typed on a running switch is refused as not live yet); no mode on / PAgP. A port out of its bundle (`no channel-group`, `no interface port-channel N`) runs STP with its own `spanning-tree cost` and `port-priority` lines again. Real-KVM test `test_native_microvm_etherchannel` (Po1(SU) with both ports (P) on both switches, one STP port forwarding, a member shut live keeps the bundle and the ping) |
| Micro-VM cables pass every frame | — | Each micro-VM tap is joined to its cable (the veth in its namespace) by a tc u32 mirred redirect each way instead of a Linux bridge, which holds back the IEEE link-local group addresses (LACP, LLDP); a host kernel without tc ingress filtering falls back to the bridge. Verified in namespaces (an LACP-addressed frame crosses); real-KVM: every micro-VM test, test_native_microvm_multinic checks the redirects |
| Sixteen ports per micro-VM | Library: a 2960 now comes with Fa0/1..Fa0/16, a 9200L with Gi1/0/1..16 | eth0..eth15 (MICROVM_PORTS = 16): Firecracker's MMIO interrupts hold sixteen network devices beside the disk and vsock. The agent parses two-digit port names everywhere (valid_port, request fields, OSPF/RIP/EIGRP port lists, relay clients, STP listing; 1 KiB requests); ports are ordered by number (spec, Firecracker device order: eth10 is the guest's eleventh device, not its third). A port with no cable now shows notconnect / down, as on IOS. Real-KVM test `test_native_microvm_ports` (a 16-port 2960, PC1 on Fa0/1 reaches PC2 on Fa0/16) |
| Simulation mode (Packet Tracer's) | Toolbar « ✉ Simulation »: source, destination IP, « Ajouter le ping », Capture / Avancer, Lecture, Retour, Réinitialiser; event list; the selected frame's headers and what the receiving device does | packet_sim.py: the routed legs are Model.deliver's (now recording each leg: egress port, next hop, the packet after NAT), so the path is ping's; between routers the frame crosses the VLAN's switches (access untagged, trunks tagged, native untagged, shut ports and STP-blocked ports out). ARP before each first frame to a next hop: the request floods the VLAN (frames leaving a switch at once move together; one arriving on a blocked port is shown dropped), the reply unicast; both ends learn. Fixed guest MACs, TTL from 64 minus one per router, 802.1Q tags, a red cross with the reason where a packet is dropped (no route, ACL, firewall). ui_simulation.py animates envelopes along the drawn cables; its source and destination lists follow the project (read as they open), and a source deleted while the panel is open is said, not a silent failure. A ping or traceroute to 127.0.0.0/8 answers on the device itself with no frame on a cable, as on Linux and Windows (the model sent it out the default route before). Computed from the project (a running lab included); ICMP only for now (no TCP/UDP, DHCP or DNS PDUs) |
| Layer 3 switch (inter-VLAN routing) | — (Catalyst 9200L terminal: `ip routing`, `interface vlan N` + `ip address` per VLAN, `ip route NET MASK NEXT-HOP`; `show ip route`, `show ip interface brief`) | svi.routing() reads the stored `ip routing` line (9200L only: a 2960 answers % Invalid input, and keeps one management SVI); svi.routed() gives each addressed, unshut SVI its guest device br0.N: the bridge itself tagged in VLAN N, a VLAN interface on it (agent VLAN_ADD on br0), the address; the guest forwards. Static routes go through the SVI whose network holds the next hop. Boot and live (`ip routing` / `no ip routing` typed on a running switch), read back (br0.N up with their addresses, routes, forwarding). The model routes through the switch the same way; before `ip routing`, `show ip route` prints IOS's Layer 2 « Default gateway is … ». At most 8 SVIs; no `no switchport` routed ports yet. Real-KVM test `test_native_microvm_layer3_switch` (on the Network LABS guest kernel) |
| Spanning tree on switch micro-VMs | — (a second cable between two switches; switch terminal: `spanning-tree vlan 1 priority N` / `root primary|secondary`, `spanning-tree cost N` / `port-priority N` on a port, `show spanning-tree [vlan 1]`) | A cable that closes a loop of switch micro-VMs turns classic STP on for them (spanning_tree.close_loops: lab timers hello 2 s, max age 6 s, forward delay 4 s; IOS short-method costs 19 Fa / 4 Gi). Each guest kernel runs its own 802.1D: the agent's BRIDGE_STP / BRIDGE_STP_PORT / BRIDGE_STP_OFF write sysfs, BRIDGE_STP_SHOW reads it back (check_switch compares state, priority, timers and port costs); ports stay down at boot until STP is set. Typed lines change it live; `root primary` is stored as the priority line it writes (24576). `show spanning-tree` is read from the running bridge (Root / Desg / Altn, FWD / BLK / LIS / LRN), or computed from the cables while the lab is stopped with the same election, so it already shows the port that will block; the canvas draws that port's end amber (a shut port red), and parallel cables between two devices side by side. One tree for all VLANs (VLAN 1's; other VLAN numbers are refused), classic STP only (no Rapid PVST+); a loop-free group may mix STP and non-STP switches (a guest bridge without STP passes BPDUs on). Micro-VM ports now have fixed MACs (runtime.guest_mac, from the node name and port), so bridge IDs, ARP and MAC tables stay the same across starts. Real-KVM test `test_native_microvm_stp` (one blocked port, root primary moves it, shutting the root port fails over) |
| IOS EIGRP for real | — (router terminal: `router eigrp AS`, `network A.B.C.D [wildcard]`, `eigrp router-id`; `show ip eigrp neighbors`, `show ip route` D, `show ip protocols`) | eigrp.py turns the IOS block into FRR's eigrpd configuration (wildcard or classful networks); the agent's EIGRP_RENDER/START/STOP/SHOW run zebra + eigrpd, at boot and live; D routes with IOS's GigabitEthernet metric (FRR's, which assumes 100 Mbit/s, divided by ten); the model computes the same routes. One dynamic protocol per router; FRR's eigrpd still sends hellos on a passive-interface. Real-KVM test `test_native_microvm_eigrp_ios` |
| Telnet and SSH into a device | — (PC `telnet A`, `ssh -l USER A`; IOS `telnet A`, `ssh -l USER A`) | The address must answer for real (a ping from where it is typed, through the guests) and no ACL may drop tcp 23/22 (network model); then IOS's vty rules: `transport input`, `login` + line `password` or `login local` + `username`, `crypto key generate rsa` with `ip domain-name` for SSH, `access-class N in`, three tries, `% No password set` for enable without a secret over a vty. The session is the target's CLI until `exit`. Real-KVM proof in `test_native_microvm_quick` (PC2 telnets into R1) |
| ARP and MAC tables, ipconfig | — (PC `ipconfig`, `ipconfig /all`, `arp -a`, `ip neigh`; IOS `show arp`, `show mac address-table`, `show ip route static|connected|rip|ospf|bgp`) | Read in the running guest: the agent's NEIGHBORS (`ip neigh`) and BRIDGE_FDB (the bridge's learned MACs over netlink, own entries left out); printed as Windows (PCs) and IOS print them. In a stopped lab, the ARP tables fill with the pings and traceroutes typed in its terminals (draft_lab.DraftLab.learn, from the model's path: on each link the sender resolves its next hop and the next hop keeps the sender, even when the echo is lost further on); each entry shows the MAC that holds the address now (a port's, or the HSRP / VRRP group's virtual MAC, so a failover keeps it) and goes when the address moves or the port shuts. A workbench window keeps one table for all its terminals and device pages. Its MAC tables stay empty. Unit test `test_draft_arp`; real-KVM checks in `test_native_microvm_switch_live` and `test_native_microvm_rip_ios` |
| A PC's real network commands | — (PC `netstat [-a -n -o -r -e -s]` / Linux `netstat -tuln|-rn|-i`, `route print` / `route -n`, `pathping [-q N] NAME|A.B.C.D`, `tracert|traceroute NAME`, `ping -n N`, `ipconfig /renew|/release`, `netsh interface show interface`, `netsh interface ipv4 show config|addresses|dnsservers|route`, `netsh interface ipv4 set address … source=dhcp|static`, `netsh interface ipv4 set|add dnsservers …`) | `network_labs/appliances/pc_net.py`. netstat reads the guest kernel's /proc/net/tcp, udp, dev and snmp (the agent's read-only PROCNET request); pathping is a real trace, then real echoes to each hop (loss counted at the link and the node); netsh changes go to the running PC (addresses, gateway, DNS servers, and a port moving to or from DHCP: the agent's DHCP_CLIENT_RENEW / RELEASE / STOP, BusyBox udhcpc's SIGUSR1 / SIGUSR2). Windows PCs print as French Windows, Linux PCs as Linux. A DNS server set by hand wins over the lease's. A Linux PC's terminal prints as the guest's BusyBox: `ping` with each reply's TTL and time and the round-trip line (nothing for a lost echo; a stopped lab: TTL 64 less one per router on the way back), `ifconfig [-a|NAME]` (MAC, broadcast, flags, the /proc/net/dev counters; zero while the lab is stopped), `ip [-4|-6] addr|link [show] [dev] NAME`, `route` (« default », « * »); the stopped lab's `ip addr` has each port's MAC (`show arp` on a router lists its own addresses). A Windows PC refuses Linux's commands as cmd.exe does (`ip`, also `ip addr add` and `ip route add`, `ifconfig`, `traceroute`, `wget`: « n’est pas reconnu en tant que commande interne… »); `route add` / `route delete`, which Windows has, get the lab's note (not taken yet; netsh sets the gateway); a Linux PC's list after an unknown command names only what it answers (no `route print`, `netsh`, `ipconfig /renew`); its `nslookup` with no DNS server ends as Windows' (« No response from server »). Unit tests `test_pc_net`, `test_linux_ip`; the agent's requests in `test_guest_control`; real KVM in `test_native_microvm_external` |
| traceroute / tracert | — (router terminal `traceroute A.B.C.D`, Huawei `tracert`, Junos `traceroute A.B.C.D [no-resolve]`, PAN-OS `traceroute host A.B.C.D`, FortiOS `execute traceroute A.B.C.D`, RouterOS `/tool traceroute A.B.C.D`, PC `traceroute` or `tracert`) | Real probes from the micro-VM, one hop per guest request (BusyBox traceroute, 1 s wait), three per hop; IOS, VRP, Junos (FreeBSD's), EOS and PAN-OS (Linux', « address (address) »), FortiOS, RouterOS (a table of hops: loss, last, average, best, worst, deviation), BusyBox and Windows (Packet Tracer PC) output. Stops after 3 silent hops in a row (IOS would go on to 30). A stopped lab answers from the network model. Real-KVM proof in `test_native_microvm_rip_ios` (four hops) |
| Switch management SVI | — (switch terminal: `interface vlan 1`, `ip address`, `no shutdown`, `ip default-gateway`) | One SVI per switch micro-VM, its address on the guest bridge (with VLAN filtering, the bridge itself joins the SVI's VLAN untagged); shut when created, as on a Catalyst; the default gateway comes from the stored `ip default-gateway` line when it lies in the SVI's subnet (so it may be typed first); live; the network model puts the SVI on its VLAN's segment; `sh ip int br` lists Vlan1. Real-KVM proof in `test_native_microvm_switch_live` |
| Switch changes on a running lab | — (switch terminal: `vlan N` / `name`, `switchport …`, `shutdown`) | Typed IOS lines change the running bridge: VLAN filtering turns on with the first VLAN, ports move untagged, shut ports go link-down; `show vlan brief`, `show interfaces status` as on a Catalyst. Real-KVM test `test_native_microvm_switch_live` (Network LABS kernel). `no vlan N` while ports still use N keeps the VLAN (IOS would make those ports inactive) |
| Router-on-a-stick: 802.1Q subinterfaces on router/firewall guests | `--router-on-a-stick` | Unnumbered trunk port with `ethN.VID` subinterfaces; needs the Network LABS kernel (`setup --download` fetches it) |
| DHCP server and client in guests | `--dhcp` | Local pool only; leases via `microvm-dhcp-leases` |
| Linux PCs as their own GNOME desktops | — (a Linux PC's « Gestion web »: Ubuntu, Debian, Fedora, Rocky) | native_products_linux.js: Ubuntu 24.04 (Yaru icons, Ubuntu Sans, the Ubuntu Dock, Ubuntu's wallpaper) or GNOME's own (Adwaita icons and wallpaper, Cantarell / Adwaita Sans), files taken from the distributions' packages with their licences (assets/linux, tools/build_linux_assets.py). Top bar, quick settings, overview / app grid, Settings › Réseau (Câblé switch, connection editor: IPv4 Automatique (DHCP) / Manuel, DNS → /api/host_ip), Terminal (GNOME Terminal, Console; each line via /api/host_command, read-only: ip a / route / neigh, ifconfig, hostname, ping, traceroute, nslookup, curl, wget -qO-), Files, a browser (/api/browse); the Text Editor of the dock and the app grid says « pas relié au laboratoire » (it threw a script error before). A Linux host with services keeps the server desktop and its Services. macOS keeps the generic desktop (no open artwork). Test `test_linux_pcs_are_gnome_desktops_the_distributions_own` |
| Several DHCP pools on a router guest | — (IOS: one `ip dhcp pool` per LAN or VLAN, e.g. router-on-a-stick `network` per subinterface) | `dhcp_server` holds the first pool, `dhcp_extra` up to seven more; one BusyBox udhcpd per pool on its port or subinterface (`DHCP_SERVE eth0.10 …`). Typed on a running router a pool starts, changes or stops at once (`DHCP_STOP` keeps the lease file, as IOS keeps its bindings); `no ip dhcp pool NAME`; running-config prints the excluded addresses then each pool; `show ip dhcp binding` lists every pool; the stopped-lab model leases from each pool. One pool per interface. Tests `test_dhcp_pools` (agent in namespaces) |
| Server services: DNS, web (HTTP), NTP, Syslog, TFTP | — (server desktop › « Services » tab: HTTP pages, DNS A/CNAME records, NTP, SYSLOG, TFTP; PC « Configuration IP » DNS server, « Navigateur web »; IOS `ip host`, `ip dns server`, `ip name-server`, `ntp master [N]`, `ntp server`, `logging host`, `logging trap`, `ip http server`) | dnsmasq answers DNS (A, CNAME, PTR from the A records; any other name NXDOMAIN), chrony answers NTP (its local reference at the given stratum; a server is stratum 1) and keeps the association of `ntp server` (`show ntp status|associations`, `show clock` without « * »; the guest clock itself is never set: chronyd -x); the agent's `--services` mode runs both, counts what they answer, collects syslog datagrams and serves TFTP itself; BusyBox httpd serves the pages. Clients for real: PC `nslookup` (A, CNAME, reverse, NXDOMAIN), `ping NAME`, `curl [-i]`, `wget -qO-`, `logread`; IOS `ping NAME` (« Translating … [OK] »), `show hosts`, `show logging` (buffer and collectors; log messages leave as IOS syslog datagrams, local7, filtered by `logging trap`). Boot and live changes; a stopped lab answers through the network model (UDP 53 / TCP 80 / UDP 123 checked through ACLs and firewalls). TFTP (RFC 1350, 64 KiB files): IOS `copy running-config|startup-config tftp:` and `copy tftp: running-config|startup-config` with IOS's questions (or `tftp://HOST/FILE`), the file merged back as IOS does; the server's files in its Services › TFTP tab and `ls -l /tftpboot`. Windows PCs answer `ping` / `nslookup` as Windows does, inline in their command prompt. Checked in network namespaces (BusyBox nslookup against dnsmasq, chrony's association, multi-block TFTP); real-KVM test `test_native_microvm_services` |
| OSPFv2 area 0 on router guests (BIRD 2 in the guest) | `--ospf` | Image built `microvm-rootfs --with-routing`; no static routes on OSPF routers; process-wide hello/dead; learned routes are never saved |
| Ways out of the lab: the Internet (NAT) and a bridge of this computer | `--external` (workbench: device › « 🌐 Vers l'extérieur ») | Lab-level `external` entries: a port joined to this computer by a veth. NAT: a gateway address on the computer, MASQUERADE of that subnet and FORWARD rules (first, ahead of ufw/Docker), DHCP (.100-.199, the gateway, itself as DNS) and DNS forwarded to the computer's resolver by a dnsmasq bound to the exit only (INPUT rules for 53 and 67; a PC put on the exit switches to DHCP), IP forwarding turned on and back off by the last lab out; a subnet already used on the computer is refused before start. Bridge: a Linux bridge (created and tagged `network-labs` if missing, removed once empty) shared with virt-manager/GNOME Boxes VMs or libvirt's `virbr0`. VirtualBox and VMware VMs cannot run beside KVM; their disks convert for virt-manager. Drawn as a cloud cabled to the port. Checked: `test_native_integration_external` (containers), `test_native_microvm_external` (real KVM) |
| Capture on a guest port | — (`capture LAB NODE ethN`) | Recorded on the host-side TAP |
| Isolation and limits | — | Jailer chroot, per-lab uid block, cgroup memory/CPU caps, vCPU and memory budgets (a device past the memory budget is refused in French with the memory asked, the reserve, the budget and how to raise `budget_mib`; a micro-VM with every port cabled says so, « son seul port » or « ses N ports ») |

## Micro-VM guests — not yet

- Static routes through a subinterface are unit-tested only. (Firewall and NAT rules on a tagged subinterface, eth0.20,
  are accepted since Codex's campus work: the agent, guest_control and guest_firewall take them.)
- Rapid PVST+/MST (classic STP runs), DHCP snooping, DAI and IP Source Guard on switch guests (port security, BPDU
  guard and LACP run).
- OSPF areas other than 0, OSPF on subinterfaces or switch guests, iBGP and route policies beyond announced networks,
  OSPF and BGP on one router (OSPF moves to FRR next), VRRPv3 and GLBP (HSRP and VRRPv2 run); RADIUS, SNMP and HTTPS inside guests
  (these exist on containers only; DNS, HTTP, NTP, Syslog and TFTP run in guests).
- Two DHCP pools on one router interface (udhcpd serves one pool per interface), and DHCP reservations on guests.
- IPv6 on guests.
- VMware/VirtualBox VMs beside a running lab (they cannot share the processor's virtualization with KVM; their disks
  convert for virt-manager, which joins a lab through a bridge exit). A DHCP server on a NAT exit (devices take a
  static address). VXLAN/EVPN, WAN.

## Containers (OCI) — what works

Bounded, tested profiles; see [LAN_PROTOCOL_COVERAGE.md](LAN_PROTOCOL_COVERAGE.md)
for exact limits of each.

- Switching: access/trunk VLANs, SVIs, common STP and scoped RSTP, LACP, port security,
  DHCP snooping, DAI, IP Source Guard, IGMP snooping, received LLDP.
- Routing: static IPv4/IPv6, OSPFv2 and OSPFv3 subsets (BIRD), router-on-a-stick.
- Addressing: DHCP (leases, reservations, relay, multiple pools), SLAAC, DHCPv6 IA_NA,
  relay and prefix delegation.
- Services: DNS (A/AAAA, UDP/TCP), HTTPS, Syslog (UDP/TCP/TLS), SNMP v2c/v3 with
  traps and informs, NTP, TFTP.
- Security and access: nftables filtering and NAT, IPv6 filtering, RA Guard,
  RADIUS (PAP/EAP-MD5) for SSH/Telnet, wired 802.1X.
- Lifecycle: start/stop, declarative save and cold restore, drift refusal, capture,
  `verify`/`probe` diagnostics, IOS-style `show` aliases.

## GUI

Tk desktop app (`python3 -m network_labs`) that opens the native lab workbench directly (the old
« Switching Studio » canvas window was removed; its engine and example labs stay, in `demo_labs.py`): the
workbench (topology editing, lifecycle, inspection, capture and console
entries) and browser-based management pages. For micro-VMs the workbench can add
host, router, firewall and switch nodes (kernel, disk, 1–16 ports, static addresses
or `dhcp`), start and stop the lab, show each node as running while its VMM is
alive, and capture on its ports. The interface form edits a micro-VM's name, port
addresses and gateway in the draft (typed `10.0.0.10/24`, `10.0.0.10/255.255.255.0` or `10.0.0.10 255.255.255.0`;
a missing mask is asked for, not read as a /32; mistakes are said in French). Every path (form, terminals, JSON)
refuses a port address no device holds, in the lab's words: a network's own address or its broadcast (a /31 or /32
has none), 0.x, 127.x, multicast and 240.x up; and a gateway at its network's broadcast, which Linux refuses. A
gateway at the PC's own address or at the network's is kept, as Linux keeps it, and its ping fails as there
(a routing loop, a gateway that does not answer). The « Ajouter » dialog reads its address the same way, for a container too, takes a whole number of ports (1 to 16, as its hint now says: it read 1 to 4) and says that a switch's ports take no address. A change the project refuses, typed in a terminal while the lab is stopped, is said as the reason alone (it was « Pas applicable à chaud … Enregistrer puis redémarrer », which would not have taken it either). The browser management pages offer each guest
role what it supports (VLAN ports on switches, subinterfaces on routers and firewalls,
DHCP server, firewall policy, resources). Draft changes apply on the next start.
**Appliquer le pare-feu au lab actif** sends a saved firewall policy to the running lab,
for containers and micro-VMs, with rollback on failure. A micro-VM has no console by
design (its agent takes typed requests only).

**One design: white and sky blue** (`appliances/design.py`): a white window, sky blue device tiles and cables, navy
text; every colour the modules set by hand lands on that palette (greys on a navy-to-white ramp, strong colours sky blue).
Few buttons: the rail holds the topology, the missions and ⚙ (project, log, JSON editor, tools, setup); three canvas tools
(cable, delete, fit); a device shows « Terminal », « Gestion web » and « ⋯ »; a mission « Charger », « Vérifier » (the
configuration, and real pings once the lab runs) and « Indice », its kernel and disk fields only until setup has filled
them. The Network LABS web pages (Network LABS view, Simple design, PC desktop) stay black and white. Copies of products'
own pages keep theirs.

**Smooth edges** (`appliances/smooth_art.py`). On Linux Tk draws a canvas's lines, ovals and polygons without
antialiasing, so up close a tile's corners, its icon, a state light and a card's corners had stepped edges. The device
tiles (their glow apart, under the cables), their icons and lights, the Internet cloud, the selection ring, the rail and
tool icons, the logo, the trace markers and every rounded box (cards, chips, pills, the segmented switch, the guide) are
now antialiased pictures, made in pure Python from the same shapes: each pixel takes its share of each shape from its
distance to the shape's edge, straight strokes land on whole pixels (hinted, as fonts are), corners keep the shape Tk gave
them, colours go through the design as the shapes' did, and the workbench makes each picture at its zoom (canvas.scale
moves a picture, never resizes it). Pictures are cached by shape, colour and size, so a redraw costs no more than before
(fewer canvas items); a new zoom level costs a few dozen milliseconds the first time. A large box is drawn in pieces (its
corners as pictures, the rest as rectangles). Still drawn by Tk: the cables (straight lines, which hover, drag and the
simulation use as shapes), dashed boxes (VLAN groups, firewall zones) and text, which Xft already smooths.

**Canvas, panel and guide.** Cables run straight between device tiles (parallel ones side by side); port names show for
the selected device, the cable under the pointer and while cabling (or always, from ⚙); a loaded lab is fitted and
centred. Device terminals and the packet simulation open as tabs of one panel under the canvas (`appliances/ui_dock.py`),
never in windows of their own: × closes a tab, the panel folds to its tabs or grows, and the device catalogue steps aside
while it is open. A « what to do next » card at the canvas's bottom right (`appliances/ui_guide.py`) follows the project
through add, cable, start and test (asking first for a PC's IP address when it has none) and its link does the step;
done, it shrinks to one line. « Simuler » in the top bar is lit while the simulation's tab is open (« Concevoir » folds it
away), the selected device's panel shows only beside the canvas (missions, JSON and tools take the whole width), and the
log's diagnostics read navy on white. « Ajuster » keeps the lab clear of the card (above it or beside it, whichever leaves
it larger; a lab that ends before the card keeps the whole canvas), and closing the card gives its room back.

**Unsaved changes.** Closing the window, « Nouveau », « Ouvrir », a template, a mission or a scenario first asks « Enregistrer
les modifications de « LAB » avant de … ? » when the project changed since it was opened or saved (Oui saves, Non leaves
the changes, Annuler stays): its devices, cables and configuration, typed in a stopped lab's terminal too, and the places
the user dragged devices to. Zoom, modes, the selection and the automatic layout are not changes; ▶ Démarrer saves first.
Another project closes the previous one's terminal and simulation tabs (`appliances/ui_project.py`).

**Terminals follow the lab.** An open terminal tab switches with its device (`ui_quick.follow_terminals`): ▶ Démarrer turns
a stopped lab's terminal, which typed into the project, into the micro-VM's own; ■ Arrêter turns it back, in the same tab
and with the panel's size kept. A running lab without its console server closes the project's terminal instead (it would
edit the project of a running lab) and says how to activate them. After an action, the line under the toolbar reads « Lab
démarré · LAB », « Lab arrêté · LAB » and so on, unless the action had more to say (how to open a terminal, a resumed lab).
No timer outlives its window: the trace animation, the mission setup's progress, tooltips and a paste in progress stop
with what they belong to. The command catalogue shares its height by weight: past five rows the list takes three quarters
of any extra room and gives it back first, so a short window keeps the example readable. The device panel's port table
lists every port down to the panel's note (a 16-port switch shows 15 rows at 1366×740, 12 at 1024×600, the wheel scrolls
the rest), and the mode switch in the top bar moves into the room between the project's name and the lab's state when the
middle of the bar would run over the state (a 1024×768 screen). In a window that narrow (960 pixels) a long project name
ends in « … » (whole under the pointer), the blank canvas's hint wraps in the middle of what is seen, the next-step card
narrows to the room beside the drawing tools (the other steps by their number), the docked simulation keeps « Ajouter le
ping » in sight (a shorter destination box, no legend, its step buttons by their symbol, named under the pointer, and the
status wrapped beside them), and the log of « Lab en direct » shows its events as a third tab instead of a second column
under 640 pixels. What the empty log says wraps at any width; the events' time and operation keep their width.

**Junos terminal.** A Juniper node's terminal behaves as Junos (`appliances/junos_console.py`): `configure` (the shared
candidate stays after an exit, « The configuration has been changed but not committed » on the next `configure`),
`configure private` (its changes go with it), `edit` / `up [N]` / `top` / `exit`, `[edit …]` before each prompt, `show [PATH]`
in braces from the current level, `| display set`, `| compare`, `commit check`, `commit`, `commit and-quit` (a refused commit
keeps the candidate), `rollback 0`, `run`, `status`; leaving with uncommitted changes asks « Exit with uncommitted changes?
[yes,no] (yes) ». Operational mode: `show configuration [PATH]`, `show version`, the pipes `match`, `except`, `find`,
`last N`, `count` and `no-more`; errors under a caret.

**Huawei terminal.** VRP views are named as on the device whatever the spelling typed (`interface g0/0/1` gives
`[R1-GigabitEthernet0/0/1]`; `area 1` gives `-area-0.0.0.1`). `display` commands run in every view, never kept as a
configuration line, and `display this` shows the view's configuration with the lines just typed in it. The
configuration and the tables name the ports in full as VRP does (`interface GigabitEthernet0/0/1`, ` sysname R1`,
defaults such as VLAN 1 left out); `display vlan` keeps VRP's short names and layout (`UT:GE0/0/1(U)`, then `TG:` on the
next line, (D) for a port that is down); `display ip interface brief` prints VRP's legend and counts and `*down` for a
port shut by `shutdown`.

**Huawei VRP services.** A Huawei AR router or S5700 switch takes the same services as the Cisco models, in VRP's own
syntax and rules (`network_labs/appliances/vendor_vrp.py`), each one driving the lab's real mechanism: ACLs (`acl number
2000-3999`, `acl name WEB advance` numbered down from 3999, rules stepped by 5, `traffic-filter inbound|outbound`; a
packet no rule matches passes, as on VRP), NAT on the outgoing port (`nat outbound 2000` as easy IP or with
`address-group`, `no-pat`, `nat static global … inside …`), DHCP (`dhcp enable` first, and `undo dhcp enable` takes the ports' DHCP lines with it; `ip pool` with `dhcp select
global`, `dhcp select interface` with `dhcp server …`, `dhcp select relay` with `dhcp relay server-ip`), VRRP (`vrrp vrid
N virtual-ip|priority|preempt-mode`), RIP (`rip 1`, classful `network`, `silent-interface`), and on the S5700 STP (`stp
root|priority|bpdu-protection`, 802.1t port costs, `stp cost`, `stp port priority`, `stp edged-port enable`), Eth-Trunk
(LACP only; a member must have default VLAN settings and gets them back when it leaves), trunk `allow-pass` that adds
VLANs, `port-security` (sticky MACs, `max-mac-num`, `protect-action`) and Vlanif routing. Access: `user-interface vty 0
4` with `authentication-mode aaa|password|none` and `protocol inbound`, `aaa` local users and their service types,
`undo telnet server enable`, `stelnet server enable`; `telnet` and `stelnet` from any node log in as VRP asks (`Login
authentication`, Username, Password, `Error: Local authentication is rejected.`). `sysname` changes the prompt at once and `display current-configuration`. Each view has VRP's prompt
(`[R1-acl-adv-3000]`, `[R1-ip-pool-LAN]`, `[R1-rip-1]`, `[R1-ui-vty0-4]`, `[R1-aaa]`, `[SW1-vlan10]`,
`[SW1-Eth-Trunk1]`); a system-view command typed in a view runs and the prompt goes back to `[R1]`. Every line is
checked as it is typed: a refused line is said at once (the caret and `Error: Unrecognized command`, `Wrong parameter`
or `Incomplete command`, or the device's own `Error: Please enable DHCP in the system view first.`) and the view's other
lines are kept. Displays (`network_labs/appliances/vrp_show.py`): `display acl all|N|name X`, `display ip pool [name
X|interface P] [used]` (a shut port keeps its pool; a note says whether the micro-VM hands the pool out, or what it waits for), `display dhcp relay all`, `display nat outbound|static|address-group|session all`, `display vrrp
[brief]`, `display rip`, `display rip 1 route`, `display stp [brief]`, `display eth-trunk [N]`, `display mac-address
[sticky]`, `display interface brief` and `display current-configuration interface P`, from the running guest or, lab
stopped, the network model; counters the lab does not keep are left out. Every display takes `| include|exclude|begin
REGEX` and `| no-more`, whole or abbreviated (`dis cur | i sysname`). Kept but without effect (the catalogue says so):
`stp mode rstp|mstp` (the micro-VM runs 802.1D) and `idle-timeout`. Tests `test_vrp`.

**MikroTik RouterOS services.** A MikroTik CCR router takes the same services in RouterOS 6's menus
(`network_labs/appliances/vendor_routeros.py`, kept menus in `routeros_store.py`), each driving the lab's real
mechanism: DHCP server (`/ip pool add`, `/ip dhcp-server add` disabled until `enable`, `network add`, `set
lease-time`), DHCP relay (`/ip dhcp-relay add` then `enable`), NAT (`/ip firewall nat add chain=srcnat
action=masquerade|src-nat`, `chain=dstnat action=dst-nat`, without an interface one entry per port), RIP (`/routing rip
network add`, `interface set passive=yes`) and OSPF (`/routing ospf instance set default router-id=…`, `network add`,
backbone only; RIP and OSPF together are refused), users and services (`/user add|set`, `/ip service disable|set
address=`) with telnet and ssh into the router (`Login: `, `[bob@R1] >`) and out of it (`/system telnet A`, `/system ssh
A user=NOM`). A pasted `/export` changes nothing, and a line typed inside a menu is refused as RouterOS refuses it
(`expected end of command (line 1 column N)`, `no such item`, `input does not match any value of interface`). Prints
(`network_labs/appliances/routeros_show.py`): `/ip pool [used] print`, `/ip dhcp-server [network|lease] print`, `/ip
dhcp-relay print`, `/ip firewall nat|filter|connection print`, `/routing rip [network|interface|route] print`,
`/routing ospf instance|network|interface|neighbor print`, `/user print`, `/ip service print`, from the running guest or,
lab stopped, the network model. Not yet: static leases on the micro-VMs' DHCP server, VRRP v3 and `/ip dns`. Tests
`test_routeros`.

**Vendor models.** The workbench library lists 56 manufacturer models from 36 brands
(`network_labs/appliances/native_models.py`): routers, switches, firewalls, client
workstations, servers and storage, and network peripherals. A model sets the node's
brand and model name, a default port count from the model's layout and the drawing;
containers also take the model's port names as aliases of their eth ports. The model
is checked against the node's role when the lab is validated. A modelled node still
runs Linux networking: no vendor firmware, logo or proprietary interface is loaded,
and vendor consoles stay as listed in `device_identity` (an IOS-style subset for Cisco
routers and switches in containers only).

Modelled nodes show their vendor's port names (FortiGate `port1`, Junos `ge-0/0/0` /
`xe-0/0/0`, RouterOS `ether1`, Catalyst `gi1/0/1`, Palo Alto `ethernet1/1`…) on the
canvas and in the port table, next to the Linux port they stand for.

**Guided missions (Scénarios tab).** Each mission loads a real micro-VM lab with vendor models,
a story, goals and hints (`appliances/missions.py`): *La route manquante* (troubleshooting,
Cisco ISR + Juniper MX), *Isoler un poste dans un VLAN* (Catalyst, needs the Network LABS
kernel) and *Publier un serveur derrière le pare-feu* (FortiGate VIP and policy). The student
configures with any tool (forms, vendor CLI, vendor web pages). **Vérifier la configuration**
grades the draft (routes, switchports, trunks, Virtual IPs, and packets run through the
firewall policy: DNAT, then first matching rule, then the default). **Tester sur le lab**
sends the mission's pings from the running guests (one sudo-confirmed request) and grades what
the network did. Two more missions: *Routage inter-VLAN sur un seul lien* (router-on-a-stick
troubleshooting: a subinterface tagged with the wrong VLAN) and *Distribuer les adresses avec
DHCP* (an IOS DHCP pool with excluded addresses). The IOS subset now covers 802.1Q
subinterfaces (`interface gi0/0/0.20`, `encapsulation dot1Q 20`) and DHCP pools (`ip dhcp
pool`, `network`, `default-router`, `dns-server`, `lease`, `ip dhcp excluded-address`). Each
student's best score, solved missions, hints used and micro-VM paths are kept in a private
`~/.config/network-labs/progress.json` (badges and a progression count on the mission list). Real-KVM tested: the broken route lab fails its pings, the IOS fix passes.

**OSPF between three vendors.** Router guests run real OSPFv2 (area 0) with BIRD 2 inside the guest:
the agent writes BIRD's configuration from typed fields only (`OSPF_START router-id hello dead
port:cost:stub:type:priority,...`), byte-identical to the lab's own rendering, which the startup and
the save read back. The guest's BusyBox `ip route` never prints a route's protocol, so BIRD's
routes are told apart by the metric BIRD's kernel protocol gives them (32). The vendor CLIs configure it: IOS and EOS `router ospf`, `router-id`, `network …
area 0`, `passive-interface`, `ip ospf cost|network|priority`; VRP `ospf 1 router-id`, `area 0.0.0.0`,
`network`, `silent-interface`, `ospf cost|network-type|dr-priority`; Junos `set protocols ospf area
0.0.0.0 interface … [passive | metric N | interface-type p2p]` and `routing-options router-id`. Live
`show ip ospf neighbor` (IOS, EOS), `show ospf neighbor` (Junos), `display ospf peer brief` (VRP) read
the guest's BIRD, and the route tables show OSPF routes with BIRD's metric. Mission *OSPF entre trois
constructeurs*: R2 (Juniper MX204) and R3 (Huawei AR6120) already run OSPF; the student brings R1
(Cisco ISR 4331) in, LAN passive; a real check reads R1's neighbour table (2.2.2.2 Full), then pings
cross the three routers. The workbench staggers three or more routers in a row and draws their
cables as L-shapes, clear of the titles. Mode panne gains an OSPF lab (same three routers) with three faults: OSPF
removed from R1, R2's link toward R3 made passive, R3 no longer advertising its LAN; each is repaired
from its own vendor's CLI and graded by comparing OSPF behaviour, not text. The device page's live relevé lists OSPF-learned
routes as « Apprise OSPF » (with BIRD's cost; never an écart), the OSPF interfaces (active or passive,
cost, Full neighbours) and the neighbour table, with a verdict when an active interface has no Full
neighbour.

**Generated scenarios (Mode panne › Scénarios générés, 1 200 réseaux).** Each number builds the same
micro-VM network (`appliances/scenarios.py`): one of four families (sites in a chain, a star around a core
router, a VLAN campus with or without router-on-a-stick, an Internet exit behind a FortiGate or Palo Alto
with NAT), with random size, addressing, names, vendor models and routing (static or OSPF), and one
random fault among 14 kinds: missing static route, route through the wrong neighbour, gateway or transit
address, host gateway, OSPF passive / unannounced network / removed, access VLAN, trunk VLAN, subinterface
tag, swapped cables, firewall rule, NAT. A network model (`appliances/network_model.py`: Ethernet segments
through access/trunk ports and plain bridges, connected networks, gateways, static and OSPF routes, DHCP
leases, firewall policy, masquerade and DNAT with replies tracked back) keeps only faults that change what
the network does, fixes what each probe (pings between hosts, up to 12) should give, and grades a repair
by behaviour: any correct fix passes (a device the probes start from, removed or renamed, is named and keeps the check failing: deleting the PC that must stay blocked is no fix). The student gets only a user ticket; « Un peu d’aide » reveals one
step per click (the probes in error, where the packet stops, the device, the kind of fault, the
solution), each counted in the progress file. Generated labs open in a tree layout (sites side by side,
LANs under their router, hosts grouped by VLAN) zoomed to fit; a VLAN box covers one island of cabled
switches, so VLAN 1 at two sites is two LANs. The model agrees with every lab tested on
real guests; all 1 200 scenarios are distinct and generated in about 15 s by the unit tests.

**Unique scenarios and « Mes scénarios gardés ».** « ✨ Nouveau » draws a scenario from a random 40-bit seed
outside the catalogue, shown as a code (`NL-XXXX-XXXX`, Crockford base 32; the code rebuilds it). Every
scenario a student is given leaves a fingerprint (its network without the micro-VM paths, and its fault) in
the private progress file, and a new one is drawn again if it matches one already seen: the same network and
fault never come twice. « ★ Garder ce scénario » saves the whole scenario (broken and working labs, pings,
expected results, fault, ticket) as a private JSON file under `~/.config/network-labs/scenarios/`, so it comes
back identical even if the generator changes, with today's kernel and disk paths; the list reopens or deletes
it. Real pings for a generated or saved scenario carry the scenario's own probes in the privileged mission
request (validated: node names, IPv4 addresses, at most 12), since the backend cannot rebuild it.

**Packet replay (PCAP tab › Suivre un paquet).** From the selected running node, one real ping is
sent while every link of the lab is recorded at once (`appliances/packet_trace.py`, one bounded
capture per link, no lab lock held while recording). The workbench then replays the packet on the
topology, cable by cable in time order: request in orange, reply in green, with the addresses
seen on each wire, the 802.1Q tag and a NAT mark where the addresses change, plus a hop table.
Real-KVM tested on the NAT firewall: VM2's request leaves as 192.0.2.20 and crosses FW1's
outside link as 198.51.100.1.

**Troubleshooting mode (Mode panne).** Three working labs (two routed sites, two VLAN
switches, a NAT firewall) each get one hidden fault drawn at random from ten
(`appliances/faults.py`): a missing route, a wrong router address, a wrong host gateway, a
port in the wrong VLAN, a trunk without its VLAN, a removed or denied firewall policy, a
removed Virtual IP. Only the user's symptom is shown; hints end with the solution. Grading
checks the repair (by behaviour for firewall policies) without naming the fault before it is
repaired, and runs each lab's health probes on the running guests. Real-KVM tested: the
firewall lab's probes hold on the working lab and the inbound-deny fault fails the
publication probe.

**Device pages.** The GUI tab opens with a device header (drawing, name, brand · model, role,
status, port count, runtime, CLI syntax). The browser management page (**Gestion web**) shows
a product header, a front panel with every model port (declared ports with link LED, details
and neighbour; switch ports coloured by VLAN; undeclared model ports dimmed) and a dashboard per
role: firewall security policy and NAT tables, router interfaces (with 802.1Q subinterfaces)
and declared routing table, switch VLAN membership and port modes. Tables use vendor port
names; switches show no address fields. All values come from the lab draft
(`appliances/device_view.py`, `native_device_view.js`).
On a running lab, **Relever l’état réel** on the dashboard reads the node (one sudo-confirmed
`show` request: interfaces and addresses, routes, the switch bridge's VLAN entries, and a
firewall's tracked connections) and compares it row by row with the draft: each interface,
static route and VLAN entry is marked conforming, missing or undeclared. Real-KVM tested on
the NAT firewall (its ports and the masqueraded ICMP session).

**FortiOS-style pages (Fortinet models).** Gestion web opens on a page organised like FortiOS
(Dashboard › Status; Network › Interfaces, Static Routes; Policy & Objects › Firewall Policy,
Virtual IPs; System › Settings) with its terms, table columns and Create New → form → OK flow,
in a neutral look (no vendor logo, colours or assets). Each form shows the FortiOS CLI block it
sends, applied to the draft by the CLI tab's parser (`/api/cli`). Policy NAT (`set nat enable`)
and Virtual IPs (`config firewall vip`, with port forwarding) are part of the FortiOS subset.
The page carries FortiOS's whole menu tree; items the lab cannot back (security profiles, VPN,
SD-WAN, HA, FortiGuard, …) are shown greyed with the reason instead of forms that would do
nothing. The interface form includes the DHCP server (`config system dhcp server` with
`config ip-range`), served by the node's real DHCP daemon.
"Vue Network LABS" returns to the standard device page.

**Vendor configuration console (CLI tab).** Cisco, Fortinet, Juniper, MikroTik, Arista, Huawei and
Palo Alto models show their lab configuration in IOS, FortiOS, Junos, RouterOS, EOS, VRP or PAN-OS syntax
(`network_labs/appliances/vendor_config.py`), and commands typed there are written to the
lab draft and validated like the forms; a refused command is reported with its line.
Subsets: interface addresses and static routes in all four; firewall policies in FortiOS
(`config firewall policy`) and RouterOS (`/ip firewall filter`, chain forward); VLANs and
access/trunk switchports in IOS, EOS and VRP (`vlan batch`, `port link-type`); PAN-OS zones
(one port per zone), static routes and security rules (`application any` only; route names are not kept). They work for micro-VMs and containers alike because they
edit the draft; the change reaches the guests on the next start (or the live firewall
action). This is configuration syntax, not the vendor's operating system: there is no
live state beyond the read-only commands below, and other brands keep the forms only.

**Live vendor `show` commands (CLI tab, running lab).** The same brands print the running node's
state in their vendor's layout (`network_labs/appliances/vendor_show.py`): IOS `show ip interface
brief`, `show ip route`, `show vlan brief` (switches; abbreviations such as `sh ip ro` work);
FortiOS `get system interface`, `get router info routing-table all`; Junos `show interfaces terse`,
`show route`; RouterOS `/interface print`, `/ip address print`, `/ip route print`; EOS `show ip
interface brief`, `show ip route`, `show vlan`; VRP `display ip interface brief`, `display ip
routing-table`, `display vlan`; OSPF neighbours on router guests running OSPF (see above); PAN-OS `show interface all`, `show routing route`.
The ARP table on every brand (`network_labs/appliances/vendor_arp.py`, IOS and EOS `show arp` in ios_exec): Junos `show arp
[no-resolve]`, VRP `display arp` (its own addresses as type I too), RouterOS `/ip arp print`, FortiOS `get system arp`, PAN-OS
`show arp all`: what the guest kernel resolved, or in a stopped lab what its pings and traceroutes resolved. Tests
`test_vendor_arp`, `test_draft_arp`.
Each brand's first commands (`network_labs/appliances/vendor_status.py`): VRP `display version`, RouterOS `/system
identity print`, `/system resource print` and `/system clock print`, FortiOS `get system status`, PAN-OS `show system
info` and `show clock`, Junos `show system uptime`, in each device's layout with the node's own name, model, memory,
clock and uptime (the terminal's, as IOS `show version`); the software version is the CLI's, and no serial number,
licence or load is made up. IOS `show interfaces` says what each model's ports are (ISR4331-3x1GE, Fast or Gigabit
Ethernet on a Catalyst, EtherSVI, Arista's Ethernet) with the guest's own MAC address, why a switch port is down
(connected, notconnect, disabled, err-disabled) and a subinterface's 802.1Q VLAN; `show interfaces description` lists
each port, its state and its description. All brands but PAN-OS take the start of each word (`/ip ad pr`, `get sys
int`, `sh int ter`), RouterOS for its changes too (`/ip ad add …`). A command the device does not have is refused as
the device refuses it, the caret or column on the word as typed (`dis ip` is incomplete): VRP's caret and `Error:
Unrecognized command found at '^' position.` (Incomplete, Ambiguous), RouterOS `bad command name X (line 1 column N)`
(a menu it does not have too, `/ip ad foo`), FortiOS `Unknown action 0` or `command parse error before 'X'`, PAN-OS
`Unknown command: X` or `Invalid syntax.`, as IOS and Junos already did. On a router-on-a-stick the ARP tables of every
brand list the subinterfaces' addresses and neighbours, and Junos names each VLAN subinterface as the port's unit
(`xe-0/0/0.10`). The RouterOS terminal moves into a menu as RouterOS 6 does: `/ip address` (or `ip ad`) changes the
prompt to `[admin@R1] /ip address>`, where `print`, `add …` and `export` run; `..` goes up a menu (`.. route print`
runs the menu above's command), `/` back to the top, a `/…` command runs from the root and Tab completes from the menu.
A `#` line is a comment, so a pasted `/export` runs line by line.
Tests `test_vendor_status`, `test_vendor_arp`.
Route tables list what OSPF, BGP or RIP learned beside connected and static routes (RouterOS `ADo`, `ADb`, `ADr`) and go by
network, as the devices print them; EOS puts the default route under « Gateway of last resort: », FortiOS prints its
« Routing table for VRF=0 » line and each static route's priority and weight. One sudo-confirmed
`show` request reads the node (micro-VM agent read-only requests, or `ip -j` in a container); later
commands format that observation locally until **Relire**. Vendor `ping` (`ping`, `execute ping`, `/ping`,
`ping host`) sends five real one-second echo requests from the running node (guest agent or the
container's namespace) and prints them in the vendor's layout (Junos and FortiOS print no line for a lost echo,
FortiOS times to a tenth; EOS and PAN-OS as Linux' iputils; RouterOS 6 in whole milliseconds); each ping is its own
sudo-confirmed request. This gives micro-VM nodes a GUI ping. Values come from Linux only: no counters,
timers or hardware fields a Linux node does not have. Real-KVM tested in the router-chain test.

## How to run

```bash
python3 -m network_labs                                   # desktop app
python3 -m network_labs.appliances doctor                 # what this host can run
python3 -m network_labs.appliances setup --download      # first launch: verified Firecracker + kernel, one full disk
python3 -m network_labs.appliances microvm-rootfs --busybox "$(command -v busybox)" \
    --with-agent --with-firewall --output guest.ext4      # guest disk image
python3 -m network_labs.appliances microvm-example --dhcp --kernel vmlinux --disk guest.ext4 > lab.json
sudo python3 -m network_labs.appliances start lab.json
sudo python3 -m network_labs.appliances status microvm-dhcp
sudo python3 -m network_labs.appliances stop microvm-dhcp
```

Micro-VMs need Linux with `/dev/kvm`, `firecracker` (and optionally `jailer`) and a
guest kernel; the CI job pins Firecracker v1.10.1 and its CI kernel 5.10.

Packaging and installation: `pyproject.toml` makes the project a pip-installable package with no dependency beyond
the standard library (`network-labs` opens the workbench, `network-labs-lab` is the command line above).
`.github/workflows/guest-kernel-release.yml` builds the Network LABS guest kernel (802.1Q, bonding, macvlan), boots it on
KVM and publishes it with its corresponding source (Run workflow on `main`, or a pushed `guest-kernel-*` tag). Published
as `guest-kernel-5.10.223-nl1`, its SHA-256 pinned in `setup.GUEST_KERNEL`: `setup --download` fetches it instead of
Firecracker's kernel.

Licence: GPL-3.0-or-later (`LICENSE`); bundled third-party files and the trademarks the pages name are listed in
`THIRD_PARTY_NOTICES.md`.

## Tests

- Unit tests: `python3 -m unittest discover -s tests` (privileged and KVM cases skip
  without root, containers or `/dev/kvm`).
- CI: `.github/workflows/tests.yml` runs about 60 jobs on push and pull request;
  `microvm-kvm` runs when dispatched with `suite: microvm-kvm`, and every night from `nightly.yml`, which also
  installs the project as the README says on a clean runner and starts a real lab on what setup prepared.
- `lint-and-fuzz`: pyflakes over the whole tree (clean), then the guest agent under libFuzzer with ASan and UBSan for
  two minutes (`tests/fuzz`: HSRP and port-guard frames, Syslog, TFTP and the host's typed fields, with the keepalived,
  dnsmasq and chrony configurations written from them: no field may add a line of its own). A ten-minute run on four
  cores (21 million inputs) found nothing. DNS, NTP, VRRP and the DHCP relay are no longer parsed by the agent: dnsmasq,
  chrony and keepalived do it.
- `device-pages`: every one of the 56 device models' pages in Chromium, with hostile text in the configuration
  (`test_page_smoke`), and the products' own forms (`test_product_pages`).
- Ubuntu 26.04 runners are not supported yet; jobs are pinned to 24.04.

## Known limits

- A live firewall change on a guest briefly pauses forwarding (containers change atomically).
- Guest DHCP and NAT depend on the guest kernel; the current one supports both.
- `main` now holds the full history; new work branches from `main`.
- Pull requests must pass `tools/check_added_lines.py`: no joined statements and no lines
  over 140 characters on the lines they add (existing code is not checked). It reads the files
  on disk against the merge base, so uncommitted changes are checked where they are.
