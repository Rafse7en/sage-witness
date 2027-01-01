# Memory Model v2 Design & Verification (`src/sage_witness/v2_layer/`)

Memory Model v2 (`v2.0-alpha`) layers four capabilities on top of the **frozen v1.0 core store** (`src/sage_witness/core_layer/verdict_store.py`) without altering v1 behavior or v1 test bars.

## Architecture

| Module | Role |
|---|---|
| `src/sage_witness/v2_layer/canonicalize.py` | Deterministic key canonicalization, closed inflection folding, frozen exception list, symmetric trailing-noun key ladder (`<= 2` entries/verdict), separate `CanonicalIndex` with explicit collision reporting |
| `src/sage_witness/v2_layer/scope_binding.py` | Scope-binding linter (`lint_scope_binding`) and preposition stripper (`clean_scope_key`) enforcing "framing is not binding" |
| `src/sage_witness/v2_layer/triggers.py` | Declarative `Trigger` and `TriggerRegistry` with assuredness-gated read firing, write-time firing, deterministic priority/specificity collision resolution, and staleness expiry |
| `src/sage_witness/v2_layer/modes.py` | Unified `select_mode()` and `V2VerdictStore` supporting `judgement`, `capsule`, and `hybrid` modes under hard token budgets |
| `src/sage_witness/v2_layer/cli.py` | CLI exposing `canonicalize`, `lint-scope`, and mode-aware `consult` |
| `src/sage_witness/v2_layer/tests/run_v2_tests.py` | Evaluation harness for T1–T6 plus the frozen v1 regression gate |

## 1. Key Canonicalization (`src/sage_witness/v2_layer/canonicalize.py`)

- **One deterministic function** applied identically at write and lookup: join `predicate` and `object` into one stream, casefold, replace non-alphanumerics with spaces, drop `ARTICLES = {"a", "an", "the"}`, and fold regular inflections while preserving `PLURAL_EXCEPTIONS` (64 frozen entries, including `series`, `status`, `postgres`, `dns`, `news`, `lens`).
- **Key ladder:** if the canonical stream has length `>= 2` and ends with a token in `LADDER_NOUNS = {"session", "track", "take"}`, index a second entry under the trimmed stream (`<= 2` entries per verdict). Ladder hits are annotated (`match="canonical_ladder"`, `ladder_trimmed`) and counted.
- **Separate index & collision discipline:** surface keys stay intact on verdict records as provenance; canonical keys live in `CanonicalIndex` (never consuming tier cap slots). Any bucket holding `> 1` active verdict is recorded in `active_collisions()` and refused on canonical lookup rather than silently overwritten.
- **Lookup chain:** exact surface key -> canonical key -> symmetric key ladder -> calibrated v1 token-set Jaccard fuzzy fallback.

## 2. Three Modes & Trigger Layer (`src/sage_witness/v2_layer/triggers.py`, `src/sage_witness/v2_layer/modes.py`)

All three modes share one vocabulary (`subject`, `predicate`, `object`, `value`, `tier`, `scope`, `scope_key`, `authority`, `status`, `source`):

- **`judgement`:** bare verdict only (v1 economy).
- **`capsule`:** trigger-fired, hard-budgeted Context Capsule (contested replacement note, Tier 1 safety/compliance constraints, active scoped co-verdicts, and truncated log rationale only within `capsule_token_budget`).
- **`hybrid` (working default):** bare verdict plus a triggered capsule within the remaining token ceiling; when no trigger fires, automatically falls back to bare `judgement` mode.
- **Gate discipline:** read-time triggers never fire when `assuredness != "neither"`, preventing triggers from becoming a second always-on retrieval path.

## 3. Calibration Upgrades (`src/sage_witness/core.py`)

- **Per-tier & per-category half-lives:** optional `tier` (`1: 0d`, `2: 30d`, `3: 7d`) and `category` (`constraint: 0d`, `identity: 365d`, `decision: 60d`, `preference: 30d`, `status: 7d`, `ephemeral: 3d`) decay overrides with automatic SQLite migration for existing databases.
- **Source-tier confidence rubric:** `CONFIDENCE_RUBRIC` and `suggest_confidence(source_tier)` provide calibrated writer defaults (`primary_source: 0.95`, `user_stated: 0.90`, `tool_output: 0.85`, `secondary_doc: 0.75`, `model_inferred: 0.55`, `unverified: 0.35`).

## 4. Verification Bars (T1–T6 + Frozen v1 Gate)

Run `python src/sage_witness/v2_layer/tests/run_v2_tests.py`:

| Bar | Requirement | Verified result |
|---|---|---|
| **T1** Trigger firing accuracy | >= 9/10 accurate, 0 false triggers, stale skipped, write-time events | **10/10 accurate**, 0 false triggers, stale skipped, 3 write events |
| **T2** Trigger coverage vs gate | <= 2/20 trigger fires on confident states | **0/20 trigger fires**, 0/20 store consults |
| **T3** Capsule cost ceiling | 0 ceiling breaches; beats naive log baseline | **judgement 100 / hybrid 224 / capsule 224 vs naive 580 tokens** (0 breaches at 36-token ceiling) |
| **T4** Hybrid value over bare verdicts | hybrid strictly beats judgement (>= 9/10) | **hybrid 10/10 vs judgement 0/10** contextual completeness |
| **T5** Scope-binding guidance & lint | catch framing/intrinsic/preposition defects, 0 false warnings | **12/12 caught, 12/12 clean accepted** |
| **T6** Key canonicalization | >= 19/20 formation, 0 silent collisions, <= 4/20 ladder hits, 0 self-inflicted | **20/20 formation** (1 exact, 16 canonical, 3 ladder), **0 silent collisions**, **3/20 ladder hits**, **0 self-inflicted** |
| **V1_REGRESSION** Frozen v1 battery | `src/sage_witness/core_layer/tests/run_tests.py` + `src/sage_witness/core_layer/tests/test_fuzzy.py` unchanged | **20/20 + 14/14 passed** |
