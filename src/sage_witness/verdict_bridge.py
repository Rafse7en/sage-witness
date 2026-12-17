"""Bridge connecting the scaffold package (sage_witness) to the tiered
Memory Model v1.0 core store and v2 canonicalization/modes layer.

Allows MCP clients and library callers to use both SQLite epistemic
claim tracking (Witness) and the 3-tier assuredness-gated verdict store
(V2VerdictStore over frozen v1.0 VerdictStore) from one package.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any, Dict, Optional


def _ensure_repo_layers_on_path() -> None:
    """Locate repo root containing core/ and v2/ when running from source."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "core" / "verdict_store.py").exists():
            root_str = str(parent)
            core_str = str(parent / "core")
            if root_str not in sys.path:
                sys.path.insert(0, root_str)
            if core_str not in sys.path:
                sys.path.insert(0, core_str)
            return


_ensure_repo_layers_on_path()

try:
    from core.verdict_store import VerdictStore, store_lock  # noqa: E402
except ImportError:
    from verdict_store import VerdictStore, store_lock  # noqa: E402
from v2.modes import V2VerdictStore  # noqa: E402


def open_verdict_store(directory: str | Path) -> V2VerdictStore:
    """Load an existing verdict store directory or initialize an empty one."""
    dir_str = str(directory)
    if os.path.exists(os.path.join(dir_str, "verdicts.json")):
        return V2VerdictStore.load(dir_str)
    return V2VerdictStore()


def default_verdict_dir_for_db(db_path: str | Path) -> str:
    """Derive a companion verdict-store directory beside a Witness SQLite file."""
    env_dir = os.environ.get("SAGE_WITNESS_VERDICT_DIR")
    if env_dir:
        return env_dir
    db_str = str(db_path)
    if db_str == ":memory:":
        return os.path.join(os.getcwd(), "sage-witness-verdicts")
    p = Path(db_str).resolve()
    return str(p.with_name(p.stem + "_verdicts"))


def log_verdict(
    store: V2VerdictStore,
    subject: str,
    predicate: str,
    obj: str,
    value: str,
    tier: int,
    text: str,
    scope: str = "global",
    scope_key: Optional[str] = None,
    authority: str = "model-inferred",
    literal: bool = True,
    consulted: bool = False,
    clean_scope: bool = True,
) -> Dict[str, Any]:
    """Log raw evidence to the log layer and write a tiered verdict."""
    source = store.log.add(text)
    turn = {"consulted": bool(consulted), "literal": bool(literal)}
    verdict, outcome = store.write_verdict(
        subject,
        predicate,
        obj,
        value,
        tier,
        source,
        turn,
        scope=scope,
        authority=authority,
        scope_key=scope_key,
        clean_scope=clean_scope,
    )
    return {
        "outcome": outcome,
        "verdict": verdict,
        "scope_warnings": list(store.last_scope_warnings),
    }


def consult_verdict(
    store: V2VerdictStore,
    assuredness: str,
    subject: str,
    predicate: str,
    obj: str,
    scope: str = "global",
    scope_key: Optional[str] = None,
    condition: Optional[str] = None,
    session: Optional[str] = None,
    project: Optional[str] = None,
    mode: str = "hybrid",
    query_text: str = "",
) -> Dict[str, Any]:
    """Consult the tiered verdict store through the assuredness gate."""
    return store.consult_v2(
        assuredness,
        subject,
        predicate,
        obj,
        scope=scope,
        scope_key=scope_key,
        condition=condition,
        session=session,
        project=project,
        mode=mode,
        query_text=query_text,
    )


def subject_profile(
    store: V2VerdictStore,
    assuredness: str,
    subject: str,
    predicate: Optional[str] = None,
    condition: Optional[str] = None,
    session: Optional[str] = None,
    project: Optional[str] = None,
) -> Dict[str, Any]:
    """Return non-shadowed effective verdicts for a subject in context."""
    verdicts = store.store.consult_subject(
        assuredness,
        subject,
        predicate=predicate,
        condition=condition,
        session=session,
        project=project,
    )
    rendered = "\n".join(VerdictStore.format_verdict(v) for v in verdicts)
    return {"verdicts": verdicts, "rendered": rendered}


def verdict_provenance(
    store: V2VerdictStore,
    verdict_id: str,
) -> Optional[Dict[str, Any]]:
    """Escalate a verdict to its full log-layer provenance history."""
    return store.store.provenance_history(verdict_id)


__all__ = [
    "V2VerdictStore",
    "VerdictStore",
    "store_lock",
    "open_verdict_store",
    "default_verdict_dir_for_db",
    "log_verdict",
    "consult_verdict",
    "subject_profile",
    "verdict_provenance",
]
