"""Build the Relate store from the raw sources.

Graph:
  (:Gene {symbol})-[:HAS]->(:Curation {classification, kind, date, moi, gcep, report})-[:OF]->(:Disease {id, name})
  (:Disease)-[:IS_A]->(:Disease)                                   Mondo
  (:Submitter {name, calls})-[:SUBMITTED]->(:Submission {scv, classification, evaluated, ...})-[:FOR]->(:Variant)-[:IN]->(:Gene)
  (:Submission)-[:CONDITION]->(:Disease)                           ClinVar condition, via MedGen -> Mondo
Only genes with at least one weak (Limited, Disputed, Refuted, No Known) curation are loaded with their
submissions: in any other gene no submission can be flagged.
"""
from __future__ import annotations

import os
import sys
from collections import Counter

import relate

from . import detect, sources

BATCH = 5000

SCHEMA = [
    "CREATE CONSTRAINT disease_id IF NOT EXISTS FOR (n:Disease) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT gene_symbol IF NOT EXISTS FOR (n:Gene) REQUIRE n.symbol IS UNIQUE",
    "CREATE CONSTRAINT variant_vid IF NOT EXISTS FOR (n:Variant) REQUIRE n.vid IS UNIQUE",
    "CREATE CONSTRAINT submission_scv IF NOT EXISTS FOR (n:Submission) REQUIRE n.scv IS UNIQUE",
    "CREATE CONSTRAINT curation_id IF NOT EXISTS FOR (n:Curation) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT submitter_name IF NOT EXISTS FOR (n:Submitter) REQUIRE n.name IS UNIQUE",
]


def batched(c, query, rows):
    for i in range(0, len(rows), BATCH):
        c.execute(query, {"rows": rows[i:i + BATCH]})


def load(raw: str):
    """Read and join the sources. Returns the rows to write, all plain data."""
    cur = sources.clingen(os.path.join(raw, "gv.csv"))
    scope = {c["gene"] for c in cur if c["kind"] in ("contradicted", "limited")}
    cur = [c for c in cur if c["gene"] in scope]
    for i, c in enumerate(cur):
        c["id"] = f'{c["gene"]}|{c["disease"]}|{c["moi"]}|{i}'
    names, edges, synonyms = sources.mondo(os.path.join(raw, "mondo.obo"))
    medgen = sources.medgen_to_mondo(os.path.join(raw, "MedGenIDMappings.txt.gz"))
    subs = list(sources.submissions(os.path.join(raw, "submission_summary.txt.gz")))
    var = sources.variants(os.path.join(raw, "variant_summary.txt.gz"), {s["vid"] for s in subs})
    # A condition MedGen cannot map is matched by its exact Mondo name or exact synonym (names first, then lower id),
    # the same table `proofread check` uses; anything else stays unmapped.
    by_name = {}
    for rank, m, key in sorted([(0, m, n) for m, n in names.items()] + [(1, m, x) for m in names for x in synonyms.get(m, ())]):
        by_name.setdefault(key.lower(), m)
    keep = []
    for s in subs:
        gene = s["gene"] or var.get(s["vid"], {}).get("gene", "")
        if gene not in scope:
            continue
        mapped = [(n, [m for m in medgen.get(cui, ()) if m in names] or ([by_name[n.lower()]] if n.lower() in by_name else []))
                  for cui, n in s["conditions"]]
        mondo_ids = sorted({m for _, ms in mapped for m in ms})
        unmapped = [n for n, ms in mapped if not ms]
        keep.append({**{k: s[k] for k in ("scv", "version", "vid", "classification", "evaluated", "submitter",
                                          "review", "flagged")},
                     "gene": gene, "mondo": mondo_ids, "unmapped": unmapped,
                     "conditions": [n for _, n in s["conditions"]]})
    keep = list({s["scv"]: s for s in keep}.values())  # one row per submission
    vid_gene = {}
    for s in keep:  # a variant joins the gene of its first submission (submitters rarely disagree)
        vid_gene.setdefault(s["vid"], s["gene"])
    variants_rows = [{"vid": v, "name": var.get(v, {}).get("name", ""), "gene": g} for v, g in sorted(vid_gene.items())]
    # The part of Mondo a check can walk: every disease below a curated one (a condition there walks up to
    # it), and every ancestor of those and of the reported conditions (a broader condition, and the is_a paths).
    # Any other condition has no curation above or below it, so its answer is the same without it.
    up, down = {}, {}
    for a, b in edges:
        up.setdefault(a, []).append(b)
        down.setdefault(b, []).append(a)
    below, stack = set(), [c["disease"] for c in cur]
    while stack:
        m = stack.pop()
        if m in names and m not in below:
            below.add(m)
            stack.extend(down.get(m, ()))
    used, stack = set(), [m for s in keep for m in s["mondo"]] + sorted(below)
    while stack:
        m = stack.pop()
        if m in names and m not in used:
            used.add(m)
            stack.extend(up.get(m, ()))
    # Every other Mondo disease stays as a name to search, with no is_a edges: none is above or below a curated
    # disease, so its answer is "no curation nearby" either way, and a search never lands on a wrong neighbour.
    edges = [(a, b) for a, b in edges if a in used and b in used]
    return {"curations": cur, "names": names, "edges": edges, "submissions": keep, "variants": variants_rows,
            "genes": sorted(scope), "submitters": sorted(Counter(s["submitter"] for s in keep).items()),
            "synonyms": {m: " | ".join(synonyms[m]) for m in names if synonyms.get(m)}}


