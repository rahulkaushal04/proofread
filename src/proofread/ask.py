"""Questions to the store. Each returns plain data (dicts and lists); the CLI prints it, the MCP server returns it."""
from __future__ import annotations

import csv
import io
import os
import re

import relate

from . import detect

STORE = os.environ.get("PROOFREAD_STORE", os.path.join(os.path.dirname(__file__), "..", "..", "data", "proofread.rl"))


def store_problem(path: str | None = None) -> str | None:
    """Why the store cannot be opened, or None. A clone made without git-lfs holds a small pointer file instead."""
    path = path or STORE
    if not os.path.exists(path):
        return f"{path}: no store here; build one with `make data store`"
    with open(path, "rb") as f:
        if f.read(24).startswith(b"version https://git-lfs"):
            return f"{path} is a Git LFS pointer, not the store: install git-lfs, then run `git lfs pull`"
    return None


def connect(path: str | None = None):
    problem = store_problem(path)
    if problem:
        raise FileNotFoundError(problem)
    return relate.connect(path or STORE, read_only=True)


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def stats(c) -> dict:
    """Findings by kind, split by whether ClinVar already flags the submission, by timing, and by whether the
    submission also names another disease that no curation of the gene is near."""
    rows = c.execute("""MATCH (f:Finding)-[:ON]->(s:Submission)
        RETURN f.kind AS kind, s.flagged AS flagged, f.timing AS timing, size(f.also) > 0 AS also, count(*) AS n""").fetchall()
    out = {}
    for r in rows:
        k = out.setdefault(r["kind"], {"total": 0, "already_flagged": 0, "new": 0, "new_evaluated_before_curation": 0,
                                       "also_names_another_disease": 0})
        k["total"] += r["n"]
        k["also_names_another_disease"] += r["n"] if r["also"] else 0
        k["already_flagged" if r["flagged"] else "new"] += r["n"]
        if not r["flagged"] and r["timing"] == "before":
            k["new_evaluated_before_curation"] += r["n"]
    return out


def explain(c, scv: str) -> dict | None:
    """One submission: each condition with its deciding verdict (see verdict()), and if it is a finding, the path
    that makes it one."""
    scv = scv.split(".")[0].upper()
    rows = c.execute("""MATCH (b:Submitter)-[:SUBMITTED]->(s:Submission {scv: $scv})-[:FOR]->(v:Variant)-[:IN]->(g:Gene)
        OPTIONAL MATCH (s)-[:CONDITION]->(m:Disease)
        RETURN s, s.evaluated AS evaluated, b.name AS submitter, v.vid AS vid, v.name AS variant, g.symbol AS gene,
               collect({id: m.id, name: m.name}) AS conditions""", {"scv": scv}).fetchall()
    if not rows:
        return None
    r, s = rows[0], rows[0]["s"]  # evaluated comes as its own column: Relate leaves a null property out of the node
    out = {"scv": scv, "version": s["version"], "submitter": r["submitter"], "classification": s["classification"],
           "evaluated": _iso(r["evaluated"]), "clinvar_flagged": s["flagged"], "gene": r["gene"],
           "variant": {"vid": r["vid"], "name": r["variant"]},
           "conditions": [], "unmapped_conditions": s["unmapped"], "finding": None}
    for m in sorted((m for m in r["conditions"] if m["id"]), key=lambda m: m["id"]):
        v, cu = verdict(c, r["gene"], m["id"])
        out["conditions"].append({**m, "verdict": v, **({"curation": cu} if cu else {})})
    f = c.execute("""MATCH (f:Finding)-[:ON]->(:Submission {scv: $scv}), (f)-[:CITES]->(cu:Curation)-[:OF]->(d:Disease),
                           (f)-[:VIA]->(m:Disease)
        MATCH p = (m)-[:IS_A*0..40]->(d)
        RETURN f, cu, d.id AS disease, [n IN nodes(p) | n.id + ' ' + n.name] AS path
        ORDER BY length(p) LIMIT 1""", {"scv": scv}).fetchall()
    if f:
        f, cu = f[0], f[0]["cu"]
        out["finding"] = {"kind": f["f"]["kind"], "timing": f["f"]["timing"], "steps": f["f"]["steps"],
                          "also": f["f"]["also"], "path": f["path"],
                          "curation": {"classification": cu["classification"], "disease": f["disease"],
                                       "label": cu["label"], "moi": cu["moi"], "date": _iso(cu["date"]),
                                       "gcep": cu["gcep"], "report": cu["report"]}}
    return out


FIND = """MATCH (n:Disease)
SEARCH n IN (FULLTEXT INDEX disease_text FOR $q LIMIT $k) SCORE AS score
RETURN n.id AS id, n.name AS name ORDER BY score DESC, id"""


