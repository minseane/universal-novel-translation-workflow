# Third-Party Licenses & Attribution Inventory

This file is the human-readable companion to [`THIRD_PARTY_NOTICES.json`](THIRD_PARTY_NOTICES.json).

All code, schemas, presets, and skills distributed in this repository are authored cleanly under **`AGPL-3.0-only`** (`LICENSE`). No third-party source code or binary packages are vendored. External open-source tools listed below are documented strictly for interoperable file-contract adapters or clean-room architectural design references (`bundled: false`).

| Component | Origin URL | Pinned Ref | Target Path | SPDX | Bundled | License File | Notice Required |
|---|---|---|---|---|---|---|---|
| `universal-novel-translation-workflow-core` | https://github.com/minseane/universal-novel-translation-workflow | `v1.0.0` | `core/` | `AGPL-3.0-only` | `true` | `LICENSE` | `true` |
| `untw-agent-skills` | https://github.com/minseane/universal-novel-translation-workflow | `v1.0.0` | `.agents/skills/` | `AGPL-3.0-only` | `true` | `LICENSE` | `true` |
| `TranslateBooksWithLLMs` | https://github.com/hydropix/TranslateBooksWithLLMs | `2026-12-02-ref` | `core/workflow/adapters/tbl.py` | `AGPL-3.0-only` | `false` | — | `false` |
| `AiNiee` | https://github.com/NEKOparapa/AiNiee | `2026-12-02-ref` | `core/workflow/adapters/ainiee.py` | `GPL-3.0-only` | `false` | — | `false` |
| `LinguaGacha` | https://github.com/neavo/LinguaGacha | `2026-12-02-ref` | `core/workflow/adapters/linguagacha.py` | `GPL-3.0-only` | `false` | — | `false` |
| `GalTransl` | https://github.com/GalTransl/GalTransl | `2026-12-02-ref` | `core/workflow/adapters/galtransl.py` | `GPL-3.0-only` | `false` | — | `false` |
| `ainiee-translate-skill` | https://github.com/xuanji86/ainiee-translate-skill | `2026-12-02-ref` | `core/workflow/helpers/guarded_patch.py` | `AGPL-3.0-only` | `false` | — | `false` |
| `monkey-skills` | https://github.com/kouko/monkey-skills | `v0.3.0-ref` | `core/workflow/stages/W3_DIRECT_TRANSLATION.md` | `MIT` | `false` | — | `false` |
| `Novel-Editing-Automation` | https://github.com/mcoville/Novel-Editing-Automation | `2026-12-02-ref` | `core/workflow/stages/W4_READER_QA.md` | `MIT` | `false` | — | `false` |
| `autopunk-media-skills` | https://github.com/ur-grue/autopunk-media-skills | `2026-12-02-ref` | `core/workflow/stages/W4_READER_QA.md` | `MIT` | `false` | — | `false` |
