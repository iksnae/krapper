"""Paths a run leaves out because the user named them with `--exclude`.

A pattern is matched against a path relative to `--root`, with `/`
separators, and against each of that path's parent directories, so a
directory pattern excludes everything below it. `*` and `?` stay inside one
path segment, `[...]` is a character class, and a `**` segment matches any
number of segments, including none. Patterns are anchored at the root:
`tests.rs` names only `<root>/tests.rs`, `**/tests.rs` names one at any depth.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

_SEGMENT_TOKENS = re.compile(r"\*|\?|\[[^\]/]+\]|[^*?\[]+|\[")


_WILDCARDS = {"*": "[^/]*", "?": "[^/]"}


def _character_class(token: str) -> str:
    inner = token[1:-1]
    return "[" + ("^" + inner[1:] if inner.startswith("!") else inner) + "]"


def _segment_token(token: str) -> str:
    if token in _WILDCARDS:
        return _WILDCARDS[token]
    if len(token) > 2 and token.startswith("["):
        return _character_class(token)
    return re.escape(token)


def _segment(segment: str) -> str:
    return "".join(_segment_token(token) for token in _SEGMENT_TOKENS.findall(segment))


def _normalize(pattern: str) -> str:
    text = pattern.replace("\\", "/").strip("/")
    while text.startswith("./"):
        text = text[2:]
    text = text.removesuffix("/**")
    return "*" if text == "**" else text


def compile_pattern(pattern: str) -> re.Pattern[str]:
    """Regex that matches whole relative paths named by one `--exclude` pattern."""

    parts = []
    for segment in _normalize(pattern).split("/"):
        parts.append("(?:[^/]+/)*" if segment == "**" else _segment(segment) + "/")
    return re.compile("".join(parts).removesuffix("/"))


@dataclass
class Exclusions:
    """The `--exclude` patterns of one run, and what they removed."""

    root: Path
    patterns: tuple[str, ...] = ()
    # Paths removed, relative to root. A directory ends with `/`.
    excluded: set[str] = field(default_factory=set)
    matched: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.root = self.root.resolve()
        self._compiled = [(pattern, compile_pattern(pattern)) for pattern in self.patterns]

    def _relative(self, path: Path) -> PurePosixPath | None:
        resolved = path.resolve()
        if not self._compiled or not resolved.is_relative_to(self.root):
            return None
        return PurePosixPath(resolved.relative_to(self.root).as_posix())

    def pattern_for(self, path: Path) -> str | None:
        """The first pattern that names `path` or one of its parents, if any."""

        relative = self._relative(path)
        if relative is None:
            return None
        candidates = [relative.as_posix(), *(parent.as_posix() for parent in relative.parents if parent.parts)]
        for pattern, compiled in self._compiled:
            if any(compiled.fullmatch(candidate) for candidate in candidates):
                return pattern
        return None

    def record(self, path: Path, pattern: str, is_dir: bool = False) -> None:
        self.matched.add(pattern)
        relative = path.resolve().relative_to(self.root).as_posix()
        self.excluded.add(relative + ("/" if is_dir else ""))

    def excludes(self, path: Path) -> bool:
        """Whether source file `path` is excluded. A match is recorded for the report."""

        pattern = self.pattern_for(path)
        if pattern is not None:
            self.record(path, pattern)
        return pattern is not None

    def unmatched(self) -> list[str]:
        return [pattern for pattern in self.patterns if pattern not in self.matched]

    def listed(self) -> tuple[str, ...]:
        return tuple(sorted(self.excluded))
