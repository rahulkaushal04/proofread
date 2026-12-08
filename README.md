<div align="center">

<img src="docs/logo.svg" width="96" alt="Proofread logo">

# Proofread

**Find the "pathogenic" variant calls in ClinVar that rest on a gene-disease link ClinGen experts have rejected.**

[![Tests](https://github.com/rahulkaushal04/proofread/actions/workflows/tests.yml/badge.svg)](https://github.com/rahulkaushal04/proofread/actions/workflows/tests.yml)
[![Relate by Neo4j Hackathon](https://img.shields.io/badge/Relate_by_Neo4j-Hackathon_2026-018bff)](https://relate.devpost.com)
[![Relate 1.5.0](https://img.shields.io/badge/Relate-1.5.0-13865b)](https://relatedb.ai)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab?logo=python&logoColor=white)](pyproject.toml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

</div>

<p align="center">
  <a href="https://rahulkaushal04.github.io/proofread/"><b>Try it in your browser</b></a> &nbsp;·&nbsp;
  <a href="#setup-and-run">Run it locally</a> &nbsp;·&nbsp;
  <a href="RESULTS.md">Results</a>
</p>

<a href="https://rahulkaushal04.github.io/proofread/"><img src="docs/img/page.png" alt="The Proofread page: a lab's list of ten gene and disease pairs checked in the browser. SCN4B with long QT syndrome 10 is marked Disputed, with the three is_a steps from long QT syndrome 10 up to long QT syndrome, the disease ClinGen rated."></a>

## The problem

Genetic test results are shared in [ClinVar](https://www.ncbi.nlm.nih.gov/clinvar/), the public archive that labs,
doctors and software look up. Each result takes for granted that the gene can cause the disease. Experts at
[ClinGen](https://clinicalgenome.org) later check that claim, and some links fail. The old results stay.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/problem-dark.svg">
  <img src="docs/img/problem-light.svg" alt="Timeline. 2007: a lab reports that a variant in SCN4B causes long QT syndrome 10 (Pathogenic). 2018: ClinGen's experts rate the link between SCN4B and long QT syndrome Disputed. Today: the 2007 call is still Pathogenic in ClinVar, with no flag. Proofread finds 1,942 unflagged calls like it; 1,152 were last reviewed before the experts' verdict.">
</picture>

It is like a citation to a study that was later retracted: the citation stays, and the retraction is somewhere
else. ClinGen's curators find these calls by hand. Proofread finds them all at once.

## Why it needs a graph

The lab and the experts rarely name the same disease. The lab names a subtype; the experts rate the broad disease.
Only [Mondo](https://mondo.monarchinitiative.org/)'s disease hierarchy connects them, so Proofread puts all three
sources in one [Relate](https://relatedb.ai) graph and walks it in Cypher:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/walk-dark.svg">
  <img src="docs/img/walk-light.svg" alt="The call as a path in the Relate graph: Submission SCV000022721 is FOR variant c.535C>T, IN gene SCN4B, which HAS a ClinGen curation, Disputed, OF the disease long QT syndrome. The submission's CONDITION, long QT syndrome 10, climbs three IS_A steps (isolated congenital long QT syndrome, familial long QT syndrome) to long QT syndrome. Matching disease IDs exactly misses the call; walking the graph finds it.">
</picture>

## Results at a glance

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/stats-dark.svg">
  <img src="docs/img/stats-light.svg" alt="Results at a glance: 151,666 pathogenic calls in 760 genes loaded into one Relate graph. 1,942 rest on a link experts dispute or refute, with no flag in ClinVar; 1,152 of those were last reviewed before the experts' verdict. 2,592 more rest on a Limited link. 36% of findings are found only by walking the disease hierarchy. 70.8% of the calls ClinGen's curators flagged by hand are found again. 282 labs have a finding. Relate and the graph load in a browser tab in about 2 seconds.">
</picture>

## Use case

Who reads ClinVar and would act on a finding, and what Proofread gives each of them:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/people-dark.svg">
  <img src="docs/img/people-light.svg" alt="Who it helps. ClinGen curators ask which ClinVar calls rest on a link they disputed; Proofread lists every one, ranked, with the disease path and date (proofread list). Clinical labs ask whether any pair on a report is weak before they sign it; Proofread gives a verdict per line in the browser, and the list stays in the tab (proofread check-list). AI agents and software ask whether the link under a call still holds; Proofread offers seven MCP tools that quote ClinGen's verdict and report (proofread-mcp).">
</picture>

The relationships that matter: a **submission** is FOR a **variant** IN a **gene**; it names a **disease**; that
disease IS_A broader disease, up Mondo's hierarchy; the gene HAS ClinGen **curations**, each OF one disease. A
finding is one path through all of them, and no single source has that path.

## How it uses Relate

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/relate-dark.svg">
  <img src="docs/img/relate-light.svg" alt="Four public sources (ClinVar, ClinGen, Mondo, MedGen) are loaded into one Relate file, data/proofread.rl, with 265,629 nodes and 544,211 relationships. The command line and the MCP server open it read-only; the browser page runs Relate as WebAssembly on an export, docs/kb.json. All three run the same Cypher. Relate features used: variable-length paths, EXISTS subquery, full-text index, unique constraints, single-file store, WebAssembly build.">
</picture>

- **Mode:** a single file, `data/proofread.rl` (92 MB); in memory in the browser, from `docs/kb.json`.
- **Why this mode:** one file is the whole graph. It is committed, so a clone needs no download and no build. The
  browser cannot open a file, so the page loads the part a check needs, and the lab's list never leaves the tab.
- **What the graph models:** three public sources joined, plus the findings Proofread adds:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/model-dark.svg">
  <img src="docs/img/model-light.svg" alt="The graph model. From ClinVar: Submitter SUBMITTED Submission, FOR Variant, IN Gene, and the Submission's CONDITION, a Disease. From ClinGen: Gene HAS Curation, OF Disease. From Mondo: Disease IS_A Disease. Proofread adds Finding nodes: ON a Submission, CITES a Curation, VIA a Disease. 265,629 nodes and 544,211 relationships in one file, data/proofread.rl.">
</picture>

## How a call is decided

Walk up from the disease the lab named to the nearest ClinGen verdict on that gene
([detect.py](src/proofread/detect.py), one Cypher query):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/rule-dark.svg">
  <img src="docs/img/rule-light.svg" alt="How a call is decided, in four cases. A weak verdict above the lab's disease: a contradicted finding. Two verdicts above: the nearest one wins, here Limited. A supported curation below the lab's disease: the call is broader than a link ClinGen supports, not a finding. No verdict on the path: not a finding.">
</picture>

A call with several diseases is a finding only when none of them is supported. A test checks the Cypher against a
plain-Python version of the rule on all 151,666 calls.

## Setup and run

You need Python 3.10+, [uv](https://docs.astral.sh/uv/), `make` and [Git LFS](https://git-lfs.com). Nothing else to
download or build.

```bash
git clone https://github.com/rahulkaushal04/proofread
cd proofread
make install            # a .venv with Proofread and Relate 1.5.0, and the graph through Git LFS
source .venv/bin/activate
```

Explain one call, the one in the figures above:

```console
$ proofread explain SCV000022721
SCV000022721 (SCV000022721.1)  Pathogenic  by OMIM, evaluated 2007-07-10
  variant   NM_174934.4(SCN4B):c.535C>T (p.Leu179Phe)  (gene SCN4B)
  condition MONDO:0012737 long QT syndrome 10
  FINDING   contradicted: ClinGen rates SCN4B and long QT syndrome "Disputed" (AD, 2018-09-25, Long QT syndrome Gene Curation Expert Panel)
  path      MONDO:0012737 long QT syndrome 10
            is_a MONDO:1060291 isolated congenital long QT syndrome
            is_a MONDO:0019171 familial long QT syndrome
            is_a MONDO:0002442 long QT syndrome
  The submission was last evaluated before ClinGen's classification (2018-09-25).
  report    https://search.clinicalgenome.org/kb/gene-validity/CGGV:assertion_0e276096-21ab-42bc-866a-b1b4dcb01753-2018-09-25T160000.000Z
```

Check one gene and disease, by name, synonym or Mondo ID:

```console
$ proofread check BRIP1 "hereditary breast carcinoma"
BRIP1 + MONDO:0016419 hereditary breast carcinoma: contradicted
  nearest ClinGen curation: Refuted for hereditary breast carcinoma (MONDO:0016419, 0 is_a steps up, 2023-12-21)
  A P/LP call for this pair would be a finding.
```

Or open the browser page: `python3 -m http.server 8000 --bind 127.0.0.1 -d docs`, then http://127.0.0.1:8000.

<details>
<summary><b>More examples</b>: a lab's whole list, a guessed name, one lab's calls, a call that is not a finding</summary>

How many calls rest on a rejected link:

```console
$ proofread stats
                 total  flagged     new  new, before  also names
contradicted      1964       22    1942         1152         173
limited           2703      111    2592         1390         277
"flagged": ClinVar already flags it. "new, before": not flagged, last evaluated before ClinGen's call.
"also names": the call also names a disease ClinGen has not curated for the gene; it may be for that one.
```

A lab's whole list ([examples/lab.csv](examples/lab.csv); a comma or a tab between gene and condition):

```console
$ proofread check-list examples/lab.csv
contradicted       SCN4B,long QT syndrome 10          -> MONDO:0012737 long QT syndrome 10; ClinGen: Disputed for long QT syndrome (2018-09-25)
contradicted       ABCC9,Brugada syndrome             -> MONDO:0015263 Brugada syndrome; ClinGen: Disputed for Brugada syndrome (2025-10-28)
supported          ABCC9,Cantu syndrome               -> MONDO:0009406 hypertrichotic osteochondrodysplasia Cantu type; ClinGen: Definitive for hypertrichotic osteochondrodysplasia Cantu type (2025-02-21)
limited            RAD51C,MONDO:0013248               -> MONDO:0013248 Fanconi anemia complementation group O; ClinGen: Limited for Fanconi anemia complementation group O (2023-12-20)
no_condition       MLH3,not provided                  A call is checked against the disease it names; this one names none.
out_of_scope       BRCA1,hereditary breast carcinoma  This gene has no Limited, Disputed, Refuted or No Known curation in ClinGen.
6 checked, 3 rest on a weak ClinGen curation
```

A disease name that is not a Mondo name or synonym is matched by full-text search, and the answer says so:

```console
$ proofread check SCN4B "long qt"
SCN4B + MONDO:0019171 familial long QT syndrome: contradicted
  "long qt" is not a Mondo name or synonym; this is the closest search hit. Check it.
  nearest ClinGen curation: Disputed for long QT syndrome (MONDO:0002442, 1 is_a step up, 2018-09-25)
  A P/LP call for this pair would be a finding.
  also matched: MONDO:0002442 long QT syndrome
  also matched: MONDO:0011377 long QT syndrome 3
  also matched: MONDO:0012736 long QT syndrome 9
  also matched: MONDO:0012737 long QT syndrome 10
```

What one lab's calls rest on (`proofread lab` with no name ranks all labs; add `--csv` for a spreadsheet):

```console
$ proofread lab Myriad --limit 3
Myriad Genetics, Inc.: 7450 P/LP calls in these genes, 583 findings, 583 not flagged by ClinVar (496 contradicted, 449 evaluated before ClinGen's call)
  SCV003806509  contradicted before  BRIP1    Refuted      NM_032043.3(BRIP1):c.2082del (p.Leu695fs)
  SCV003806531  contradicted before  BRIP1    Refuted      NM_032043.3(BRIP1):c.2060_2061del (p.Val687f
  SCV003806577  contradicted before  BRIP1    Refuted      NM_032043.3(BRIP1):c.292_293del (p.Asn97_Asn
```

A call that is not a finding gets its reasons too, one per condition:

```console
$ proofread explain SCV000205841
SCV000205841 (SCV000205841.5)  Pathogenic  by Laboratory for Molecular Medicine, Mass General Brigham Personalized Medicine, evaluated 2013-10-21
  variant   NM_000335.5(SCN5A):c.3992del (p.Pro1331fs)  (gene SCN5A)
  condition MONDO:0005021 dilated cardiomyopathy
  condition MONDO:0015263 Brugada syndrome
  Not a finding, because:
    dilated cardiomyopathy: ClinGen rates SCN5A and dilated cardiomyopathy 1E "Definitive" (3 is_a steps down, so this condition is broader, 2026-03-04)
    Brugada syndrome: no ClinGen curation of SCN5A sits on, above or below it
    A condition ClinGen supports clears the call.
```

Also: `proofread gene SCN4B` and `proofread list --gene ABCC9`. Add `--json` to any command.

</details>

<details>
<summary><b>From an AI agent (MCP)</b></summary>

`proofread-mcp` is an MCP server over stdio. Add it to your MCP client's configuration, with the full path of your
clone:

```json
{
  "mcpServers": {
    "proofread": { "command": "/path/to/proofread/.venv/bin/proofread-mcp" }
  }
}
```

Then ask the agent, for example, "Check these calls before I sign the report: SCN4B with long QT syndrome 10, ABCC9
with Brugada syndrome". It has seven tools: `proofread_check`, `proofread_check_list`, `proofread_explain`,
`proofread_gene`, `proofread_lab`, `proofread_findings` and `proofread_stats`. Its instructions tell it to quote ClinGen's
classification, date and report, and that a finding is a reason to review a call, not proof the variant is benign.

</details>

<details>
<summary><b>In the browser</b></summary>

Open [the page](https://rahulkaushal04.github.io/proofread/), or serve `docs/` yourself:

```bash
python3 -m http.server 8000 --bind 127.0.0.1 -d docs     # then open http://127.0.0.1:8000
```

Relate 1.5.0's WebAssembly build loads ClinGen's curations, all of Mondo and the 4,667 findings in about two
seconds, then checks the pasted list with the same Cypher as the command line. Select a row to see the is_a path up
to ClinGen's curation. Below the list, find a lab by name and see its findings, with the same query as
`proofread lab`.

</details>

<details>
<summary><b>Tests and rebuilding</b></summary>

```bash
make test               # the Cypher rule against the Python reference on every submission, RESULTS.md, this README
make data store flags   # download the sources again (about 900 MB) and rebuild the graph
make results web        # recompute RESULTS.md and docs/kb.json from the new graph
```

GitHub Actions runs `make test` on every push and pull request ([tests.yml](.github/workflows/tests.yml)).

</details>

## Where the data lives

| Path | What |
|---|---|
| `data/proofread.rl` | The Relate store: the whole graph, findings included |
| `data/flag_reasons.json` | ClinGen's reasons for the ClinVar calls it flagged, read from ClinVar's records; the answer key for recall |
| `docs/kb.json` | The browser's part of the graph: genes, ClinGen curations, Mondo, the findings with their labs, and the Cypher it runs |
| `data/raw/` | The downloaded sources, not committed (`make data`) |

<details>
<summary><b>Sources</b></summary>

The sources, all downloaded on 2026-12-08:
[ClinVar](https://www.ncbi.nlm.nih.gov/clinvar/) `submission_summary` and `variant_summary`;
[ClinGen gene-disease validity](https://search.clinicalgenome.org/kb/gene-validity) (file of 2026-12-07);
[Mondo](https://mondo.monarchinitiative.org/) (release 2026-12-01);
[MedGen](https://www.ncbi.nlm.nih.gov/medgen/) ID mappings, to turn ClinVar's conditions into Mondo diseases.
Only genes with at least one Limited, Disputed, Refuted or No Known curation are loaded with their submissions; in
any other gene no call can be flagged.

</details>

## Results

| Finding | Total | Already flagged by ClinVar | New | New, last evaluated before ClinGen's call |
|---|---|---|---|---|
| Contradicted (Disputed, Refuted, No Known) | 1,964 | 22 | 1,942 | 1,152 |
| Limited | 2,703 | 111 | 2,592 | 1,390 |

Matching disease IDs exactly misses 1,663 of the 4,667 findings (35.6%); only the is_a walk finds them. Proofread
finds 109 of the 154 calls ClinGen's curators flagged for a gene-disease reason (70.8%), and 83.2% of those in genes
ClinGen still rates weak. Every number is in [RESULTS.md](RESULTS.md), which `make test` recomputes from the graph.

<details>
<summary><b>Recall, precision, and a rule that was dropped</b></summary>

- **Recall.** 154 of the calls ClinGen curators flagged give a reason that names the gene-disease relationship.
  Proofread finds 109 (70.8%). 131 of the 154 are in genes ClinGen still rates weak; there it finds 83.2%. The rest
  are in genes ClinGen has since re-curated, or have no gene symbol.
- **Precision.** 40 random new findings of each kind were read one by one against ClinGen's curations of the gene.
  Contradicted: 31 name the disputed or refuted disease itself or a subtype of it (78%), 3 name a related disease
  the gene does cause (MUTYH and colon cancer), and 6 also name a second disease ClinGen has not curated for the
  gene. Limited: 36 are clear (90%), and 4 also name such a second disease. Those 10 are exactly the findings
  Proofread now marks "also names" (450 of 4,667 in all): the call may be for the other disease, and the finding
  says which. Without them, 31 of 34 contradicted findings are clear (91%) and all 36 limited ones.
- **A rule that was tried and dropped.** A third of the calls name no condition Proofread can map. Judging those by
  the gene alone (flag them when ClinGen supports the gene for no disease) raised recall to 83.1%, but in a sample
  of 40 such findings only about 10 held up: ClinGen has simply not curated many well-known links, such as PSEN1 and
  Alzheimer disease or PCDH15 and Usher syndrome. Those calls are reported as not checked instead.
- **How the rule was tested.** The rule and its success bar were written down before the data was run. The first
  run missed the bar (recall 37.8%), because ClinVar's files say a call is flagged but not why, so flags for other
  reasons counted against it. The answer key was then narrowed, as a declared amendment, to flags whose reason
  names the gene-disease link. Both results are kept.

</details>

## Limits

- **Not medical advice.** A finding is a reason to review a call, not proof that the variant is benign: the variant
  may still cause a related disease the gene is known for.
- **Condition mapping.** 47,773 calls (31.5%) name no condition that maps to Mondo, most of them "not provided",
  and are not checked. Calls that name no gene are not loaded.
- **A snapshot.** ClinVar and ClinGen change every week; rerun `make data store flags results` to refresh.
- **Speed in the browser.** About 50 ms a line: a 600-line list takes about half a minute.

## License and data

The code is under [Apache-2.0](LICENSE). The graph (`data/proofread.rl`) and the browser's copy of part of it
(`docs/kb.json`) hold data from public sources, each shared under its own terms:

| Source | Terms | Used here |
|---|---|---|
| [ClinVar](https://www.ncbi.nlm.nih.gov/clinvar/) and [MedGen](https://www.ncbi.nlm.nih.gov/medgen/), NCBI | No restrictions on use or distribution ([NCBI policies](https://www.ncbi.nlm.nih.gov/home/about/policies/)); please cite ClinVar, PMID [29165669](https://pubmed.ncbi.nlm.nih.gov/29165669/) | Submissions, variants and submitters, downloaded 2026-12-08 |
| [ClinGen](https://clinicalgenome.org) gene-disease validity | [CC0 1.0](https://clinicalgenome.org/docs/terms-of-use/) | Gene-Disease Validity classifications, obtained from the Clinical Genome Resource (www.clinicalgenome.org), accessed 2026-12-08 |
| [Mondo Disease Ontology](https://mondo.monarchinitiative.org/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Release 2026-12-01: disease names, synonyms and is_a links; is_a links no check can walk are left out |

As ClinVar says of its own data, none of this is meant for diagnosis or medical decisions without review by a
genetics professional.
