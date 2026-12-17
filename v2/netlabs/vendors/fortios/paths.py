"""Every `config` path of the FortiOS 7.4.4 CLI Reference (docs.fortinet.com, its table
of contents), by first word: `config firewall vip` exists on a real FortiGate even where
the lab does not simulate it, and the lab says so instead of a parse error."""

from __future__ import annotations

_PATHS = {
    'alertemail': 'setting',
    'antivirus': 'exempt-list,profile,quarantine,settings',
    'application': 'custom,group,list,name,rule-settings',
    'authentication': 'rule,scheme,setting',
    'automation': 'setting',
    'casb': 'profile,saas-application,user-activity',
    'certificate': 'ca,crl,local,remote',
    'diameter-filter': 'profile',
    'dlp': (
        'data-type,dictionary,exact-data-match,filepattern,fp-doc-source,profile,sensitivity,'
        'sensor,settings'),
    'dnsfilter': 'domain-filter,profile',
    'dpdk': 'cpus,global',
    'emailfilter': 'block-allow-list,bword,dnsbl,fortishield,iptrust,mheader,options,profile',
    'endpoint-control': 'fctems,fctems-override,settings',
    'ethernet-oam': 'cfm',
    'extension-controller': (
        'dataplan,extender,extender-profile,extender-vap,fortigate,fortigate-profile'),
    'file-filter': 'profile',
    'firewall': (
        'DoS-policy,DoS-policy6,access-proxy,access-proxy-ssh-client-cert,'
        'access-proxy-virtual-host,access-proxy6,acl,acl6,address,address6,address6-template,'
        'addrgrp,addrgrp6,auth-portal,central-snat-map,city,country,decrypted-traffic-mirror,'
        'dnstranslation,global,identity-based-route,interface-policy,interface-policy6,'
        'internet-service,internet-service-addition,internet-service-append,'
        'internet-service-botnet,internet-service-custom,internet-service-custom-group,'
        'internet-service-definition,internet-service-extension,internet-service-group,'
        'internet-service-ipbl-reason,internet-service-ipbl-vendor,internet-service-list,'
        'internet-service-name,internet-service-owner,internet-service-reputation,'
        'internet-service-sld,internet-service-subapp,ip-translation,ipmacbinding setting,'
        'ipmacbinding table,ippool,ippool6,ipv6-eh-filter,ldb-monitor,local-in-policy,'
        'local-in-policy6,multicast-address,multicast-address6,multicast-policy,'
        'multicast-policy6,network-service-dynamic,on-demand-sniffer,policy,profile-group,'
        'profile-protocol-options,proxy-address,proxy-addrgrp,proxy-policy,region,schedule group,'
        'schedule onetime,schedule recurring,security-policy,service category,service custom,'
        'service group,shaper per-ip-shaper,shaper traffic-shaper,shaping-policy,shaping-profile,'
        'sniffer,ssh host-key,ssh local-ca,ssh local-key,ssh setting,ssl setting,ssl-server,'
        'ssl-ssh-profile,traffic-class,ttl-policy,vendor-mac,vip,vip6,vipgrp,vipgrp6,'
        'wildcard-fqdn custom,wildcard-fqdn group'),
    'ftp-proxy': 'explicit',
    'icap': 'profile,server,server-group',
    'ips': 'custom,decoder,global,rule,rule-settings,sensor,settings,view-map',
    'log': (
        'custom-field,disk filter,disk setting,eventfilter,fortianalyzer filter,'
        'fortianalyzer override-filter,fortianalyzer override-setting,fortianalyzer setting,'
        'fortianalyzer-cloud filter,fortianalyzer-cloud override-filter,'
        'fortianalyzer-cloud override-setting,fortianalyzer-cloud setting,fortianalyzer2 filter,'
        'fortianalyzer2 override-filter,fortianalyzer2 override-setting,fortianalyzer2 setting,'
        'fortianalyzer3 filter,fortianalyzer3 override-filter,fortianalyzer3 override-setting,'
        'fortianalyzer3 setting,fortiguard filter,fortiguard override-filter,'
        'fortiguard override-setting,fortiguard setting,gui-display,memory filter,'
        'memory global-setting,memory setting,null-device filter,null-device setting,setting,'
        'syslogd filter,syslogd override-filter,syslogd override-setting,syslogd setting,'
        'syslogd2 filter,syslogd2 override-filter,syslogd2 override-setting,syslogd2 setting,'
        'syslogd3 filter,syslogd3 override-filter,syslogd3 override-setting,syslogd3 setting,'
        'syslogd4 filter,syslogd4 override-filter,syslogd4 override-setting,syslogd4 setting,'
        'tacacs+accounting filter,tacacs+accounting setting,tacacs+accounting2 filter,'
        'tacacs+accounting2 setting,tacacs+accounting3 filter,tacacs+accounting3 setting,'
        'threat-weight,webtrends filter,webtrends setting'),
    'monitoring': 'np6-ipsec-engine,npu-hpe',
    'nsxt': 'service-chain,setting',
    'report': 'layout,setting',
    'router': (
        'access-list,access-list6,aspath-list,auth-path,bfd,bfd6,bgp,community-list,'
        'extcommunity-list,isis,key-chain,multicast,multicast-flow,multicast6,ospf,ospf6,policy,'
        'policy6,prefix-list,prefix-list6,rip,ripng,route-map,setting,static,static6'),
    'rule': 'fmwp,otdt,otvp',
    'sctp-filter': 'profile',
    'ssh-filter': 'profile',
    'switch-controller': (
        '802-1X-settings,acl group,acl ingress,auto-config custom,auto-config default,'
        'auto-config policy,custom-command,dsl policy,dynamic-port-policy,flow-tracking,'
        'fortilink-settings,global,igmp-snooping,initial-config template,initial-config vlans,'
        'lldp-profile,lldp-settings,location,mac-policy,managed-switch,network-monitor-settings,'
        'ptp interface-policy,ptp profile,qos dot1p-map,qos ip-dscp-map,qos qos-policy,'
        'qos queue-policy,quarantine,remote-log,security-policy 802-1X,'
        'security-policy local-access,sflow,snmp-community,snmp-sysinfo,snmp-trap-threshold,'
        'snmp-user,storm-control,storm-control-policy,stp-instance,stp-settings,switch-group,'
        'switch-interface-tag,switch-log,switch-profile,system,traffic-policy,traffic-sniffer,'
        'virtual-port-pool,vlan-policy'),
    'system': (
        '3g-modem custom,accprofile,acme,admin,affinity-interrupt,affinity-packet-redistribution,'
        'alarm,alias,api-user,arp-table,auto-install,auto-script,automation-action,'
        'automation-destination,automation-stitch,automation-trigger,autoupdate schedule,'
        'autoupdate tunneling,bypass,central-management,console,csf,custom-language,ddns,'
        'dedicated-mgmt,device-upgrade,dhcp server,dhcp6 server,dnp3-proxy,dns,dns-database,'
        'dns-server,dns64,dscp-based-priority,elbc,email-server,evpn,external-resource,'
        'fabric-vpn,federated-upgrade,fips-cc,fortiguard,fortindr,fortisandbox,fsso-polling,'
        'ftm-push,geneve,geoip-override,global,gre-tunnel,ha,ha-monitor,icond,ike,interface,ipam,'
        'ipip-tunnel,ips,ips-urlfilter-dns,ips-urlfilter-dns6,ipsec-aggregate,'
        'ipv6-neighbor-cache,ipv6-tunnel,isf-queue-profile,link-monitor,lldp network-policy,'
        'lte-modem,mac-address-table,management-tunnel,mobile-tunnel,modem,nd-proxy,netflow,'
        'network-visibility,np6,np6xlite,npu,npu-post,npu-setting prp,npu-vlink,ntp,'
        'object-tagging,password-policy,password-policy-guest-admin,pcp-server,physical-switch,'
        'pppoe-interface,probe-response,proxy-arp,ptp,replacemsg admin,replacemsg alertmail,'
        'replacemsg auth,replacemsg automation,replacemsg custom-message,'
        'replacemsg fortiguard-wf,replacemsg ftp,replacemsg http,replacemsg icap,replacemsg mail,'
        'replacemsg nac-quar,replacemsg spam,replacemsg sslvpn,replacemsg traffic-quota,'
        'replacemsg utm,replacemsg webproxy,replacemsg-group,replacemsg-image,resource-limits,'
        'saml,sdn-connector,sdn-proxy,sdwan,serial-port,session-helper,session-ttl,settings,'
        'sflow,sit-tunnel,smc-ntp,sms-server,snmp community,snmp mib-view,snmp sysinfo,snmp user,'
        'speed-test-schedule,speed-test-server,speed-test-setting,ssh-config,sso-admin,'
        'sso-forticloud-admin,sso-fortigate-cloud-admin,standalone-cluster,storage,stp,'
        'switch-interface,timezone,tos-based-priority,vdom,vdom-dns,vdom-exception,vdom-link,'
        'vdom-netflow,vdom-property,vdom-radius-server,vdom-sflow,vin-alarm,virtual-switch,'
        'virtual-wire-pair,vne-tunnel,vxlan,wccp,wireless ap-status,wireless settings,zone'),
    'user': (
        'adgrp,certificate,domain-controller,exchange,external-identity-provider,fortitoken,fsso,'
        'fsso-polling,group,krb-keytab,ldap,local,nac-policy,password-policy,peer,peergrp,pop3,'
        'quarantine,radius,saml,security-exempt-list,setting,tacacs+'),
    'videofilter': 'keyword,profile,youtube-key',
    'virtual-patch': 'profile',
    'voip': 'profile',
    'vpn': (
        'certificate ca,certificate crl,certificate local,certificate ocsp-server,'
        'certificate remote,certificate setting,ipsec concentrator,ipsec fec,ipsec forticlient,'
        'ipsec manualkey,ipsec manualkey-interface,ipsec phase1,ipsec phase1-interface,'
        'ipsec phase2,ipsec phase2-interface,kmip-server,l2tp,pptp,qkd,ssl client,ssl settings,'
        'ssl web host-check-software,ssl web portal,ssl web realm,ssl web user-bookmark,'
        'ssl web user-group-bookmark'),
    'waf': 'main-class,profile,signature,sub-class',
    'wanopt': (
        'auth-group,cache-service,content-delivery-network-rule,peer,profile,remote-storage,'
        'settings,webcache'),
    'web-proxy': (
        'debug-url,explicit,fast-fallback,forward-server,forward-server-group,global,profile,'
        'url-match,wisp'),
    'webfilter': (
        'content,content-header,fortiguard,ftgd-local-cat,ftgd-local-rating,'
        'ips-urlfilter-cache-setting,ips-urlfilter-setting,ips-urlfilter-setting6,override,'
        'profile,search-engine,urlfilter'),
    'wireless-controller': (
        'access-control-list,ap-status,apcfg-profile,arrp-profile,ble-profile,bonjour-profile,'
        'global,hotspot20 anqp-3gpp-cellular,hotspot20 anqp-ip-address-type,'
        'hotspot20 anqp-nai-realm,hotspot20 anqp-network-auth-type,'
        'hotspot20 anqp-roaming-consortium,hotspot20 anqp-venue-name,hotspot20 anqp-venue-url,'
        'hotspot20 h2qp-advice-of-charge,hotspot20 h2qp-conn-capability,'
        'hotspot20 h2qp-operator-name,hotspot20 h2qp-osu-provider,'
        'hotspot20 h2qp-osu-provider-nai,hotspot20 h2qp-terms-and-conditions,'
        'hotspot20 h2qp-wan-metric,hotspot20 hs-profile,hotspot20 icon,hotspot20 qos-map,'
        'inter-controller,log,mpsk-profile,nac-profile,qos-profile,region,setting,snmp,'
        'ssid-policy,syslog-profile,timers,vap,vap-group,wag-profile,wids-profile,wtp,wtp-group,'
        'wtp-profile'),
}

PATHS = frozenset(f'{head} {tail}'.strip() for head, tails in _PATHS.items()
                   for tail in tails.split(','))


def real_path(words: list[str]) -> str | None:
    """The longest real path WORDS start with, each word maybe abbreviated; None: none."""
    candidates = [path.split() for path in PATHS]
    found = None
    for index, word in enumerate(words):
        names = {path[index] for path in candidates if len(path) > index}
        matches = [word] if word in names else [n for n in names if n.startswith(word)]
        if len(matches) != 1:
            break
        candidates = [path for path in candidates
                      if len(path) > index and path[index] == matches[0]]
        whole = [path for path in candidates if len(path) == index + 1]
        if whole:
            found = ' '.join(whole[0])
    return found