def name_table(c) -> dict[str, list[tuple[int, str, str]]]:
    """Lower-cased Mondo name or exact synonym -> [(0 for a name, 1 for a synonym, id, name)]. docs/worker.js builds
    the same table from kb.json."""
    table = {}
    for r in c.execute("MATCH (n:Disease) RETURN n.id AS id, n.name AS name, n.synonyms AS syn").fetchall():
        keys = [(0, r["name"])] + [(1, s) for s in (r["syn"] or "").split(" | ") if s]
        for rank, key in keys:
            table.setdefault(key.lower(), []).append((rank, r["id"], r["name"]))
    return table


def find_disease(c, text: str, k: int = 5, names: dict | None = None) -> tuple[list[dict], str]:
    """Mondo diseases matching free text, and how they matched: exact name or synonym matches if any (names first,
    then by id) with "exact", else full-text hits with "search" (a guess the reader should confirm)."""
    hits = {}
    for rank, i, name in sorted((names if names is not None else name_table(c)).get(text.strip().lower(), ())):
        hits.setdefault(i, {"id": i, "name": name})  # sorted by (rank, id): a disease keeps its best rank
    if hits:
        return list(hits.values())[:k], "exact"
    words = " ".join(re.findall(r"[a-z0-9]+", text.lower()))  # plain terms: AND, OR, NOT and () are query syntax
    return ([dict(r) for r in c.execute(FIND, {"q": words, "k": k}).fetchall()] if words else []), "search"


NOT_GIVEN = detect.NOT_GIVEN  # searching Mondo for these would return a made-up match


def _curation(c, cid: str) -> dict:
    cu = c.execute("MATCH (cu:Curation {id: $id})-[:OF]->(d:Disease) RETURN cu, d.id AS disease", {"id": cid}).fetchall()[0]
    return {"classification": cu["cu"]["classification"], "disease": cu["disease"], "label": cu["cu"]["label"],
            "date": _iso(cu["cu"]["date"]), "moi": cu["cu"]["moi"], "report": cu["cu"]["report"]}


def verdict(c, gene: str, disease: str) -> tuple[str, dict | None]:
    """The deciding verdict for one gene and Mondo disease, and the curation behind it with its is_a path: "up" to a
    curation on or above the disease, or "down" to a supported one below it (the disease is broader)."""
    d = detect.decide(c, gene, disease)
    if d is None:
        return "no_curation_nearby", None
    if d["curation"]:
        cu = _curation(c, d["curation"])
        path = c.execute(detect.PATH, {"from": disease, "to": cu["disease"]}).fetchall()[0]["path"]
        return d["kind"], {**cu, "steps": d["steps"], "direction": "up", "path": path}
    b = c.execute(detect.BELOW, {"gene": gene, "disease": disease}).fetchall()[0]
    return "supported", {**_curation(c, b["curation"]), "steps": len(b["path"]) - 1, "direction": "down",
                         "path": b["path"]}


def check(c, gene: str, condition: str | None = None, names: dict | None = None) -> dict:
    """Would a P/LP call for this gene and condition be flagged? condition: a MONDO id or free text; with none (or
    "not provided") the verdict is no_condition. match says how the condition was found: "id", "exact" (a Mondo name
    or synonym) or "search" (full-text, a guess to confirm)."""
    gene = gene.upper()
    if not c.execute("MATCH (g:Gene {symbol: $g}) RETURN g", {"g": gene}).fetchall():
        return {"gene": gene, "verdict": "out_of_scope",
                "why": "This gene has no Limited, Disputed, Refuted or No Known curation in ClinGen."}
    condition = (condition or "").strip()
    if condition.lower() in NOT_GIVEN:
        return {"gene": gene, "verdict": "no_condition",
                "why": "A call is checked against the disease it names; this one names none."}
    if condition.upper().startswith("MONDO:"):
        hits = c.execute("MATCH (n:Disease {id: $id}) RETURN n.id AS id, n.name AS name",
                         {"id": condition.upper()}).fetchall()
        hits, match = [dict(h) for h in hits], "id"
    else:
        hits, match = find_disease(c, condition, names=names)
    if not hits:
        return {"gene": gene, "verdict": "unknown_condition", "why": f"No Mondo disease in the store matches '{condition}'."}
    m = hits[0]
    v, cu = verdict(c, gene, m["id"])
    out = {"gene": gene, "condition": m, "match": match, "other_matches": hits[1:], "verdict": v}
    if cu:
        out["curation"] = cu
    return out


def check_many(c, text: str) -> list[dict]:
    """check() for every line of "GENE<tab or comma>condition" text (a gene alone gets no_condition); blank lines,
    # comments and a header skipped."""
    out, names = [], name_table(c)
    for line in text.splitlines():
        parts = [p.strip() for p in re.split(r"\t|,", line, maxsplit=1)] + [""]
        if not parts[0] or line.lstrip().startswith("#") or parts[0].lower() == "gene":
            continue
        out.append({"input": line.strip(), **check(c, parts[0], parts[1], names)})
    return out


