"""Rust module files that are compiled only for tests, or only with a feature.

A file is a test module when a `mod name;` declaration that is test code (see
`rust.is_test_code`), or that is named `tests`, loads it, or when a test module declares it in turn. A
file that starts with `#![cfg(test)]` is one too. Declarations are read from
every `.rs` file of each crate a selected file belongs to, so the declaring
file need not be selected itself.

`mod name;` loads `name.rs` or `name/mod.rs` from the directory of its file
when that file is `mod.rs`, `lib.rs`, `main.rs` or a `src/bin` crate root, and
from a directory named after the file otherwise. Inline modules add their
names to that directory. `#[path = "..."]` is taken relative to the file's
directory, or to the inline module's directory inside one.
"""

import os
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from crapper.discover import ALWAYS_SKIP_DIRS, OUTPUT_DIRS, TEST_DIRS
from crapper.languages.rust import _crate_name, is_test_code
from crapper.languages.rust_cfg import cfg_predicates, features, only_for_tests, path_attribute, scoped_predicates
from crapper.languages.treesitter import child_of_type, descendants, node_text, parse

_ROOT_FILES = {"mod.rs", "lib.rs", "main.rs"}
_PRUNED = ALWAYS_SKIP_DIRS | OUTPUT_DIRS | TEST_DIRS


def _crate_dir(path: Path) -> Path:
    return _crate_name(str(path))[1] or path.parent


def _crate_sources(crate: Path) -> list[Path]:
    found = []
    for dirpath, dirnames, filenames in os.walk(crate):
        dirnames[:] = [name for name in dirnames if name not in _PRUNED]
        found.extend(Path(dirpath, name).resolve() for name in filenames if name.endswith(".rs"))
    return found


def _module_dir(file: Path) -> Path:
    if file.name in _ROOT_FILES or file.parent.name == "bin":
        return file.parent
    return file.parent / file.stem


def _inline_names(data: bytes, node) -> list[str]:
    names = []
    current = node.parent
    while current is not None:
        ident = child_of_type(current, "identifier") if current.type == "mod_item" else None
        if ident is not None:
            names.append(node_text(data, ident))
        current = current.parent
    return names[::-1]


def _module_file(file: Path, data: bytes, node) -> Path | None:
    inline = _inline_names(data, node)
    explicit = path_attribute(data, node)
    if explicit is not None:
        base = file.parent if not inline else _module_dir(file).joinpath(*inline)
        return (base / explicit).resolve()
    name = node_text(data, child_of_type(node, "identifier"))
    base = _module_dir(file).joinpath(*inline)
    for candidate in (base / f"{name}.rs", base / name / "mod.rs"):
        if candidate.is_file():
            return candidate.resolve()
    return None


def _is_declaration(node) -> bool:
    return (node.type == "mod_item" and child_of_type(node, "declaration_list") is None
            and child_of_type(node, "identifier") is not None)


def _declares_tests(data: bytes, node) -> bool:
    named = node_text(data, child_of_type(node, "identifier")) == "tests"
    return named or is_test_code(data, node)


class Declaration(NamedTuple):
    """One `mod name;` that loads `child`."""

    child: Path
    test: bool
    # Cargo features the declaration's cfg, or an enclosing item's, mentions.
    features: frozenset[str]


def _gates(data: bytes, node) -> frozenset[str]:
    return frozenset(name for predicate in scoped_predicates(data, node) for name in features(predicate))


@lru_cache(maxsize=4096)
def _declared(file: Path, _stamp: tuple[int, int]) -> tuple[bool, tuple[Declaration, ...]]:
    """Whether `file` is test-only itself, and each module file it declares.
    `_stamp` (mtime, size) keeps the cache honest when a file changes."""

    data, tree = parse(file.read_text(encoding="utf-8", errors="replace"), "rust")
    whole = any(only_for_tests(predicate) for predicate in cfg_predicates(data, tree.root_node))
    found = []
    for node in descendants(tree.root_node):
        child = _module_file(file, data, node) if _is_declaration(node) else None
        if child is not None:
            found.append(Declaration(child, _declares_tests(data, node), _gates(data, node)))
    return whole, tuple(found)


def _stamp(file: Path) -> tuple[int, int]:
    status = file.stat()
    return status.st_mtime_ns, status.st_size


def _graph(paths: Iterable[Path]) -> tuple[dict[Path, tuple[Declaration, ...]], list[Path]]:
    """Declarations of every file in the crates of `paths`, and the files that are test-only whole."""

    crates = {_crate_dir(path.resolve()) for path in paths if path.suffix == ".rs"}
    graph: dict[Path, tuple[Declaration, ...]] = {}
    whole_files: list[Path] = []
    for file in sorted({source for crate in crates for source in _crate_sources(crate)}):
        whole, graph[file] = _declared(file, _stamp(file))
        whole_files.extend([file] if whole else [])
    return graph, whole_files


def _closure(graph: dict[Path, tuple[Declaration, ...]], seeds: list[Path]) -> set[Path]:
    found: set[Path] = set()
    pending = list(seeds)
    while pending:
        current = pending.pop()
        if current not in found:
            found.add(current)
            pending.extend(declaration.child for declaration in graph.get(current, ()))
    return found


def files_only_for_tests(paths: Iterable[Path]) -> set[Path]:
    """The resolved `.rs` files among, and around, `paths` that are test modules."""

    graph, seeds = _graph(paths)
    seeds += [item.child for declarations in graph.values() for item in declarations if item.test]
    return _closure(graph, seeds)


def module_features(paths: Iterable[Path]) -> dict[Path, tuple[str, ...]]:
    """Cargo features that gate each module file through its declaration.

    `#[cfg(feature = "x")] mod m;` gates `m.rs` and every module below it.
    Features gathered along the way accumulate. Files with no gate are absent.
    """

    graph, _whole = _graph(paths)
    found: dict[Path, set[str]] = {}
    pending = [(item.child, item.features) for items in graph.values() for item in items if item.features]
    while pending:
        file, gates = pending.pop()
        known = found.setdefault(file, set())
        if gates <= known:
            continue
        known |= gates
        pending.extend((item.child, frozenset(known | item.features)) for item in graph.get(file, ()))
    return {file: tuple(sorted(gates)) for file, gates in found.items()}
