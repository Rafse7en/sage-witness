<img src="sage_witness_v2_cutout.png" alt="Sage Witness" width="480">

# Sage Witness

**Memory for AI agents that carries its own doubt.** Every memory is stamped with its source, its calibrated confidence, its decay clock, and what contradicts it — so an agent can ask *"is this still true?"* and get an answer with receipts.

**Zero embeddings. Zero vector DBs. Zero external runtime dependencies. Python standard library only (macOS, Linux, Windows).**

A CyberSage Technologies project.

![Sage Witness spotlight](sage-witness-spotlight.gif)

---

## The problem

Agent memory systems store facts and hand them back. Nothing about the hand-back tells the agent how old the fact is, where it came from, whether it was a sarcastic remark, or whether a newer source already disagreed with it. So agents do the natural thing: they recall a stale deploy target, an old version number, or a superseded decision, and state it with full confidence.

The memory was not lying when it was stored. It just never learned to doubt itself.

Sage Witness tracks the **epistemic status** of every memory, not just its text.

---

## 1-Command Reproducible Benchmark

Don't take screenshots on faith — audit the public dataset ([`benchmarks/dataset.py`](benchmarks/dataset.py)) and run the head-to-head comparison locally in under a second (no API keys, no downloads):

```bash
python benchmarks/compare.py
```

| Metric | Naive RAG (top-k logs) | Overwrite Memory (KV) | Sage Witness |
|---|---:|---:|---:|
| Stale facts flagged (45d decay) | 0/10 | 0/10 | **10/10** |
| Reversals with old receipts preserved | 0/10 | 0/10 | **10/10** |
| Sarcasm leaked above Tier 3 (lower is better) | 10/10 | 10/10 | **0/10** |
| Self-echo writes blocked | 0/10 | 0/10 | **10/10** |
| Unnecessary consults on confident turns (lower is better) | 20/20 | 20/20 | **0/20** |
| Injected tokens across 20 retrievals (lower is better) | 429 | 429 | **121 (71.8% fewer)** |

---

## Architecture: One Package, Three Clean Layers

All layers share the same epistemic discipline (source receipts, explicit contradictions, zero embeddings, Python standard library only) and are unified behind one MCP server:

| Layer | Where it lives | What it implements |
|---|---|---|
| **Epistemic Claims & MCP Server** (`v0.1.0`) | [`src/sage_witness/`](src/sage_witness/), [`demo/`](demo/), [`examples/local-gguf/`](examples/local-gguf/), [`skills/sage-witness/`](skills/sage-witness/), [`tests/`](tests/) | SQLite-backed claim records, exponential confidence decay (per-tier & per-category half-lives), source-tier confidence rubric, explicit 2-way contradiction links, unified 10-tool MCP server, agent skill, and local GGUF pairing example. |
| **Core Memory Model** (`v1.0`, frozen) | [`src/sage_witness/core_layer/`](src/sage_witness/core_layer/), [`SPEC.md`](SPEC.md), [`PROTOCOL.md`](PROTOCOL.md), [`src/sage_witness/core_layer/tests/`](src/sage_witness/core_layer/tests/) | Bare verdicts `(subject, predicate, object, value)` across 3 cost-of-error tiers, assuredness gate, append-only log layer, exact-key lookup with calibrated token-set Jaccard fuzzy fallback, cross-platform cross-process store locking (`fcntl.flock` / `msvcrt.locking`), and CLI. **This layer earned the scored pass chart below.** |
| **Memory Model v2 Track** (`v2.0-alpha`) | [`src/sage_witness/v2_layer/`](src/sage_witness/v2_layer/), [`docs/V2_DESIGN.md`](docs/V2_DESIGN.md), [`docs/SCOPE_BINDING.md`](docs/SCOPE_BINDING.md) | Layered on top of frozen v1.0 without altering v1 behavior: deterministic key canonicalization + symmetric key ladder, scope-binding lint ("framing is not binding"), assuredness-gated trigger layer, and 3 budget-capped modes (`judgement`, `capsule`, `hybrid`), verified against bars T1–T6 + frozen v1 regression. |

---

## 30-Second Demo

Stdlib only, no install:

```bash
git clone https://github.com/Rafse7en/sage-witness
cd sage-witness
python demo/demo.py
```

1. **Session 1:** an agent learns `"the deploy target is nexus-01"` from runbook v1 (`confidence=0.90`).
2. **45 days pass:** runbook v2 and a migration note move prod to `nexus-02`. Witness flags the old memory `CONTRADICTED` without overwriting it.
3. **Session 2:** a naive agent confidently deploys to a dead server. Witness returns `status: CONTRADICTED`, confidence decayed `0.90 -> 0.3182`, the contradicting claim with its source, and the current fact.

![Demo output](demo.png)

---

## Install & Use as an MCP Server

Core library (zero dependencies, Python 3.10+):

```bash
pip install .
```

With the MCP server:

```bash
pip install ".[mcp]"
sage-witness-mcp
```

Client config (Claude Code, Cursor, Windsurf, Cline, and other MCP clients):

