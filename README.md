# ado-toolkit

Lightweight, dependency-light **Azure DevOps automation for TPMs** who live in a heavily
customized ADO process — board export, sprint moves, bulk status comments, field probing, and
work-item creation that survives strict custom-field validation.

Standard library only (optional `python-dotenv` for the CLI). Every write defaults to `--dry-run`.

## Why this exists

Enterprise ADO processes make custom fields **required** but don't expose their allowed pick-list
values on the field API. A naive create call `400`s forever, and probing every field by hand is slow.
This toolkit is the set of patterns I built to work *inside* that reality instead of fighting it.

## The trick: clone-to-pass validation

The headline tool. Instead of guessing the required custom-field values a strict process demands,
`create` **copies them from a known-valid sibling** work item of the same type, then overrides only
title / description / due-date / assignee. It passes exactly the validation the sibling already
passed — no reverse-engineering the pick lists.

```python
# ado_toolkit/tools.py — create_from_sibling()
ref = client.get_item(sibling_id)                 # a work item that already validated
for fref in clone_fields:                          # e.g. Custom.YourOrg_Priority, ...Severity
    val = ref.get(fref)
    if val in (None, ""): continue
    if isinstance(val, dict):                      # identity/people fields -> objects
        val = val.get("displayName") or val.get("uniqueName")
    ops.append({"op": "add", "path": f"/fields/{fref}", "value": val})
client.create_item(wtype, ops)                     # passes the same gate the sibling passed
```

```bash
# clone_fields.json lists the required custom fields for YOUR process
ado create --type Task --sibling 1042 \
  --title "Backfill historical records" --due 2026-07-31T00:00:00Z \
  --assignee "Doe, Jane" --parent 1001 \
  --clone-fields examples/clone_fields.json --dry-run
```

## Tools

| Command | What it does |
|---|---|
| `export LABEL=ID ...` | Recursive WIQL tree export of the **whole board** under a root (all assignees/states) → JSON |
| `create` | Create a work item by **cloning required fields** from a valid sibling (above) |
| `set-sprint --ids ... --sprint "Sprint 13"` | Resolve the full iteration path and move items into a sprint |
| `comment --map file.json` | Bulk status comments from an `{id: text}` map |
| `probe --type Task` | Discover **required fields + allowed values** for a work-item type |
| `owners --root ID` | Map work items under a root to their owner / creator |
| `flip --id ID --state Active` | Set a work item's `State` |
| `mine` | Your open assigned items |

## Setup

```bash
cp .env.example .env        # ADO_ORG / ADO_PROJECT / ADO_PAT
pip install -r requirements.txt   # optional — only python-dotenv
pip install -e .            # gives you the `ado` command
```

Your PAT needs **Work Items (Read & Write)**. `.env` is gitignored; never commit it.

## Safety

Every mutating command (`create`, `set-sprint`, `comment`, `flip`) **defaults to a dry run** — it
resolves and prints the exact payload but changes nothing. Add `--apply` to actually write. Read-only
commands (`export`, `probe`, `owners`, `mine`) never mutate.

## Design notes

- Auth: Basic (PAT), `api-version=7.0`, `application/json-patch+json` for writes.
- No heavy deps: raw `urllib`, so it drops into any locked-down environment where you can only get a PAT.
- `clone_fields` is config, not code — point it at your process's required custom fields and the create
  tool is portable to any org.

## License

MIT — see [LICENSE](LICENSE).
