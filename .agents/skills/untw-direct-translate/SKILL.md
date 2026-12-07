---
name: untw-direct-translate
description: Coordinate UNTW Lane B (W3_DIRECT / agent_direct) chunked novel translation using prev_scene_v2 bundles, single worker role w3-chunk-translator, attempt reclaim, and atomic merge.
license: AGPL-3.0-only
---

# `untw-direct-translate`

Follow `core/workflow/stages/W3_DIRECT_TRANSLATION.md` and `core/workflow/subagents/w3-chunk-translator.md`:
1. Plan chunks (`batch.py w3-plan`), claim/reclaim (`batch.py w3-next [--reclaim]`), and slice 6-layer KV-cache `prev_scene_v2` bundles (`batch.py slice-window --mode w3-direct`).
2. Dispatch ONLY the single worker role `w3-chunk-translator` writing strictly inside `batches/<id>/staging/w3_chunks/<chunk_id>_<attempt_id>.txt` and `newterms_<chunk_id>_<attempt_id>.tsv`.
3. Validate every chunk with `integrity.py validate-w3-chunk` (rejecting stale reclaimed attempts) and merge via single integrator `integrity.py merge-w3-direct` (checking `newterms_*.tsv` conflicts).
4. Always hand merged output to `integrity.py intake-raw0` -> `radar.py scan` -> fresh-context independent `W4` review (never self-grade in the same context).
