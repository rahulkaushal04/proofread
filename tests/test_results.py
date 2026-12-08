import json
import re
import os

import pytest

from proofread import ask, results

ROOT = os.path.join(os.path.dirname(__file__), "..")
REASONS = os.path.join(ROOT, "data", "flag_reasons.json")


@pytest.mark.skipif(not os.path.exists(REASONS) or ask.store_problem() is not None,
                    reason="needs the store and data/flag_reasons.json: make store flags")
def test_results_md_matches_the_store():
    """Every number in RESULTS.md is recomputed from the committed store."""
    with ask.connect() as c:
        fresh = results.render(results.numbers(c, json.load(open(REASONS))))
    assert open(os.path.join(ROOT, "RESULTS.md")).read() == fresh


def test_readme_quotes_results_md():
    """The README's results table and recall figures are the ones in RESULTS.md."""
    results, readme = (open(os.path.join(ROOT, f)).read() for f in ("RESULTS.md", "README.md"))
    rows = [line for line in results.splitlines() if line.startswith(("| Contradicted", "| Limited"))]
    assert len(rows) == 2 and all(row in readme for row in rows)
    for figure in re.findall(r"\d+ of them \(\d+\.\d%\)|\d+\.\d%", results):
        assert figure.split(" of them ")[-1].strip("()") in readme, figure
