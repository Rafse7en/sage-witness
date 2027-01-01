"""Three operating modes (judgement, capsule, hybrid) and V2VerdictStore.

Wraps the frozen v1.0 core VerdictStore without modifying v1 behavior,
adding:
  - Separate CanonicalIndex + key ladder (Part 4.1)
  - Scope-binding lint diagnostics (Part 4.4)
  - TriggerRegistry with gated read-time & write-time firing (Part 4.3)
  - Unified mode selection logic & hard-budgeted Context Capsules (Part 4.3)
"""

from __future__ import annotations

from datetime import date
import os
import re
from typing import Any, Dict, List, Optional, Tuple


from ..core_layer.verdict_store import (
    ASSURED_STATES,
    SCOPES,
    VerdictStore,
    _normalize_scope_key,
    _validate_assuredness,
    _validate_triple,
)

from .canonicalize import CanonicalIndex
from .scope_binding import clean_scope_key, lint_scope_binding
from .triggers import Trigger, TriggerHit, TriggerRegistry

MODES = ("judgement", "capsule", "hybrid")
DEFAULT_CAPSULE_BUDGET = 48

_TOKEN_RE = re.compile(r"\w+|[^\w\s]")


def count_tokens(text: str) -> int:
    return len(_TOKEN_RE.findall(text)) if text else 0


def select_mode(
    requested_mode: str,
    assuredness: str,
    trigger_hits: List[TriggerHit],
    verdict: Optional[Dict[str, Any]],
    capsule_budget: int,
) -> Tuple[str, str]:
    """Single mode-selection decision point (Part 4.3).

    Returns (selected_mode, reason).
    """
    if requested_mode not in MODES:
        raise ValueError("mode must be one of {}".format(MODES))
    _validate_assuredness(assuredness)
    if assuredness != "neither":
        return "closed", "assuredness gate closed"
    if requested_mode == "judgement":
        return "judgement", "bare judgement mode requested"
    if trigger_hits and capsule_budget > 0:
        if requested_mode == "capsule":
            return "capsule", "trigger fired within capsule budget"
        return "hybrid", "verdict plus triggered capsule within budget"
    return "judgement", "no trigger fired; bare verdict suffices"


