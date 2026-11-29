"""Reports name the parser versions their complexity came from (#18)."""

import json
import subprocess
from importlib.metadata import version

import crapper.languages.treesitter as treesitter
from crapper.cli import run
from crapper.metrics import render_edn
from crapper.model import RunInfo
from crapper.report import format_report

_INFO = RunInfo(parsers=(("tree-sitter", "0.27.0"), ("tree-sitter-language-pack", "0.13.0")))


def test_parser_versions_are_the_installed_distributions():
    assert treesitter.parser_versions() == (
        ("tree-sitter", version("tree-sitter")),
        ("tree-sitter-language-pack", version("tree-sitter-language-pack")),
    )


def test_a_missing_distribution_is_reported_as_unknown(monkeypatch):
    monkeypatch.setattr(treesitter, "PARSER_DISTRIBUTIONS", ("no-such-krapper-parser",))
    assert treesitter.parser_versions() == (("no-such-krapper-parser", "unknown"),)


def test_report_header_names_parser_versions():
    lines = format_report([], _INFO).splitlines()
    assert lines[2] == "Parsers: tree-sitter 0.27.0, tree-sitter-language-pack 0.13.0"


def test_report_without_run_info_has_no_parsers_line():
    assert "Parsers:" not in format_report([])


def test_edn_records_parsers_after_entries():
    assert render_edn([], run=_INFO) == (
        '{:entries []\n :parsers {"tree-sitter" "0.27.0", "tree-sitter-language-pack" "0.13.0"}}\n'
    )


def test_cli_snapshot_parsers_read_back_with_babashka(tmp_path):
    (tmp_path / "pkg.go").write_text("package pkg\n\nfunc F() int { return 1 }\n", encoding="utf-8")
    assert run(["--root", str(tmp_path), "--no-coverage"]) == 0
    program = (
        "(let [data (clojure.edn/read-string (slurp (first *command-line-args*)))]"
        " (println (json/generate-string {:parsers (:parsers data) :names (map :name (:entries data))})))"
    )
    snapshot = tmp_path / ".metrics" / "crap.edn"
    read = subprocess.run(["bb", "-e", program, str(snapshot)], capture_output=True, text=True, check=True)
    assert json.loads(read.stdout) == {
        "parsers": {name: installed for name, installed in treesitter.parser_versions()},
        "names": ["F"],
    }
