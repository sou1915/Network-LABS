"""Offline, self-contained report built only from this invocation's observations."""
from html import escape
from pathlib import Path
import json

TEMPLATE = Path(__file__).with_name('report.html')


def write(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'result.json').write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    reference = data['mode'] == 'reference'
    phases = data['phases']
    rows = []
    for p in phases:
        expected = 'Réponse' if p['expected'] else 'Silence'
        verdict = 'Conforme' if p['passed'] else 'Écart'
        rows.append(f"<tr><th>{escape(p['name'])}</th><td>{p['vlan']}</td><td>{expected}</td>"
                    f"<td>{p['received']} / {p['sent']}</td><td><strong>{verdict}</strong></td></tr>")
    if not rows:
        rows.append('<tr><td colspan="5">Aucune sonde mesurée.</td></tr>')
    timing = data.get('tarit', {})
    details = ''.join(f"<h3>{escape(p['name'])}</h3><pre>{escape(p['output'])}</pre>" for p in phases)
    fields = dict(state=data['status'], mode='Banc Linux de référence' if reference else 'Micro-VM Tarit · Docker',
                  pc='Namespace Linux' if reference else 'Micro-VM · Tarit',
                  peer='CapeOS Bolt · moteur L2' if reference else 'CapeOS Bolt · conteneur',
                  status={'pass': 'Validé', 'fail': 'Écart détecté', 'error': 'Interrompu'}[data['status']],
                  count=f"{sum(p['passed'] for p in phases)} / 3", rows=''.join(rows),
                  timing=(f"Démarrage → agent • {timing['cold_to_agent_ms']} ms<br>"
                          f"Restauration → réseau prêt • {timing['restore_to_network_ms']} ms"
                          if 'restore_to_network_ms' in timing else 'Aucune mesure de restauration Tarit.'),
                  details=details or '<p>Aucune sortie ICMP disponible.</p>',
                  error=escape(data.get('error', '')), date=escape(data['started']))
    (folder / 'index.html').write_text(TEMPLATE.read_text().format_map(fields))