class V2VerdictStore:
    """Memory Model v2 store layered over a frozen v1.0 VerdictStore."""

    def __init__(
        self,
        store: Optional[VerdictStore] = None,
        *,
        tier_caps: Optional[Dict[int, Optional[int]]] = None,
        case_sensitive: bool = False,
        default_mode: str = "hybrid",
        capsule_token_budget: int = DEFAULT_CAPSULE_BUDGET,
    ) -> None:
        if default_mode not in MODES:
            raise ValueError("default_mode must be one of {}".format(MODES))
        if capsule_token_budget < 0:
            raise ValueError("capsule_token_budget must be non-negative")
        self.store = (
            store if store is not None
            else VerdictStore(tier_caps=tier_caps,
                              case_sensitive=case_sensitive)
        )
        self.canonical = CanonicalIndex()
        self.canonical.rebuild(self.store.verdicts)
        self.triggers = TriggerRegistry()
        self.default_mode = default_mode
        self.capsule_token_budget = capsule_token_budget
        self.last_scope_warnings: List[Dict[str, str]] = []
        self.lookup_collisions: List[Dict[str, Any]] = []

    @property
    def log(self):
        return self.store.log

    @property
    def query_count(self) -> int:
        return self.store.query_count

    def write_verdict(
        self,
        subject: str,
        predicate: str,
        obj: str,
        value: str,
        tier: int,
        source: str,
        turn: Dict[str, Any],
        scope: str = "global",
        authority: str = "model-inferred",
        scope_key: Optional[str] = None,
        *,
        clean_scope: bool = False,
        today: Optional[date] = None,
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Write through the frozen v1 store, lint scope, update canonical index,
        and evaluate write-time triggers."""
        effective_skey = (
            clean_scope_key(scope, scope_key) if clean_scope else scope_key
        )
        entry = self.store.log.get(source)
        stmt_text = entry["text"] if entry is not None else ""
        self.last_scope_warnings = lint_scope_binding(
            stmt_text, scope, effective_skey, obj
        )
        verdict, outcome = self.store.write_verdict(
            subject, predicate, obj, value, tier, source, turn,
            scope=scope, authority=authority, scope_key=effective_skey,
        )
        self.canonical.rebuild(self.store.verdicts)
        self.triggers.evaluate_write(verdict=verdict, outcome=outcome,
                                     today=today)
        return verdict, outcome

    def _build_probes(
        self,
        scope: str,
        scope_key: Optional[str],
        condition: Optional[str],
        session: Optional[str],
        project: Optional[str],
    ) -> List[Tuple[str, Optional[str]]]:
        if any(x is not None for x in (condition, session, project)):
            probes: List[Tuple[str, Optional[str]]] = []
            if condition is not None:
                probes.append(("conditional",
                               _normalize_scope_key("conditional", condition)))
            probes.append(("conditional", None))
            if session is not None:
                probes.append(("session",
                               _normalize_scope_key("session", session)))
            probes.append(("session", None))
            if project is not None:
                probes.append(("project",
                               _normalize_scope_key("project", project)))
            probes.append(("project", None))
            probes.append(("global", None))
            return probes
        return [(scope, _normalize_scope_key(scope, scope_key))]

    def _resolve_verdict(
        self,
        subject: str,
        predicate: str,
        obj: str,
        probes: List[Tuple[str, Optional[str]]],
        *,
        allow_fuzzy: bool = True,
    ) -> Tuple[Optional[Dict[str, Any]], str, float, Optional[str]]:
        """Resolve exact -> canonical -> canonical_ladder -> fuzzy across probes."""
        # 1. Exact surface match (v1 O(1) index).
        for sc, sk in probes:
            key = self.store._make_key(subject, predicate, obj, sc, sk)
            found = self.store._lookup_key(key)
            if found is not None:
                return found, "exact", 1.0, None

        # 2. Deterministic canonical + key ladder (separate v2 index).
        for sc, sk in probes:
            found, kind, trimmed = self.canonical.lookup(
                subject, predicate, obj, sc, sk, self.store.verdicts
            )
            if kind == "collision":
                self.lookup_collisions.append({
                    "subject": subject,
                    "predicate": predicate,
                    "object": obj,
                    "scope": sc,
                    "scope_key": sk,
                })
                return None, "collision", 0.0, None
            if found is not None:
                score = 1.0 if kind == "canonical" else 0.95
                return found, kind, score, trimmed

        # 3. Calibrated v1 fuzzy fallback (read-only proposal).
        if allow_fuzzy:
            for sc, sk in probes:
                key = self.store._make_key(subject, predicate, obj, sc, sk)
                fuzzy = self.store._fuzzy_lookup(key)
                if fuzzy is not None:
                    return fuzzy[0], "fuzzy", fuzzy[1], None

        return None, "miss", 0.0, None

    def _build_capsule(
        self,
        *,
        subject: str,
        primary_verdict: Optional[Dict[str, Any]],
        probes: List[Tuple[str, Optional[str]]],
        budget: int,
    ) -> Dict[str, Any]:
        """Assemble a hard-budgeted Context Capsule using shared verdict vocabulary."""
        items: List[str] = []
        used_tokens = 0
        truncated = False
        seen_ids = set()
        if primary_verdict is not None:
            seen_ids.add(primary_verdict["id"])

        def try_add(line: str) -> bool:
            nonlocal used_tokens, truncated
            toks = count_tokens(line)
            if used_tokens + toks > budget:
                truncated = True
                return False
            items.append(line)
            used_tokens += toks
            return True

        # 1. Contested-partner context for the primary verdict (highest value).
        if primary_verdict is not None and primary_verdict.get("contested_with"):
            partner = self.store.get(primary_verdict["contested_with"])
            if partner is not None:
                seen_ids.add(partner["id"])
                try_add("replaces: {}".format(
                    VerdictStore.format_verdict(partner)))

        # 2. Tier 1 hard constraints and active context-matched co-verdicts.
        allowed_scopes = set(probes)
        norm_subj = self.store._norm(subject)
        candidates: List[Dict[str, Any]] = []
        for v in self.store.verdicts.values():
            if v["id"] in seen_ids or v["status"] != "active":
                continue
            if self.store._norm(v["subject"]) != norm_subj:
                continue
            sc = v.get("scope", "global")
            sk = v.get("scope_key")
            norm_sk = None if sk is None else self.store._norm(sk)
            matched_scope = any(
                psc == sc and (None if psk is None else self.store._norm(psk)) == norm_sk
                for psc, psk in allowed_scopes
            )
            if v["tier"] == 1 or (matched_scope and sc != "global"):
                candidates.append(v)

        candidates.sort(key=lambda v: (v["tier"], -v["priority"], -v["seq"]))
        for v in candidates:
            line = VerdictStore.format_verdict(v)
            if not try_add(line):
                break
            seen_ids.add(v["id"])

        # 3. Short log-layer rationale note for primary verdict if budget allows.
        if primary_verdict is not None and used_tokens < budget:
            log_entry = self.store.providence(primary_verdict["id"])
            if log_entry is not None:
                words = log_entry["text"].split()
                snippet = " ".join(words[:10])
                if len(words) > 10:
                    snippet += "..."
                try_add("why: {}".format(snippet))

        return {
            "items": items,
            "tokens": used_tokens,
            "budget": budget,
            "truncated": truncated,
        }

    def consult_v2(
        self,
        assuredness: str,
        subject: str,
        predicate: str,
        obj: str,
        *,
        scope: str = "global",
        scope_key: Optional[str] = None,
        condition: Optional[str] = None,
        session: Optional[str] = None,
        project: Optional[str] = None,
        mode: Optional[str] = None,
        query_text: str = "",
        capsule_budget: Optional[int] = None,
        allow_fuzzy: bool = True,
        today: Optional[date] = None,
    ) -> Dict[str, Any]:
        """Consult using canonicalization, gated triggers, and mode selection."""
        _validate_assuredness(assuredness)
        _validate_triple(subject, predicate, obj)
        if scope not in SCOPES:
            raise ValueError("scope must be one of {}".format(SCOPES))
        requested = self.default_mode if mode is None else mode
        if requested not in MODES:
            raise ValueError("mode must be one of {}".format(MODES))
        probes = self._build_probes(scope, scope_key, condition, session, project)

        if assuredness != "neither":
            sel_mode, reason = select_mode(requested, assuredness, [], None, 0)
            return {
                "mode": sel_mode,
                "requested_mode": requested,
                "reason": reason,
                "verdict": None,
                "match": "gated",
                "match_score": 0.0,
                "ladder_trimmed": None,
                "capsule": None,
                "triggers": [],
                "stale_triggers": [],
                "rendered": "",
                "total_tokens": 0,
            }

        self.store.query_count += 1
        found, match_kind, match_score, ladder_trimmed = self._resolve_verdict(
            subject, predicate, obj, probes, allow_fuzzy=allow_fuzzy
        )

        verdict_copy = None
        if found is not None:
            verdict_copy = dict(found)
            verdict_copy["match"] = match_kind
            verdict_copy["match_score"] = match_score
            if ladder_trimmed is not None:
                verdict_copy["ladder_trimmed"] = ladder_trimmed

        active_scope = found.get("scope", scope) if found else probes[0][0]
        active_skey = found.get("scope_key", scope_key) if found else probes[0][1]
        has_contested = bool(found and found.get("contested_with"))

        trigger_hits, stale_ids = self.triggers.evaluate_read(
            assuredness=assuredness,
            subject=subject,
            predicate=predicate,
            obj=obj,
            query_text=query_text,
            scope=active_scope,
            scope_key=active_skey,
            verdict=found,
            has_contested=has_contested,
            today=today,
        )

        base_budget = (
            self.capsule_token_budget if capsule_budget is None else capsule_budget
        )
        eff_budget = base_budget
        if trigger_hits:
            eff_budget = min(base_budget, trigger_hits[0].max_capsule_tokens)

        selected_mode, reason = select_mode(
            requested, assuredness, trigger_hits, found, eff_budget
        )

        verdict_line = (
            VerdictStore.format_verdict(verdict_copy)
            if verdict_copy is not None else ""
        )
        capsule = None
        parts: List[str] = []

        if selected_mode == "judgement":
            if verdict_line:
                parts.append(verdict_line)
        elif selected_mode == "capsule":
            capsule = self._build_capsule(
                subject=subject,
                primary_verdict=found,
                probes=probes,
                budget=eff_budget,
            )
            if verdict_line and count_tokens(verdict_line) + capsule["tokens"] <= eff_budget:
                parts.append(verdict_line)
            parts.extend(capsule["items"])
        elif selected_mode == "hybrid":
            if verdict_line:
                parts.append(verdict_line)
            rem_budget = max(0, eff_budget - count_tokens(verdict_line))
            capsule = self._build_capsule(
                subject=subject,
                primary_verdict=found,
                probes=probes,
                budget=rem_budget,
            )
            parts.extend(capsule["items"])

        rendered = "\n".join(parts)
        return {
            "mode": selected_mode,
            "requested_mode": requested,
            "reason": reason,
            "verdict": verdict_copy,
            "match": match_kind,
            "match_score": match_score,
            "ladder_trimmed": ladder_trimmed,
            "capsule": capsule,
            "triggers": [
                {
                    "trigger_id": h.trigger_id,
                    "name": h.name,
                    "priority": h.priority,
                    "specificity": h.specificity,
                    "reason": h.reason,
                }
                for h in trigger_hits
            ],
            "stale_triggers": stale_ids,
            "rendered": rendered,
            "total_tokens": count_tokens(rendered),
        }

    def save(self, directory: str) -> None:
        self.store.save(directory)

    @classmethod
    def load(cls, directory: str, **kwargs: Any) -> "V2VerdictStore":
        base = VerdictStore.load(directory)
        return cls(store=base, **kwargs)
