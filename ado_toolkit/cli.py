"""Command-line interface. Writes default to --dry-run; pass --apply to mutate the board."""
from __future__ import annotations
import argparse, json, os, sys
from .client import AdoClient, AdoError
from . import tools

try:
    from dotenv import load_dotenv
    load_dotenv()  # optional local .env
except Exception:
    pass


def _out(obj):
    print(json.dumps(obj, indent=2, default=str))


def cmd_export(c, a):
    roots = {}
    for pair in a.root:
        label, _, wid = pair.partition("=")
        roots[label if wid else "root"] = int(wid or label)
    _out(tools.board_export(c, roots))


def cmd_mine(c, a):
    _out(tools.my_items(c))


def cmd_probe(c, a):
    _out(tools.probe_fields(c, a.type))


def cmd_owners(c, a):
    _out(tools.list_owners(c, a.root, a.type))


def cmd_flip(c, a):
    _out(tools.flip_state(c, a.id, a.state, apply=a.apply))


def cmd_sprint(c, a):
    _out(tools.set_sprint(c, [int(x) for x in a.ids], a.sprint, apply=a.apply))


def cmd_comment(c, a):
    mapping = json.load(open(a.map)) if a.map else {str(a.id): a.text}
    _out(tools.post_comments(c, mapping, apply=a.apply))


def cmd_create(c, a):
    clone = json.load(open(a.clone_fields)) if a.clone_fields else []
    _out(tools.create_from_sibling(
        c, a.type, a.sibling, a.title, clone,
        description=a.description or "", due_date=a.due, assignee=a.assignee,
        parent_id=a.parent, apply=a.apply))


def build_parser():
    p = argparse.ArgumentParser(prog="ado", description="Azure DevOps automation for TPMs.")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("export", help="Export the full work-item tree under one or more roots.")
    e.add_argument("root", nargs="+", help="LABEL=ID (or just ID) parent work-item(s).")
    e.set_defaults(func=cmd_export)

    m = sub.add_parser("mine", help="Your open assigned items.")
    m.set_defaults(func=cmd_mine)

    pr = sub.add_parser("probe", help="Discover required fields + allowed values for a work-item type.")
    pr.add_argument("--type", required=True)
    pr.set_defaults(func=cmd_probe)

    o = sub.add_parser("owners", help="List items under a root with their owner/creator.")
    o.add_argument("--root", type=int, required=True)
    o.add_argument("--type", default=None)
    o.set_defaults(func=cmd_owners)

    fl = sub.add_parser("flip", help="Set a work item's State.")
    fl.add_argument("--id", type=int, required=True)
    fl.add_argument("--state", required=True)
    fl.add_argument("--apply", action="store_true")
    fl.set_defaults(func=cmd_flip)

    sp = sub.add_parser("set-sprint", help="Move items into a sprint (resolves the full iteration path).")
    sp.add_argument("--ids", nargs="+", required=True)
    sp.add_argument("--sprint", required=True)
    sp.add_argument("--apply", action="store_true")
    sp.set_defaults(func=cmd_sprint)

    co = sub.add_parser("comment", help="Post status comments. --map file.json ({id:text}) or --id/--text.")
    co.add_argument("--map"); co.add_argument("--id", type=int); co.add_argument("--text")
    co.add_argument("--apply", action="store_true")
    co.set_defaults(func=cmd_comment)

    cr = sub.add_parser("create", help="Create a work item by CLONING required fields from a valid sibling.")
    cr.add_argument("--type", required=True, help="Work-item type, e.g. Task / Bug / Action / Decision.")
    cr.add_argument("--sibling", type=int, required=True, help="A known-valid work item of the same type.")
    cr.add_argument("--title", required=True)
    cr.add_argument("--description", default="")
    cr.add_argument("--due", default=None, help="ISO 8601, e.g. 2026-07-31T00:00:00Z")
    cr.add_argument("--assignee", default=None, help='Display name, e.g. "Doe, Jane"')
    cr.add_argument("--parent", type=int, default=None)
    cr.add_argument("--clone-fields", default=None, help="JSON file: list of field reference names to clone.")
    cr.add_argument("--apply", action="store_true")
    cr.set_defaults(func=cmd_create)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        client = AdoClient()
        args.func(client, args)
        return 0
    except (AdoError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
