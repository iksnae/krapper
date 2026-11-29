"""Rust source files that are compiled only for tests.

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
from pathlib import Path

from crapper.discover import ALWAYS_SKIP_DIRS, OUTPUT_DIRS, TEST_DIRS
from crapper.languages.rust import _crate_name, is_test_code
from crapper.languages.rust_cfg import cfg_predicates, path_attribute, only_for_tests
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


def _declared(file: Path) -> tuple[bool, list[tuple[Path, bool]]]:
    """Whether `file` is test-only itself, and each module file it declares with
    whether that declaration is test code."""

    data, tree = parse(file.read_text(encoding="utf-8", errors="replace"), "rust")
    whole = any(only_for_tests(predicate) for predicate in cfg_predicates(data, tree.root_node))
    children = []
    for node in descendants(tree.root_node):
        if _is_declaration(node):
            child = _module_file(file, data, node)
            if child is not None:
                children.append((child, _declares_tests(data, node)))
    return whole, children


def _closure(graph: dict[Path, list[tuple[Path, bool]]], seeds: list[Path]) -> set[Path]:
    found: set[Path] = set()
    pending = list(seeds)
    while pending:
        current = pending.pop()
        if current not in found:
            found.add(current)
            pending.extend(child for child, _test in graph.get(current, ()))
    return found


def files_only_for_tests(paths: Iterable[Path]) -> set[Path]:
    """The resolved `.rs` files among, and around, `paths` that are test modules."""

    crates = {_crate_dir(path.resolve()) for path in paths if path.suffix == ".rs"}
    graph: dict[Path, list[tuple[Path, bool]]] = {}
    seeds: list[Path] = []
    for file in sorted({source for crate in crates for source in _crate_sources(crate)}):
        whole, children = _declared(file)
        graph[file] = children
        seeds.extend([file] if whole else [])
        seeds.extend(child for child, test in children if test)
    return _closure(graph, seeds)
