"""Write the crap4clj snapshot uml-viewer reads."""

import os
from pathlib import Path

from crapper.model import Entry, RunInfo


def metrics_path(root: Path) -> Path:
    return root / ".metrics" / "crap.edn"


def _edn_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _edn_number(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    if "." not in text:
        text += ".0"
    return text


def _edn_value(value: float | None) -> str:
    if value is None:
        return "nil"
    return _edn_number(value)


def _edn_line(line: int | None) -> str:
    return "nil" if line is None else str(line)


def _edn_na_reason(reason: str | None) -> str:
    return "" if reason is None else f", :na-reason :{reason}"


def _file(path: str, root: Path | None) -> str:
    """Path from `root`, with `/` separators. A file outside the root is reached
    with `..`, so the snapshot never records where the checkout lives.
    """

    if root is None or not os.path.isabs(path):
        return path.replace("\\", "/")
    return Path(os.path.relpath(path, root)).as_posix()


def _edn_parsers(run: RunInfo) -> str:
    if not run.parsers:
        return ""
    pairs = ", ".join(f"{_edn_string(name)} {_edn_string(version)}" for name, version in run.parsers)
    return "\n :parsers {" + pairs + "}"


def _edn_excluded(run: RunInfo) -> str:
    if not run.excluded:
        return ""
    return "\n :excluded [" + " ".join(_edn_string(path) for path in run.excluded) + "]"


def _edn_run(run: RunInfo | None) -> str:
    if run is None:
        return ""
    return _edn_parsers(run) + _edn_excluded(run)


def render_edn(entries: list[Entry], root: Path | None = None, run: RunInfo | None = None) -> str:
    """EDN map `{:entries [...]}` with crap4clj's keys, in crap4clj's order.

    uml-viewer groups this file by `:namespace` and joins each operation on
    `:name`. Coverage is a percentage. `nil` coverage and CRAP mean coverage
    was disabled or unavailable. Measured zero coverage remains `0.0`.

    `:file` and `:line` follow crap4clj's keys. `:namespace` and `:name` can
    repeat; with `:file` and `:line` an entry is unique in its snapshot.
    `:line` moves when the file is edited, so it locates a function and does
    not identify it across snapshots.

    `:na-reason` follows `:line` only when the reason for nil coverage is
    known. `:cfg-feature` means a Cargo feature the coverage run did not
    enable compiled the function out.

    `:parsers` maps each parser distribution to its installed version.
    `:excluded` lists the paths `--exclude` removed. Both follow `:entries`
    and are left out when empty.
    """

    rows = []
    for entry in entries:
        rows.append(
            "  {"
            f":name {_edn_string(entry.name)}, "
            f":namespace {_edn_string(entry.namespace)}, "
            f":complexity {entry.complexity}, "
            f":coverage {_edn_value(entry.coverage)}, "
            f":crap {_edn_value(entry.crap)}, "
            f":file {_edn_string(_file(entry.path, root))}, "
            f":line {_edn_line(entry.line)}"
            f"{_edn_na_reason(entry.na_reason)}"
            "}"
        )
    body = "\n".join(rows)
    vector = "[\n" + body + "\n]" if body else "[]"
    return "{:entries " + vector + _edn_run(run) + "}\n"


def write_metrics(entries: list[Entry], root: Path, run: RunInfo | None = None) -> Path:
    path = metrics_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_edn(entries, root, run), encoding="utf-8")
    return path
