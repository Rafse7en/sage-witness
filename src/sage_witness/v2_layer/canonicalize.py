"""Deterministic key canonicalization and key-ladder indexing (v2, Part 4.1).

Design invariants:
- One deterministic function applied identically at write and at lookup.
  Rules requiring writer-only information are excluded by construction.
- Joins predicate and object into a single token stream (eliminates
  predicate/object segmentation misses), casefolds, maps punctuation to
  spaces, drops a frozen article set {a, an, the}, and folds inflections
  using closed rules with a frozen exception set.
- Key ladder: if the canonical stream has length >= 2 and ends with a
  token in LADDER_NOUNS ({session, track, take}), also indexes under the
  trimmed key (at most 2 index entries per verdict). Ladder hits are
  explicitly annotated and counted.
- Surface keys remain untouched on verdict records as provenance.
- Canonical keys live in a separate index (never consuming tier cap slots).
- Collisions are detected and reported, never silently overwritten.
- No semantic or synonym folding (that remains the fuzzy layer's job).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

# Frozen closed article list (Part 4.1).
ARTICLES = frozenset({"a", "an", "the"})

# Frozen closed trailing context-noun ladder list (Part 4.1 draft).
LADDER_NOUNS = frozenset({"session", "track", "take"})

# Frozen plural/inflection exception list: singular, uncountable, and
# proper/technical tokens ending in 's' or 'ies' that must not be stripped.
PLURAL_EXCEPTIONS = frozenset({
    "access", "address", "alias", "always", "analysis", "atlas", "aws",
    "axis", "basis", "bias", "bonus", "boss", "bus", "business", "campus",
    "canvas", "chess", "class", "crisis", "cross", "css", "darkness",
    "diagnosis", "dns", "express", "fitness", "focus", "gas", "glass",
    "his", "https", "ios", "its", "js", "kubernetes", "lens", "less",
    "linux", "loss", "macos", "mass", "minus", "news", "nexus", "ops",
    "pass", "plus", "postgres", "press", "process", "progress", "redis",
    "series", "species", "status", "stress", "success", "thesis", "this",
    "tls", "ts", "virus", "witness", "yes",
})

_NON_ALNUM = re.compile(r"[^0-9a-z]+")

CanonicalKey = Tuple[str, Tuple[str, ...], str, Optional[str]]


def fold_inflection(token: str) -> str:
    """Fold regular plural and 3rd-person singular inflections by closed rules."""
    if not token or token in PLURAL_EXCEPTIONS or len(token) <= 3:
        return token
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith(("ches", "shes", "xes", "zes")):
        return token[:-2]
    if (len(token) > 3 and token.endswith("s")
            and not token.endswith(("ss", "us", "is"))):
        return token[:-1]
    return token


def canonical_tokens(predicate: str, obj: str) -> Tuple[str, ...]:
    """Deterministically canonicalize predicate + object into one token tuple."""
    joined = "{} {}".format(predicate, obj).casefold()
    raw = _NON_ALNUM.split(joined)
    tokens: List[str] = []
    for tok in raw:
        if not tok or tok in ARTICLES:
            continue
        folded = fold_inflection(tok)
        if folded:
            tokens.append(folded)
    return tuple(tokens)


def canonical_keys(subject: str, predicate: str, obj: str,
                   scope: str = "global",
                   scope_key: Optional[str] = None
                   ) -> Tuple[CanonicalKey, Optional[CanonicalKey], Optional[str]]:
    """Return (primary_key, ladder_key_or_None, trimmed_noun_or_None).

    At most 2 keys are ever produced per verdict.
    """
    norm_subj = " ".join(subject.split()).casefold()
    norm_skey = (
        None if scope_key is None else " ".join(scope_key.split()).casefold()
    )
    toks = canonical_tokens(predicate, obj)
    primary: CanonicalKey = (norm_subj, toks, scope, norm_skey)
    if len(toks) >= 2 and toks[-1] in LADDER_NOUNS:
        ladder: CanonicalKey = (norm_subj, toks[:-1], scope, norm_skey)
        return primary, ladder, toks[-1]
    return primary, None, None


class CanonicalIndex:
    """Separate canonical & key-ladder index over active verdicts.

    Never consumes tier cap slots and never overwrites surface records.
    Collisions are explicitly recorded and refused rather than resolved
    silently.
    """

    def __init__(self) -> None:
        self._primary: Dict[CanonicalKey, List[str]] = {}
        self._ladder: Dict[CanonicalKey, List[Tuple[str, str]]] = {}
        self._verdict_keys: Dict[str, Tuple[CanonicalKey, Optional[CanonicalKey]]] = {}
        self.ladder_hits: int = 0
        self.canonical_hits: int = 0
        self.collision_events: List[Dict[str, Any]] = []

    def clear(self) -> None:
        self._primary.clear()
        self._ladder.clear()
        self._verdict_keys.clear()

    def add(self, verdict: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Index an active verdict. Returns any newly created collisions."""
        if verdict.get("status") != "active":
            return []
        vid = verdict["id"]
        if vid in self._verdict_keys:
            self.remove(vid)
        primary, ladder, trimmed = canonical_keys(
            verdict["subject"],
            verdict["predicate"],
            verdict["object"],
            scope=verdict.get("scope", "global"),
            scope_key=verdict.get("scope_key"),
        )
        new_collisions: List[Dict[str, Any]] = []

        pbucket = self._primary.setdefault(primary, [])
        if vid not in pbucket:
            pbucket.append(vid)
        if len(pbucket) > 1:
            event = {
                "kind": "primary",
                "canonical_key": primary,
                "verdict_ids": list(pbucket),
            }
            self.collision_events.append(event)
            new_collisions.append(event)

        if ladder is not None and trimmed is not None:
            lbucket = self._ladder.setdefault(ladder, [])
            if all(existing_id != vid for existing_id, _ in lbucket):
                lbucket.append((vid, trimmed))
            if len(lbucket) > 1:
                event = {
                    "kind": "ladder",
                    "canonical_key": ladder,
                    "verdict_ids": [eid for eid, _ in lbucket],
                }
                self.collision_events.append(event)
                new_collisions.append(event)

        self._verdict_keys[vid] = (primary, ladder)
        return new_collisions

    def remove(self, verdict_id: str) -> None:
        entry = self._verdict_keys.pop(verdict_id, None)
        if entry is None:
            return
        primary, ladder = entry
        pbucket = self._primary.get(primary)
        if pbucket is not None:
            pbucket[:] = [vid for vid in pbucket if vid != verdict_id]
            if not pbucket:
                self._primary.pop(primary, None)
        if ladder is not None:
            lbucket = self._ladder.get(ladder)
            if lbucket is not None:
                lbucket[:] = [
                    (vid, noun) for vid, noun in lbucket if vid != verdict_id
                ]
                if not lbucket:
                    self._ladder.pop(ladder, None)

    def rebuild(self, verdicts: Dict[str, Dict[str, Any]]) -> None:
        self.clear()
        self.collision_events.clear()
        for v in verdicts.values():
            if v.get("status") == "active":
                self.add(v)

    def active_collisions(self) -> List[Dict[str, Any]]:
        """Return all current primary or ladder buckets with >1 active verdict."""
        out: List[Dict[str, Any]] = []
        for k, ids in self._primary.items():
            if len(ids) > 1:
                out.append({"kind": "primary", "canonical_key": k,
                            "verdict_ids": list(ids)})
        for k, pairs in self._ladder.items():
            if len(pairs) > 1:
                out.append({"kind": "ladder", "canonical_key": k,
                            "verdict_ids": [eid for eid, _ in pairs]})
        return out

    def entry_count_for(self, verdict_id: str) -> int:
        entry = self._verdict_keys.get(verdict_id)
        if entry is None:
            return 0
        return 2 if entry[1] is not None else 1

    def lookup(self, subject: str, predicate: str, obj: str,
               scope: str, scope_key: Optional[str],
               verdicts: Dict[str, Dict[str, Any]]
               ) -> Tuple[Optional[Dict[str, Any]], str, Optional[str]]:
        """Resolve via primary canonical key, then symmetric key ladder.

        Returns (verdict_or_None, match_kind, ladder_trimmed_noun_or_None):
          - match_kind in {"canonical", "canonical_ladder", "collision", "miss"}
        """
        primary, query_ladder, query_trimmed = canonical_keys(
            subject, predicate, obj, scope=scope, scope_key=scope_key
        )
        # 1. Exact canonical stream match.
        p_ids = [
            vid for vid in self._primary.get(primary, ())
            if vid in verdicts and verdicts[vid].get("status") == "active"
        ]
        if len(p_ids) == 1:
            self.canonical_hits += 1
            return verdicts[p_ids[0]], "canonical", None
        if len(p_ids) > 1:
            return None, "collision", None

        # 2a. Stored verdict had a trailing ladder noun; query omitted it.
        l_pairs = [
            (vid, noun) for vid, noun in self._ladder.get(primary, ())
            if vid in verdicts and verdicts[vid].get("status") == "active"
        ]
        if len(l_pairs) == 1:
            self.ladder_hits += 1
            return verdicts[l_pairs[0][0]], "canonical_ladder", l_pairs[0][1]
        if len(l_pairs) > 1:
            return None, "collision", None

        # 2b. Query had a trailing ladder noun; stored verdict omitted it.
        if query_ladder is not None:
            q_ids = [
                vid for vid in self._primary.get(query_ladder, ())
                if vid in verdicts and verdicts[vid].get("status") == "active"
            ]
            if len(q_ids) == 1:
                self.ladder_hits += 1
                return verdicts[q_ids[0]], "canonical_ladder", query_trimmed
            if len(q_ids) > 1:
                return None, "collision", None

        return None, "miss", None
