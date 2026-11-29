"""Turn source files and coverage into CRAP entries."""

import sys
from dataclasses import replace
from pathlib import Path

from crapper.coverage import CoverageBundle
from crapper.crap import make_entry, sort_entries
from crapper.discover import language_of
from crapper.languages import functions_in_file
from crapper.languages.rust_modules import module_features
from crapper.model import NOT_BUILT, Entry, Function


def _missing(function: Function) -> str | None:
    """Why a function has no measurement: NOT_BUILT when a cfg feature gates it."""

    where = f"{function.path}:{function.start_line}"
    if function.cfg_features:
        gates = ", ".join(function.cfg_features)
        print(f"Not built: {where} (cfg feature {gates}); not counted by --threshold.", file=sys.stderr)
        return NOT_BUILT
    print(f"Coverage unavailable: {where}; CRAP is N/A.", file=sys.stderr)
    return None


def _coverage(bundle: CoverageBundle | None, function: Function) -> tuple[float | None, str | None]:
    """Percentage for one function, and why it is None when that is known.

    None means coverage was not requested or no measurement is available.
    Measured zero stays numeric; missing data must never invent a CRAP score.
    A feature-gated function with no measurement was not compiled in the
    measured build, which is the only reason given.
    """

    if bundle is None:
        return None, None
    found = bundle.percent_for(function)
    if found is None:
        return None, _missing(function)
    return found, None


def _gated(function: Function, module_gates: tuple[str, ...]) -> Function:
    """`function` with the features that gate its module file through a declaration."""

    if not module_gates:
        return function
    return replace(function, cfg_features=tuple(sorted({*function.cfg_features, *module_gates})))


def _source_path(file: Path, root: Path) -> str:
    try:
        return file.relative_to(root).as_posix()
    except ValueError:
        return file.as_posix()


def analyze_files(
    files: list[Path],
    project_root: Path,
    bundle: CoverageBundle | None,
) -> list[Entry]:
    root = project_root.resolve()
    if bundle is not None:
        bundle.bind_sources([_source_path(file.resolve(), root) for file in files])
    gates = module_features(files)
    entries: list[Entry] = []
    for file in files:
        file = file.resolve()
        language = language_of(file)
        if language is None:
            continue
        source = file.read_text(encoding="utf-8", errors="replace")
        relative = _source_path(file, root)
        for function in functions_in_file(language, source, relative, str(root)):
            function = _gated(function, gates.get(file, ()))
            entries.append(make_entry(function, *_coverage(bundle, function)))
    return sort_entries(entries)
