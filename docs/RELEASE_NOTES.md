# Release Notes Draft: Sage Witness (Scaffold `v0.1.0` / Core `v1.0` / v2 Track `v2.0-alpha`)

Prepared for tagging a citable GitHub Release.

## Highlights

- **Local-first epistemic memory (zero dependencies, Python 3.10+, POSIX & Windows):**
  - **Scaffold & MCP layer (`src/sage_witness/`):** SQLite store with source receipts, exponential confidence decay (now supporting per-tier and per-category half-lives plus a source-tier confidence rubric), explicit contradiction linking, 6 `witness_*` MCP tools, agent skill (`skills/sage-witness/SKILL.md`), 30-second demo (`demo/demo.py`), and local GGUF pairing example (`examples/local-gguf/`).
  - **Memory Model v1.0 core (`src/sage_witness/core_layer/`, `SPEC.md`, `PROTOCOL.md`):** bare verdicts across three cost-of-error tiers, assuredness gate, append-only log layer, exact-key lookup with calibrated token-set Jaccard fuzzy fallback, cross-platform cross-process store locking (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows), and CLI (`src/sage_witness/core_layer/cli.py`).
  - **Memory Model v2.0-alpha track (`src/sage_witness/v2_layer/`, `docs/V2_DESIGN.md`, `docs/SCOPE_BINDING.md`):** layered cleanly on top of frozen v1.0 with deterministic key canonicalization + symmetric key ladder, scope-binding lint ("framing is not binding"), assuredness-gated trigger layer, and three operating modes (`judgement`, `capsule`, `hybrid`) verified against T1–T6 plus the frozen v1 regression gate.

## Scored Record (Memory Model v1 Protocol)

- **Retrieval:** 20 / 20 (bar 18)
- **Flower test:** 20 / 20 (bar 18)
- **Contradiction handling:** 10 / 10 (bar 9)
- **Joke containment:** 0 above tier 3 (bar <= 2)
- **Gate discipline:** 0 / 20 unnecessary consults (bar <= 2)
- **Token cost per answer:** 158 tokens verdict path vs 284 tokens naive baseline (44% fewer)

## Verified Local Test Suites

- `pytest tests/` — **21/21 passing**
- `python src/sage_witness/core_layer/tests/run_tests.py` — **20/20 passing** (including 20 concurrent CLI subprocess writes on Windows)
- `python src/sage_witness/core_layer/tests/test_fuzzy.py` — **14/14 checks passing**
- `python examples/local-gguf/tests/run_example_test.py` — **both routes (`mcp`, `core`) PASS**
- `python src/sage_witness/v2_layer/tests/run_v2_tests.py` — **7/7 bars passing (T1–T6 + frozen v1 regression gate)**
