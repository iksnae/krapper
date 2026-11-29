"""--exclude patterns and the gate on directories skipped by name alone (#16, #10)."""

import subprocess

import pytest

from crapper.cli import parse_args, run, select_files
from crapper.exclude import Exclusions, compile_pattern
from crapper.integrity import inputs

GO = "package p\n\nfunc F() int { return 1 }\n"


def _write(root, relative, text=GO):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.mark.parametrize(
    "pattern,path,matches",
    [
        ("src/gen.go", "src/gen.go", True),
        ("*.go", "gen.go", True),
        ("*.go", "src/gen.go", False),
        ("src/*.go", "src/a/gen.go", False),
        ("**/tests.rs", "tests.rs", True),
        ("**/tests.rs", "src/a/b/tests.rs", True),
        ("src/**/support.rs", "src/support.rs", True),
        ("src/**/support.rs", "src/a/b/support.rs", True),
        ("src/**/support.rs", "lib/support.rs", False),
        ("src/ge?.go", "src/gen.go", True),
        ("src/ge?.go", "src/ge/.go", False),
        ("src/[ab].go", "src/b.go", True),
        ("src/[!ab].go", "src/b.go", False),
        ("src/[!ab].go", "src/c.go", True),
        ("src/a+b[.go", "src/a+b[.go", True),
        ("./src/gen/", "src/gen", True),
        ("src/gen/**", "src/gen", True),
    ],
)
def test_pattern_matches_whole_relative_paths(pattern, path, matches):
    assert (compile_pattern(pattern).fullmatch(path) is not None) is matches


def test_a_directory_pattern_excludes_everything_below_it(tmp_path):
    exclusions = Exclusions(tmp_path, ("gen",))
    assert exclusions.excludes(tmp_path / "gen" / "deep" / "f.go") is True
    assert exclusions.listed() == ("gen/deep/f.go",)


def test_double_star_alone_excludes_everything(tmp_path):
    assert Exclusions(tmp_path, ("**",)).excludes(tmp_path / "a" / "f.go") is True


def test_paths_outside_the_root_are_never_excluded(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    assert Exclusions(root, ("**",)).excludes(tmp_path / "other" / "f.go") is False


def test_without_patterns_nothing_is_excluded_or_unmatched(tmp_path):
    exclusions = Exclusions(tmp_path)
    assert exclusions.excludes(tmp_path / "f.go") is False
    assert exclusions.unmatched() == []


def test_exclude_is_repeatable_and_requires_a_value():
    assert parse_args(["--exclude", "a", "--exclude", "b/**"]).excludes == ["a", "b/**"]
    assert parse_args(["--exclude", "--threshold"]).exit_code == 1


def test_excluded_files_are_not_scored_and_are_listed(tmp_path, capsys):
    _write(tmp_path, "pkg/keep.go")
    _write(tmp_path, "pkg/gen/gen.go")
    _write(tmp_path, "pkg/support.go")
    assert run(["--root", str(tmp_path), "--no-coverage", "--exclude", "pkg/gen", "--exclude", "**/support.go"]) == 0
    out = capsys.readouterr().out
    assert "Excluded: pkg/gen/, pkg/support.go" in out
    snapshot = (tmp_path / ".metrics" / "crap.edn").read_text(encoding="utf-8")
    assert snapshot.count(":name ") == 1 and "pkg/keep.go" in snapshot
    assert snapshot.endswith(' :excluded ["pkg/gen/" "pkg/support.go"]}\n')


def test_an_excluded_directory_without_source_is_not_listed(tmp_path, capsys):
    _write(tmp_path, "pkg/keep.go")
    _write(tmp_path, "docs/notes.md", "notes\n")
    run(["--root", str(tmp_path), "--no-coverage", "--exclude", "docs"])
    captured = capsys.readouterr()
    assert "Excluded:" not in captured.out
    assert "WARNING: --exclude docs matched no source files." in captured.err


def test_a_pattern_that_matches_nothing_is_a_warning(tmp_path, capsys):
    _write(tmp_path, "pkg/keep.go")
    assert run(["--root", str(tmp_path), "--no-coverage", "--exclude", "src/**/test_support.rs"]) == 0
    assert "WARNING: --exclude src/**/test_support.rs matched no source files." in capsys.readouterr().err


def test_exclude_applies_to_named_paths_source_roots_and_changed_files(tmp_path):
    _git(tmp_path, "init")
    _write(tmp_path, "pkg/keep.go")
    _write(tmp_path, "pkg/drop.go")
    for extra in (["pkg"], ["pkg/drop.go", "pkg/keep.go"], ["-s", "pkg"], ["--changed"]):
        options = parse_args(["--root", str(tmp_path), "--exclude", "pkg/drop.go", *extra])
        assert [path.name for path in select_files(options)] == ["keep.go"], extra


def test_excluded_files_stay_coverage_receipt_inputs(tmp_path):
    _write(tmp_path, "pkg/drop.go")
    assert "pkg/drop.go" in inputs(tmp_path)


def test_outside_git_a_gate_fails_on_source_skipped_by_name_alone(tmp_path, capsys):
    _write(tmp_path, "pkg/coverage/f.go")
    _write(tmp_path, "pkg/ok/g.go")
    assert run(["--root", str(tmp_path), "--no-coverage", "--threshold", "100"]) == 1
    assert ("Cannot evaluate CRAP threshold: source skipped by directory name alone: pkg/coverage."
            in capsys.readouterr().err)


def test_the_name_skip_gate_clears_once_excluded_or_named(tmp_path, capsys):
    _write(tmp_path, "pkg/coverage/f.go")
    _write(tmp_path, "pkg/ok/g.go")
    root = ["--root", str(tmp_path), "--no-coverage", "--threshold", "100"]
    run([*root, "--exclude", "pkg/coverage"])
    assert "skipped by directory name" not in capsys.readouterr().err
    run([*root, "pkg/coverage", "pkg/ok"])
    assert "skipped by directory name" not in capsys.readouterr().err


def test_in_git_an_unignored_root_build_directory_fails_the_gate_until_ignored(tmp_path, capsys):
    root = tmp_path.resolve()
    _git(root, "init")
    _write(root, "build/f.go")
    _write(root, "pkg/g.go")
    assert run(["--root", str(root), "--no-coverage", "--threshold", "100"]) == 1
    assert "directory name alone: build." in capsys.readouterr().err
    _write(root, ".gitignore", "build/\n")
    run(["--root", str(root), "--no-coverage", "--threshold", "100"])
    assert "directory name alone" not in capsys.readouterr().err


def test_without_a_threshold_name_skipped_source_only_warns(tmp_path, capsys):
    _write(tmp_path, "pkg/coverage/f.go")
    _write(tmp_path, "pkg/ok/g.go")
    assert run(["--root", str(tmp_path), "--no-coverage"]) == 0
    assert "WARNING: source files skipped by directory name and not scored: pkg/coverage." in capsys.readouterr().err
