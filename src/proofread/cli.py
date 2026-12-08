"""proofread: find ClinVar pathogenic calls that rest on a gene-disease link ClinGen rejects."""
from __future__ import annotations

import argparse
import json
import signal
import sys

from . import ask


def _stats(c, a):
    s = ask.stats(c)
    if a.json:
        return s
    lines = [f'{"":14}{"total":>8}{"flagged":>9}{"new":>8}{"new, before":>13}{"also names":>12}']
    for kind in ("contradicted", "limited"):
        k = s.get(kind, {})
        lines.append(f'{kind:14}{k.get("total", 0):>8}{k.get("already_flagged", 0):>9}{k.get("new", 0):>8}'
                     f'{k.get("new_evaluated_before_curation", 0):>13}{k.get("also_names_another_disease", 0):>12}')
    lines.append('"flagged": ClinVar already flags it. "new, before": not flagged, last evaluated before ClinGen\'s call.')
    lines.append('"also names": the call also names a disease ClinGen has not curated for the gene; it may be for that one.')
    return "\n".join(lines)


def _explain(c, a):
    e = ask.explain(c, a.scv)
    if e is None:
        sys.exit(f"{a.scv}: not in the store (only P/LP submissions in genes with a weak ClinGen curation are loaded)")
    if a.json:
        return e
    out = [f'{e["scv"]} ({e["version"]})  {e["classification"]}  by {e["submitter"]}, evaluated {e["evaluated"] or "?"}',
           f'  variant   {e["variant"]["name"] or e["variant"]["vid"]}  (gene {e["gene"]})']
    out += [f'  condition {m["id"]} {m["name"]}' for m in e["conditions"]]
    out += [f'  condition {n} (no Mondo match)' for n in e["unmapped_conditions"] or []]
    if not e["finding"]:
        out.append("  Not a finding, because:")
        for m in e["conditions"]:
            cu = m.get("curation")
            if m["verdict"] == "no_curation_nearby":
                why = f'no ClinGen curation of {e["gene"]} sits on, above or below it'
            else:
                where = ("it is the curated disease" if cu["steps"] == 0 else
                         f'{cu["steps"]} is_a {"step" if cu["steps"] == 1 else "steps"} '
                         + ("up" if cu["direction"] == "up" else "down, so this condition is broader"))
                why = f'ClinGen rates {e["gene"]} and {cu["label"]} "{cu["classification"]}" ({where}, {cu["date"]})'
            out.append(f'    {m["name"]}: {why}')
        if not e["conditions"]:
            out.append("    no condition maps to Mondo, and a call is checked against the disease it names")
        elif any(m["verdict"] == "supported" for m in e["conditions"]):
            out.append("    A condition ClinGen supports clears the call.")
    if e["clinvar_flagged"]:
        out.append("  ClinVar already flags this submission.")
    f = e["finding"]
    if not f:
        return "\n".join(out)
    cu = f["curation"]
    out.append(f'  FINDING   {f["kind"]}: ClinGen rates {e["gene"]} and {cu["label"]} "{cu["classification"]}" '
               f'({cu["moi"]}, {cu["date"]}, {cu["gcep"]})')
    out.append("  path      " + "\n            is_a ".join(f["path"]))
    for n in f["also"]:
        out.append(f'  also      {n}: no ClinGen curation of {e["gene"]} on, above or below it. The call may be for this.')
    if f["timing"] == "before":
        out.append(f'  The submission was last evaluated before ClinGen\'s classification ({cu["date"]}).')
    out.append(f'  report    {cu["report"]}')
    return "\n".join(out)


def _check(c, a):
    r = ask.check(c, a.gene, a.condition)
    if a.json:
        return r
    m, cu = r.get("condition"), r.get("curation")
    out = [f'{r["gene"]} + {m["id"]} {m["name"]}: {r["verdict"]}' if m else f'{r["gene"]}: {r["verdict"]}']
    if r.get("match") == "search":
        out.append(f'  "{a.condition}" is not a Mondo name or synonym; this is the closest search hit. Check it.')
    if "why" in r:
        out.append(f'  {r["why"]}')
    if cu and cu["direction"] == "down":
        out.append(f'  broader than a supported ClinGen curation: {cu["classification"]} for {cu["label"]} '
                   f'({cu["disease"]}, {cu["steps"]} is_a {"step" if cu["steps"] == 1 else "steps"} down, {cu["date"]})')
    elif cu:
        out.append(f'  nearest ClinGen curation: {cu["classification"]} for {cu["label"]} ({cu["disease"]}, '
                   f'{cu["steps"]} is_a {"step" if cu["steps"] == 1 else "steps"} up, {cu["date"]})')
    if r["verdict"] in ("contradicted", "limited"):
        out.append("  A P/LP call for this pair would be a finding.")
    for o in r.get("other_matches", ()):
        out.append(f'  also matched: {o["id"]} {o["name"]}')
    return "\n".join(out)


def _check_list(c, a):
    rows = ask.check_many(c, (sys.stdin if a.file == "-" else open(a.file)).read())
    if a.json:
        return rows
    out, width = [], min(50, max((len(r["input"]) for r in rows), default=0))
    for r in rows:
        m, cu = r.get("condition"), r.get("curation")
        out.append(f'{r["verdict"]:<18} {r["input"].replace(chr(9), " ")[:width]:<{width}}  '
                   + (f'{"~>" if r["match"] == "search" else "->"} {m["id"]} {m["name"]}' if m else r["why"])
                   + (f'; ClinGen: {cu["classification"]} for {cu["label"]} ({cu["date"]})' if cu else ""))
    weak = sum(r["verdict"] in ("contradicted", "limited") for r in rows)
    guessed = sum(r.get("match") == "search" for r in rows)
    out.append(f"{len(rows)} checked, {weak} rest on a weak ClinGen curation"
               + (f'; {guessed} conditions (~>) are search guesses, not exact Mondo names: check them' if guessed else ""))
    return "\n".join(out)


