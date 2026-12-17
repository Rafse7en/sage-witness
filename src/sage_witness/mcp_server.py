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
from .verdict_bridge import (
    V2VerdictStore,
    consult_verdict,
    default_verdict_dir_for_db,
    log_verdict,
    open_verdict_store,
    store_lock,
    subject_profile,
    verdict_provenance,
)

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
                     confidence: float | None = None,
                     category: str | None = None,
                     tier: int | None = None,
                     source_tier: str | None = None) -> dict:
    return store.remember(
        claim, source, confidence,
        category=category, tier=tier, source_tier=source_tier,
    ).to_dict()


def witness_recall(store: Witness, query: str = "") -> list[dict]:
    return [
        {**m.to_dict(),
         "effective_confidence": round(store.effective_confidence(m), 4)}
        for m in store.recall(query)
    ]


def witness_verify(store: Witness, memory_id: str) -> dict:
    return store.verify(memory_id)


def witness_contradict(store: Witness, new_claim: str, source: str,
                       contradicts_id: str,
                       confidence: float | None = None,
                       category: str | None = None,
                       tier: int | None = None,
                       source_tier: str | None = None) -> dict:
    return store.contradict(
        new_claim, source, confidence, contradicts_id,
        category=category, tier=tier, source_tier=source_tier,
    ).to_dict()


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


# -- Unified tiered-verdict tool layer (v1.0 core + v2 canonical/hybrid) --

def witness_log_verdict(
    verdict_store: V2VerdictStore,
    subject: str,
    predicate: str,
    obj: str,
    value: str,
    tier: int,
    text: str,
    scope: str = "global",
    scope_key: str | None = None,
    authority: str = "model-inferred",
    literal: bool = True,
    consulted: bool = False,
) -> dict:
    return log_verdict(
        verdict_store, subject, predicate, obj, value, tier, text,
        scope=scope, scope_key=scope_key, authority=authority,
        literal=literal, consulted=consulted,
    )


def witness_consult(
    verdict_store: V2VerdictStore,
    assuredness: str,
    subject: str,
    predicate: str,
    obj: str,
    scope: str = "global",
    scope_key: str | None = None,
    condition: str | None = None,
    session: str | None = None,
    project: str | None = None,
    mode: str = "hybrid",
    query_text: str = "",
) -> dict:
    return consult_verdict(
        verdict_store, assuredness, subject, predicate, obj,
        scope=scope, scope_key=scope_key, condition=condition,
        session=session, project=project, mode=mode, query_text=query_text,
    )


def witness_profile(
    verdict_store: V2VerdictStore,
    assuredness: str,
    subject: str,
    predicate: str | None = None,
    condition: str | None = None,
    session: str | None = None,
    project: str | None = None,
) -> dict:
    return subject_profile(
        verdict_store, assuredness, subject,
        predicate=predicate, condition=condition,
        session=session, project=project,
    )


def witness_verdict_provenance(
    verdict_store: V2VerdictStore,
    verdict_id: str,
) -> dict | None:
    return verdict_provenance(verdict_store, verdict_id)


VERDICT_TOOLS = {
    "witness_log_verdict": witness_log_verdict,
    "witness_consult": witness_consult,
    "witness_profile": witness_profile,
    "witness_verdict_provenance": witness_verdict_provenance,
}


def build_server(store: Witness | None = None,
                 verdict_dir: str | None = None):
    """Build a FastMCP server bound to both Witness and the tiered verdict store."""
    if not _HAS_MCP:
        raise RuntimeError(
            "The mcp Python SDK is not installed. Install it with:"
            ' pip install "sage-witness[mcp]"'
        )
    db_path = os.environ.get("SAGE_WITNESS_DB", "sage-witness.db")
    store = store or Witness(db_path)
    vdir = verdict_dir or default_verdict_dir_for_db(store.db_path)
    server = FastMCP("sage-witness")

    @server.tool(name="witness_remember")
    def _remember(claim: str, source: str, confidence: float | None = None,
                  category: str | None = None, tier: int | None = None,
                  source_tier: str | None = None) -> dict:
        """Store a memory with its source, confidence (0 to 1, or derived from
        source_tier), and optional category/tier for calibrated decay."""
        return witness_remember(
            store, claim, source, confidence,
            category=category, tier=tier, source_tier=source_tier,
        )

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
                    confidence: float | None = None,
                    category: str | None = None, tier: int | None = None,
                    source_tier: str | None = None) -> dict:
        """Record a claim that conflicts with an existing memory. Flags
        the old memory instead of overwriting it."""
        return witness_contradict(
            store, new_claim, source, contradicts_id, confidence,
            category=category, tier=tier, source_tier=source_tier,
        )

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

    @server.tool(name="witness_log_verdict")
    def _log_verdict(
        subject: str,
        predicate: str,
        obj: str,
        value: str,
        tier: int,
        text: str,
        scope: str = "global",
        scope_key: str | None = None,
        authority: str = "model-inferred",
        literal: bool = True,
        consulted: bool = False,
    ) -> dict:
        """Write a tiered bare verdict (+/-) with log-layer evidence."""
        with store_lock(vdir):
            vstore = open_verdict_store(vdir)
            result = witness_log_verdict(
                vstore, subject, predicate, obj, value, tier, text,
                scope=scope, scope_key=scope_key, authority=authority,
                literal=literal, consulted=consulted,
            )
            vstore.save(vdir)
            return result

    @server.tool(name="witness_consult")
    def _consult(
        assuredness: str,
        subject: str,
        predicate: str,
        obj: str,
        scope: str = "global",
        scope_key: str | None = None,
        condition: str | None = None,
        session: str | None = None,
        project: str | None = None,
        mode: str = "hybrid",
        query_text: str = "",
    ) -> dict:
        """Consult the tiered verdict store through the assuredness gate."""
        with store_lock(vdir):
            vstore = open_verdict_store(vdir)
            result = witness_consult(
                vstore, assuredness, subject, predicate, obj,
                scope=scope, scope_key=scope_key, condition=condition,
                session=session, project=project, mode=mode,
                query_text=query_text,
            )
            vstore.save(vdir)
            return result

    @server.tool(name="witness_profile")
    def _profile(
        assuredness: str,
        subject: str,
        predicate: str | None = None,
        condition: str | None = None,
        session: str | None = None,
        project: str | None = None,
    ) -> dict:
        """Return effective non-shadowed verdicts for a subject in context."""
        with store_lock(vdir):
            vstore = open_verdict_store(vdir)
            result = witness_profile(
                vstore, assuredness, subject,
                predicate=predicate, condition=condition,
                session=session, project=project,
            )
            vstore.save(vdir)
            return result

    @server.tool(name="witness_verdict_provenance")
    def _verdict_provenance(verdict_id: str) -> dict | None:
        """Escalate a verdict id to its full log-layer provenance history."""
        with store_lock(vdir):
            vstore = open_verdict_store(vdir)
            return witness_verdict_provenance(vstore, verdict_id)

    return server


def run() -> None:
    build_server().run()


if __name__ == "__main__":
    run()
