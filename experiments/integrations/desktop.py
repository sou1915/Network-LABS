"""Prepare the native file-auth profile consumed by Apache Guacamole."""
import hashlib
import ipaddress
import os
import re
import secrets
from xml.etree import ElementTree as ET

from .tunnel import save


def profile(folder, host, port, login):
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        if len(host) > 253 or not all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', part)
                                      for part in host.split('.')):
            raise ValueError('Hôte Windows invalide.') from None
    if not 1 <= port <= 65535 or not re.fullmatch(r'[A-Za-z0-9_.-]{1,48}', login):
        raise ValueError('Port RDP ou identifiant Guacamole invalide.')
    directory = folder / 'guacamole'
    directory.mkdir(mode=0o700, exist_ok=True)
    password = secrets.token_urlsafe(24)
    root = ET.Element('user-mapping')
    auth = ET.SubElement(root, 'authorize', username=login, encoding='sha256',
                         password=hashlib.sha256(password.encode()).hexdigest())
    connection = ET.SubElement(auth, 'connection', name='Poste Windows')
    ET.SubElement(connection, 'protocol').text = 'rdp'
    for k, v in {'hostname': host, 'port': str(port), 'security': 'nla', 'ignore-cert': 'false',
                 'resize-method': 'display-update'}.items():
        ET.SubElement(connection, 'param', name=k).text = v
    save(directory / 'user-mapping.xml', ET.tostring(root, encoding='unicode'))
    # The unprivileged Tomcat user reads this single, read-only bind mount;
    # the state directory above the mount stays private to the local user.
    directory.chmod(0o755)
    os.chmod(directory / 'user-mapping.xml', 0o644)
    return password


def target(folder):
    path = folder / 'guacamole' / 'user-mapping.xml'
    if not path.exists():
        return None
    params = {p.get('name'): p.text for p in ET.parse(path).findall('./authorize/connection/param')}
    return f"{params['hostname']}:{params['port']}"
