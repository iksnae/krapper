"""--version reports krapper and parser versions (khaos-engine feedback)."""

import tomllib
from pathlib import Path

import crapper
from crapper.cli import run
from crapper.languages.treesitter import parser_versions


def test_package_version_matches_pyproject():
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    assert crapper.__version__ == tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]


def test_version_flags_print_one_line_and_exit_zero(capsys):
    parsers = ", ".join(f"{name} {installed}" for name, installed in parser_versions())
    for flag in ("--version", "-V"):
        assert run([flag]) == 0
        out = capsys.readouterr().out
        assert out == f"krapper {crapper.__version__} ({parsers})\n"
        assert out.split()[1] == crapper.__version__


def test_version_wins_over_other_arguments_but_not_help(capsys):
    assert run(["--threshold", "5", "-V", "src"]) == 0
    assert capsys.readouterr().out.startswith("krapper ")
    run(["-V", "--help"])
    assert capsys.readouterr().out.startswith("Usage: krapper")
