from crapper.model import NOT_BUILT, Entry, RunInfo


def _format_coverage(coverage: float | None) -> str:
    if coverage is None:
        return "  N/A "
    return f"{coverage:5.1f}%"


def _format_crap(entry: Entry) -> str:
    if entry.na_reason == NOT_BUILT:
        return "not built"
    if entry.crap is None:
        return f"{'N/A':>9}"
    return f"{entry.crap:9.1f}"


def _not_built_line(entries: list[Entry]) -> list[str]:
    count = sum(entry.na_reason == NOT_BUILT for entry in entries)
    if not count:
        return []
    return [f"Not built: {count} (behind a cfg feature the coverage run did not enable; not counted by --threshold)"]


def _run_lines(run: RunInfo | None) -> list[str]:
    if run is None:
        return []
    lines = []
    if run.parsers:
        lines.append("Parsers: " + ", ".join(f"{name} {version}" for name, version in run.parsers))
    if run.excluded:
        lines.append("Excluded: " + ", ".join(run.excluded))
    return lines


def format_report(entries: list[Entry], run: RunInfo | None = None) -> str:
    name_width = 30
    namespace_width = 35
    if entries:
        name_width = max(name_width, min(48, max(len(entry.name) for entry in entries)))
        namespace_width = max(
            namespace_width, min(72, max(len(entry.namespace) for entry in entries))
        )
    header = (
        f"{'Function':<{name_width}} {'Namespace':<{namespace_width}} "
        f"{'CC':>4} {'Cov%':>7} {'CRAP':>9}"
    )
    separator = "-" * len(header)
    languages = ", ".join(sorted({entry.language for entry in entries}))
    lines = ["CRAP Report", "===========", *_run_lines(run), *_not_built_line(entries)]
    if languages:
        lines.append(f"Languages: {languages}")
        lines.append("")
    lines.extend([header, separator])
    for entry in entries:
        lines.append(
            f"{entry.name:<{name_width}} {entry.namespace:<{namespace_width}} "
            f"{entry.complexity:4d} {_format_coverage(entry.coverage)} "
            f"{_format_crap(entry)}"
        )
    lines.append("")
    return "\n".join(lines)
