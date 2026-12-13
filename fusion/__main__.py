import argparse
import json
import sys
from pathlib import Path

from netlabs.project import load

from .campus import build
from .runner import CAMPUS, SAMPLE, TRUNK, WAN, run
from .services import CHOICES, validate_policy
from .wan import EXTRA, PROTOCOLS, validate_ospf


def main():
    parser = argparse.ArgumentParser(description="Network LABS Fusion")
    parser.add_argument("action", choices=["studio", "gui", "check", "compare"])
    sample = parser.add_mutually_exclusive_group()
    sample.add_argument("lab", type=Path, nargs="?")
    sample.add_argument(
        "--trunk", action="store_true", help="Exemple inter-VLAN 802.1Q"
    )
    sample.add_argument(
        "--campus", action="store_true", help="Trois VLAN avec flux témoin"
    )
    sample.add_argument(
        "--wan", action="store_true", help="Deux sites et deux routeurs Linux"
    )
    sample.add_argument(
        "--firewall", action="store_true", help="WAN avec pare-feu transparent FW1"
    )
    parser.add_argument("--routing", choices=PROTOCOLS, default="ospf")
    parser.add_argument(
        "--profile",
        choices=CHOICES,
        default="all",
        help="Services à bloquer pendant le test FW1",
    )
    parser.add_argument(
        "--policy", type=Path, help="Règles ordonnées de FW1 au format JSON"
    )
    parser.add_argument(
        "--access", type=Path, help="Plan des trois ports Campus au format JSON"
    )
    parser.add_argument(
        "--ospf-plan", type=Path, help="Zone et identifiants OSPF du WAN"
    )
    parser.add_argument("--source")
    parser.add_argument("--target")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.routing in EXTRA and (
        not args.wan or args.action not in ("compare", "studio")
    ):
        parser.error("Ce protocole nécessite compare --wan ou studio --wan")
    ospf_plan = None
    if args.ospf_plan is not None:
        if not args.wan or args.action != "compare" or args.routing != "ospf":
            parser.error("--ospf-plan nécessite compare --wan en mode OSPF")
        ospf_plan = validate_ospf(
            json.loads(args.ospf_plan.read_text(encoding="utf-8"))
        )
    access = None
    if args.access is not None:
        if not args.campus or args.action not in ("check", "compare"):
            parser.error("--access nécessite check ou compare --campus")
        access = json.loads(args.access.read_text(encoding="utf-8"))
        if access is None:
            parser.error("Plan Campus manquant")
    document = None
    if args.policy is not None:
        if args.action != "compare" or not args.firewall or args.profile != "all":
            parser.error("--policy nécessite compare --firewall sans profil de blocage")
        document = validate_policy(json.loads(args.policy.read_text(encoding="utf-8")))
    if args.profile != "all" and (args.action != "compare" or not args.firewall):
        parser.error("--profile nécessite compare --firewall")
    if args.action == "studio":
        from .web import serve

        initial = (
            "firewall"
            if args.firewall
            else "campus"
            if args.campus
            else "trunk"
            if args.trunk
            else "wan"
        )
        return serve(initial, args.lab, args.routing)
    args.lab = (
        WAN
        if args.wan or args.firewall
        else CAMPUS
        if args.campus
        else TRUNK
        if args.trunk
        else args.lab or SAMPLE
    )
    if args.action == "gui" and args.firewall:
        parser.error("Utilisez studio --firewall pour ce labo.")
    if args.action == "gui":
        from .ui import launch

        return launch(args.lab, args.routing)
    project = build(access) if access is not None else load(str(args.lab))
    if project.refused:
        raise ValueError("Configuration IOS refusée")
    report = run(
        project.to_dict(),
        args.source,
        args.target,
        routing=args.routing,
        firewall=args.firewall,
        profile=args.profile,
        service_policy=document,
        ospf_plan=ospf_plan,
        hybrid=args.action == "compare",
        campus=args.campus,
        notify=lambda s: print(s, file=sys.stderr, flush=True),
    )
    if access is not None:
        report.info["access"] = access
    if args.output:
        report.export(args.output)
    print(json.dumps(report.data(), ensure_ascii=False))
    return 0 if report.ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(str(error))
