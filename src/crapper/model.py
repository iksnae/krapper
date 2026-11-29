from dataclasses import dataclass


@dataclass(frozen=True)
class Function:
    """One scored unit: a function or method."""

    name: str
    namespace: str
    complexity: int
    start_line: int
    end_line: int
    path: str
    language: str
    jacoco_class: str | None = None
    # UTF-8 byte span of the function. -1 when the language does not record it.
    # Mutator uses the span to give a nested handler the sites inside it.
    start_byte: int = -1
    end_byte: int = -1
    # Cargo features a `#[cfg]` on the function or an enclosing item mentions.
    # A gated function the coverage run did not build is "not built", not unmeasured.
    cfg_features: tuple[str, ...] = ()


@dataclass(frozen=True)
class Entry:
    """One row of the CRAP report and of `.metrics/crap.edn`."""

    name: str
    namespace: str
    complexity: int
    coverage: float | None
    crap: float | None
    path: str
    language: str
    # First line of the function in `path`. None when the reader did not record it.
    line: int | None = None
    # Why coverage is None, when it is known. NOT_BUILT: compiled out by a cfg
    # feature the coverage run did not enable, so no gate counts it as missing.
    na_reason: str | None = None


NOT_BUILT = "cfg-feature"


@dataclass(frozen=True)
class RunInfo:
    """Facts about one run that apply to every entry of its report."""

    # (distribution, version) of each parser package the scores came from.
    # Two reports are comparable only when these match.
    parsers: tuple[tuple[str, str], ...] = ()
    # Paths relative to the root that `--exclude` removed. Directories end with `/`.
    excluded: tuple[str, ...] = ()
