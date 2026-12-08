"""Every `$ proofread ...` command in the README's console blocks prints exactly the output shown under it."""
import contextlib
import io
import os
import re
import shlex

import pytest

from proofread import ask, cli

ROOT = os.path.join(os.path.dirname(__file__), "..")
BLOCKS = re.findall(r"```console\n(.*?)```", open(os.path.join(ROOT, "README.md")).read(), re.S)
EXAMPLES = [(m.group(1), m.group(2)) for b in BLOCKS for m in re.finditer(r"^\$ proofread (.*)\n((?:(?!\$ ).*\n)*)", b, re.M)]


@pytest.mark.skipif(ask.store_problem() is not None, reason=str(ask.store_problem()))
@pytest.mark.parametrize("command,expected", EXAMPLES, ids=[c for c, _ in EXAMPLES])
def test_readme_console(command, expected, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cli.main(shlex.split(command))
    assert out.getvalue() == expected


def test_readme_has_examples():
    assert len(EXAMPLES) >= 4
