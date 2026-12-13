"""Bundle a Studio recording and interactive editors for offline use."""

import argparse
import base64
import json
from pathlib import Path

from .runner import CAMPUS
from .wan import EXTRA
from .web import FONTS, STATIC, WAN, measure


def standalone(
    firewall,
    rules=False,
    vendors=False,
    terminal=False,
    switch=False,
    routing="ospf",
    endpoints=False,
    live=False,
    live_wan=False,
):
    endpoints = endpoints or live
    if vendors or terminal or switch or endpoints or live_wan:
        folder = (
            CAMPUS.parents[1]
            / "evidence"
            / (
                "live-wan"
                if live_wan
                else "live"
                if live
                else "endpoints"
                if endpoints
                else "switch"
                if switch
                else "vendors"
                if vendors
                else "terminal"
            )
        )
        report = json.loads((folder / "report.json").read_text())
        data = measure(
            CAMPUS if vendors or switch or endpoints else WAN,
            "simulation",
            "ospf",
            report["info"]["source"] == "PC2",
            lambda _: None,
            None,
            firewall=live_wan,
            access=report["info"].get("access"),
            pc_addresses={
                n: pc["address"] for n, pc in report["info"]["endpoints"].items()
            }
            if endpoints
            else None,
        )
        if live_wan:
            # FW1 stays cabled to the same physical interfaces on reversal.
            data["links"] = [
                link for link in data["links"] if "FW1" not in (link[0], link[2])
            ] + report["info"]["firewall"]["links"]
        if switch:
            data["console"] = "SW1"
        data.update(
            archived=True,
            report=report,
            pcap=base64.b64encode((folder / "router.pcap").read_bytes()).decode(),
        )
    else:
        data = measure(
            WAN,
            "example" if rules else "archive",
            routing,
            False,
            None,
            None,
            firewall=firewall or rules,
        )
    # Keep captured payloads inert even if a project contains HTML in a device name.
    recording = json.dumps(data).replace("<", r"\u003c")
    html = STATIC["/"][1].read_text()
    css = STATIC["/studio.css"][1].read_text()
    js = STATIC["/app.js"][1].read_text()
    for url, (mime, path) in STATIC.items():
        if mime == "font/woff2":
            uri = (
                "data:font/woff2;base64," + base64.b64encode(path.read_bytes()).decode()
            )
            css = css.replace("url(" + url + ")", "url(" + uri + ")")
    modules = {}
    for name in ("devices.js", "vendors.mjs", "terminal.mjs", "switch.mjs"):
        source = STATIC["/" + name][1].read_text()
        for specifier, uri in modules.items():
            source = source.replace(specifier, uri)
        encoded = base64.b64encode(source.encode()).decode()
        specifier = f'"./{name}"'
        modules[specifier] = '"data:text/javascript;base64,' + encoded + '"'
        js = js.replace(specifier, modules[specifier])
    notices = "\n".join(
        (FONTS / name).read_text()
        for name in ("CASCADIA-LICENSE.txt", "pfsense/LICENSE")
    )
    html = html.replace(
        '<meta name="session" content="__TOKEN__" />',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; """
        """script-src 'unsafe-inline' data:; img-src data:; font-src data:">""",
    )
    html = html.replace(
        '<link rel="stylesheet" href="/studio.css" />', f"<style>{css}</style>"
    )
    html = html.replace('<script type="module" src="/app.js"></script>', "")
    return html.replace(
        "</body>",
        f"""<script id="recording" type="application/json">{recording}</script>
    <script type="module">{js}</script>
    <script type="text/plain" id="font-licenses">{notices}</script>
    </body>""",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--vendors", action="store_true", help="Include the Campus CLI workshop"
    )
    group.add_argument(
        "--terminal", action="store_true", help="Include the OSPF router consoles"
    )
    group.add_argument(
        "--switch",
        action="store_true",
        help="Open the SW1 console with the VLAN 120 recording",
    )
    group.add_argument(
        "--endpoints", action="store_true", help="Open the five-VM Campus recording"
    )
    group.add_argument(
        "--live",
        action="store_true",
        help="Replay the second Campus test after a hot update",
    )
    group.add_argument(
        "--live-wan",
        action="store_true",
        help="Replay the reverse test on the persistent WAN firewall",
    )
    group.add_argument("--firewall", action="store_true")
    group.add_argument(
        "--rules", action="store_true", help="Include the ordered FW1 rule exercise"
    )
    group.add_argument("--routing", choices=sorted(EXTRA), default="ospf")
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as dest:
        dest.write(
            standalone(
                args.firewall,
                args.rules,
                args.vendors,
                args.terminal,
                args.switch,
                args.routing,
                endpoints=args.endpoints,
                live=args.live,
                live_wan=args.live_wan,
            )
        )
