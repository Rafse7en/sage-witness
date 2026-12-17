# Changelog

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
- Confidence decay with a configurable half-life (default 30 days),
  stale flagging below an effective confidence of 0.5.
- MCP tool layer (`src/sage_witness/mcp_server.py`): the four
  witness_* tools as thin adapters over the core, unit tested without
  the MCP SDK installed.
- Agent skill file at `skills/sage-witness/SKILL.md` and repo root.
- Runnable demo at `demo/demo.py`.
- Pytest suite in `tests/`.

### Scaffold, not yet built

- The MCP server entry point requires the optional `mcp` Python SDK
  (`pip install "sage-witness[mcp]"`, pinned to the 1.x line because
  the 2.x SDK renamed the FastMCP API). The server was verified to
  build and register all four witness_* tools with mcp 1.30.0
  installed. A live MCP protocol session was run on 2026-12-07
  (newline-delimited JSON-RPC over stdio, as a real client speaks
  it): initialize handshake, tools/list, and all four tools called
  end to end, 6/6 steps passed, including contradict + verify
  returning CONTRADICTED with receipts. One FastMCP quirk found:
  a single-element list from `witness_recall` renders in the text
  content as the bare dict, not a list; `structuredContent` carries
  the correct list. Cosmetic, not a data loss. A live session from
  a real MCP client (Claude Code, Cursor) has still not been run.
- No semantic or embedding search. Recall is keyword matching over
  claim text.
- No automatic re-verification. `mark_verified` is called by the
  agent or the user; Witness does not fetch sources on its own.
- Contradiction detection is explicit. An agent or user calls
  `contradict()`; Witness does not infer conflicts between claims.
- Single store, single user. No sync, no sharing, no multi-agent
  merge.