def write(data: dict, path: str):
    if os.path.exists(path):
        os.remove(path)
    c = relate.connect(path, read_only=False)
    try:
        for stmt in SCHEMA:
            c.execute(stmt)
        syn = data.get("synonyms", {})
        batched(c, "UNWIND $rows AS r CREATE (:Disease {id: r[0], name: r[1], synonyms: r[2]})",
                [(m, n, syn.get(m, "")) for m, n in sorted(data["names"].items())])
        c.execute("CREATE FULLTEXT INDEX disease_text IF NOT EXISTS FOR (n:Disease) ON EACH [n.name, n.synonyms]")
        batched(c, "UNWIND $rows AS r MATCH (a:Disease {id: r[0]}), (b:Disease {id: r[1]}) CREATE (a)-[:IS_A]->(b)",
                data["edges"])
        batched(c, "UNWIND $rows AS s CREATE (:Gene {symbol: s})", data["genes"])
        batched(c, """UNWIND $rows AS r
            MATCH (g:Gene {symbol: r.gene}), (d:Disease {id: r.disease})
            CREATE (g)-[:HAS]->(:Curation {id: r.id, classification: r.classification, kind: r.kind,
                date: date(r.date), moi: r.moi, gcep: r.gcep, report: r.report, label: r.label})-[:OF]->(d)""",
                [c_ for c_ in data["curations"] if c_["disease"] in data["names"]])
        batched(c, """UNWIND $rows AS r MATCH (g:Gene {symbol: r.gene})
            CREATE (:Variant {vid: r.vid, name: r.name})-[:IN]->(g)""", data["variants"])
        batched(c, "UNWIND $rows AS r CREATE (:Submitter {name: r[0], calls: r[1]})", data["submitters"])
        batched(c, """UNWIND $rows AS r MATCH (v:Variant {vid: r.vid}), (b:Submitter {name: r.submitter})
            CREATE (b)-[:SUBMITTED]->(s:Submission {scv: r.scv, version: r.version, classification: r.classification,
                evaluated: CASE WHEN r.evaluated = '' THEN null ELSE date(r.evaluated) END,
                review: r.review, flagged: r.flagged, unmapped: r.unmapped})-[:FOR]->(v)""", data["submissions"])
        batched(c, """UNWIND $rows AS r MATCH (s:Submission {scv: r[0]}), (d:Disease {id: r[1]})
            CREATE (s)-[:CONDITION]->(d)""", [(s["scv"], m) for s in data["submissions"] for m in s["mondo"]])
        save_findings(c)
    finally:
        c.close()


def save_findings(c):
    """Run the Cypher detector once and keep its answers as (:Finding) nodes, so reads are instant.
    timing: 'before' when the submission was last evaluated before ClinGen's classification date.
    also: other diseases the submission names that no curation of the gene is near (see detect.findings)."""
    rows = [{"scv": scv, "kind": f["kind"], "steps": f["steps"], "curation": f["curation"], "condition": f["condition"],
             "also": f["also"]} for scv, f in sorted(detect.findings(c).items())]
    batched(c, """UNWIND $rows AS r
        MATCH (s:Submission {scv: r.scv}), (cu:Curation {id: r.curation}), (m:Disease {id: r.condition})
        CREATE (f:Finding {scv: r.scv, kind: r.kind, steps: r.steps, also: r.also,
            timing: CASE WHEN s.evaluated IS NULL THEN 'undated' WHEN s.evaluated < cu.date THEN 'before' ELSE 'after' END})
        CREATE (f)-[:ON]->(s), (f)-[:CITES]->(cu), (f)-[:VIA]->(m)""", rows)


def main(argv=None):
    raw, out = (argv or sys.argv[1:] + ["data/raw", "data/proofread.rl"])[:2]
    data = load(raw)
    print(f'genes {len(data["genes"])}, curations {len(data["curations"])}, diseases {len(data["names"])}, '
          f'submissions {len(data["submissions"])}, variants {len(data["variants"])}', flush=True)
    write(data, out)
    print(f"wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
