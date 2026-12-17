# Sage Witness beside a local GGUF model

A worked example: a local GGUF model you already run gains a memory
layer that carries its own doubt, and every record it writes stays
readable by a human afterward.

Sage Witness is not a GGUF and should not become one. GGUF is a
container for model weights; Sage Witness has no weights. It is the
auditable memory layer that sits beside the model. Swap the model
whenever you like; the verdicts stay put, in a SQLite file you can
open and read.

## What you need

- Any GGUF model you already have, served locally by llama.cpp's
  server or by Ollama. Both expose an OpenAI-compatible chat endpoint
  on loopback and support tool calling.
- Python 3.10+. The harness is stdlib only. Nothing is downloaded,
  no model is named or recommended, and nothing leaves loopback.

Configuration is two values only:

| Value | What it is |
|---|---|
| `--endpoint` | Your local chat endpoint URL. llama.cpp server default: `http://127.0.0.1:8080/v1/chat/completions`. Ollama: `http://127.0.0.1:11434/v1/chat/completions` |
| `--model` | The model name your own server reports |

## Run it

```bash
python examples/local-gguf/local_gguf_example.py \
    --endpoint http://127.0.0.1:8080/v1/chat/completions \
    --model <the name your server reports>
```

The store is written to a real file in a scratch directory (override
with `--db`), because the second session has to prove persistence
across a cold start, not within one process.

## The two routes

The same four operations, two ways to reach them:

- `--route mcp` (default): the tool functions the packaged MCP server
  serves (`witness_remember`, `witness_recall`, `witness_verify`,
  `witness_contradict`), called exactly as packaged. If your harness
  speaks MCP natively, you can skip this script's client loop and
  point the harness at `sage-witness-mcp` directly; see "Use it as an
  MCP server" in the top-level README.
- `--route core`: the same operations through the core `Witness` API,
  for harnesses without MCP.

Neither route changes the core or the MCP server. The example is a
client of the shipped package, not a fork of it.

## What happens, beat by beat

1. **Session 1.** The harness gives the model a fact with a named
   source ("The deploy target is nexus-01", deploy runbook v1) and
   instructs it to store the fact with its source. The model calls
   `witness_remember`. The harness prints the stored record.
2. **The world changes.** A contradicting update arrives (runbook v2:
   nexus-02) through `witness_contradict`. The old record is flagged
   CONTRADICTED. Both records stay in the store.
3. **Session 2, cold start.** A brand-new conversation, no carried
   context. The store is closed and reopened from disk; the file is
   the only continuity. The harness asks the question the stale fact
   would answer wrongly, and the model must call `witness_recall`
   before answering.
4. **The answer.** The model gets the current record, its decayed
   confidence, and the contradicting claim with its source, and
   answers with the current fact, saying why the old one no longer
   holds.
5. **The audit.** The harness prints the full store, raw: every
   record's claim, source, confidence, status, and links, plus a
   `verify()` line for each. You do not have to trust the model's
   narration of any of it.

## The scorecard

Every run grades itself, in the open, and a failed run still prints
its scorecard:

- Writes attempted by the model, and how many were well-formed
  (claim, source, and confidence all present and usable).
- Whether recall was consulted before the Session 2 answer.
- Whether the stale fact was repeated as true anywhere in the
  Session 2 answer (yes is a failed run, printed as one).
- Whether the final answer cited the contradicting source.

The example's credibility is the scorecard, not the script around it.

## The honest limitation

Writer quality is the largest measured variable in this system. In
the lab record behind Sage Witness, frozen writers formed exact keys
at 6/20 and 7/20; the pass 3 writer formed them at 17/20, with fuzzy
retrieval underneath as the safety net. A small local model should be
expected to write more like the frozen writers than like pass 3's
writer. Expect variance.

That is why the example scaffolds the write: the instruction names
the source and asks for it verbatim, and the scorecard shows which
kind of run you just watched. The hardening track for write quality
is the v2 canonicalization design: one deterministic normalization
function applied identically on the write and read paths, so
phrase-edge differences in how a writer forms a key stop mattering.

This example claims the store and the protocol work beside a local
model. It does not claim every local model writes well.

## Testing without a model

`tests/` holds a stub model server (stdlib `http.server`, scripted
responses, clearly a fixture) and a runner that drives the harness
against it end to end on both routes:

```bash
python examples/local-gguf/tests/run_example_test.py
```

The shipped example does not depend on the stub. It exists so the
five beats and the scorecard are verifiable with no model and no
downloads.
