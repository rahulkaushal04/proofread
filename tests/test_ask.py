import relate

from proofread import ask, build
from test_detect import SUBS, fixture_data


def test_queries_on_small_graph(tmp_path):
    path = str(tmp_path / "t.rl")
    build.write(fixture_data(), path)
    with relate.connect(path, read_only=True) as c:
        assert ask.stats(c) == {
            "contradicted": {"total": 3, "already_flagged": 0, "new": 3, "new_evaluated_before_curation": 3,
                             "also_names_another_disease": 2},
            "limited": {"total": 1, "already_flagged": 0, "new": 1, "new_evaluated_before_curation": 1,
                        "also_names_another_disease": 0}}
        e = ask.explain(c, "s-contra.2")
        assert e["finding"]["kind"] == "contradicted"
        assert e["finding"]["path"] == ["MONDO:4 D4", "MONDO:1 D1"]
        assert ask.explain(c, "S-NONE")["finding"] is None
        assert ask.explain(c, "nope") is None
        assert ask.check(c, "g", "MONDO:4")["verdict"] == "contradicted"
        assert ask.check(c, "g", "MONDO:4")["match"] == "id"
        assert ask.check(c, "G", "D2")["condition"]["id"] == "MONDO:2"
        assert ask.check(c, "G", "D2")["match"] == "exact"
        root = ask.check(c, "G", "MONDO:0")  # broader than G's Definitive D3: cleared, and says by which curation
        assert root["verdict"] == "supported" and root["curation"]["direction"] == "down"
        assert [n["id"] for n in root["curation"]["path"]] == ["MONDO:0", "MONDO:1", "MONDO:3"]
        assert [(m["id"], m["verdict"]) for m in ask.explain(c, "S-MIXED")["conditions"]] == [
            ("MONDO:2", "limited"), ("MONDO:3", "supported")]
        assert ask.explain(c, "S-APART-K")["conditions"] == [
            {"id": "MONDO:5", "name": "D5", "verdict": "no_curation_nearby"}]
        assert ask.check(c, "X", "D1")["verdict"] == "out_of_scope"
        assert ask.check(c, "K", "not provided")["verdict"] == "no_condition"
        assert [r["verdict"] for r in ask.check_many(c, "gene,condition\nK\nG, D2\n# note\n")] == [
            "no_condition", "limited"]
        assert [cu["findings"] for cu in ask.gene(c, "G")["curations"]] == [1, 1, 0]
        assert ask.explain(c, "S-ALSO")["finding"]["also"] == ["D5"]
        assert [r["scv"] for r in ask.findings_list(c)] == ["S-ALSO", "S-CONTRA", "S-K", "S-LIMITED"]
        assert ask.labs(c) == [{"submitter": "lab", "calls": len(SUBS), "total": 4, "new": 4,
                                "new_contradicted": 3, "new_before": 4}]
        lab = ask.lab(c, "LA", limit=2)
        assert lab["submitter"] == "lab" and [f["scv"] for f in lab["findings"]] == ["S-ALSO", "S-CONTRA"]
        assert ask.lab(c, "nobody") == {"matches": []}


def test_findings_csv(tmp_path):
    import csv
    import io
    path = str(tmp_path / "t.rl")
    build.write(fixture_data(), path)
    with relate.connect(path, read_only=True) as c:
        rows = list(csv.DictReader(io.StringIO(ask.findings_csv(ask.lab(c, "lab", limit=100)["findings"]))))
    assert [r["scv"] for r in rows] == ["S-ALSO", "S-CONTRA", "S-K", "S-LIMITED"]
    assert list(rows[0]) == ask.CSV_COLUMNS
    assert rows[0]["also_names"] == "D5" and rows[2]["also_names"] == "Some rare syndrome"
    assert rows[0]["clinvar_url"] == "https://www.ncbi.nlm.nih.gov/clinvar/S-ALSO/"
