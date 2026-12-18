# Stage `clean-source` — Standalone Two-Phase Source Hygiene Entry

`clean-source` invokes UNTW's deterministic, non-LLM two-phase source hygiene pass independently before `W1` (or on demand when onboarding a noisy raw file). All full source-integrity rules, profile-aware guards, boundary inspection craft, and witness policies live in [W1_SOURCE.md](W1_SOURCE.md) — follow that contract as the single source of truth.

## Standalone Two-Phase Invocation (`--dry-run` -> User Confirm -> `--apply`)
1. **Preview (`--dry-run`):** `python -B untw.py batch --json clean-source --novel <id> --source <file> --dry-run`
   - Evaluates raw pre-normalization lines against frozen `NOVEL_PROFILE.json#effective_config.hygiene_patterns`, shows exact proposed removals/changes, guards 2-in-1 chapters (`二合一`), preserves intentional blank lines, ruby, and profile punctuation, and halts fail-closed if non-whitelist retention drops `> 3%`.
2. **Apply (`--apply --plan-sha <64-hex>`):** Pass the approved `plan_sha256` from `--dry-run` to write cleaned output strictly under `novels/<id>/SOURCE/CORRECTED/`.

## Invariants
- `SOURCE/ORIGINAL/` and `SOURCE/WITNESSES/` are strictly immutable.
- Compare editions and keep cleanup scoped to the requested interval; inspect both sides of any suspicious heading or boundary (never strip lines by frequency alone).
- Preserve deliberate locks; historical publication alone grants no authority to alter a source file.