def _gene(c, a):
    g = ask.gene(c, a.symbol)
    if g is None:
        sys.exit(f"{a.symbol}: not in the store (no Limited, Disputed, Refuted or No Known curation in ClinGen)")
    if a.json:
        return g
    out = [f'{g["gene"]}: {g["plp_submissions"]} P/LP submissions']
    for cu in g["curations"]:
        out.append(f'  {cu["classification"]:<30} {cu["label"][:50]:<50} {cu["moi"]:<4} {cu["date"]}  '
                   f'findings {cu["findings"]} ({cu["already_flagged"]} flagged)')
    return "\n".join(out)


def _lab(c, a):
    if a.csv and not a.name:
        sys.exit("--csv needs a lab name: proofread lab NAME --csv")
    if not a.name:
        rows = ask.labs(c, None, a.limit or 20)
    else:
        r = ask.lab(c, a.name, not a.all, a.limit or (10 ** 6 if a.csv else 20))
        rows = r.get("matches")
        if rows is None:
            if a.csv:
                return ask.findings_csv(r["findings"]).rstrip("\n")
            if a.json:
                return r
            out = [f'{r["submitter"]}: {r["calls"]} P/LP calls in these genes, {r["total"]} findings, {r["new"]} not '
                   f'flagged by ClinVar ({r["new_contradicted"]} contradicted, {r["new_before"]} evaluated before ClinGen\'s call)']
            out += [f'  {f["scv"]}  {f["kind"]:<12} {f["timing"]:<7} {f["gene"]:<8} {f["curation"]:<12} '
                    f'{(f["variant"] or "")[:44]}' + (f'  (also: {f["also"][0][:30]})' if f["also"] else "")
                    for f in r["findings"]]
            return "\n".join(out)
        if not rows:
            sys.exit(f'{a.name}: no lab in the store has that in its name')
    if a.json:
        return rows
    return "\n".join([f'{"new":>5} {"contra":>6} {"before":>6} {"calls":>6}  lab'] +
                     [f'{r["new"]:>5} {r["new_contradicted"]:>6} {r["new_before"]:>6} {r["calls"]:>6}  {r["submitter"]}'
                      for r in rows])


def _list(c, a):
    rows = ask.findings_list(c, a.gene, a.kind, not a.all, a.limit or (10 ** 6 if a.csv else 20))
    if a.csv:
        return ask.findings_csv(rows).rstrip("\n")
    if a.json:
        return rows
    return "\n".join(f'{r["scv"]}  {r["kind"]:<12} {r["timing"]:<7} {r["gene"]:<8} {r["curation"]:<12} '
                     f'{(r["variant"] or "")[:40]:<40} {r["submitter"][:30]}' + ("  (also names another)" if r["also"] else "")
                     for r in rows) or "no findings"


def main(argv=None):
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # `proofread lab X --csv | head` ends quietly
    p = argparse.ArgumentParser(prog="proofread", description=__doc__)
    p.add_argument("--store", help="path to proofread.rl (default: data/proofread.rl, or $PROOFREAD_STORE)")
    p.add_argument("--json", action="store_true", help="print JSON")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats", help="how many findings, by kind").set_defaults(fn=_stats)
    s = sub.add_parser("explain", help="why one submission is (or is not) a finding")
    s.add_argument("scv")
    s.set_defaults(fn=_explain)
    s = sub.add_parser("check", help="would a P/LP call for this gene and condition be flagged?")
    s.add_argument("gene")
    s.add_argument("condition", nargs="?", default="", help="a MONDO id or disease name (none: judge by the gene)")
    s.set_defaults(fn=_check)
    s = sub.add_parser("check-list", help='check every "GENE<tab or comma>condition" line of a file (- for stdin)')
    s.add_argument("file")
    s.set_defaults(fn=_check_list)
    s = sub.add_parser("gene", help="a gene's ClinGen curations and their findings")
    s.add_argument("symbol")
    s.set_defaults(fn=_gene)
    s = sub.add_parser("lab", help="labs by findings ClinVar does not flag; with a name, one lab's findings")
    s.add_argument("name", nargs="?", help="part of the lab's name, as in ClinVar")
    s.add_argument("--all", action="store_true", help="include submissions ClinVar already flags")
    s.add_argument("--limit", type=int, help="how many to show (default 20; all with --csv)")
    s.add_argument("--csv", action="store_true", help="print the lab's findings as CSV")
    s.set_defaults(fn=_lab)
    s = sub.add_parser("list", help="list findings, contradicted and evaluated-before-ClinGen first")
    s.add_argument("--gene")
    s.add_argument("--kind", choices=["contradicted", "limited"])
    s.add_argument("--all", action="store_true", help="include submissions ClinVar already flags")
    s.add_argument("--limit", type=int, help="how many to show (default 20; all with --csv)")
    s.add_argument("--csv", action="store_true", help="print the findings as CSV")
    s.set_defaults(fn=_list)
    a = p.parse_args(argv)
    problem = ask.store_problem(a.store)
    if problem:
        sys.exit(f"proofread: {problem}")
    with ask.connect(a.store) as c:
        out = a.fn(c, a)
    print(json.dumps(out, indent=2) if a.json else out)


if __name__ == "__main__":
    main()
