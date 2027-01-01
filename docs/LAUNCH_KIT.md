# Sage Witness — Launch Kit

Ready-to-use copy and distribution checklist grounded strictly in the repo's verified behavior and reproducible numbers.

---

## 1. Pre-Launch Checklist (10 minutes)

- [ ] Push local repo changes to `https://github.com/Rafse7en/sage-witness`.
- [ ] In GitHub **Repo Settings -> Social Preview**, upload `benchmarks.png`.
- [ ] Tag and publish a GitHub Release (`v0.1.0` / `core-v1.0`) using `docs/RELEASE_NOTES.md`.
- [ ] Publish to PyPI so `pip install sage-witness` and `uvx sage-witness-mcp` work zero-clone:
  ```bash
  pip install build twine
  python -m build
  twine check dist/*
  twine upload dist/*
  ```
- [ ] Submit the MCP server to:
  - Smithery (`smithery.ai`)
  - Glama (`glama.ai/mcp/servers`)
  - PulseMCP (`pulsemcp.com`)
  - `awesome-mcp-servers` PR on GitHub
- [ ] Optional high-impact bonus for `r/LocalLLaMA`: run `examples/local-gguf/local_gguf_example.py` once against a real 4B–8B GGUF model on Ollama or `llama.cpp` and attach the unedited terminal output + scorecard.

---

## 2. Hacker News (`Show HN`)

**Title (79 chars):**
> Show HN: Sage Witness – Stdlib-only agent memory with decay, receipts, 0 embeddings

**Opening comment (post immediately after submitting):**
> Hey HN — I built Sage Witness because every AI agent memory layer I tried kept making the same mistake: recalling a 45-day-old fact or a reversed decision with 100% confidence and zero receipts.
>
> Most agent memory stacks reach for a vector DB, embeddings, and an LLM judge. Embeddings are great for finding similar documents, but terrible for knowing whether a fact went stale, was reversed yesterday, came from a sarcastic remark, or is just the agent echoing its own stored mistake back to itself.
>
> Sage Witness takes the opposite approach:
> - **Zero embeddings, zero vector DBs, Python stdlib only** (POSIX + Windows).
> - **Receipts & decay:** every memory carries its source, calibrated confidence, exponential half-life decay (configurable per tier/category), and explicit two-way contradiction links — old facts are flagged `CONTRADICTED`, never silently overwritten.
> - **Tiered bare verdicts + assuredness gate (`src/sage_witness/core_layer/` & `src/sage_witness/v2_layer/`):** instead of injecting raw transcripts on every turn, verdicts live in 3 cost-of-error tiers behind an assuredness gate (the store stays closed when the model already knows), with deterministic key canonicalization + a calibrated token-set Jaccard fallback.
> - **10 MCP tools in one server (`sage-witness-mcp`):** works with Claude Code, Cursor, Windsurf, or any MCP client, plus a stdlib local-GGUF pairing example (`examples/local-gguf/`).
>
> Everything is reproducible in one command with no API keys:
> `python benchmarks/compare.py`
>
> On the bundled dataset (stale 45-day facts, 10 explicit reversals, 10 sarcasm traps, 10 anti-echo turns, 20 confident-state gate queries, 20 retrievals), it catches 10/10 stale facts, preserves 10/10 contradiction receipts, leaks 0/10 jokes above Tier 3, blocks 10/10 echo writes, makes 0/20 unnecessary consults, and uses 71.8% fewer injected tokens than naive top-k log RAG (121 vs 429 tokens).
>
> Repo includes the full spec (`SPEC.md`), writer protocol (`PROTOCOL.md`), and the v2 canonicalization/hybrid-capsule verification suite (`python src/sage_witness/v2_layer/tests/run_v2_tests.py`). Happy to hear where this breaks down or where you'd push it next.

---

## 3. X / Twitter Thread (4 Posts)

**Post 1 (Attach `demo_split.gif` — NO external link in post 1):**
> Agent memory systems don't lie on purpose. They just never learned to doubt themselves.
>
> An agent learns a deploy target in Session 1. 45 days later, infra migrates. In Session 2, standard memory confidently deploys to a dead server.
>
> We built Sage Witness: memory that carries its own doubt.
>
> 0 embeddings. 0 vector DBs. Pure Python stdlib.