```json
{
  "mcpServers": {
    "sage-witness": {
      "command": "sage-witness-mcp",
      "env": {
        "SAGE_WITNESS_DB": "/path/to/sage-witness.db",
        "SAGE_WITNESS_VERDICT_DIR": "/path/to/sage-witness-verdicts"
      }
    }
  }
}
```

**10 unified MCP tools exposed:**
- **Epistemic claims (SQLite):** `witness_remember`, `witness_recall`, `witness_verify`, `witness_contradict`, `witness_mark_verified`, `witness_forget`
- **Tiered verdicts (Memory Model v1/v2):** `witness_log_verdict`, `witness_consult`, `witness_profile`, `witness_verdict_provenance`

---

## Use with Local GGUF Models (llama.cpp / Ollama)

See [`examples/local-gguf/`](examples/local-gguf/) for a complete zero-dependency pairing example connecting Sage Witness to any local OpenAI-compatible chat endpoint (`llama.cpp` or Ollama) across cold-start sessions, with a built-in stub test (`python examples/local-gguf/tests/run_example_test.py`).

## Use as an Agent Skill

The skill file lives at [`skills/sage-witness/SKILL.md`](skills/sage-witness/SKILL.md) (mirrored at [`SKILL.md`](SKILL.md)). Copy `skills/sage-witness/` into your agent's skills directory to teach your agent to recall before asserting, verify before acting, stamp real sources, and flag contradictions instead of overwriting them.

## Use as a Python Library

```python
from sage_witness import Witness

w = Witness("memory.db")
m = w.remember(
    "The deploy target is nexus-01",
    source="deploy runbook v1",
    source_tier="primary_source",
    category="decision",
)
check = w.verify(m.id)
print(check["is_still_true"], check["effective_confidence"],
      check["receipts"]["source"])
```

---

## How It Works

Each SQLite claim record holds:

| Field | Meaning |
|---|---|
| `id` | Unique memory id |
| `claim` | The fact, as a plain statement |
| `source` | Who or what it came from: a file, URL, person, or tool output |
| `confidence` | 0 to 1, stamped directly or derived from `source_tier` via `CONFIDENCE_RUBRIC` |
| `created_at`, `last_verified_at` | Timestamps for storage and last verification |
| `status` | `active`, `contradicted`, `stale`, or `superseded` |
| `category`, `tier`, `source_tier` | Optional calibration metadata for per-tier/category decay half-lives |
| `contradictions` | IDs of memories that conflict with this one |
| `supersedes`, `superseded_by` | Links when one memory replaces another |

- **Recall:** In `src/sage_witness/core.py`, `recall()` performs case-insensitive term matching over stored claim text ordered by effective (decayed) confidence. In `src/sage_witness/core_layer/verdict_store.py` (and `src/sage_witness/v2_layer/`), consultation performs exact-key lookup, deterministic canonicalization + symmetric key ladder (v2), and a calibrated token-set Jaccard fuzzy fallback. Zero embeddings anywhere — every match is inspectable.
- **Confidence decay & calibration:** `effective = confidence * 0.5 ** (age_days / half_life_days)`. Default half-life is 30 days, overridable per store, per tier (`1: 0d`, `2: 30d`, `3: 7d`), or per category (`constraint: 0d`, `identity: 365d`, `decision: 60d`, `preference: 30d`, `status: 7d`, `ephemeral: 3d`). Dropping below `0.5` flags an active memory `stale`; `mark_verified()` resets the clock.
- **Contradictions:** `contradict()` stores the new claim, links both memories bidirectionally, and flags the old claim `contradicted` without deleting or overwriting it.

---

## Scored Pass Record & Verified Suites

The Memory Model v1 protocol ([`SPEC.md`](SPEC.md), [`PROTOCOL.md`](PROTOCOL.md), [`src/sage_witness/core_layer/`](src/sage_witness/core_layer/)) cleared every bar in its latest scored live-writer pass: retrieval `20/20`, flower `20/20`, contradiction handling `10/10`, joke `0` above tier 3, gate `0/20` unnecessary consults, and `158` tokens on the verdict path vs `284` tokens naive baseline (`44%` fewer).

![Latest scored pass benchmarks](benchmarks.png)

**Local test suites (all passing on Python 3.14 / Windows & POSIX):**
- `pytest tests/` — **23/23 passing** (epistemic claims, calibration, MCP tools, benchmark sanity)
- `python src/sage_witness/core_layer/tests/run_tests.py` — **20/20 passing** (including 20 concurrent CLI subprocess writes)
- `python src/sage_witness/core_layer/tests/test_fuzzy.py` — **14/14 checks passing**
- `python src/sage_witness/v2_layer/tests/run_v2_tests.py` — **7/7 bars passing** (T1–T6 + frozen v1 regression gate)
- `python examples/local-gguf/tests/run_example_test.py` — **both routes (`mcp`, `core`) PASS**
- `python benchmarks/compare.py` — **head-to-head benchmark PASS**

## Local-First & License

Storage is local SQLite / JSON files on your machine. Zero telemetry, zero accounts, zero network calls in the core, demo, or benchmark. MIT License — see [`LICENSE`](LICENSE).

Built by CyberSage Technologies.
