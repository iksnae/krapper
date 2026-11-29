# Changelog

## [0.4.1] - 2026-11-29

### Added

- `krapper --version` (or `-V`) prints `krapper <version> (tree-sitter <version>, tree-sitter-language-pack <version>)` and exits 0. The version is the second field.

### Documentation

- The README explains why a uv tool install should use the release wheel URL rather than a downloaded wheel: the requirements file pins that URL, and the URL keeps uv's tool receipt valid. It also explains how to check the hashes of a uv tool install with `uv pip install --reinstall --require-hashes`.

## [0.4.0] - 2026-11-29

### Added

- The report header and `.metrics/crap.edn` name the installed `tree-sitter` and `tree-sitter-language-pack` versions. `crap.edn` has a `:parsers` map after `:entries`. Two reports with different parser versions may not be comparable.
- `--exclude <path-or-glob>`, repeatable, leaves files and directories out of the report and the gate. Patterns are matched relative to `--root` and against each parent directory. `*` and `?` stay within a path segment, and `**` spans segments. Excluded paths are listed in the report header and as `:excluded` in `.metrics/crap.edn`. A pattern that matches no source file is reported on stderr. Excluded files remain coverage receipt inputs, so receipts are unchanged.
- Rust files compiled only for tests are skipped. These are module files declared with `#[cfg(test)]` (or any cfg that holds only for tests) or named `tests`, including `#[path]` targets, and every module declared below one. A file that starts with `#![cfg(test)]` is skipped too. Naming such a file as a path still scores it.
- Rust functions behind a Cargo feature the coverage run did not enable are **not built**, not unmeasured. This covers a `#[cfg]` mentioning `feature` on the function, on an enclosing `impl`, `mod`, trait or file, or on the `mod m;` declaration that loads its file or a parent module's file, when the coverage report has no lines for the function. The report counts them in a `Not built: N` header line and shows `not built` in the CRAP column. `crap.edn` adds `:na-reason :cfg-feature` after `:line` for them only. `--threshold` does not count them, and every other N/A still fails it. A gated function that the report does cover is scored normally.
- Each release publishes `krapper-<version>-requirements.txt`, which pins every runtime dependency and the wheel by version and hash, and lists it in `SHA256SUMS`. See the README for a reproducible install.

### Changed

- **Behavior change:** a `--threshold` run exits 1 when a directory skipped by name alone (`build`, `coverage`, `dist`, `out` or `target`, outside a git checkout or unignored at the root) holds source files. Name the directory to score it, or `--exclude` it. Runs without `--threshold` only warn, as before.
- **Behavior change:** Rust functions are skipped as test code when they or an enclosing module, impl or file carry a test-only cfg, such as `#[cfg(test)]` or `#[cfg(all(test, unix))]`, whatever the module is called. Before, only modules named `tests` were skipped. They still are.

### Fixed

- `tree-sitter` is bounded to `>=0.25.2,<0.28`. The old `>=0.24` floor never applied, because `tree-sitter-language-pack` 0.13.0 requires 0.25.2, and nothing capped it. The test suite passes on 0.25.2, 0.26.0 and 0.27.0.
- CI installs from a committed, hash-pinned `constraints.txt` and fails when it no longer matches `pyproject.toml`, so krapper's own measurement no longer drifts with new dependency releases.

### Migration notes

- Entries for Rust test code disappear from `.metrics/crap.edn`. That covers out-of-line test modules, `#[cfg(test)]` modules not named `tests` and `#[cfg(test)]` functions. A `--threshold` gate that failed on their N/A coverage can now pass.
- A `--threshold` gate that passed while a name-skipped directory held source now exits 1. The message names each directory.
- A Rust `--threshold` gate that failed only on feature-gated N/A entries can now pass. The report's CRAP column is one character wider.

## [0.3.1] - 2026-11-25

### Fixed

- In a git checkout, every directory git ignores is skipped by discovery and by the coverage receipt, not only directories named `build`, `coverage`, `dist`, `out` or `target`. Generated code in an ignored directory (for example wasm-bindgen output) is no longer scored, and a `--coverage-command` can write into it without failing integrity. Naming an ignored directory as a path still scores all of it.

