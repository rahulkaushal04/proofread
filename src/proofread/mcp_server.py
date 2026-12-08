"""MCP server: lets an AI agent ask the Proofread store about ClinVar calls ClinGen disagrees with.

Run with: proofread-mcp   (stdio). Requires the `mcp` extra: pip install -e '.[mcp]'.
"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import ask

INSTRUCTIONS = """Proofread holds ClinVar's pathogenic and likely pathogenic submissions for genes that ClinGen rates
Limited, Disputed, Refuted or No Known for some disease, plus Mondo's disease hierarchy. A submission is a finding
when the nearest ClinGen curation above its condition (walking Mondo is_a) is weak and none is supported.
Use proofread_check (proofread_check_list for a lab's list) before trusting a P/LP call for a gene and disease,
proofread_explain to show why one submission is a finding, proofread_gene for a gene's curations, proofread_lab for
one lab's findings, and proofread_findings to list findings. A finding's "also" lists other diseases the call names
that ClinGen has not curated for the gene: the call may be for one of them, so mention them. When a check's match is "search", the disease was
guessed from free text: say so. Quote ClinGen's classification, date and report link; a finding is a reason for
review, not proof the variant is benign."""

server = MCPServer("proofread", instructions=INSTRUCTIONS)


def _run(fn, *args):
    if problem := ask.store_problem():
        raise ToolError(problem)
    with ask.connect() as c:
        out = fn(c, *args)
    if out is None:
        raise ToolError("not in the store: only P/LP submissions in genes with a weak ClinGen curation are loaded")
    return out


@server.tool()
def proofread_stats() -> dict:
    """How many findings there are, by kind, and how many ClinVar already flags."""
    return _run(ask.stats)


@server.tool()
def proofread_check(gene: str, condition: str = "") -> dict:
    """Would a pathogenic call for this gene and condition be flagged? condition is a MONDO id or a disease name;
    with none (or "not provided") the verdict is no_condition. When match is "search", the condition was not an exact
    Mondo name: say so and show the matched disease."""
    return _run(ask.check, gene, condition)


@server.tool()
def proofread_check_list(pairs: str) -> list:
    """proofread_check for many pairs at once: one "GENE<tab or comma>condition" per line."""
    return _run(ask.check_many, pairs)


@server.tool()
def proofread_explain(scv: str) -> dict:
    """One ClinVar submission (SCV accession): its variant, conditions, and the Mondo path to the ClinGen
    curation that makes it a finding, if any."""
    return _run(ask.explain, scv)


@server.tool()
def proofread_gene(symbol: str) -> dict:
    """A gene's ClinGen curations and how many submissions each one turns into a finding."""
    return _run(ask.gene, symbol)


@server.tool()
def proofread_lab(name: str = "", include_flagged: bool = False, limit: int = 20) -> dict:
    """A lab (ClinVar submitter): how many of its P/LP calls are findings, and the findings themselves. With no
    name, or a name several labs share, returns {"matches": [...]} ranked by findings ClinVar does not flag."""
    with ask.connect() as c:
        if not name.strip():
            return {"matches": ask.labs(c, None, min(limit, 200))}
        return ask.lab(c, name, not include_flagged, min(limit, 200))


@server.tool()
def proofread_findings(gene: str | None = None, kind: str | None = None, include_flagged: bool = False,
                      limit: int = 20) -> list:
    """List findings, contradicted ones and ones evaluated before ClinGen's call first. kind: contradicted or limited."""
    return _run(ask.findings_list, gene, kind, not include_flagged, min(limit, 200))


def main():
    server.run()


if __name__ == "__main__":
    main()
