"""Readers for the five public sources. Each returns plain Python data; nothing here touches Relate.

- ClinVar submission_summary: one row per submission (SCV).
- ClinVar variant_summary: variant name and gene per VariationID.
- ClinGen gene-disease validity: the expert curations (CSV download).
- Mondo (mondo.obo): disease names and the is_a hierarchy.
- MedGen ID mappings: ClinVar's MedGen condition IDs to Mondo.
"""
from __future__ import annotations

import csv
import datetime
import gzip
import re
from collections import defaultdict

csv.field_size_limit(10**9)

PLP = {"Pathogenic", "Likely pathogenic", "Pathogenic/Likely pathogenic"}
SUPPORTED = {"definitive", "strong", "moderate"}
CONTRADICTED = {"disputed", "refuted", "no known disease relationship"}
WEAK = CONTRADICTED | {"limited"}


def kind(classification: str) -> str:
    c = classification.lower()
    return "supported" if c in SUPPORTED else "contradicted" if c in CONTRADICTED else "limited" if c == "limited" else "other"


def clingen(path: str) -> list[dict]:
    """ClinGen gene-disease validity rows (the CSV has six header lines)."""
    out = []
    for r in list(csv.reader(open(path)))[6:]:
        if len(r) < 10 or not r[3].startswith("MONDO:"):
            continue
        out.append({"gene": r[0], "hgnc": r[1], "disease": r[3], "label": r[2], "moi": r[4],
                    "classification": r[6], "kind": kind(r[6]), "report": r[7], "date": r[8][:10], "gcep": r[9]})
    return out


def mondo(path: str) -> tuple[dict[str, str], list[tuple[str, str]], dict[str, list[str]]]:
    """Mondo names, is_a edges (child, parent) and exact synonyms. Obsolete terms are skipped."""
    names, edges, synonyms, cur, obsolete = {}, [], defaultdict(list), None, False
    pending = []
    for line in open(path):
        line = line.rstrip("\n")
        if line == "[Term]" or line == "[Typedef]" or not line:
            if cur and not obsolete:
                edges.extend(pending)
            if line in ("[Term]", "[Typedef]"):
                cur, obsolete, pending = None, False, []
            continue
        if line.startswith("id: MONDO:"):
            cur = line[4:]
        elif cur and line.startswith("name: "):
            names[cur] = line[6:]
        elif cur and line == "is_obsolete: true":
            obsolete = True
            names.pop(cur, None)
        elif cur and line.startswith("is_a: MONDO:"):
            pending.append((cur, line.split()[1]))
        elif cur and line.startswith('synonym: "') and " EXACT" in line:
            synonyms[cur].append(line.split('"')[1])
    if cur and not obsolete:
        edges.extend(pending)
    return names, [(a, b) for a, b in edges if a in names and b in names], synonyms


def medgen_to_mondo(path: str) -> dict[str, set[str]]:
    out = defaultdict(set)
    with gzip.open(path, "rt") as f:
        for line in f:
            p = line.rstrip("\n").split("|")
            if len(p) >= 4 and p[3] == "MONDO" and p[2].startswith("MONDO:"):
                out[p[0]].add(p[2])
    return out


def variants(path: str, wanted: set[str] | None = None) -> dict[str, dict]:
    """VariationID -> {name, gene} from variant_summary (GRCh38 rows; single-gene variants)."""
    out = {}
    with gzip.open(path, "rt", errors="replace") as f:
        r = csv.reader(f, delimiter="\t")
        h = {k.lstrip("#"): i for i, k in enumerate(next(r))}
        for row in r:
            vid = row[h["VariationID"]]
            if (wanted is not None and vid not in wanted) or vid in out and row[h["Assembly"]] != "GRCh38":
                continue
            g = row[h["GeneSymbol"]]
            out[vid] = {"name": row[h["Name"]], "gene": g if g and ";" not in g and g != "-" else ""}
    return out


def _date(s: str) -> str:
    try:
        return datetime.datetime.strptime(s, "%b %d, %Y").date().isoformat()
    except ValueError:
        return ""


CONDITION = re.compile(r"(C\w+|CN\d+):([^;]*)")


def submissions(path: str):
    """Yield every P/LP submission: scv, variation id, class, date, submitter, review status, gene, conditions."""
    head = None
    with gzip.open(path, "rt", errors="replace") as f:
        for line in f:
            if line.startswith("#"):
                head = line[1:].rstrip("\n").split("\t")
                continue
            row = dict(zip(head, line.rstrip("\n").split("\t")))
            if row["ClinicalSignificance"] not in PLP:
                continue
            g = row.get("SubmittedGeneSymbol", "")
            yield {"scv": row["SCV"].split(".")[0], "version": row["SCV"], "vid": row["VariationID"],
                   "classification": row["ClinicalSignificance"], "evaluated": _date(row["DateLastEvaluated"]),
                   "submitter": row["Submitter"], "review": row["ReviewStatus"],
                   "flagged": row["ReviewStatus"] == "flagged submission",
                   "gene": g if g and g != "-" and ";" not in g else "",
                   "conditions": [(c, n.strip()) for c, n in CONDITION.findall(row["ReportedPhenotypeInfo"])]}
