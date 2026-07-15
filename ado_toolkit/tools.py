"""Higher-level operations built on AdoClient. Every write takes apply=False (dry-run) by default."""
from __future__ import annotations
import json
from .client import AdoClient

BOARD_FIELDS = [
    "System.Id", "System.Title", "System.State", "System.WorkItemType",
    "System.AssignedTo", "System.IterationPath", "System.AreaPath",
    "System.Parent", "System.Tags", "Microsoft.VSTS.Common.Priority",
    "Microsoft.VSTS.Scheduling.DueDate", "System.ChangedDate",
]


def _person(v):
    return v.get("displayName", "") if isinstance(v, dict) else (str(v) if v else "")


def _simplify(raw):
    f = raw.get("fields", {})
    it = f.get("System.IterationPath", "") or ""
    return {
        "id": raw.get("id"),
        "type": f.get("System.WorkItemType", ""),
        "title": f.get("System.Title", ""),
        "state": f.get("System.State", ""),
        "assigned_to": _person(f.get("System.AssignedTo")),
        "sprint": it.split("\\")[-1] if it else "",
        "area": f.get("System.AreaPath", ""),
        "parent": f.get("System.Parent"),
        "priority": f.get("Microsoft.VSTS.Common.Priority"),
        "due_date": f.get("Microsoft.VSTS.Scheduling.DueDate"),
        "changed": f.get("System.ChangedDate"),
        "tags": f.get("System.Tags", "") or "",
    }


def board_export(client: AdoClient, roots: dict[str, int]):
    """roots: {label: root_work_item_id} -> full descendant tree per root."""
    out = {}
    for label, root in roots.items():
        ids = client.tree_ids(root)
        items = [_simplify(r) for r in client.get_items(ids, BOARD_FIELDS)]
        items.sort(key=lambda x: (x.get("sprint") or "~", x.get("type") or "", x.get("id") or 0))
        out[label] = {"root_id": root, "count": len(items), "items": items}
    return out


def my_items(client: AdoClient, states=("New", "Active", "Committed")):
    st = " OR ".join(f"[System.State] = '{s}'" for s in states)
    q = (f"SELECT [System.Id] FROM WorkItems WHERE [System.AssignedTo] = @Me AND ({st}) "
         "ORDER BY [System.ChangedDate] DESC")
    ids = [r["id"] for r in client.wiql(q).get("workItems", [])]
    return [_simplify(r) for r in client.get_items(ids, BOARD_FIELDS)]


def probe_fields(client: AdoClient, wtype: str):
    """Discover required fields + allowed pick-list values for a work-item type."""
    rows = []
    for fd in client.type_fields(wtype):
        if fd.get("alwaysRequired") or fd.get("required"):
            rows.append({
                "ref": fd.get("referenceName"),
                "name": fd.get("name"),
                "required": True,
                "allowedValues": fd.get("allowedValues") or [],
            })
    return rows


def list_owners(client: AdoClient, root: int, wtype: str = None):
    ids = client.tree_ids(root)
    items = client.get_items(ids, BOARD_FIELDS + ["System.CreatedBy"])
    out = []
    for r in items:
        f = r.get("fields", {})
        if wtype and f.get("System.WorkItemType") != wtype:
            continue
        out.append({"id": r.get("id"), "type": f.get("System.WorkItemType"),
                    "title": f.get("System.Title"),
                    "assigned_to": _person(f.get("System.AssignedTo")),
                    "created_by": _person(f.get("System.CreatedBy"))})
    return out


def flip_state(client: AdoClient, wid: int, state: str, apply=False):
    ops = [{"op": "add", "path": "/fields/System.State", "value": state}]
    if not apply:
        return {"work_item": wid, "would_set_state": state, "dry_run": True}
    r = client.patch_item(wid, ops)
    return {"work_item": wid, "state": r.get("fields", {}).get("System.State"), "applied": True}


def set_sprint(client: AdoClient, ids: list[int], sprint: str, apply=False):
    path = client.iteration_path(sprint)
    if not path:
        raise ValueError(f"Sprint/iteration '{sprint}' not found under this project.")
    ops = [{"op": "add", "path": "/fields/System.IterationPath", "value": path}]
    results = []
    for wid in ids:
        if not apply:
            results.append({"work_item": wid, "would_set_iteration": path, "dry_run": True})
            continue
        r = client.patch_item(wid, ops)
        results.append({"work_item": wid, "iteration": r.get("fields", {}).get("System.IterationPath"), "applied": True})
    return {"iteration_path": path, "items": results}


def post_comments(client: AdoClient, mapping: dict, apply=False):
    """mapping: {work_item_id: comment_text}."""
    results = []
    for wid, text in mapping.items():
        if not apply:
            results.append({"work_item": int(wid), "would_comment": text[:80], "dry_run": True})
            continue
        client.add_comment(int(wid), text)
        results.append({"work_item": int(wid), "commented": True})
    return results


def create_from_sibling(client: AdoClient, wtype: str, sibling_id: int, title: str,
                        clone_fields: list, description="", due_date=None, assignee=None,
                        parent_id=None, apply=False):
    """THE TRICK: copy the required custom fields from a known-valid sibling of the same type,
    then override only title/description/due/assignee. Passes exactly the validation the sibling
    already passed — no guessing pick-list values that the field API won't expose."""
    ref = client.get_item(sibling_id)
    ops = [{"op": "add", "path": "/fields/System.Title", "value": title}]
    if description:
        ops.append({"op": "add", "path": "/fields/System.Description", "value": description})
    if assignee:
        ops.append({"op": "add", "path": "/fields/System.AssignedTo", "value": assignee})
    if due_date:
        ops.append({"op": "add", "path": "/fields/Microsoft.VSTS.Scheduling.DueDate", "value": due_date})

    cloned = {}
    for fref in clone_fields:
        val = ref.get(fref)
        if val in (None, ""):
            continue
        if isinstance(val, dict):                       # identity/people fields come back as objects
            val = val.get("displayName") or val.get("uniqueName")
        ops.append({"op": "add", "path": f"/fields/{fref}", "value": val})
        cloned[fref] = val

    if parent_id:
        ops.append({"op": "add", "path": "/relations/-", "value": {
            "rel": "System.LinkTypes.Hierarchy-Reverse",
            "url": f"{client.base}/wit/workItems/{parent_id}"}})

    if not apply:
        return {"type": wtype, "title": title, "cloned_from": sibling_id,
                "cloned_fields": cloned, "parent": parent_id, "dry_run": True, "payload": ops}
    r = client.create_item(wtype, ops)
    return {"created_id": r.get("id"), "cloned_fields": cloned,
            "url": f"https://dev.azure.com/{client.org}/{client.project}/_workitems/edit/{r.get('id')}"}
