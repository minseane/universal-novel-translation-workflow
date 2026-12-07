# Contributing to UNTW

Contributions to presets, adapters, documentation, bug fixes, and cross-OS tests are warmly welcome under **`AGPL-3.0-only`**.

## Mandatory Pull Request Gates

Every PR must pass all checks in `.github/workflows/ci.yml`:

1. **Zero-Leak & Zero-Stubs (`python -B tools/lint_harness.py --strict`):**
   - Zero private novel corpora, personal paths, API keys, or platform-specific branding in `core/` or `presets/`.
   - Zero symlinks or NTFS junctions (`0-symlink` policy) and zero case-insensitive path collisions.
   - Zero shadowed generic global skill names in `.agents/skills/` (`S03_NO_SHADOWING`).
   - Zero unapproved nested `LICENSE*`/`COPYING*`/`NOTICE*` files; every bundled component must declare a compatible SPDX license (`MIT | Apache-2.0 | BSD-2-Clause | BSD-3-Clause | GPL-3.0-only | AGPL-3.0-only`) in `THIRD_PARTY_NOTICES.json`.
2. **5-ADE Bridge Sync (`python -B tools/sync_agent_bridges.py --check`):**
   - If you edit any canonical brief in `core/workflow/subagents/`, regenerate all 5 ADE wrappers via `python -B tools/sync_agent_bridges.py --apply`.
   - Keep `AGENTS.md <= 120` lines (`< 24,000` bytes) and thin root bridges (`CLAUDE.md`, `.cursor/rules/untw-core.mdc`, `.github/copilot-instructions.md`) `<= 20` lines.
3. **Zero Third-Party Runtime Dependencies (`Python 3.11–3.15` Stdlib Only):**
   - Keep `pyproject.toml#dependencies = []`, avoid Python `3.12+`-only APIs (such as `Path.is_junction()`), and avoid APIs deprecated in Python `3.12+` (such as `datetime.utcnow()` and `datetime.utcfromtimestamp()`) because CI runs with `-W error::DeprecationWarning`.
4. **Preset Hygiene & Budget:**
   - Keep new language/genre presets concise, practical, schema-valid, and free of academic/theorist citations.
   - Put source-pair translation traps inside `presets/target_languages/<dst>/style_guide.md` rather than adding a 4th preset directory axis.
5. **Full Test Suite (`0` Warnings):**
   ```bash
   python -B tools/lint_harness.py --strict
   python -B tools/sync_agent_bridges.py --check
   python -B -W error::DeprecationWarning -m unittest discover -s core/workflow/tests -v
   ```
