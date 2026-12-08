"""The detector in Cypher. Same rule as reference.py, run inside Relate.

For each (gene, condition) pair the store holds, walk up Mondo's is_a hierarchy to the nearest ClinGen curation
of that gene; supported beats contradicted beats limited at the same distance, then the lower curation id. A
condition broader than a supported curation (the curated disease sits below it) counts as supported. A submission
is a finding when none of its conditions resolves to supported and at least one resolves to a weak curation.
"""
from __future__ import annotations

ALL_PAIRS = """
MATCH (s:Submission)-[:FOR]->(:Variant)-[:IN]->(g:Gene), (s)-[:CONDITION]->(m:Disease)
WITH DISTINCT g, m
"""
ONE_PAIR = "MATCH (g:Gene {symbol: $gene}), (m:Disease {id: $disease})\n"
DECIDE = """OPTIONAL MATCH p = (m)-[:IS_A*0..40]->(:Disease)<-[:OF]-(c:Curation)<-[:HAS]-(g)
WITH g, m, c, min(length(p)) - 2 AS steps
ORDER BY steps, CASE c.kind WHEN 'supported' THEN 0 WHEN 'contradicted' THEN 1 ELSE 2 END, c.id
WITH g, m, [x IN collect(CASE WHEN c IS NULL THEN null ELSE {id: c.id, kind: c.kind, steps: steps} END)
            WHERE x IS NOT NULL][0] AS nearest
WITH g, m, nearest,
     EXISTS { MATCH (m)<-[:IS_A*1..40]-(:Disease)<-[:OF]-(:Curation {kind: 'supported'})<-[:HAS]-(g) } AS broader
RETURN g.symbol AS gene, m.id AS condition,
       CASE WHEN broader THEN 'supported' ELSE nearest.kind END AS kind,
       CASE WHEN broader THEN null ELSE nearest.id END AS curation,
       CASE WHEN broader THEN 0 ELSE nearest.steps END AS steps
"""

# The is_a ladder from a condition up to the curated disease, shortest first.
PATH = """MATCH p = (m:Disease {id: $from})-[:IS_A*0..40]->(:Disease {id: $to})
RETURN [n IN nodes(p) | {id: n.id, name: n.name}] AS path ORDER BY length(p) LIMIT 1"""

# What labs write when they name no condition; never a disease the call could be for.
NOT_GIVEN = {"", "not provided", "not specified", "none provided", "unspecified", "-"}

# For a condition broader than a supported curation: the nearest one below it, and the is_a ladder down to it.
BELOW = """MATCH (g:Gene {symbol: $gene}), (m:Disease {id: $disease})
MATCH p = (m)<-[:IS_A*1..40]-(:Disease)<-[:OF]-(cu:Curation {kind: 'supported'})<-[:HAS]-(g)
RETURN cu.id AS curation, [n IN nodes(p) WHERE n:Disease | {id: n.id, name: n.name}] AS path
ORDER BY length(p), curation LIMIT 1"""

RANK = {"supported": 0, "contradicted": 1, "limited": 2}


def pair_decisions(conn) -> dict[tuple[str, str], dict]:
    return {(r["gene"], r["condition"]): dict(r) for r in conn.execute(ALL_PAIRS + DECIDE).fetchall() if r["kind"]}


def decide(conn, gene: str, disease: str) -> dict | None:
    """The verdict for one gene and one Mondo disease: {kind, curation, steps}, or None when no curation is near."""
    rows = conn.execute(ONE_PAIR + DECIDE, {"gene": gene, "disease": disease}).fetchall()
    return dict(rows[0]) if rows and rows[0]["kind"] else None


def findings(conn) -> dict[str, dict]:
    """scv -> {kind, curation, condition, steps, gene, also} for every flagged-by-us submission. also: the other
    diseases the submission names that no curation of the gene sits on, above or below (mapped to Mondo or not);
    the call may be for one of them, so a reviewer should look."""
    pairs = pair_decisions(conn)
    rows = conn.execute("""
        MATCH (s:Submission)-[:FOR]->(:Variant)-[:IN]->(g:Gene), (s)-[:CONDITION]->(m:Disease)
        RETURN s.scv AS scv, g.symbol AS gene, collect([m.id, m.name]) AS conditions, s.unmapped AS unmapped""").fetchall()
    out = {}
    for r in rows:
        conditions = sorted(r["conditions"])
        decided = [pairs[(r["gene"], m)] for m, _ in conditions if (r["gene"], m) in pairs]
        if not decided or any(d["kind"] == "supported" for d in decided):
            continue
        best = min(decided, key=lambda d: (RANK[d["kind"]], d["steps"], d["condition"]))
        also = [n for m, n in conditions if (r["gene"], m) not in pairs]
        also += [n for n in r["unmapped"] or [] if n.strip().lower() not in NOT_GIVEN]
        out[r["scv"]] = {**best, "also": also}
    return out
