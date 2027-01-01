# Changelog

## Unreleased (2026-12-17 — fix batch & hardening)

### Fixed & hardened

- **Cross-platform store lock (`src/sage_witness/core_layer/verdict_store.py`, mirrored in `src/sage_witness/core_layer/tests/verdict_store.py`).** Replaced the POSIX-only `fcntl` import with platform-guarded locking (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows), added per-directory `threading.RLock` serialization for intra-process thread safety, locked `VerdictStore.load()`, added Windows transient `PermissionError` retry on atomic `os.replace`, and added a 20-process concurrent CLI lock test (`src/sage_witness/core_layer/tests/run_tests.py`, 20/20 passing on Windows).
- **Benchmarks chart (`benchmarks.png`).** Corrected the Gate discipline label from `"0 / 20 false answers"` to `"0 / 20 unnecessary consults"` to match `SPEC.md` §11.
- **Scaffold hardening (`src/sage_witness/core.py`, `tests/test_witness.py`).**
  - `remember(..., supersedes=...)` and `contradict(...)` now validate target IDs before writing and execute in a single atomic SQLite transaction.
  - Fixed `recall(query)` so short-token queries (e.g. `"v2"`, `"AI"`) filter instead of returning all memories unfiltered.
  - `forget()` now clears dangling `supersedes` and `superseded_by` links on surviving memories.
  - Added finite-number validation for `confidence` and `half_life_days`, `PRAGMA busy_timeout = 5000`, WAL mode for file-backed stores, and `threading.RLock` thread safety.
  - Expanded `tests/test_witness.py` to 21/21 tests (including per-tier & per-category half-lives, `CONFIDENCE_RUBRIC` / `suggest_confidence()`, and transparent SQLite schema migration from older v0.1.0 databases).
- **Scrub & documentation reconciliation.** Scrubbed remaining internal names and location examples across `SPEC.md`, `PROTOCOL.md`, and `src/sage_witness/core_layer/verdict_store.py` (mirror synced). Updated `README.md` with a layer map (`src/sage_witness/`, frozen `src/sage_witness/core_layer/`, and `src/sage_witness/v2_layer/`), reconciled recall descriptions and test counts across `README.md`, `CHANGELOG.md`, and `SPEC.md`, and added `docs/RELEASE_NOTES.md`.

### Added — v2 Track (`src/sage_witness/v2_layer/`, layered over frozen v1.0)

- **Key canonicalization (`src/sage_witness/v2_layer/canonicalize.py`):** deterministic predicate+object stream canonicalizer, frozen `ARTICLES`, `LADDER_NOUNS = {"session", "track", "take"}`, and 64-entry `PLURAL_EXCEPTIONS`, separate `CanonicalIndex` (<= 2 entries/verdict, zero tier-cap consumption), and explicit collision reporting/refusal.
- **Scope-binding guidance & linter (`src/sage_witness/v2_layer/scope_binding.py`, `docs/SCOPE_BINDING.md`):** programmatic detection of framing over-binding, intrinsic-condition over-binding, and leading preposition filler on `scope_key`.
- **Trigger layer & three modes (`src/sage_witness/v2_layer/triggers.py`, `src/sage_witness/v2_layer/modes.py`, `src/sage_witness/v2_layer/cli.py`, `docs/V2_DESIGN.md`):** assuredness-gated read triggers, write-time triggers, priority/specificity collision resolution, staleness expiry, unified `select_mode()`, and hard-budgeted `judgement`, `capsule`, and `hybrid` modes.
- **v2 test harness (`src/sage_witness/v2_layer/tests/run_v2_tests.py`):** T1–T6 evaluation suite plus the frozen v1 regression gate (7/7 bars passing).

### Added — Launch, Packaging & Reproducibility

- **Unified 10-tool MCP server (`src/sage_witness/verdict_bridge.py`, `src/sage_witness/mcp_server.py`):** bridged the frozen v1.0 / v2 tiered verdict engine directly into `sage-witness-mcp` via `witness_log_verdict`, `witness_consult`, `witness_profile`, and `witness_verdict_provenance` alongside the 6 SQLite epistemic claim tools, with PyPI-ready `pyproject.toml` metadata and `src/sage_witness/core_layer/__init__.py`.
- **1-command head-to-head benchmark (`benchmarks/dataset.py`, `benchmarks/compare.py`):** deterministic stdlib benchmark comparing Naive RAG vs Overwrite KV vs Sage Witness across stale facts, contradiction receipts, sarcasm containment, anti-echo resistance, gate discipline, and injected token cost (`71.8%` fewer tokens than Naive RAG).
- **Split-screen animated GIF & launch kit (`demo_split.gif`, `demo/render_split_gif.py`, `docs/LAUNCH_KIT.md`):** 188 KB dark-mode side-by-side terminal animation plus platform-tailored launch copy and PyPI/MCP registry checklists.

## 0.1.0, 2026-12-07

First working scaffold.

### Working, tested

- Core library (`src/sage_witness/core.py`), Python standard library
  only, SQLite storage.
- Memory record with source, confidence, timestamps, status
  (active / contradicted / stale / superseded), contradiction links,
  and supersede links.
- Operations: remember, recall, verify, contradict, forget,
  mark_verified.
- MCP tool layer (`src/sage_witness/mcp_server.py`): all six
  `witness_*` tools (`witness_remember`, `witness_recall`,
  `witness_verify`, `witness_contradict`, `witness_mark_verified`,
  `witness_forget`) as thin adapters over `Witness`, unit tested
  without the MCP SDK installed.
- Confidence decay with a configurable half-life (default 30 days),
  stale flagging below an effective confidence of 0.5.
- Agent skill file at `skills/sage-witness/SKILL.md` and repo root.
- Runnable demo at `demo/demo.py` and local GGUF pairing example at
  `examples/local-gguf/`.
- Pytest suite in `tests/`.

### Scaffold, not yet built

- The MCP server entry point requires the optional `mcp` Python SDK
  (`pip install "sage-witness[mcp]"`, pinned to the 1.x line because
  the 2.x SDK renamed the FastMCP API). All six `witness_*` tools are
  registered in `build_server()` and covered by unit tests. An initial
  live MCP protocol session was run on 2026-12-07 (newline-delimited
  JSON-RPC over stdio) verifying the initialize handshake, `tools/list`,
  and the original four tools end to end (6/6 steps passed, including
  contradict + verify returning CONTRADICTED with receipts) before
  `witness_mark_verified` and `witness_forget` were added for full
  six-tool parity. One FastMCP quirk found: a single-element list from
  `witness_recall` renders in the text content as the bare dict, not a
  list; `structuredContent` carries the correct list. Cosmetic, not a
  data loss. A live session from a real MCP client (Claude Code, Cursor)
  has still not been run.
- No semantic or embedding search. In `src/sage_witness/core.py`,
  `Witness.recall()` performs case-insensitive term matching over claim
  text, ordered by effective (decayed) confidence. In the separate
  Memory Model v1.0 store (`src/sage_witness/core_layer/verdict_store.py`), `consult()` and
  `consult_context()` perform exact-key lookup first, then a calibrated
  token-set Jaccard fuzzy fallback.
- No automatic re-verification. `mark_verified` is called by the
  agent or the user; Witness does not fetch sources on its own.
- Contradiction detection is explicit. An agent or user calls
  `contradict()`; Witness does not infer conflicts between claims.
- Single store, single user. No sync, no sharing, no multi-agent
  merge.
