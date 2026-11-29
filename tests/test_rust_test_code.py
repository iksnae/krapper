"""Rust code compiled only for tests is not scored (#16)."""

import pytest

from crapper.cli import parse_args, run, select_files
from crapper.languages.rust import functions_in_source
from crapper.languages.rust_cfg import evaluate, parse_predicate, path_attribute, only_for_tests
from crapper.languages.rust_modules import files_only_for_tests
from crapper.languages.treesitter import parse

CARGO = '[package]\nname = "demo"\nversion = "0.1.0"\n'


def _write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _names(source):
    return sorted(function.name for function in functions_in_source(source, "src/lib.rs"))


@pytest.mark.parametrize(
    "predicate,only",
    [
        ("test", True),
        ("all(test, unix)", True),
        ('all(test, not(feature = "x"))', True),
        ("any(test, unix)", False),
        ("not(test)", False),
        ("unix", False),
        ('feature = "x"', False),
        ("all()", False),
        ("any()", True),
        ("not(any(unix, not(test)))", True),
        ("all(test", False),
        ("test)", False),
        ("not(test, unix)", False),
        ("cfg_attr(test)", False),
    ],
)
def test_test_only_reads_cfg_predicates_with_unknown_options(predicate, only):
    assert only_for_tests(predicate) is only


def test_predicates_parse_into_nested_options():
    assert parse_predicate('all(test, feature = "a b",)') == (
        "all", [("option", "test", None), ("option", "feature", "a b")])
    assert parse_predicate("") is None
    assert evaluate(None, lambda *_: True) is None


def test_inline_test_modules_are_skipped_by_cfg_or_by_name():
    source = (
        "pub fn prod(x: u8) -> u8 { x }\n"
        "#[cfg(test)]\nmod t { fn cfg_test_helper() {} }\n"
        "mod tests { fn plain_tests_helper() {} }\n"
        "#[cfg(test)]\n// note\n#[allow(dead_code)]\nfn test_only_fn() {}\n"
        "#[cfg(any(test, unix))]\nfn maybe_prod() {}\n"
        "mod m { #![cfg(test)] fn inner_cfg_test() {} }\n"
        "#[cfg(test)]\nimpl W { fn helper(&self) {} }\n"
    )
    assert _names(source) == ["maybe_prod", "prod"]


def test_a_file_marked_cfg_test_scores_nothing():
    assert _names("#![cfg(test)]\nfn helper() {}\n") == []


def test_path_attribute_is_read_from_a_module_declaration():
    data, tree = parse('#[path = "x/y.rs"]\nmod z;\nmod w;\n', "rust")
    z, w = [node for node in tree.root_node.named_children if node.type == "mod_item"]
    assert path_attribute(data, z) == "x/y.rs"
    assert path_attribute(data, w) is None


@pytest.fixture
def crate(tmp_path):
    root = tmp_path.resolve()
    _write(root, "Cargo.toml", CARGO)
    return root


def test_out_of_line_test_modules_and_their_children_are_test_files(crate):
    _write(crate, "src/lib.rs",
           "pub mod canonical;\n#[cfg(test)]\nmod test_support;\nmod plain;\n"
           "#[cfg(all(test, unix))]\n#[path = \"elsewhere/fixture.rs\"]\nmod fixture;\n"
           "mod outer { #[cfg(test)] mod deep; }\n")
    _write(crate, "src/canonical/mod.rs", "pub fn f() {}\nmod tests;\n")
    _write(crate, "src/canonical/tests.rs", "fn t() {}\n")
    _write(crate, "src/test_support.rs", "mod nested;\n")
    _write(crate, "src/test_support/nested/mod.rs", "fn n() {}\n")
    _write(crate, "src/plain.rs", "#[cfg(test)]\nmod checks;\n")
    _write(crate, "src/plain/checks.rs", "fn c() {}\n")
    _write(crate, "src/elsewhere/fixture.rs", "fn fx() {}\n")
    _write(crate, "src/outer/deep.rs", "fn d() {}\n")
    _write(crate, "src/bin/tool.rs", "#[cfg(test)]\nmod tool_tests;\nfn main() {}\n")
    _write(crate, "src/bin/tool_tests.rs", "fn tt() {}\n")
    found = files_only_for_tests([crate / "src" / "lib.rs"])
    assert sorted(path.relative_to(crate).as_posix() for path in found) == [
        "src/bin/tool_tests.rs",
        "src/canonical/tests.rs",
        "src/elsewhere/fixture.rs",
        "src/outer/deep.rs",
        "src/plain/checks.rs",
        "src/test_support.rs",
        "src/test_support/nested/mod.rs",
    ]


def test_a_declared_module_with_no_file_and_a_crate_without_cargo_are_handled(tmp_path):
    _write(tmp_path, "lib.rs", "#[cfg(test)]\nmod missing;\n")
    _write(tmp_path, "other.rs", "#![cfg(test)]\nfn o() {}\n")
    found = files_only_for_tests([tmp_path / "lib.rs", tmp_path / "notes.txt"])
    assert found == {(tmp_path / "other.rs").resolve()}


def test_test_module_files_are_not_selected_unless_named(crate, capsys):
    _write(crate, "src/lib.rs", "pub mod canonical;\n")
    _write(crate, "src/canonical/mod.rs", "pub fn f(x: u8) -> u8 { if x > 1 { 1 } else { 0 } }\n#[cfg(test)]\nmod tests;\n")
    tests = _write(crate, "src/canonical/tests.rs", "use super::*;\nfn helper() {}\n")
    options = parse_args(["--root", str(crate), "src"])
    assert [path.relative_to(crate).as_posix() for path in select_files(options)] == [
        "src/canonical/mod.rs", "src/lib.rs"]
    assert run(["--root", str(crate), "--no-coverage", str(tests)]) == 0
    assert "helper" in capsys.readouterr().out
