<img src="sage_witness_v2_cutout.png" alt="Sage Witness" width="480">

# Sage Witness

Memory for AI agents that carries its own doubt: every memory is stamped with its source, its confidence, and what contradicts it, so an agent can ask "is this still true?" and get an answer with receipts.

A CyberSage Technologies project.

## The problem

Agent memory systems store facts and hand them back. Nothing about the hand-back tells the agent how old the fact is, where it came from, or whether a newer source already disagreed with it. So agents do the natural thing: they recall a stale deploy target, an old version number, a superseded decision, and state it with full confidence. The memory was not lying when it was stored. It just never learned to doubt itself.

Sage Witness tracks the epistemic status of each memory, not just its content.

## The demo

Thirty seconds, stdlib only, no install:

```bash
git clone https://github.com/Rafse7en/sage-witness
cd sage-witness
python demo/demo.py
```

What it plays out:

1. Session 1: an agent learns "the deploy target is nexus-01" from runbook v1, confidence 0.9.
2. Forty five days pass. Runbook v2 and a migration note say the target is nexus-02. Witness flags the old memory as contradicted. It does not overwrite it.
3. Session 2: a naive agent recalls the old fact and confidently deploys to a dead server. The same recall through Witness returns status CONTRADICTED, confidence decayed from 0.9 to 0.3182, the contradicting claim with its source, and the current fact.

Payoff line from the demo: "Memory that carries its own doubt does not confidently lie to you."

![Demo output](demo.png)

## Install

Core library (zero dependencies, Python 3.10+):

```bash
pip install .
```

With the MCP server:

```bash
pip install ".[mcp]"
```

Or use it straight from a clone by adding `src/` to your `PYTHONPATH`.

## Use it as an MCP server

```bash
sage-witness-mcp
```

Client config (Claude Code, Cursor, and other MCP clients):

```json
{
  "mcpServers": {
    "sage-witness": {
      "command": "sage-witness-mcp",
      "env": { "SAGE_WITNESS_DB": "/path/to/sage-witness.db" }
    }
  }
}
```

Tools exposed: `witness_remember`, `witness_recall`, `witness_verify`, `witness_contradict`, `witness_mark_verified`, `witness_forget`.

## Use it as an agent skill

The skill file lives at `skills/sage-witness/SKILL.md` (also copied to the repo root as `SKILL.md`). Copy the `skills/sage-witness/` folder into your agent's skills directory. The skill tells the agent to recall before asserting, verify before acting, stamp new facts with real sources, and flag contradictions instead of overwriting them.

## Use it as a library

```python
from sage_witness import Witness

w = Witness("memory.db")
m = w.remember("The deploy target is nexus-01",
               source="deploy runbook v1", confidence=0.9)
check = w.verify(m.id)
print(check["is_still_true"], check["effective_confidence"],
      check["receipts"]["source"])
```

## How it works

Each memory record holds:

| Field | Meaning |
|---|---|
| `id` | Unique memory id |
| `claim` | The fact, as a plain statement |
| `source` | Who or what it came from: a file, URL, person, or tool output |
| `confidence` | 0 to 1, as judged when the memory was stored |
| `created_at`, `last_verified_at` | Timestamps for storage and last check |
| `status` | `active`, `contradicted`, `stale`, or `superseded` |
| `contradictions` | Ids of memories that conflict with this one |
| `supersedes`, `superseded_by` | Links when one memory replaces another |

Operations: `remember`, `recall`, `verify`, `contradict`, `forget`, plus `mark_verified` to re-check a memory against its source.

**Recall.** Recall is exact-key lookup first, then a fuzzy string-similarity fallback over the stored claims. There are no embeddings and no model inside the store, deliberately: every match is string matching a person can audit, not a vector score nobody can inspect.

**Confidence decay.** Effective confidence decays exponentially with age since last verification:

```
effective = confidence * 0.5 ** (age_days / half_life_days)
```

The default half-life is 30 days and is configurable per store. If an active memory's effective confidence drops below 0.5, `verify()` marks it `stale`. Decay never deletes a memory and never changes its stored confidence. Re-verifying resets the clock.

Confidence itself is the writer's judgment, stamped at write time next to its source. It is not treated as ground truth. The corrective is `verify()` and `mark_verified`: re-check the memory against its source and reset the clock. Effective confidence is computed on read from the stored value, and the stored value is never mutated.

**Contradictions.** Sage Witness does not detect contradictions by itself. The calling agent flags a conflict by calling `contradict()` (or `witness_contradict` over MCP). The store's guarantee is the bookkeeping: `contradict()` stores the new claim, links the two memories in both directions, and flags the old one as `contradicted`. Both claims and both sources stay in the store. Verifying either memory surfaces the other, with receipts.

## Local-first

Storage is a single SQLite file on your machine. The core is Python standard library only. There is no telemetry, no account, and no network call anywhere in the core or the demo. The MCP server talks to your local client over stdio.

## Status

Version 0.1.0, working and tested. The core library, the MCP server, the
skill, and the demo run today, stdlib only.

**Tests: 12/12 passing.**

The Memory Model v1 protocol behind Sage Witness cleared every bar in its
latest scored pass: retrieval 20/20, contradiction handling 10/10, and a
verdict path at 158 tokens against a 284-token naive baseline.

![Latest scored pass benchmarks](benchmarks.png)

## License

MIT. See `LICENSE`.

Built by CyberSage Technologies.
