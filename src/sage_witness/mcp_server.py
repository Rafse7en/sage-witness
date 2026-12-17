"""MCP server wrapper for Sage Witness.

This module is a thin adapter: every tool delegates straight to the
core Witness class. The core library imports and tests with no MCP SDK
installed. This module also imports without the SDK; only run() needs it.

Install the SDK with:  pip install "sage-witness[mcp]"
Run the server with:   sage-witness-mcp  (or: python -m sage_witness.mcp_server)
The database path comes from the SAGE_WITNESS_DB environment variable,
defaulting to ./sage-witness.db in the working directory.
"""

from __future__ import annotations

import os

from .core import Witness

try:  # The SDK is optional for the core, required only to serve.
    from mcp.server.fastmcp import FastMCP
    _HAS_MCP = True
except ImportError:  # pragma: no cover, exercised when SDK is absent
    FastMCP = None
    _HAS_MCP = False


# -- Thin tool layer -----------------------------------------------------
# Each function takes a Witness store as its first argument so the tool
# logic is testable without the MCP SDK or a running server.

def witness_remember(store: Witness, claim: str, source: str,
                     confidence: float = 0.8) -> dict:
    return store.remember(claim, source, confidence).to_dict()


def witness_recall(store: Witness, query: str = "") -> list[dict]:
    return [
        {**m.to_dict(),
         "effective_confidence": round(store.effective_confidence(m), 4)}
        for m in store.recall(query)
    ]


def witness_verify(store: Witness, memory_id: str) -> dict:
    return store.verify(memory_id)


def witness_contradict(store: Witness, new_claim: str, source: str,
                       contradicts_id: str, confidence: float = 0.8) -> dict:
    return store.contradict(new_claim, source, confidence,
                            contradicts_id).to_dict()


def witness_mark_verified(store: Witness, memory_id: str) -> dict:
    return store.mark_verified(memory_id).to_dict()


def witness_forget(store: Witness, memory_id: str) -> bool:
    return store.forget(memory_id)


TOOLS = {
    "witness_remember": witness_remember,
    "witness_recall": witness_recall,
    "witness_verify": witness_verify,
    "witness_contradict": witness_contradict,
    "witness_mark_verified": witness_mark_verified,
    "witness_forget": witness_forget,
}


def build_server(store: Witness | None = None):
    """Build a FastMCP server bound to a Witness store."""
    if not _HAS_MCP:
        raise RuntimeError(
            "The mcp Python SDK is not installed. Install it with:"
            ' pip install "sage-witness[mcp]"'
        )
    store = store or Witness(os.environ.get("SAGE_WITNESS_DB",
                                            "sage-witness.db"))
    server = FastMCP("sage-witness")

    @server.tool(name="witness_remember")
    def _remember(claim: str, source: str, confidence: float = 0.8) -> dict:
        """Store a memory with its source and confidence (0 to 1)."""
        return witness_remember(store, claim, source, confidence)

    @server.tool(name="witness_recall")
    def _recall(query: str = "") -> list[dict]:
        """Recall memories matching a query, with decayed confidence."""
        return witness_recall(store, query)

    @server.tool(name="witness_verify")
    def _verify(memory_id: str) -> dict:
        """Ask "is this still true?" Returns status, decayed confidence,
        contradictions, and receipts for a memory."""
        return witness_verify(store, memory_id)

    @server.tool(name="witness_contradict")
    def _contradict(new_claim: str, source: str, contradicts_id: str,
                    confidence: float = 0.8) -> dict:
        """Record a claim that conflicts with an existing memory. Flags
        the old memory instead of overwriting it."""
        return witness_contradict(store, new_claim, source,
                                  contradicts_id, confidence)

    @server.tool(name="witness_mark_verified")
    def _mark_verified(memory_id: str) -> dict:
        """Re-verify a memory against its source: resets its decay
        clock and restores a stale memory to active."""
        return witness_mark_verified(store, memory_id)

    @server.tool(name="witness_forget")
    def _forget(memory_id: str) -> bool:
        """Delete a memory and its contradiction links. Returns True
        if a memory was removed."""
        return witness_forget(store, memory_id)

    return server


def run() -> None:
    build_server().run()


if __name__ == "__main__":
    run()