def gene(c, symbol: str) -> dict | None:
    """ClinGen curations of a gene and how many submissions each one makes a finding."""
    symbol = symbol.upper()
    rows = c.execute("""MATCH (g:Gene {symbol: $g})-[:HAS]->(cu:Curation)-[:OF]->(d:Disease)
        OPTIONAL MATCH (f:Finding)-[:CITES]->(cu)
        OPTIONAL MATCH (f)-[:ON]->(s:Submission)
        RETURN cu, d.id AS disease, count(f) AS findings, count(CASE WHEN s.flagged THEN 1 END) AS flagged
        ORDER BY findings DESC, disease""", {"g": symbol}).fetchall()
    if not rows:
        return None
    subs = c.execute("MATCH (:Gene {symbol: $g})<-[:IN]-(:Variant)<-[:FOR]-(s:Submission) RETURN count(s) AS n",
                     {"g": symbol}).fetchall()[0]["n"]
    return {"gene": symbol, "plp_submissions": subs,
            "curations": [{"classification": r["cu"]["classification"], "disease": r["disease"],
                           "label": r["cu"]["label"], "moi": r["cu"]["moi"], "date": _iso(r["cu"]["date"]),
                           "findings": r["findings"], "already_flagged": r["flagged"]} for r in rows]}


FINDINGS = """MATCH (f:Finding)-[:ON]->(s:Submission)-[:FOR]->(v:Variant)-[:IN]->(g:Gene),
      (f)-[:CITES]->(cu:Curation), (b:Submitter)-[:SUBMITTED]->(s)
WHERE ($gene IS NULL OR g.symbol = $gene) AND ($kind IS NULL OR f.kind = $kind)
  AND ($submitter IS NULL OR b.name = $submitter) AND (NOT $new_only OR NOT s.flagged)
RETURN s.scv AS scv, g.symbol AS gene, v.name AS variant, b.name AS submitter, f.kind AS kind,
       f.timing AS timing, s.flagged AS flagged, cu.classification AS curation, cu.label AS disease, f.also AS also
ORDER BY CASE f.kind WHEN 'contradicted' THEN 0 ELSE 1 END, CASE f.timing WHEN 'before' THEN 0 ELSE 1 END, scv
LIMIT $limit"""


def findings_list(c, gene: str | None = None, kind: str | None = None, new_only: bool = True, limit: int = 20,
                  submitter: str | None = None) -> list:
    """Findings, contradicted first, then the ones evaluated before ClinGen's call."""
    rows = c.execute(FINDINGS, {"gene": gene.upper() if gene else None, "kind": kind, "submitter": submitter,
                                "new_only": new_only, "limit": limit}).fetchall()
    return [dict(r) for r in rows]


# Labs (ClinVar submitters) by how many of their P/LP calls are findings ClinVar does not flag yet.
LABS = """MATCH (b:Submitter)
WHERE $name IS NULL OR toLower(b.name) CONTAINS toLower($name)
OPTIONAL MATCH (b)-[:SUBMITTED]->(s:Submission)<-[:ON]-(f:Finding)
WITH b, count(f) AS total, count(CASE WHEN NOT s.flagged THEN 1 END) AS new,
     count(CASE WHEN NOT s.flagged AND f.kind = 'contradicted' THEN 1 END) AS new_contradicted,
     count(CASE WHEN NOT s.flagged AND f.timing = 'before' THEN 1 END) AS new_before
RETURN b.name AS submitter, b.calls AS calls, total, new, new_contradicted, new_before
ORDER BY new DESC, submitter LIMIT $limit"""


def labs(c, name: str | None = None, limit: int = 20) -> list[dict]:
    """Labs whose name contains `name` (all labs when None), most new findings first."""
    return [dict(r) for r in c.execute(LABS, {"name": name or None, "limit": limit}).fetchall()]


def lab(c, name: str, new_only: bool = True, limit: int = 20) -> dict:
    """One lab: its counts (total findings, new ones ClinVar does not flag) and the findings themselves. When the name matches several labs and none exactly, {"matches": [...]}."""
    rows = labs(c, name, 50)
    pick = next((r for r in rows if r["submitter"].lower() == name.strip().lower()), rows[0] if len(rows) == 1 else None)
    if pick is None:
        return {"matches": rows}
    return {**pick, "findings": findings_list(c, new_only=new_only, limit=limit, submitter=pick["submitter"])}


# One row per finding, for a lab to open in a spreadsheet. docs/app.js writes the same columns.
CSV_COLUMNS = ["scv", "clinvar_url", "gene", "variant", "submitter", "finding", "clingen_classification",
               "clingen_disease", "timing", "also_names", "clinvar_flagged"]


def findings_csv(rows: list[dict]) -> str:
    """findings_list() rows as CSV text. timing: before (last evaluated before ClinGen's call), after or undated."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for r in rows:
        w.writerow([r["scv"], f'https://www.ncbi.nlm.nih.gov/clinvar/{r["scv"]}/', r["gene"], r["variant"] or "",
                    r["submitter"], r["kind"], r["curation"], r["disease"], r["timing"], "; ".join(r["also"]),
                    "yes" if r["flagged"] else "no"])
    return out.getvalue()
