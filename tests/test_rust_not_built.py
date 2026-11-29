"""Feature-gated Rust functions the coverage run did not build (#17)."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from crapper.analyze import analyze_files
from crapper.cli import Options, _threshold_status
from crapper.coverage import CoverageBundle, parse_lcov
from crapper.languages.rust import functions_in_source
from crapper.languages.rust_cfg import features
from crapper.metrics import render_edn
from crapper.model import NOT_BUILT, Entry
from crapper.report import format_report

SOURCE = """pub fn always(x: u8) -> u8 { if x > 1 { 1 } else { 0 } }

#[cfg(feature = "extra")]
pub fn gated(x: u8) -> u8 { if x > 2 { 2 } else { 0 } }

#[cfg(all(unix, not(feature = "slow")))]
impl W { pub fn method(&self) -> u8 { 1 } }

#[cfg(feature = "a")]
mod m { #[cfg(any(feature = "b", test))] pub fn nested() {} }

#[cfg(unix)]
pub fn platform() {}
"""


def _entry(**overrides):
    values = dict(name="f", namespace="n", complexity=2, coverage=None, crap=None, path="src/lib.rs", language="rust")
    values.update(overrides)
    return Entry(**values)


def test_features_lists_every_feature_a_predicate_mentions():
    assert features('all(unix, not(feature = "slow"), any(feature = "a", feature="b"))') == {"slow", "a", "b"}
    assert features("unix") == set()
    assert features("all(") == set()


def test_functions_record_features_from_themselves_and_enclosing_items():
    found = {function.name: function.cfg_features for function in functions_in_source(SOURCE, "src/lib.rs")}
    assert found == {
        "always": (),
        "gated": ("extra",),
        "method": ("slow",),
        "nested": ("a", "b"),
        "platform": (),
    }


@pytest.fixture
def analyzed(tmp_path):
    def analyze(lcov):
        source = tmp_path / "src" / "lib.rs"
        source.parent.mkdir(exist_ok=True)
        source.write_text(SOURCE, encoding="utf-8")
        bundle = CoverageBundle(lcov=parse_lcov(lcov), root=tmp_path)
        return {entry.name: entry for entry in analyze_files([source], tmp_path, bundle)}
    return analyze


def test_a_gated_function_missing_from_coverage_is_not_built(analyzed, capsys):
    entries = analyzed("SF:src/lib.rs\nDA:1,1\nend_of_record\n")
    assert entries["gated"].na_reason == NOT_BUILT and entries["gated"].crap is None
    assert entries["method"].na_reason == NOT_BUILT
    assert entries["always"].na_reason is None and entries["always"].crap == 2.0
    assert entries["platform"].na_reason is None and entries["platform"].crap is None
    err = capsys.readouterr().err
    assert "Not built: src/lib.rs:4 (cfg feature extra); not counted by --threshold." in err
    assert "Coverage unavailable: src/lib.rs:13; CRAP is N/A." in err


def test_a_gated_function_that_was_built_is_scored(analyzed):
    entries = analyzed("SF:src/lib.rs\nDA:1,1\nDA:4,0\nend_of_record\n")
    assert entries["gated"].na_reason is None
    assert entries["gated"].crap == 6.0


def test_without_coverage_a_gated_function_has_no_reason(tmp_path):
    source = tmp_path / "lib.rs"
    source.write_text(SOURCE, encoding="utf-8")
    entries = analyze_files([source], tmp_path, None)
    assert all(entry.na_reason is None for entry in entries)


def test_report_marks_not_built_rows_and_counts_them():
    text = format_report([_entry(coverage=100.0, crap=2.0, name="always"), _entry(name="gated", na_reason=NOT_BUILT)])
    assert "Not built: 1 (behind a cfg feature the coverage run did not enable; not counted by --threshold)" in text
    row = next(line for line in text.splitlines() if line.startswith("gated"))
    assert row.endswith("  N/A  not built")
    assert "Not built" not in format_report([_entry(coverage=100.0, crap=2.0)])


def test_edn_records_the_reason_only_when_known(tmp_path):
    text = render_edn([_entry(name="gated", na_reason=NOT_BUILT, line=4), _entry(name="plain", line=9)])
    assert ':line 4, :na-reason :cfg-feature}' in text
    assert ':line 9}' in text
    snapshot = tmp_path / "crap.edn"
    snapshot.write_text(text, encoding="utf-8")
    program = '(println (json/generate-string (map :na-reason (:entries (clojure.edn/read-string (slurp (first *command-line-args*)))))))'
    read = subprocess.run(["bb", "-e", program, str(snapshot)], capture_output=True, text=True, check=True)
    assert json.loads(read.stdout) == ["cfg-feature", None]


def _gate(entries):
    return _threshold_status(Options(action="analyze", threshold=5.0), entries)


def test_the_gate_ignores_not_built_entries_but_not_other_missing_coverage(capsys):
    built = _entry(coverage=100.0, crap=2.0)
    assert _gate([built, _entry(na_reason=NOT_BUILT)]) == 0
    assert _gate([built, _entry(na_reason=NOT_BUILT), _entry()]) == 1
    assert "coverage is unavailable for some entries." in capsys.readouterr().err
    assert _gate([built, _entry(na_reason=NOT_BUILT), _entry(coverage=0.0, crap=9.0)]) == 2


def test_a_gate_with_only_not_built_entries_cannot_pass(capsys):
    assert _gate([_entry(na_reason=NOT_BUILT)]) == 1
    assert "every entry is behind a cfg feature" in capsys.readouterr().err


def test_entries_without_a_reason_attribute_still_gate():
    assert _gate([SimpleNamespace(crap=1.0)]) == 0


def _crate(root, files):
    (root / "Cargo.toml").write_text('[package]\nname = "demo"\nversion = "0.1.0"\n', encoding="utf-8")
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root.resolve()


def test_a_feature_on_a_module_declaration_gates_its_file_and_modules_below(tmp_path):
    from crapper.languages.rust_modules import module_features

    root = _crate(tmp_path, {
        "src/lib.rs": '#[cfg(feature = "pdf")]\nmod pdf;\nmod plain;\n#[cfg(test)]\nmod t;\n',
        "src/pdf.rs": '#[cfg(feature = "zip")]\nmod inner;\nmod open;\n',
        "src/pdf/inner.rs": "fn i() {}\n",
        "src/pdf/open.rs": "fn o() {}\n",
        "src/plain.rs": "fn p() {}\n",
        "src/t.rs": "fn t() {}\n",
    })
    found = {path.relative_to(root).as_posix(): gates for path, gates in module_features([root / "src/lib.rs"]).items()}
    assert found == {"src/pdf.rs": ("pdf",), "src/pdf/inner.rs": ("pdf", "zip"), "src/pdf/open.rs": ("pdf",)}


def test_functions_in_a_feature_gated_module_file_are_not_built(tmp_path, capsys):
    root = _crate(tmp_path, {
        "src/lib.rs": 'pub fn always() {}\n#[cfg(feature = "pdf")]\nmod pdf;\n',
        "src/pdf.rs": "pub fn render(x: u8) -> u8 { if x > 1 { 1 } else { 0 } }\n",
    })
    bundle = CoverageBundle(lcov=parse_lcov("SF:src/lib.rs\nDA:1,1\nend_of_record\n"), root=root)
    entries = {entry.name: entry for entry in analyze_files(sorted((root / "src").glob("*.rs")), root, bundle)}
    assert entries["render"].na_reason == NOT_BUILT
    assert entries["always"].crap == 1.0
    assert "Not built: src/pdf.rs:1 (cfg feature pdf)" in capsys.readouterr().err


def test_declarations_are_reread_when_a_file_changes(tmp_path):
    import os

    from crapper.languages.rust_modules import module_features

    root = _crate(tmp_path, {"src/lib.rs": "mod m;\n", "src/m.rs": "fn f() {}\n"})
    assert module_features([root / "src/lib.rs"]) == {}
    lib = root / "src/lib.rs"
    lib.write_text('#[cfg(feature = "x")]\nmod m;\n', encoding="utf-8")
    os.utime(lib, ns=(1, 1))
    assert module_features([lib]) == {(root / "src/m.rs"): ("x",)}
