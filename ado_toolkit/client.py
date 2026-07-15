"""Minimal Azure DevOps REST client — Basic (PAT) auth, api-version 7.0, stdlib only.

Reads ADO_ORG / ADO_PROJECT / ADO_PAT from the environment (see .env.example).
No third-party HTTP deps; python-dotenv is optional and only used by the CLI.
"""
from __future__ import annotations
import base64, json, os, urllib.parse, urllib.request, urllib.error


class AdoError(Exception):
    pass


class AdoClient:
    def __init__(self, org=None, project=None, pat=None, timeout=30):
        self.org = org or os.getenv("ADO_ORG")
        self.project = project or os.getenv("ADO_PROJECT")
        pat = pat or os.getenv("ADO_PAT")
        if not (self.org and self.project and pat):
            raise AdoError("Set ADO_ORG, ADO_PROJECT and ADO_PAT (see .env.example).")
        self.timeout = timeout
        self.auth = "Basic " + base64.b64encode((":" + pat).encode()).decode()
        self.projq = urllib.parse.quote(self.project)
        self.base = f"https://dev.azure.com/{self.org}/{self.projq}/_apis"

    # --- low-level ---
    def _req(self, url, method="GET", body=None, content_type="application/json"):
        headers = {"Authorization": self.auth}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            rule = self._rule_errors(detail)
            raise AdoError(f"HTTP {e.code} on {method} {url}\n{rule or detail[:600]}")

    @staticmethod
    def _rule_errors(raw):
        try:
            errs = json.loads(raw).get("RuleValidationErrors") or []
            return "\n".join(f"  - {e.get('fieldReferenceName')} [{e.get('errorCode')}]" for e in errs)
        except Exception:
            return ""

    # --- work items ---
    def get_item(self, wid, fields=None):
        url = f"{self.base}/wit/workitems/{wid}?api-version=7.0"
        if fields:
            url += "&fields=" + urllib.parse.quote(",".join(fields))
        return self._req(url).get("fields", {})

    def get_items(self, ids, fields=None):
        out, fcsv = [], urllib.parse.quote(",".join(fields)) if fields else ""
        for i in range(0, len(ids), 200):
            chunk = ",".join(str(x) for x in ids[i:i + 200])
            url = f"{self.base}/wit/workitems?ids={chunk}&api-version=7.0"
            if fcsv:
                url += f"&fields={fcsv}"
            out.extend(self._req(url).get("value", []))
        return out

    def wiql(self, query):
        url = f"{self.base}/wit/wiql?api-version=7.0"
        return self._req(url, "POST", {"query": query})

    def tree_ids(self, root):
        """All descendant work-item ids under `root` (recursive hierarchy)."""
        q = ("SELECT [System.Id] FROM workitemLinks "
             f"WHERE [Source].[System.Id] = {int(root)} "
             "AND [System.Links.LinkType] = 'System.LinkTypes.Hierarchy-Forward' "
             "MODE (Recursive)")
        res = self.wiql(q)
        ids = {int(root)}
        for rel in res.get("workItemRelations", []):
            for side in ("source", "target"):
                node = rel.get(side)
                if node and node.get("id"):
                    ids.add(node["id"])
        return sorted(ids)

    def patch_item(self, wid, ops):
        url = f"{self.base}/wit/workitems/{wid}?api-version=7.0"
        return self._req(url, "PATCH", ops, "application/json-patch+json")

    def create_item(self, wtype, ops):
        url = f"{self.base}/wit/workitems/{urllib.parse.quote('$' + wtype)}?api-version=7.0"
        return self._req(url, "POST", ops, "application/json-patch+json")

    def add_comment(self, wid, text):
        url = f"{self.base}/wit/workItems/{wid}/comments?api-version=7.0-preview.3"
        return self._req(url, "POST", {"text": text})

    def type_fields(self, wtype):
        url = f"{self.base}/wit/workitemtypes/{urllib.parse.quote(wtype)}/fields?$expand=all&api-version=7.0"
        return self._req(url).get("value", [])

    def iteration_path(self, sprint_name):
        """Resolve a sprint/iteration leaf name to its full backslash path."""
        url = f"{self.base}/wit/classificationnodes/iterations?$depth=10&api-version=7.0"
        root = self._req(url)

        def walk(node, trail):
            name = node.get("name", "")
            path = trail + [name]
            if name.lower() == sprint_name.lower():
                return "\\".join([self.project] + path[1:])
            for c in node.get("children", []) or []:
                hit = walk(c, path)
                if hit:
                    return hit
            return None
        return walk(root, [])
