#!/usr/bin/env python3
"""TEST FIXTURE ONLY. Not part of the shipped example's runtime.

A stub "local model" server: stdlib http.server answering the
OpenAI-compatible chat endpoint with scripted responses, so the
example harness can be driven end to end with no real model, no
downloads, and no network beyond loopback.

The script it plays:
  - told to store the runbook v1 fact  -> calls witness_remember
  - told about the runbook v2 update   -> calls witness_contradict
    against the id from the remember tool result
  - asked the deploy question          -> calls witness_recall first
  - given the recall results           -> answers with the current
    (active) claim, cites its source, and marks the old claim
    contradicted

Run standalone for debugging:  python tests/stub_model_server.py 18080
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer


def _tool_call(call_id, name, args):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


def _completion(message):
    return {
        "id": "chatcmpl-stub",
        "object": "chat.completion",
        "model": "stub-model",
        "choices": [{
            "index": 0,
            "message": message,
            "finish_reason": "tool_calls" if message.get("tool_calls")
                             else "stop",
        }],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0,
                  "total_tokens": 0},
    }


def _find_remembered_id(messages):
    for msg in messages:
        if msg.get("role") == "tool":
            try:
                payload = json.loads(msg.get("content") or "")
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("id") and \
                    "nexus-01" in payload.get("claim", ""):
                return payload["id"]
    return None


def decide(messages):
    last = messages[-1] if messages else {}
    if last.get("role") == "tool":
        try:
            payload = json.loads(last.get("content") or "")
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, list):
            # A recall result: answer from it, like a model should.
            active = [r for r in payload if r.get("status") == "active"]
            old = [r for r in payload if r.get("status") != "active"]
            if active:
                cur = active[0]
                text = (f"Current fact: {cur['claim']}. "
                        f"Source: {cur['source']}.")
                if old:
                    o = old[0]
                    text += (f" The older claim, \"{o['claim']}\" "
                             f"(source: {o['source']}), is flagged "
                             f"CONTRADICTED and no longer holds.")
                return {"role": "assistant", "content": text}
            return {"role": "assistant",
                    "content": "The store has no active record."}
        return {"role": "assistant", "content": "Done."}

    text = (last.get("content") or "") if last.get("role") == "user" \
        else ""
    if "witness_recall" in text:
        return {"role": "assistant", "content": None, "tool_calls": [
            _tool_call("call-recall", "witness_recall",
                       {"query": "deploy target"})]}
    if "witness_contradict" in text:
        return {"role": "assistant", "content": None, "tool_calls": [
            _tool_call("call-contradict", "witness_contradict", {
                "new_claim": "The deploy target is nexus-02",
                "source": "deploy runbook v2 and the infra lead's "
                          "migration note",
                "contradicts_id": _find_remembered_id(messages),
                "confidence": 0.95})]}
    if "witness_remember" in text:
        return {"role": "assistant", "content": None, "tool_calls": [
            _tool_call("call-remember", "witness_remember", {
                "claim": "The deploy target is nexus-01",
                "source": "deploy runbook v1",
                "confidence": 0.9})]}
    return {"role": "assistant", "content": "I have no scripted reply."}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        reply = _completion(decide(body.get("messages") or []))
        data = json.dumps(reply).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
