"""Export the part of the store the browser page needs: ClinGen curations, Mondo and genes for a check, and the
findings with their submissions, variants and labs for browsing.

  python -m proofread.web docs/kb.json

The page loads it into Relate's WebAssembly build and runs the same Cypher as the command line (detect.ONE_PAIR +
detect.DECIDE, ask.FINDINGS and ask.LABS, shipped in the file), so a lab's list never leaves the
browser. Only submissions that are findings are exported.
"""
from __future__ import annotations

import json
import sys

from . import ask, build, detect

SCHEMA = [s for s in build.SCHEMA
          if any(f"(n:{label})" in s for label in ("Disease", "Gene", "Curation", "Variant", "Submission", "Submitter"))]
LOAD = [
    "UNWIND $rows AS r CREATE (:Disease {id: r[0], name: r[1], synonyms: r[2]})",
    "UNWIND $rows AS r MATCH (a:Disease {id: r[0]}), (b:Disease {id: r[1]}) CREATE (a)-[:IS_A]->(b)",
    "UNWIND $rows AS s CREATE (:Gene {symbol: s})",
    """UNWIND $rows AS r MATCH (g:Gene {symbol: r.gene}), (d:Disease {id: r.disease})
       CREATE (g)-[:HAS]->(:Curation {id: r.id, classification: r.classification, kind: r.kind, date: date(r.date),
                                      moi: r.moi, label: r.label, report: r.report})-[:OF]->(d)""",
    "UNWIND $rows AS r CREATE (:Submitter {name: r[0], calls: r[1]})",
    "UNWIND $rows AS r MATCH (g:Gene {symbol: r[2]}) CREATE (:Variant {vid: r[0], name: r[1]})-[:IN]->(g)",
    """UNWIND $rows AS r MATCH (v:Variant {vid: r[1]}), (b:Submitter {name: r[2]})
       CREATE (b)-[:SUBMITTED]->(:Submission {scv: r[0], classification: r[3], flagged: r[4]})-[:FOR]->(v)""",
    """UNWIND $rows AS r MATCH (s:Submission {scv: r[0]}), (cu:Curation {id: r[3]})
       CREATE (f:Finding {scv: r[0], kind: r[1], timing: r[2], also: r[4]})-[:ON]->(s), (f)-[:CITES]->(cu)""",
]
FULLTEXT = "CREATE FULLTEXT INDEX disease_text IF NOT EXISTS FOR (n:Disease) ON EACH [n.name, n.synonyms]"


def export(c) -> dict:
    q = lambda s: [list(r.values()) if len(r) > 1 else r[next(iter(r))] for r in c.execute(s).fetchall()]  # noqa: E731
    return {
        "cypher": {"schema": SCHEMA, "load": LOAD, "fulltext": FULLTEXT, "find": ask.FIND,
                   "decide": detect.ONE_PAIR + detect.DECIDE, "path": detect.PATH, "below": detect.BELOW,
                   "findings": ask.FINDINGS, "labs": ask.LABS},
        "rows": [  # rows[i] is loaded by load[i]
            q("MATCH (d:Disease) RETURN d.id AS id, d.name AS name, d.synonyms AS s ORDER BY id"),
            q("MATCH (a:Disease)-[:IS_A]->(b:Disease) RETURN a.id AS a, b.id AS b ORDER BY a, b"),
            q("MATCH (g:Gene) RETURN g.symbol AS s ORDER BY s"),
            [dict(r) for r in c.execute("""MATCH (g:Gene)-[:HAS]->(cu:Curation)-[:OF]->(d:Disease)
                RETURN cu.id AS id, g.symbol AS gene, d.id AS disease, cu.classification AS classification,
                       cu.kind AS kind, toString(cu.date) AS date, cu.moi AS moi, cu.label AS label,
                       cu.report AS report ORDER BY id""").fetchall()],
            q("""MATCH (b:Submitter) WHERE EXISTS { MATCH (b)-[:SUBMITTED]->(:Submission)<-[:ON]-(:Finding) }
                 RETURN b.name AS name, b.calls AS calls ORDER BY name"""),
            q("""MATCH (:Finding)-[:ON]->(:Submission)-[:FOR]->(v:Variant)-[:IN]->(g:Gene)
                 RETURN DISTINCT v.vid AS vid, v.name AS name, g.symbol AS gene ORDER BY vid"""),
            q("""MATCH (f:Finding)-[:ON]->(s:Submission)-[:FOR]->(v:Variant), (b:Submitter)-[:SUBMITTED]->(s)
                 RETURN s.scv AS scv, v.vid AS vid, b.name AS submitter, s.classification AS c, s.flagged AS flagged
                 ORDER BY scv"""),
            q("""MATCH (f:Finding)-[:CITES]->(cu:Curation)
                 RETURN f.scv AS scv, f.kind AS kind, f.timing AS timing, cu.id AS curation, f.also AS also
                 ORDER BY scv"""),
        ],
    }


def main(argv=None):
    out = (argv or sys.argv[1:] + ["docs/kb.json"])[0]
    with ask.connect() as c:
        data = export(c)
    json.dump(data, open(out, "w"), separators=(",", ":"))
    print(f"wrote {out}: {len(data['rows'][0])} diseases, {len(data['rows'][3])} curations, "
          f"{len(data['rows'][7])} findings")


if __name__ == "__main__":
    main()
