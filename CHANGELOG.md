# Changelog

## 0.3.1 — 2026-12-07

### Correctness and security fixes

- Added bounded descriptor-based file reads with regular-file, hard-link, no-follow, and
  in-flight size checks; used these reads for search fallback, test discovery, npm metadata,
  script approval, and pytest review.
- Fixed approval digest mismatches for CRLF files by hashing original bytes rather than
  newline-normalized text.
- Fixed pytest argument review so `-k` and `-m` filter values are not mistaken for file paths.
  Collection overrides and unknown pytest options fail closed.
- Added complete pytest configuration previews and digest binding, including default root config
  files and explicit `-c` config files.
- Ensured a narrow explicit test target still reviews root-level and ancestor `conftest.py` files
  by inventorying the workspace root before test execution.
- Bounded and validated pytest test-source review size to prevent unbounded digest work.
- Added five new test groups for CRLF approval, pytest filter parsing, config review, root
  `conftest.py` review, and bounded descriptor reads.

### Quality and release engineering

- Added a release archive verifier that rejects path traversal, absolute paths, duplicate members,
  symbolic/hard links, cache directories, bytecode, build outputs, environment secrets, private
  keys, encrypted members, and oversized archives while checking required prompts and metadata.
- Added CI coverage enforcement (80% minimum), Ruff lint, strict Mypy, and verified wheel/source
  distribution builds on the CI host.
- Added `pytest-cov` and `build` to the development dependency extra.

### Verification

- 230 tests passing on the local Python 3.13.5 environment; measured package coverage is 81.72%.
- `pytest -W error`, coverage checks, compilation, wheel/source archive builds, and release archive
  verification executed locally; cross-platform matrix and Ruff/Mypy remain pending CI because the
  local environment cannot download those tools.

## 0.3.0 — 2026-12-07

### Implemented missing capabilities

- Added a bounded static Python AST repository map. It reports imports and symbol names without
  importing, evaluating, or executing repository modules.
- Implemented six built-in task templates and the `oikentic templates list` / `run --template` CLI.
- Implemented optional approval before every planned tool action. Denial, unavailable reviewers,
  callback errors, and oversized review previews fail closed.
- Improved project-memory retrieval to prefer task-relevant summaries; memory remains opt-in.
- Added strict project-memory JSON/schema validation and credential redaction on load.
- Added `oikentic init`, which creates a private starter configuration and refuses to overwrite.
- Added CLI version reporting and task-length limits.
- Hardened API response parsing against duplicate JSON keys, non-standard constants, malformed
  envelopes, malformed model IDs, and oversized model content.
- Added GitHub Actions coverage for supported Python and operating-system combinations.
- Removed the non-functional license-verification feature flag. No unsupported licensing capability
  is advertised; a genuine signature system requires an owner-managed signing-key lifecycle.

### Verification

- Test suite: 201 tests passing in the development container before final packaging.
- Ruff and Mypy could not be installed in the offline environment; their execution is not claimed.

## 0.2.2 — 2026-12-07

### Security and correctness

- Hardened Git commit inspection with `--no-renames`, preventing sensitive source paths such as `.env`
  from disappearing from the staged-path check after a rename.
- Refused staged regular files with multiple hard links before a Git commit.
- Rejected hard-linked files in workspace file operations and optional project-memory loading.
- Reworked text-file reads to use a bounded file descriptor, no-follow opening where supported,
  regular-file checks, and an enforced byte limit during the read.
- Made planner JSON parsing reject duplicate keys, `NaN`/`Infinity`, invalid response types, and
  responses larger than 32,000 characters.
- Made YAML configuration parsing reject duplicate keys at all mapping depths.
- Reduced sensitive data persisted in routine run logs: task, model rationale, finish summary, file
  contents, and patch bodies are represented by character counts and SHA-256 hashes.
- Added regression tests for the security and parsing cases above.

### Verification

- Automated test suite: 186 tests passing in the development container.
- Release packaging, extracted-archive tests, and wheel installation were verified separately.
