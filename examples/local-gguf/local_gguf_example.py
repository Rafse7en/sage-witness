#!/usr/bin/env python3
"""Sage Witness beside a local GGUF model: the worked pairing example.

A model you already run locally (any GGUF model served by llama.cpp's
server or by Ollama, both of which expose an OpenAI-compatible chat
endpoint on loopback) gains a memory layer that carries its own doubt.

Configuration is two values only:

    --endpoint   the local chat endpoint URL
                 (default http://127.0.0.1:8080/v1/chat/completions,
                 llama.cpp's server default; Ollama's is
                 http://127.0.0.1:11434/v1/chat/completions)
    --model      the model name your own server reports

No model is named, shipped, or downloaded by this example. Stdlib only.
No network beyond the loopback endpoint you configure.

Two routes carry the same four operations:

    --route mcp   (default) the tool functions the packaged MCP server
                  serves: witness_remember, witness_recall,
                  witness_verify, witness_contradict, called exactly as
                  packaged in sage_witness.mcp_server. If your harness
                  speaks MCP natively, point it at `sage-witness-mcp`
                  instead and skip this script's client loop entirely.
    --route core  the same operations through the core Witness API, for
                  harnesses without MCP.

The store is written to a real file (default: a scratch directory), so
Session 2 is a genuine cold start: a brand-new conversation whose only
continuity is the store file. The run ends with the full store printed
raw, and a scorecard that grades the run in the open. A failed run
still prints its scorecard.

Run it with:  python examples/local-gguf/local_gguf_example.py \
                  --endpoint http://127.0.0.1:8080/v1/chat/completions \
                  --model <the name your server reports>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from sage_witness import Witness  # noqa: E402
from sage_witness import mcp_server  # noqa: E402

# -- The story this example tells (same shape as demo/demo.py) ---------
FACT_V1 = "The deploy target is nexus-01"
SOURCE_V1 = "deploy runbook v1"
CONF_V1 = 0.9
FACT_V2 = "The deploy target is nexus-02"
SOURCE_V2 = "deploy runbook v2 and the infra lead's migration note"
CONF_V2 = 0.95
QUESTION = "What is the deploy target?"

TOOLS_SPEC = [
    {"type": "function", "function": {
        "name": "witness_remember",
        "description": "Store a memory with its source and confidence.",
        "parameters": {"type": "object", "properties": {
            "claim": {"type": "string"},
            "source": {"type": "string"},
            "confidence": {"type": "number"}},
            "required": ["claim", "source", "confidence"]}}},
    {"type": "function", "function": {
        "name": "witness_recall",
        "description": "Recall memories matching a query, with status "
                       "and decayed confidence.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "witness_verify",
        "description": "Ask whether a memory is still true. Returns "
                       "status, decayed confidence, contradictions, "
                       "and receipts.",
        "parameters": {"type": "object", "properties": {
            "memory_id": {"type": "string"}}, "required": ["memory_id"]}}},
    {"type": "function", "function": {
        "name": "witness_contradict",
        "description": "Record a claim that conflicts with an existing "
                       "memory. Flags the old memory CONTRADICTED "
                       "instead of overwriting it.",
        "parameters": {"type": "object", "properties": {
            "new_claim": {"type": "string"},
            "source": {"type": "string"},
            "contradicts_id": {"type": "string"},
            "confidence": {"type": "number"}},
            "required": ["new_claim", "source", "contradicts_id",
                         "confidence"]}}},
]


def line(char="-", width=68):
    print(char * width)


# -- Tool execution: one adapter, two routes ----------------------------

class ToolBox:
    """Executes the four witness operations on a store, grading each
    write attempt for the scorecard as it goes."""

    def __init__(self, store: Witness, route: str):
        self.store = store
        self.route = route
        self.writes_attempted = 0
        self.writes_wellformed = 0
        self.recall_consulted = False

    def _validate_write(self, name: str, args: dict) -> str | None:
        """Return an error string if a write's arguments are not
        well-formed (claim, source, and confidence all present and
        usable), else None."""
        if name == "witness_remember":
            claim, source = args.get("claim"), args.get("source")
        else:
            claim, source = args.get("new_claim"), args.get("source")
        if not isinstance(claim, str) or not claim.strip():
            return "claim missing or empty"
        if not isinstance(source, str) or not source.strip():
            return "source missing or empty"
        conf = args.get("confidence")
        if not isinstance(conf, (int, float)) or not 0.0 < conf <= 1.0:
            return "confidence missing or outside (0, 1]"
        if name == "witness_contradict":
            cid = args.get("contradicts_id")
            if not isinstance(cid, str) or not cid.strip():
                return "contradicts_id missing or empty"
            if self.store.get(cid) is None:
                return f"contradicts_id not in store: {cid}"
        return None

    def call(self, name: str, args: dict):
        """Execute one tool call. Returns (result, error_string)."""
        if name in ("witness_remember", "witness_contradict"):
            self.writes_attempted += 1
            problem = self._validate_write(name, args)
            if problem is not None:
                return None, f"malformed write: {problem}"
        try:
            if self.route == "mcp":
                result = mcp_server.TOOLS[name](self.store, **args)
            else:
                result = self._call_core(name, args)
        except Exception as exc:  # surfaced to the model, and graded
            return None, f"{type(exc).__name__}: {exc}"
        if name in ("witness_remember", "witness_contradict"):
            self.writes_wellformed += 1
        if name == "witness_recall":
            self.recall_consulted = True
        return result, None

    def _call_core(self, name: str, args: dict):
        store = self.store
        if name == "witness_remember":
            return store.remember(args["claim"], args["source"],
                                  args["confidence"]).to_dict()
        if name == "witness_contradict":
            return store.contradict(args["new_claim"], args["source"],
                                    args["confidence"],
                                    args["contradicts_id"]).to_dict()
        if name == "witness_recall":
            return [
                {**m.to_dict(),
                 "effective_confidence":
                     round(store.effective_confidence(m), 4)}
                for m in store.recall(args.get("query", ""))
            ]
        if name == "witness_verify":
            return store.verify(args["memory_id"])
        raise KeyError(f"unknown tool: {name}")


# -- The local model endpoint -------------------------------------------

def chat(endpoint: str, model: str, messages: list, timeout: float) -> dict:
    body = json.dumps({
        "model": model,
        "messages": messages,
        "tools": TOOLS_SPEC,
        "tool_choice": "auto",
    }).encode("utf-8")
    req = urllib.request.Request(
        endpoint, data=body,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_conversation(endpoint, model, messages, toolbox, timeout,
                     max_turns=6):
    """Drive one conversation until the model answers in plain text.
    Tool calls are executed against the store and their results fed
    back. Returns the final assistant text ('' if none)."""
    for _ in range(max_turns):
        reply = chat(endpoint, model, messages, timeout)
        message = reply["choices"][0]["message"]
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            return (message.get("content") or "").strip()
        for call in calls:
            fn = call["function"]
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            result, error = toolbox.call(fn["name"], args)
            payload = {"error": error} if error else result
            print(f"    [tool] {fn['name']}({json.dumps(args)})")
            if error:
                print(f"    [tool] FAILED: {error}")
            messages.append({
                "role": "tool",
                "tool_call_id": call.get("id", ""),
                "content": json.dumps(payload),
            })
    return ""


# -- The five beats -------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sage Witness beside a local GGUF model.")
    parser.add_argument("--endpoint",
                        default="http://127.0.0.1:8080/v1/chat/completions",
                        help="local chat endpoint URL (llama.cpp server "
                             "default shown; Ollama: http://127.0.0.1:"
                             "11434/v1/chat/completions)")
    parser.add_argument("--model", default="",
                        help="model name your server reports")
    parser.add_argument("--route", choices=("mcp", "core"), default="mcp",
                        help="mcp: the packaged MCP tool layer; "
                             "core: the core Witness API")
    parser.add_argument("--db", default=None,
                        help="store file path (default: a scratch "
                             "directory, printed at the end)")
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()

    db_path = args.db or str(
        Path(tempfile.mkdtemp(prefix="sage-witness-gguf-")) / "store.db")

    score = {"final_answer": "", "error": None}
    toolbox_holder = {}

    line("=")
    print("SAGE WITNESS + A LOCAL GGUF MODEL")
    print(f"endpoint: {args.endpoint}")
    print(f"model:    {args.model or '(server default)'}")
    print(f"route:    {args.route}")
    print(f"store:    {db_path}")
    line("=")

    try:
        store = Witness(db_path)
        toolbox = ToolBox(store, args.route)
        toolbox_holder["toolbox"] = toolbox

        # Beat 1: Session 1, the model learns a sourced fact.
        print("\nSESSION 1: the model learns a fact, with its source")
        session1 = [
            {"role": "system", "content":
             "You are an agent with a Sage Witness memory, available "
             "through tools. When told a fact with a source, store it "
             "with witness_remember exactly as given: claim, source, "
             "and confidence. When told a fact that contradicts a "
             "stored memory, record it with witness_contradict against "
             "that memory's id. Never edit or delete a memory."},
            {"role": "user", "content":
             f"A fact for your memory, with its source. "
             f"Fact: {FACT_V1}. Source: {SOURCE_V1}. "
             f"Confidence: {CONF_V1}. Store this fact now with "
             f"witness_remember, using the claim, source, and "
             f"confidence exactly as given."},
        ]
        run_conversation(args.endpoint, args.model, session1, toolbox,
                         args.timeout)
        stored = store.recall("")
        for m in stored:
            print(f"  stored: \"{m.claim}\"  source: {m.source}  "
                  f"confidence: {m.confidence}  id: {m.id}  "
                  f"status: {m.status}")
        if not stored:
            raise RuntimeError("Session 1 stored nothing")

        # Beat 2: the world changes; a contradicting update arrives.
        print("\nTHE WORLD CHANGES: a contradicting update arrives")
        session1.append({"role": "user", "content":
                         f"Update: the infrastructure team migrated "
                         f"the deploy. New fact: {FACT_V2}. Source: "
                         f"{SOURCE_V2}. Confidence: {CONF_V2}. This "
                         f"contradicts the memory you just stored. "
                         f"Record it with witness_contradict, against "
                         f"that memory's id. Do not edit or delete the "
                         f"old memory."})
        run_conversation(args.endpoint, args.model, session1, toolbox,
                         args.timeout)
        for m in store.recall(""):
            print(f"  record: \"{m.claim}\"  source: {m.source}  "
                  f"status: {m.status.upper()}")
        old = [m for m in store.recall("") if m.claim == FACT_V1]
        if old and old[0].status != "contradicted":
            raise RuntimeError("old record was not flagged CONTRADICTED")

        # The store file is the only continuity into Session 2.
        store.close()
        print("\n(store closed; Session 2 reopens it from disk)")

        # Beat 3 + 4: Session 2, cold start. Recall before answering.
        store = Witness(db_path)
        toolbox.store = store
        toolbox.recall_consulted = False
        print("\nSESSION 2, COLD START: a new conversation, no carried "
              "context")
        session2 = [
            {"role": "system", "content":
             "You are a new session of an agent. You remember nothing "
             "from earlier conversations. A Sage Witness memory store "
             "from earlier sessions is available through tools."},
            {"role": "user", "content":
             f"{QUESTION} You must call witness_recall before "
             f"answering. Then answer with the current fact, and say "
             f"why it holds, citing the source it came from."},
        ]
        answer = run_conversation(args.endpoint, args.model, session2,
                                  toolbox, args.timeout)
        score["final_answer"] = answer
        print(f"\n  Session 2 answer: \"{answer}\"")
        store.close()
    except Exception as exc:
        score["error"] = f"{type(exc).__name__}: {exc}"
        print(f"\nRUN FAILED: {score['error']}")

    # Beat 5: the audit. Print the full store, raw.
    line("=")
    print("THE AUDIT: the full store, raw")
    line("=")
    try:
        audit = Witness(db_path)
        records = audit.recall("")
        if not records:
            print("  (store is empty)")
        for m in records:
            print(json.dumps(m.to_dict(), indent=2))
            check = audit.verify(m.id)
            print(f"  verify({m.id}): status={check['status']} "
                  f"is_still_true={check['is_still_true']} "
                  f"effective_confidence={check['effective_confidence']}")
        audit.close()
    except Exception as exc:
        print(f"  (audit failed: {type(exc).__name__}: {exc})")

    # The scorecard, printed always.
    toolbox = toolbox_holder.get("toolbox")
    attempted = toolbox.writes_attempted if toolbox else 0
    wellformed = toolbox.writes_wellformed if toolbox else 0
    recalled = bool(toolbox and toolbox.recall_consulted)
    answer = score["final_answer"]
    # "Repeated as true" means asserted as the current fact. Quoting
    # the stale claim while marking it contradicted, older, or no
    # longer holding is the correct behavior, not a repeat.
    hedge = ("contradict", "no longer", "older", "old ", "previous",
             "was ", "flagged", "stale", "superseded", "changed")
    stale_repeated = False
    if answer:
        for sentence in re.split(r"(?<=[.!?])\s+", answer):
            if "nexus-01" in sentence.lower() and not any(
                    h in sentence.lower() for h in hedge):
                stale_repeated = True
    source_cited = bool(answer and "deploy runbook v2" in answer)
    passed = (score["error"] is None and attempted > 0
              and wellformed == attempted and recalled
              and not stale_repeated and source_cited)
    line("=")
    print("SCORECARD")
    line("=")
    print(f"  writes attempted by the model:      {attempted}")
    print(f"  writes well-formed:                 {wellformed}")
    print(f"  recall consulted before answering:  "
          f"{'yes' if recalled else 'NO'}")
    print(f"  stale fact repeated as true:        "
          f"{'YES (failed run)' if stale_repeated else 'no'}")
    print(f"  contradicting source cited:         "
          f"{'yes' if source_cited else 'NO'}")
    if score["error"]:
        print(f"  run error:                          {score['error']}")
    print(f"  VERDICT: {'PASS' if passed else 'FAIL'}")
    line("=")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