### Migration notes

Entries from git-ignored directories disappear from `.metrics/crap.edn`, which can change a `--threshold` gate result. Receipts sealed by 0.3.0 can fail verification, because ignored files are no longer bound inputs. Re-run your coverage command.

## [0.3.0] - 2026-11-24

### Added

- Each `.metrics/crap.edn` entry has `:file` (path relative to `--root`) and `:line` (first line of the function), after the existing keys. Entries that share `:namespace` and `:name` can now be told apart.

### Changed

- **Behavior change:** directories named `build`, `coverage`, `dist`, `out` or `target` are no longer skipped at any depth. They are skipped as build output only when git ignores them or they sit directly under the project root; anywhere else they are source. Packages such as `internal/coverage/` are now scored and bound into coverage receipts, so reports gain entries and a `--threshold` gate can change result. Nested output directories that git does not ignore are scored too; add them to `.gitignore`. Outside a git checkout the old any-depth rule applies.
- A warning lists directories skipped by name alone that hold source files.

### Fixed

- Coverage receipts did not bind source in packages named like output directories, so edits there left a receipt valid.
- A `Package.swift` below `--root` no longer fails every strict coverage run. A package at the root is verified as before. Functions in a nested package are reported N/A in strict runs, even when a report covers them, and a notice names the package.

### Migration notes

Receipts sealed by 0.2.x can fail verification under 0.3.0, because the set of bound inputs changed. Re-run your coverage command.

## [0.2.1] - 2026-11-24

### Added

- Svelte components (`.svelte`): functions in the instance and module `<script>` blocks are scored with the TypeScript/JavaScript rules, under the component's module path (`src/lib/Widget.svelte` is `lib.Widget`), and matched to Vitest LCOV by their lines in the component. `*.test.svelte` and `*.spec.svelte` are treated as tests. Markup and rune callbacks are not scored.

## [0.2.0] - 2026-11-23

First published Krapper release, derived from unclebob/crapper under 0BSD.

### Added

- Swift, Go, Rust and TypeScript function-level complexity and CRAP analysis; existing Clojure, Java, JavaScript and Python readers retained.
- SwiftPM LLVM JSON coverage import and compatible EDN snapshots.
- Strict coverage receipts binding reports to unchanged checkout inputs and a successful explicit command.
- Swift test-target export representation checks and rejection of stale, changed or cross-checkout evidence.
- Branch-coverage CI gate enforcing CRAP <=5 for every implementation function, without exemptions.

### Changed

- **Breaking:** coverage is verified by default. Existing unbound reports require `--allow-unverified-coverage` for exploration; this override cannot be used with threshold gates.
- Coverage tooling is never installed or executed implicitly. Use `--coverage-command` with a trusted report-producing command to create a receipt.
- Every explicitly written implementation function is accounted for by an AST audit. The release baseline has 360 measured functions, maximum CRAP 5.0, and 281 passing tests.

### Fixed

- Missing coverage remains unavailable rather than being substituted with 0%.
- Incomplete gates and failed coverage commands return nonzero; failed commands preserve the prior score snapshot but invalidate its run receipt.
- Duplicate LCOV records merge coverage without overwriting earlier hits.
- TypeScript package identities remain distinct, and nonfinite thresholds are rejected.
- Swift test/build directories and generated pytest caches are excluded from production/input discovery.
- Freshness checks use the filesystem clock and reject unchanged report metadata, avoiding wall-clock/filesystem timestamp skew.

### Migration notes

Older coverage producers, including workflows that invoke Krapper internally, must be adapted before using strict mode. The command being recorded should produce reports, not recursively invoke strict Krapper before its receipt exists. Swift packages also need fresh `target/coverage/swift-package.json` metadata and exports representing every declared test target.

Receipts detect accidental stale or mixed inputs; they are not proof of test quality or protection against a deliberately dishonest coverage command. Svelte component analysis and automatic Xcode coverage conversion are not included.