**Post 2 (Reply to Post 1 — attach `benchmarks.png`):**
> Vector search is the wrong abstraction for agent truth.
>
> Cosine similarity can't tell you if a fact:
> 1. Decayed 45 days ago without re-verification
> 2. Was explicitly reversed by a newer runbook
> 3. Came from a sarcastic joke ("oh sure, I LOVE Mondays")
> 4. Is an echo of the agent's own previous output
>
> Sage Witness tracks source receipts, exponential decay, explicit 2-way contradictions, and an assuredness gate.

**Post 3 (Reply to Post 2):**
> Don't trust screenshots — run the head-to-head benchmark locally in 1 second with zero API keys:
>
> `python benchmarks/compare.py`
>
> Naive RAG vs Overwrite KV vs Sage Witness on the same public dataset:
> - Stale 45d facts flagged: 0/10 vs 0/10 vs **10/10**
> - Reversals with old receipts kept: 0/10 vs 0/10 vs **10/10**
> - Sarcasm leaked above Tier 3: 10/10 vs 10/10 vs **0/10**
> - Unnecessary consults on confident turns: 20/20 vs 20/20 vs **0/20**
> - Injected tokens: 429 vs 429 vs **121 (71.8% fewer)**

**Post 4 (Reply to Post 3 — GitHub link + drop-in MCP):**
> MIT licensed, works on macOS, Linux, and Windows, ships with 10 MCP tools for Claude Code / Cursor + a local GGUF pairing example (Ollama / llama.cpp).
>
> Try the 30-second demo:
> `git clone https://github.com/Rafse7en/sage-witness && cd sage-witness && python demo/demo.py`
>
> Repo: https://github.com/Rafse7en/sage-witness

---

## 4. Reddit (`r/LocalLLaMA`)

**Title:**
> I built an epistemic memory layer for local GGUF models with zero embeddings, zero vector DBs, and Python stdlib only — catches stale facts, reversals, and sarcasm with 71.8% fewer tokens

**Body:**
> Most "agent memory" projects for local LLMs require spinning up a vector database, running an embedding model, and burning extra context tokens on raw transcript chunks — and small local models still hallucinate stale facts because retrieved chunks carry no age, no source authority, and no contradiction state.
>
> **Sage Witness** (MIT, Python stdlib only) takes a different route:
> - **Auditable receipts + exponential decay** (`src/sage_witness/`): SQLite-backed claims with source stamping, per-tier/category half-lives, and explicit two-way contradiction links (old claims are flagged `CONTRADICTED`, never silently overwritten).
> - **3-tier bare verdicts + assuredness gate** (`src/sage_witness/core_layer/` + `src/sage_witness/v2_layer/`): stores bare `(+/-)` verdicts sorted by cost of error behind an assuredness gate, with deterministic key canonicalization + token-set Jaccard fuzzy fallback and optional budget-capped hybrid capsules.
> - **Local GGUF example included** (`examples/local-gguf/`): works directly with any OpenAI-compatible local endpoint (`llama.cpp` server or Ollama) over either the MCP tool layer or direct Python API, with a cold-start Session 2 scorecard.
>
> **Reproduce everything locally in 5 seconds (zero downloads, zero keys):**
> ```bash
> git clone https://github.com/Rafse7en/sage-witness
> cd sage-witness
> python demo/demo.py
> python benchmarks/compare.py
> python examples/local-gguf/tests/run_example_test.py
> ```
>
> Repo: https://github.com/Rafse7en/sage-witness

---

## 5. MCP Directory Listing Copy (Smithery / Glama / PulseMCP)

**Name:** `sage-witness`
**Tagline:** Local-first epistemic memory MCP server — source receipts, confidence decay, explicit contradictions, and 3-tier assuredness-gated verdicts with zero embeddings.
**Tools (10):**
- Epistemic claim memory (SQLite): `witness_remember`, `witness_recall`, `witness_verify`, `witness_contradict`, `witness_mark_verified`, `witness_forget`
- Tiered verdict store (Memory Model v1/v2): `witness_log_verdict`, `witness_consult`, `witness_profile`, `witness_verdict_provenance`
