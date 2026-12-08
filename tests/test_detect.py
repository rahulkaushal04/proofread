from collections import defaultdict

import pytest
import relate

from proofread import ask, build, detect, reference

STORE = ask.STORE

#   D0 (root)
#   └── D1  <- G: Disputed
#       ├── D2  <- G: Limited
#       ├── D3  <- G: Definitive
#       └── D4  (no curation)
NAMES = {f"MONDO:{i}": f"D{i}" for i in range(6)}  # D5 stands apart: nothing curated above or below it
EDGES = [("MONDO:1", "MONDO:0"), ("MONDO:2", "MONDO:1"), ("MONDO:3", "MONDO:1"), ("MONDO:4", "MONDO:1")]
CURATIONS = [
    {"id": "c1", "gene": "G", "disease": "MONDO:1", "classification": "Disputed", "kind": "contradicted"},
    {"id": "c2", "gene": "G", "disease": "MONDO:2", "classification": "Limited", "kind": "limited"},
    {"id": "c3", "gene": "G", "disease": "MONDO:3", "classification": "Definitive", "kind": "supported"},
    {"id": "c6", "gene": "K", "disease": "MONDO:1", "classification": "Refuted", "kind": "contradicted"},
]
SUBS = {  # scv -> gene, conditions, expected finding kind
    "S-LIMITED": ("G", ["MONDO:2"], "limited"),         # nearest is the Limited curation itself, not the Disputed parent
    "S-CONTRA": ("G", ["MONDO:4"], "contradicted"),     # uncurated, walks up one step to Disputed
    "S-ROOT": ("G", ["MONDO:0"], None),                 # broader than a supported curation
    "S-SUPPORTED": ("G", ["MONDO:3"], None),
    "S-MIXED": ("G", ["MONDO:2", "MONDO:3"], None),     # one condition is supported
    "S-NONE": ("G", [], None),
    "S-NONE-K": ("K", [], None),                        # no condition: not judged, though K has only weak curations
    "S-APART-K": ("K", ["MONDO:5"], None),              # no curation of K on, above or below D5
    "S-K": ("K", ["MONDO:2"], "contradicted"),          # K's Refuted D1 is one step up
    "S-ALSO": ("K", ["MONDO:2", "MONDO:5"], "contradicted"),  # D5 has no K curation near it: kept, and named in also
}
UNMAPPED = {"S-K": ["not provided", "Some rare syndrome"]}  # ClinVar names it, MedGen and Mondo do not
ALSO = {"S-ALSO": ["D5"], "S-K": ["Some rare syndrome"]}


def fixture_data():
    curs = [{**c, "moi": "AD", "date": "2024-01-01", "gcep": "x", "report": "", "label": NAMES[c["disease"]]}
            for c in CURATIONS]
    subs = [{"scv": scv, "version": scv + ".1", "vid": gene, "classification": "Pathogenic", "evaluated": "2023-01-01",
             "submitter": "lab", "review": "", "flagged": False, "gene": gene, "mondo": conds,
             "unmapped": UNMAPPED.get(scv, []),
             "conditions": []} for scv, (gene, conds, _) in SUBS.items()]
    return {"curations": curs, "names": NAMES, "edges": EDGES, "submissions": subs,
            "variants": [{"vid": g, "name": "v", "gene": g} for g in "GK"], "genes": list("GK"), "submitters": [("lab", len(SUBS))]}


def test_small_graph(tmp_path):
    path = str(tmp_path / "t.rl")
    build.write(fixture_data(), path)
    with relate.connect(path, read_only=True) as c:
        got = detect.findings(c)
    h = reference.Hierarchy(EDGES)
    for scv, (gene, conds, expected) in SUBS.items():
        assert (got.get(scv) or {}).get("kind") == expected, scv
        if expected:
            assert got[scv]["also"] == ALSO.get(scv, []), scv
        ref = reference.check(h, [c for c in CURATIONS if c["gene"] == gene], set(conds))
        assert (ref[0] if ref else None) == expected, scv


@pytest.mark.skipif(ask.store_problem() is not None, reason=str(ask.store_problem()))
def test_cypher_equals_reference_on_store():
    """Every submission in the real store gets the same verdict from Cypher and from the Python reference."""
    with relate.connect(STORE, read_only=True) as c:
        got = detect.findings(c)
        edges = [(r["a"], r["b"]) for r in c.execute(
            "MATCH (a:Disease)-[:IS_A]->(b:Disease) RETURN a.id AS a, b.id AS b").fetchall()]
        curs = defaultdict(list)
        for r in c.execute("MATCH (g:Gene)-[:HAS]->(c:Curation)-[:OF]->(d:Disease) "
                           "RETURN g.symbol AS gene, c.id AS id, c.kind AS kind, d.id AS disease").fetchall():
            curs[r["gene"]].append(dict(r))
        subs = c.execute("MATCH (s:Submission)-[:FOR]->(:Variant)-[:IN]->(g:Gene) "
                         "OPTIONAL MATCH (s)-[:CONDITION]->(m:Disease) "
                         "RETURN s.scv AS scv, g.symbol AS gene, collect(m.id) AS conds").fetchall()
    h = reference.Hierarchy(edges)
    mismatches = []
    for s in subs:
        ref = reference.check(h, curs[s["gene"]], set(s["conds"]))
        want = (ref[0], ref[1]["id"]) if ref else None
        have = (got[s["scv"]]["kind"], got[s["scv"]]["curation"]) if s["scv"] in got else None
        if want != have:
            mismatches.append((s["scv"], want, have))
    assert not mismatches, mismatches[:10]
