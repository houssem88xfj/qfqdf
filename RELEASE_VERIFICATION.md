# Oikentic Agent 0.3.1 — Release verification

Verification date: 2026-12-07

## Checks completed locally

- `python -m pytest --cov=oikentic --cov-fail-under=80 -q -W error`: 230 passed; package line coverage 81.72%.
- `python -m compileall -q src tests scripts`: passed.
- The full test suite was rerun from the extracted source ZIP: 230 passed.
- The full test suite was rerun from the extracted source distribution: 230 passed.
- CLI smoke checks (`--version`, `templates list`, `init`, and redacted `config show`): passed.
- Wheel and source distribution built with the installed Setuptools build backend.
- `scripts/verify_release.py` passed on the source ZIP, wheel, and source distribution.
- Wheel installed into an isolated target directory; import, CLI version, and bundled planner/system prompts passed.
- Release archives were checked for path traversal, absolute paths, duplicate members, symlinks/special files, encrypted members, cache directories, bytecode, environment secrets, private keys, missing runtime prompts, and excessive uncompressed size.
- No model weights or user-specific credentials are included. `.env.example` and the generic local config are templates only.

## Checks not completed locally

- Ruff and Mypy are wired into GitHub Actions but were unavailable in this offline build environment. Their passing status is not claimed.
- Only Python 3.13.5 was available locally. Python 3.11/3.12 and Windows/macOS coverage is configured in the CI matrix but has not yet been executed on GitHub.
- No live Ollama server/model was available; transport and decision flow are tested against mocked OpenAI-compatible endpoints, not a real inference session.
- No live network packet capture or external penetration test was performed.

## Security boundaries

Oikentic Agent is a local-first coding assistant, not a kernel-level sandbox. Approved scripts and package-manager commands can access files and network resources available to the host user. Application-level path checks and approvals are defense-in-depth and cannot eliminate every filesystem race or malicious behavior in approved code. Use a dedicated OS account, container/VM, and outbound firewall for untrusted repositories.
