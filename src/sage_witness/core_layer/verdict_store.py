"""Memory Model v1.0: a tiered judgement store.

Built on v0.6 (with the three v1-testbed fixes: cross-process store
lock, authority defaulting to model-inferred, consult returning active
verdicts only). v1.0 adds one thing: a fuzzy fallback on the read path,
calibrated against the first live writer's store (see
_fuzzy_lookup). The write path is unchanged and stays exact, always.

Implements a three-tier judgement store paired with an append-only log
layer and an assuredness gate:

- Verdicts are bare judgements (subject, predicate, object, value +/-)
  stored in three tiers sorted by cost of error. The store holds no
  reasons; the "why" lives in a separate log layer, and a verdict carries
  pointer(s) (`source` and `corroborations`) into that layer.
- Scope & scope_key: verdicts are keyed by normalized
  (subject, predicate, object, scope, scope_key), where
  scope in {global, project, session, conditional} and scope_key is an
  optional qualifier (e.g. "AI architecture" or a project/session id).
  consult_context() and consult_subject() resolve overrides from
  conditional -> session -> project -> global while honoring the
  assuredness gate.
- Authority: {user-stated, user-confirmed, model-inferred}. Explicit user
  verdicts cannot be silently reversed by model-inferred writes, and
  higher-authority affirmations upgrade existing verdicts.
- Tier 1 never rolls. Tiers 2 and 3 have fixed capacities and roll by
  eviction order (see VerdictStore._evict_if_needed): historical closed
  verdicts (resolved, withdrawn, superseded) roll first, followed by the
  lowest-priority, newest unweighted entries (sticky-to-established).
- Write discipline:
    * anti-echo: a verdict sourced from a "consulted" turn is rejected.
    * non-literal turns clamp to tier 3 and cannot affirm or contest
      an existing active literal verdict; literal affirmations promote
      prior non-literal entries and upgrade tier when elevated.
    * contradictions never silently overwrite: the old verdict is marked
      contested, the new one is logged, and the pair is linked 1-to-1.
      Multi-step reversals (A -> B -> C) supersede the older contested
      verdict so contested_with remains a strict bijection.
    * contested pairs share their collective max priority during eviction
      so a priority-boosted reversal is not dragged down by its stale
      contested partner.
    * repeating an active verdict affirms it (priority + 1) and records
      corroborating log pointers.
- Read path: consult(), consult_context(), and consult_subject() only
  query the store when assuredness == "neither". On an exact-key miss,
  consult() and consult_context() fall back to a calibrated fuzzy match
  over active verdicts (same subject, same scope/scope_key); results
  are annotated copies carrying "match" ("exact" or "fuzzy") and
  "match_score". providence() /
  provenance() escalates a verdict's source pointer to the log layer, and
  provenance_history() returns the full evidence chain.
- Thread-safe via RLock, O(1) key-indexed lookups, invariant verification,
  and atomic UTF-8 JSON persistence with backward-compatible load.

Python 3 standard library only. Storage is JSON.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date
import errno
import json
import os
import re
import tempfile
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import fcntl  # type: ignore[import-not-found]
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:  # POSIX
    msvcrt = None  # type: ignore[assignment]

# Default tier capacities. Tier 1 is uncapped: it never rolls.
TIER_CAPS: Dict[int, Optional[int]] = {1: None, 2: 12, 3: 20}

ASSURED_STATES = ("stated", "inferred", "neither")

SCOPES = ("global", "project", "session", "conditional")
SCOPE_RANK = {
    "global": 0,
    "project": 1,
    "session": 2,
    "conditional": 3,
}

AUTHORITIES = ("user-stated", "user-confirmed", "model-inferred")
AUTHORITY_RANK = {
    "model-inferred": 0,
    "user-stated": 1,
    "user-confirmed": 2,
}

RESOLUTIONS = ("resolved", "withdrawn")
HISTORICAL_STATUSES = ("resolved", "withdrawn", "superseded")

_UNSET = object()

VerdictKey = Tuple[str, str, str, str, Optional[str]]


def _today() -> str:
    return date.today().isoformat()


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{} must be a non-empty string".format(field_name))
    return value


def _validate_triple(subject: str, predicate: str, obj: str) -> None:
    _require_non_empty_str(subject, "subject")
    _require_non_empty_str(predicate, "predicate")
    _require_non_empty_str(obj, "object")


def _validate_assuredness(assuredness: str) -> None:
    if assuredness not in ASSURED_STATES:
        raise ValueError("assuredness must be one of {}".format(
            ASSURED_STATES))


def _normalize_scope_key(scope: str, scope_key: Optional[str]) -> Optional[str]:
    if scope_key is None:
        return None
    if not isinstance(scope_key, str) or not scope_key.strip():
        raise ValueError("scope_key must be a non-empty string or None")
    if scope == "global":
        raise ValueError("global scope cannot specify a scope_key")
    return " ".join(scope_key.split())


def _normalize_caps(tier_caps: Optional[Dict[int, Optional[int]]]) -> Dict[int, Optional[int]]:
    caps = dict(TIER_CAPS)
    if tier_caps is not None:
        for tier, cap in tier_caps.items():
            tier_int = int(tier)
            if tier_int not in (1, 2, 3):
                raise ValueError("tier key must be 1, 2, or 3")
            if cap is not None and (not isinstance(cap, int) or isinstance(cap, bool) or cap < 0):
                raise ValueError("tier {} cap must be None or a non-negative int".format(tier_int))
            caps[tier_int] = cap
    return caps


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    """Write JSON atomically using UTF-8 encoding and os.replace."""
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_", suffix=".json",
                                    dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        delay = 0.005
        for attempt in range(10):
            try:
                os.replace(tmp_path, path)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 9:
                    raise
                time.sleep(delay)
                delay = min(delay * 1.5, 0.05)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


# ----------------------------------------------------------------------
# Fuzzy read fallback (v1.0)
# ----------------------------------------------------------------------
#
# Calibration record. Method: token-set Jaccard over predicate+object.
# Tokens are casefolded, split on non-alphanumerics, stripped of the
# stopword list below, and naively singularized ("ies" -> "y" for words
# longer than 4; one trailing "s" dropped for words longer than 3 that
# do not end in "ss", "us", or "is"). A candidate is returned only if
# its score is at least FUZZY_THRESHOLD and it beats the runner-up in
# the same pool by at least FUZZY_MARGIN; a tie therefore refuses.
#
# Calibrated December 12, 2026 against the frozen first live writer's
# store (v1-live-writer/writer/store_out), queried with the 20
# ground-truth preference keys: at threshold 0.55 / margin 0.10, 19 of
# 20 queries resolve to the writer's own verdict for that statement
# (6 exact, 13 fuzzy; the lowest accepted fuzzy score is 0.571, the
# largest runner-up seen against a true target is 0.25). The one miss
# is a scope_key divergence ("at the downtown studio" vs
# "downtown studio"), which is outside the fuzzy pool by design:
# fuzzy never crosses scope or scope_key. One-token-different sibling
# keys on short phrases ("likes spicy food" vs "likes spicy drinks")
# score 0.500 and are refused; long keys differing in a single content
# word can score above threshold (0.667 observed), so a fuzzy hit is a
# proposal annotated as such, never a silent exact answer. The reader
# still disposes.

FUZZY_THRESHOLD = 0.55
FUZZY_MARGIN = 0.10

_FUZZY_STOPWORDS = frozenset(
    "a an the to of in on for is are was were be been being has have "
    "had do does did by at as it its over during while always from "
    "with into per via and or but not".split())

_FUZZY_SPLIT = re.compile(r"[^0-9a-z]+")


def _fuzzy_tokens(text: str) -> frozenset:
    """Token set for fuzzy comparison: casefolded, split on
    non-alphanumerics, stopwords dropped, naive singularization."""
    out = set()
    for tok in _FUZZY_SPLIT.split(text.casefold()):
        if not tok or tok in _FUZZY_STOPWORDS:
            continue
        if len(tok) > 4 and tok.endswith("ies"):
            tok = tok[:-3] + "y"
        elif (len(tok) > 3 and tok.endswith("s")
                and not tok.endswith(("ss", "us", "is"))):
            tok = tok[:-1]
        out.add(tok)
    return frozenset(out)


def _fuzzy_similarity(a: frozenset, b: frozenset) -> float:
    """Token-set Jaccard between two fuzzy token sets."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ----------------------------------------------------------------------
# Cross-process store lock
# ----------------------------------------------------------------------

_STORE_LOCK_STATES: Dict[str, Dict[str, Any]] = {}
_STORE_LOCK_GUARD = threading.Lock()


def _acquire_file_lock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return
    if msvcrt is not None:
        delay = 0.005
        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                time.sleep(delay)
                delay = min(delay * 1.5, 0.05)
        return
    raise RuntimeError("No supported file locking primitive on this platform")


def _release_file_lock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        return


@contextmanager
def store_lock(directory: str):
    """Hold an exclusive cross-process and cross-thread lock on a store directory.

    Uses fcntl.flock on POSIX and msvcrt.locking on Windows over a
    ".store.lock" file inside the directory, so concurrent processes
    (notably one CLI invocation per command) run their load-modify-save
    cycles one at a time instead of overwriting each other's writes.
    Serialized across threads via a per-directory threading.RLock and
    reentrant on the same thread (for example a CLI command wrapped in
    store_lock that calls VerdictStore.load() or VerdictStore.save()).
    Standard library only.
    """
    lock_path = os.path.normcase(
        os.path.join(os.path.abspath(directory), ".store.lock")
    )
    with _STORE_LOCK_GUARD:
        state = _STORE_LOCK_STATES.get(lock_path)
        if state is None:
            state = {"rlock": threading.RLock(), "depth": 0, "fd": None}
            _STORE_LOCK_STATES[lock_path] = state

    state["rlock"].acquire()
    try:
        if state["depth"] == 0:
            os.makedirs(directory, exist_ok=True)
            fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
            try:
                _acquire_file_lock(fd)
            except BaseException:
                os.close(fd)
                raise
            state["fd"] = fd
        state["depth"] += 1
        try:
            yield
        finally:
            state["depth"] -= 1
            if state["depth"] == 0:
                fd = state["fd"]
                state["fd"] = None
                try:
                    _release_file_lock(fd)
                finally:
                    os.close(fd)
    finally:
        state["rlock"].release()


class LogLayer:
    """The log layer: ordinary memory logs that hold the why.

    Entries are keyed by an id of the form "log:<date>#turn-<n>",
    matching the spec's source-pointer style. A verdict's source field
    is one of these ids.
    """

    def __init__(self) -> None:
        self.entries: Dict[str, Dict[str, Any]] = {}
        self._counter = 0
        self._lock = threading.RLock()

    def add(self, text: str, turn: Optional[int] = None) -> str:
        _require_non_empty_str(text, "text")
        with self._lock:
            self._counter += 1
            turn_num = self._counter if turn is None else turn
            created = _today()
            entry_id = "log:{}#turn-{}".format(created, turn_num)
            suffix = 0
            base = entry_id
            while entry_id in self.entries:
                suffix += 1
                entry_id = "{}-{}".format(base, suffix)
            self.entries[entry_id] = {
                "id": entry_id,
                "turn": turn_num,
                "text": text,
                "created": created,
            }
            return entry_id

    def get(self, entry_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self.entries.get(entry_id)

    def delete(self, entry_id: str) -> bool:
        with self._lock:
            return self.entries.pop(entry_id, None) is not None

    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "entries": {k: dict(v) for k, v in self.entries.items()},
                "counter": self._counter,
            }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LogLayer":
        layer = cls()
        layer.entries = {
            k: dict(v) for k, v in data.get("entries", {}).items()
        }
        layer._counter = data.get("counter", 0)
        return layer


class VerdictStore:
    """The tiered verdict store, with write, scoped-read, and lifecycle paths."""

    def __init__(self, log_layer: Optional[LogLayer] = None,
                 tier_caps: Optional[Dict[int, Optional[int]]] = None,
                 case_sensitive: bool = False) -> None:
        self.log = log_layer if log_layer is not None else LogLayer()
        self.caps = _normalize_caps(tier_caps)
        self.case_sensitive = bool(case_sensitive)
        self.verdicts: Dict[str, Dict[str, Any]] = {}
        self._key_index: Dict[VerdictKey, List[str]] = {}
        self._v_counter = 0
        self._seq = 0
        self.query_count = 0
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Normalization and indexing
    # ------------------------------------------------------------------

    def _norm(self, text: str) -> str:
        collapsed = " ".join(text.split())
        return collapsed if self.case_sensitive else collapsed.casefold()

    def _make_key(self, subject: str, predicate: str, obj: str,
                  scope: str, scope_key: Optional[str]) -> VerdictKey:
        norm_skey = None if scope_key is None else self._norm(scope_key)
        return (
            self._norm(subject),
            self._norm(predicate),
            self._norm(obj),
            scope,
            norm_skey,
        )

    def _verdict_key(self, verdict: Dict[str, Any]) -> VerdictKey:
        return self._make_key(
            verdict["subject"],
            verdict["predicate"],
            verdict["object"],
            verdict.get("scope", "global"),
            verdict.get("scope_key"),
        )

    def _index_add(self, verdict: Dict[str, Any]) -> None:
        key = self._verdict_key(verdict)
        bucket = self._key_index.setdefault(key, [])
        if verdict["id"] not in bucket:
            bucket.append(verdict["id"])

    def _index_remove(self, verdict: Dict[str, Any]) -> None:
        key = self._verdict_key(verdict)
        bucket = self._key_index.get(key)
        if not bucket:
            return
        try:
            bucket.remove(verdict["id"])
        except ValueError:
            return
        if not bucket:
            self._key_index.pop(key, None)

    def _rebuild_index(self) -> None:
        self._key_index.clear()
        for verdict in self.verdicts.values():
            self._index_add(verdict)

    def _iter_key_verdicts(self, key: VerdictKey) -> Iterable[Dict[str, Any]]:
        ids = self._key_index.get(key, ())
        for vid in ids:
            verdict = self.verdicts.get(vid)
            if verdict is not None:
                yield verdict

    def _active_verdict_for(self, key: VerdictKey) -> Optional[Dict[str, Any]]:
        for verdict in self._iter_key_verdicts(key):
            if verdict["status"] == "active":
                return verdict
        return None

    # ------------------------------------------------------------------
    # Write path
    # ------------------------------------------------------------------

    def write_verdict(self, subject: str, predicate: str, obj: str,
                      value: str, tier: int, source: str,
                      turn: Dict[str, Any], scope: str = "global",
                      authority: str = "model-inferred",
                      scope_key: Optional[str] = None
                      ) -> Tuple[Optional[Dict[str, Any]], str]:
        """Attempt to log a verdict. Returns (verdict_or_None, outcome).

        Outcomes:
          "written"             new verdict logged
          "affirmed"            same verdict already active; priority bumped
          "contested_pair"      conflicts with an active verdict; old one
                                marked contested, new one logged, pair linked
                                1-to-1 with reversal priority boost
          "clamped_tier3"       non-literal turn; written, but at tier 3
          "rejected_echo"       source turn was a consulted turn
          "rejected_source"     source pointer does not resolve
          "rejected_nonliteral" non-literal turn cannot override/affirm an
                                existing active literal verdict
          "rejected_authority"  model-inferred write cannot contradict an
                                explicit user-stated or user-confirmed verdict
        """
        _validate_triple(subject, predicate, obj)
        if value not in ("+", "-"):
            raise ValueError("value must be '+' or '-'")
        if tier not in (1, 2, 3):
            raise ValueError("tier must be 1, 2, or 3")
        if scope not in SCOPES:
            raise ValueError("scope must be one of {}".format(SCOPES))
        scope_key = _normalize_scope_key(scope, scope_key)
        if authority not in AUTHORITIES:
            raise ValueError("authority must be one of {}".format(
                AUTHORITIES))
        if not isinstance(turn, dict):
            raise TypeError("turn must be a dict")

        with self._lock:
            # Rule 1: anti-echo.
            if turn.get("consulted"):
                return None, "rejected_echo"
            if self.log.get(source) is None:
                return None, "rejected_source"

            # Rule 2: non-literal turns cannot exceed tier 3.
            is_literal = bool(turn.get("literal", True))
            clamped = False
            if not is_literal and tier < 3:
                tier = 3
                clamped = True

            key = self._make_key(subject, predicate, obj, scope, scope_key)
            existing = self._active_verdict_for(key)

            # Protect active literal verdicts from non-literal jokes/sarcasm.
            if (not is_literal
                    and existing is not None
                    and existing.get("literal", True)):
                return None, "rejected_nonliteral"

            # Protect explicit user verdicts from model-inferred contradictions.
            if (existing is not None
                    and existing["value"] != value
                    and authority == "model-inferred"
                    and existing.get("authority", "user-stated")
                    != "model-inferred"):
                return None, "rejected_authority"

            if existing is not None and existing["value"] == value:
                existing["priority"] += 1
                if is_literal:
                    if not existing.get("literal", True):
                        existing["literal"] = True
                    if tier < existing["tier"]:
                        existing["tier"] = tier
                        self._evict_if_needed(tier,
                                              protect_ids={existing["id"]})
                if (AUTHORITY_RANK[authority]
                        > AUTHORITY_RANK[existing.get("authority",
                                                      "user-stated")]):
                    existing["authority"] = authority
                corroborations = existing.setdefault("corroborations", [])
                if source != existing["source"] and source not in corroborations:
                    corroborations.append(source)
                return existing, "affirmed"

            self._v_counter += 1
            self._seq += 1
            verdict = {
                "id": "v_{:05d}".format(self._v_counter),
                "subject": subject,
                "predicate": predicate,
                "object": obj,
                "value": value,
                "tier": tier,
                "source": source,
                "created": _today(),
                "status": "active",
                "scope": scope,
                "scope_key": scope_key,
                "authority": authority,
                "literal": is_literal,
                "priority": 0,
                "seq": self._seq,
                "contested_with": None,
                "corroborations": [],
            }

            outcome = "written"
            if existing is not None:
                # Close any older contested partner of `existing` so
                # contested_with remains a strict 1-to-1 bijection.
                self._close_prior_contested_partner(existing)
                existing["status"] = "contested"
                existing["contested_with"] = verdict["id"]
                verdict["contested_with"] = existing["id"]
                verdict["priority"] = max(verdict["priority"],
                                          existing["priority"] + 1, 1)
                outcome = "contested_pair"

            self.verdicts[verdict["id"]] = verdict
            self._index_add(verdict)
            # Grace period: protect the just-written verdict from its own pass.
            self._evict_if_needed(tier, protect_ids={verdict["id"]})
            if clamped and outcome == "written":
                outcome = "clamped_tier3"
            return verdict, outcome

    def _close_prior_contested_partner(self, existing: Dict[str, Any]) -> None:
        prior_id = existing.get("contested_with")
        if not prior_id:
            return
        prior = self.verdicts.get(prior_id)
        if prior is not None:
            if prior["status"] == "contested":
                prior["status"] = "superseded"
                prior["superseded_by"] = existing["id"]
            if prior.get("contested_with") == existing["id"]:
                prior["contested_with"] = None
        existing["contested_with"] = None

    # ------------------------------------------------------------------
    # Eviction
    # ------------------------------------------------------------------

    def _evict_if_needed(self, tier: int, protect_ids=frozenset()) -> None:
        """Roll a tier back to capacity.

        Eviction order:
          1. Historical closed statuses (resolved, withdrawn, superseded)
             before live statuses (active, contested).
          2. Lowest effective priority first (a same-tier contested pair's
             effective priority is the max priority across the pair so a
             boosted reversal is never dragged down by a stale initial).
          3. Among equal priority, newest sequence first
             (sticky-to-established).

        Protection and pair rules:
          * protect_ids are never evicted (the just-written verdict).
          * Same-tier contested pairs evict as a unit (both or neither).
          * Cross-tier eviction of an active verdict transitions its
            remaining contested partner to "superseded".
        """
        cap = self.caps.get(tier)
        if cap is None:
            return
        live = [v for v in self.verdicts.values()
                if v["tier"] == tier and v["status"] != "orphaned"]
        while len(live) > cap:
            victim, partner = self._pick_victim(live, protect_ids, tier)
            if victim is None:
                break
            to_evict = [victim] if partner is None else [victim, partner]
            evict_ids = {v["id"] for v in to_evict}
            for eid in evict_ids:
                removed = self.verdicts.pop(eid, None)
                if removed is not None:
                    self._index_remove(removed)
            live = [v for v in live if v["id"] not in evict_ids]
        self._repair_contested_links()

    def _pick_victim(self, live: List[Dict[str, Any]],
                     protect_ids, tier: int
                     ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        candidates = [v for v in live if v["id"] not in protect_ids]
        best_choice = None
        best_key = None

        for victim in candidates:
            partner_id = victim.get("contested_with")
            partner = self.verdicts.get(partner_id) if partner_id else None
            if (partner is not None
                    and partner.get("tier") == tier
                    and partner["id"] in protect_ids):
                continue

            same_tier_partner = (
                partner if (partner is not None
                            and partner.get("tier") == tier
                            and partner["status"] != "orphaned")
                else None
            )
            members = ([victim] if same_tier_partner is None
                       else [victim, same_tier_partner])
            live_rank = (
                0 if all(m["status"] in HISTORICAL_STATUSES for m in members)
                else 1
            )
            eff_priority = max(m["priority"] for m in members)
            eff_seq = max(m["seq"] for m in members)
            sort_key = (live_rank, eff_priority, -eff_seq)
            if best_key is None or sort_key < best_key:
                best_key = sort_key
                best_choice = (victim, same_tier_partner)

        if best_choice is None:
            return None, None
        return best_choice

    def _repair_contested_links(self) -> None:
        """Ensure no dangling contested_with pointers or partnerless contested rows."""
        for v in self.verdicts.values():
            if v["status"] == "orphaned":
                if v.get("contested_with") is not None:
                    v["contested_with"] = None
                continue
            cw = v.get("contested_with")
            if cw:
                partner = self.verdicts.get(cw)
                if partner is None or partner["status"] == "orphaned":
                    v["contested_with"] = None
            if v["status"] == "contested" and not v.get("contested_with"):
                v["status"] = "superseded"

    # ------------------------------------------------------------------
    # Read path
    # ------------------------------------------------------------------

    def _lookup_key(self, key: VerdictKey) -> Optional[Dict[str, Any]]:
        # Active verdicts only. A contested verdict is never handed to a
        # reader as though it were the current answer; contests stay
        # visible through find_verdicts() and consult_subject().
        for verdict in self._iter_key_verdicts(key):
            if verdict["status"] == "active":
                return verdict
        return None

    @staticmethod
    def _annotated(verdict: Dict[str, Any], match: str,
                   score: float) -> Dict[str, Any]:
        """A shallow copy of a verdict annotated with how it matched,
        so consult results never pollute the stored record."""
        out = dict(verdict)
        out["match"] = match
        out["match_score"] = score
        return out

    def _fuzzy_lookup(self, key: VerdictKey
                      ) -> Optional[Tuple[Dict[str, Any], float]]:
        """Best fuzzy candidate for a key that missed exactly.

        Pool: active verdicts with the same normalized subject and the
        same scope/scope_key as the query. Fuzzy never crosses scope,
        never returns a contested or orphaned verdict, and refuses
        unless the best candidate clears FUZZY_THRESHOLD and beats the
        runner-up by FUZZY_MARGIN (a tie refuses). Returns
        (verdict, score) or None. See the calibration record above
        FUZZY_THRESHOLD.
        """
        query_tokens = (_fuzzy_tokens(key[1]) | _fuzzy_tokens(key[2]))
        if not query_tokens:
            return None
        best: Optional[Dict[str, Any]] = None
        best_score = 0.0
        second_score = 0.0
        for verdict in self.verdicts.values():
            if verdict["status"] != "active":
                continue
            vk = self._verdict_key(verdict)
            if vk[0] != key[0] or vk[3] != key[3] or vk[4] != key[4]:
                continue
            cand_tokens = (_fuzzy_tokens(verdict["predicate"])
                           | _fuzzy_tokens(verdict["object"]))
            score = _fuzzy_similarity(query_tokens, cand_tokens)
            if score > best_score:
                second_score = best_score
                best_score = score
                best = verdict
            elif score > second_score:
                second_score = score
        if (best is not None
                and best_score >= FUZZY_THRESHOLD
                and best_score - second_score >= FUZZY_MARGIN):
            return best, best_score
        return None

    def consult(self, assuredness: str, subject: str, predicate: str,
                obj: str, scope: str = "global",
                scope_key: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """The assuredness gate. Only "neither" opens the store.

        Exact key lookup first; on a miss, the calibrated fuzzy
        fallback (see _fuzzy_lookup). The returned verdict is a copy
        annotated with "match" ("exact" or "fuzzy") and "match_score"
        (1.0 for exact).
        """
        _validate_assuredness(assuredness)
        _validate_triple(subject, predicate, obj)
        if scope not in SCOPES:
            raise ValueError("scope must be one of {}".format(SCOPES))
        scope_key = _normalize_scope_key(scope, scope_key)
        with self._lock:
            if assuredness != "neither":
                return None
            self.query_count += 1
            key = self._make_key(subject, predicate, obj, scope, scope_key)
            found = self._lookup_key(key)
            if found is not None:
                return self._annotated(found, "exact", 1.0)
            fuzzy = self._fuzzy_lookup(key)
            if fuzzy is not None:
                return self._annotated(fuzzy[0], "fuzzy", fuzzy[1])
            return None

    def consult_context(self, assuredness: str, subject: str, predicate: str,
                        obj: str, condition: Optional[str] = None,
                        session: Optional[str] = None,
                        project: Optional[str] = None
                        ) -> Optional[Dict[str, Any]]:
        """Consult across scope hierarchy: conditional -> session -> project -> global.

        Honors the assuredness gate and counts as a single query when open.
        The exact probe walk runs first; only if every probe misses does
        the fuzzy fallback walk the same probes in the same order, so
        scope precedence is identical on both paths. Results are
        annotated copies (see consult).
        """
        _validate_assuredness(assuredness)
        _validate_triple(subject, predicate, obj)
        cond_key = _normalize_scope_key("conditional", condition)
        sess_key = _normalize_scope_key("session", session)
        proj_key = _normalize_scope_key("project", project)
        with self._lock:
            if assuredness != "neither":
                return None
            self.query_count += 1
            probes: List[Tuple[str, Optional[str]]] = []
            if cond_key is not None:
                probes.append(("conditional", cond_key))
            probes.append(("conditional", None))
            if sess_key is not None:
                probes.append(("session", sess_key))
            probes.append(("session", None))
            if proj_key is not None:
                probes.append(("project", proj_key))
            probes.append(("project", None))
            probes.append(("global", None))

            for scope, skey in probes:
                found = self._lookup_key(
                    self._make_key(subject, predicate, obj, scope, skey))
                if found is not None:
                    return self._annotated(found, "exact", 1.0)
            for scope, skey in probes:
                fuzzy = self._fuzzy_lookup(
                    self._make_key(subject, predicate, obj, scope, skey))
                if fuzzy is not None:
                    return self._annotated(fuzzy[0], "fuzzy", fuzzy[1])
            return None

    def consult_subject(self, assuredness: str, subject: str,
                        predicate: Optional[str] = None,
                        condition: Optional[str] = None,
                        session: Optional[str] = None,
                        project: Optional[str] = None
                        ) -> List[Dict[str, Any]]:
        """Return effective non-shadowed verdicts for a subject in context.

        Applies the assuredness gate, excludes out-of-context scoped records,
        resolves scope precedence (conditional > session > project > global)
        per (subject, predicate, object), and sorts by (tier, -priority, -seq).
        """
        _validate_assuredness(assuredness)
        _require_non_empty_str(subject, "subject")
        if predicate is not None:
            _require_non_empty_str(predicate, "predicate")
        cond_key = _normalize_scope_key("conditional", condition)
        sess_key = _normalize_scope_key("session", session)
        proj_key = _normalize_scope_key("project", project)
        context_keys = {
            "global": None,
            "project": None if proj_key is None else self._norm(proj_key),
            "session": None if sess_key is None else self._norm(sess_key),
            "conditional": None if cond_key is None else self._norm(cond_key),
        }

        with self._lock:
            if assuredness != "neither":
                return []
            self.query_count += 1
            norm_subj = self._norm(subject)
            norm_pred = None if predicate is None else self._norm(predicate)
            winners: Dict[Tuple[str, str, str], Tuple[Tuple[int, int, int], Dict[str, Any]]] = {}

            for v in self.verdicts.values():
                if v["status"] not in ("active", "contested"):
                    continue
                if self._norm(v["subject"]) != norm_subj:
                    continue
                if norm_pred is not None and self._norm(v["predicate"]) != norm_pred:
                    continue
                scope = v.get("scope", "global")
                skey = v.get("scope_key")
                norm_skey = None if skey is None else self._norm(skey)
                if scope != "global" and norm_skey is not None:
                    if context_keys[scope] != norm_skey:
                        continue
                triple = (norm_subj, self._norm(v["predicate"]), self._norm(v["object"]))
                rank = (
                    SCOPE_RANK.get(scope, 0),
                    1 if norm_skey is not None else 0,
                    1 if v["status"] == "active" else 0,
                )
                prev = winners.get(triple)
                if prev is None or rank > prev[0]:
                    winners[triple] = (rank, v)

            resolved = [pair[1] for pair in winners.values()]
            resolved.sort(key=lambda v: (v["tier"], -v["priority"], -v["seq"]))
            return resolved

    def render_context(self, assuredness: str, subject: str,
                       predicate: Optional[str] = None,
                       condition: Optional[str] = None,
                       session: Optional[str] = None,
                       project: Optional[str] = None) -> str:
        """Render effective subject verdicts as compact lines for prompts."""
        verdicts = self.consult_subject(
            assuredness, subject, predicate=predicate,
            condition=condition, session=session, project=project)
        return "\n".join(self.format_verdict(v) for v in verdicts)

    def providence(self, verdict_id: str) -> Optional[Dict[str, Any]]:
        """Escalate a verdict to the log layer. Orphaned verdicts do not
        resolve. Returns the log entry, or None."""
        with self._lock:
            verdict = self.verdicts.get(verdict_id)
            if verdict is None or verdict["status"] == "orphaned":
                return None
            return self.log.get(verdict["source"])

    def provenance(self, verdict_id: str) -> Optional[Dict[str, Any]]:
        """Alias for providence()."""
        return self.providence(verdict_id)

    def provenance_history(self, verdict_id: str) -> Optional[Dict[str, Any]]:
        """Return full log & contested-partner evidence for a verdict."""
        with self._lock:
            verdict = self.verdicts.get(verdict_id)
            if verdict is None:
                return None
            if verdict["status"] == "orphaned":
                return {
                    "verdict": verdict,
                    "primary_log": None,
                    "corroborating_logs": [],
                    "contested_partner": None,
                    "contested_partner_log": None,
                }
            corroborating = []
            for cid in verdict.get("corroborations", []):
                entry = self.log.get(cid)
                if entry is not None:
                    corroborating.append(entry)
            partner_id = verdict.get("contested_with")
            partner = self.verdicts.get(partner_id) if partner_id else None
            partner_log = (
                self.log.get(partner["source"])
                if partner is not None and partner["status"] != "orphaned"
                else None
            )
            return {
                "verdict": verdict,
                "primary_log": self.log.get(verdict["source"]),
                "corroborating_logs": corroborating,
                "contested_partner": partner,
                "contested_partner_log": partner_log,
            }

    # ------------------------------------------------------------------
    # Resolution
    # ------------------------------------------------------------------

    def resolve(self, verdict_id: str, resolution: str = "resolved") -> bool:
        """Settle a contested verdict. Returns True iff it was contested."""
        if resolution not in RESOLUTIONS:
            raise ValueError("resolution must be one of {}".format(
                RESOLUTIONS))
        with self._lock:
            v = self.verdicts.get(verdict_id)
            if v is None or v["status"] != "contested":
                return False
            v["status"] = resolution
            v["resolved_at"] = _today()
            partner_id = v.get("contested_with")
            if partner_id:
                partner = self.verdicts.get(partner_id)
                if (partner is not None
                        and partner.get("contested_with") == verdict_id):
                    partner["contested_with"] = None
            v["contested_with"] = None
            return True

    # ------------------------------------------------------------------
    # Deletes
    # ------------------------------------------------------------------

    def _release_partner_on_removal(self, removed_verdict: Dict[str, Any],
                                    partner_id: str) -> None:
        partner = self.verdicts.get(partner_id)
        if partner is None:
            return
        if partner.get("contested_with") != removed_verdict["id"]:
            return
        partner["contested_with"] = None
        if partner["status"] == "contested":
            if self._active_verdict_for(self._verdict_key(partner)) is None:
                partner["status"] = "active"
            else:
                partner["status"] = "superseded"

    def delete_log_entry(self, entry_id: str) -> int:
        """Delete a log-layer entry and orphan every verdict sourced from it."""
        with self._lock:
            if not self.log.delete(entry_id):
                return 0
            newly_orphaned = []
            for verdict in self.verdicts.values():
                corroborations = verdict.get("corroborations")
                if corroborations and entry_id in corroborations:
                    verdict["corroborations"] = [
                        cid for cid in corroborations if cid != entry_id
                    ]
                if (verdict["source"] == entry_id
                        and verdict["status"] != "orphaned"):
                    verdict["status"] = "orphaned"
                    newly_orphaned.append(verdict)
            for verdict in newly_orphaned:
                partner_id = verdict.get("contested_with")
                verdict["contested_with"] = None
                if partner_id:
                    self._release_partner_on_removal(verdict, partner_id)
            return len(newly_orphaned)

    def delete_verdict(self, verdict_id: str) -> bool:
        """Remove a verdict and reconcile any contested partner."""
        with self._lock:
            v = self.verdicts.pop(verdict_id, None)
            if v is None:
                return False
            self._index_remove(v)
            partner_id = v.get("contested_with")
            if partner_id:
                self._release_partner_on_removal(v, partner_id)
            return True

    # ------------------------------------------------------------------
    # Inspection, diagnostics, and formatting helpers
    # ------------------------------------------------------------------

    def get(self, verdict_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self.verdicts.get(verdict_id)

    def all_verdicts(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.verdicts.values())

    def find_verdicts(self, subject: Optional[str] = None,
                      predicate: Optional[str] = None,
                      obj: Optional[str] = None,
                      scope: Optional[str] = None,
                      scope_key: Any = _UNSET,
                      status: Optional[str] = None,
                      tier: Optional[int] = None) -> List[Dict[str, Any]]:
        """Filter verdicts by any combination of fields."""
        with self._lock:
            norm_subj = None if subject is None else self._norm(subject)
            norm_pred = None if predicate is None else self._norm(predicate)
            norm_obj = None if obj is None else self._norm(obj)
            if scope_key is _UNSET or scope_key is None:
                norm_skey = scope_key
            else:
                norm_skey = self._norm(scope_key)
            matches = []
            for v in self.verdicts.values():
                if norm_subj is not None and self._norm(v["subject"]) != norm_subj:
                    continue
                if norm_pred is not None and self._norm(v["predicate"]) != norm_pred:
                    continue
                if norm_obj is not None and self._norm(v["object"]) != norm_obj:
                    continue
                if scope is not None and v.get("scope", "global") != scope:
                    continue
                if norm_skey is not _UNSET:
                    vskey = v.get("scope_key")
                    vnorm_skey = None if vskey is None else self._norm(vskey)
                    if vnorm_skey != norm_skey:
                        continue
                if status is not None and v["status"] != status:
                    continue
                if tier is not None and v["tier"] != tier:
                    continue
                matches.append(v)
            return matches

    def tier_counts(self) -> Dict[int, int]:
        with self._lock:
            counts = {1: 0, 2: 0, 3: 0}
            for verdict in self.verdicts.values():
                if verdict["status"] != "orphaned":
                    counts[verdict["tier"]] += 1
            return counts

    def stats(self) -> Dict[str, Any]:
        """Return summary statistics about tiers, statuses, logs, and queries."""
        with self._lock:
            by_status: Dict[str, int] = {}
            for v in self.verdicts.values():
                st = v["status"]
                by_status[st] = by_status.get(st, 0) + 1
            return {
                "total_verdicts": len(self.verdicts),
                "tier_counts": self.tier_counts(),
                "caps": dict(self.caps),
                "by_status": by_status,
                "log_entries": len(self.log.entries),
                "query_count": self.query_count,
                "case_sensitive": self.case_sensitive,
            }

    def verify_invariants(self) -> List[str]:
        """Verify internal store invariants; return a list of any violations."""
        with self._lock:
            issues: List[str] = []
            active_by_key: Dict[VerdictKey, str] = {}
            for vid, v in self.verdicts.items():
                if v.get("id") != vid:
                    issues.append("mismatched key/id for {}".format(vid))
                key = self._verdict_key(v)
                if v["status"] == "active":
                    if key in active_by_key:
                        issues.append(
                            "duplicate active verdicts for {}: {} and {}"
                            .format(key, active_by_key[key], vid))
                    active_by_key[key] = vid

                if vid not in self._key_index.get(key, ()):
                    issues.append("missing index entry for {}".format(vid))

                cw = v.get("contested_with")
                if v["status"] == "orphaned":
                    if cw is not None:
                        issues.append("orphaned {} has contested_with {}"
                                      .format(vid, cw))
                    continue

                for cid in v.get("corroborations", []):
                    if self.log.get(cid) is None:
                        issues.append("dangling corroboration {} on {}"
                                      .format(cid, vid))

                if cw is not None:
                    partner = self.verdicts.get(cw)
                    if partner is None:
                        issues.append("dangling contested_with on {} -> {}"
                                      .format(vid, cw))
                    elif partner["status"] == "orphaned":
                        issues.append("{} points to orphaned partner {}"
                                      .format(vid, cw))
                    elif partner.get("contested_with") != vid:
                        issues.append("asymmetric contested_with {} -> {}"
                                      .format(vid, cw))

                if v["status"] == "contested":
                    if not cw or self.verdicts.get(cw) is None:
                        issues.append("contested {} has no live partner"
                                      .format(vid))

            for idx_key, vids in self._key_index.items():
                for vid in vids:
                    if vid not in self.verdicts:
                        issues.append("stale index entry {} in {}"
                                      .format(vid, idx_key))

            return issues

    @staticmethod
    def format_verdict(verdict: Dict[str, Any]) -> str:
        """Format a verdict concisely for prompt injection."""
        scope = verdict.get("scope", "global")
        scope_key = verdict.get("scope_key")
        if scope == "global":
            return "{} {} {}: {}".format(
                verdict["subject"], verdict["predicate"],
                verdict["object"], verdict["value"])
        tag = "{}:{}".format(scope, scope_key) if scope_key else scope
        return "{} {} {} [{}]: {}".format(
            verdict["subject"], verdict["predicate"],
            verdict["object"], tag, verdict["value"])

    # ------------------------------------------------------------------
    # Persistence (atomic UTF-8 JSON)
    # ------------------------------------------------------------------

    def save(self, directory: str) -> None:
        # The cross-process lock is held across the write so a second
        # process cannot interleave its own save (see store_lock).
        with store_lock(directory):
            with self._lock:
                os.makedirs(directory, exist_ok=True)
                _atomic_write_json(os.path.join(directory, "verdicts.json"), {
                    "schema_version": 7,
                    "case_sensitive": self.case_sensitive,
                    "verdicts": self.verdicts,
                    "v_counter": self._v_counter,
                    "seq": self._seq,
                    "query_count": self.query_count,
                    "caps": {str(k): v for k, v in self.caps.items()},
                })
                _atomic_write_json(os.path.join(directory, "log_layer.json"),
                                   self.log.to_dict())

    @classmethod
    def load(cls, directory: str) -> "VerdictStore":
        verdicts_path = os.path.join(directory, "verdicts.json")
        log_path = os.path.join(directory, "log_layer.json")
        if not os.path.exists(verdicts_path):
            raise FileNotFoundError(verdicts_path)
        with store_lock(directory):
            with open(verdicts_path, encoding="utf-8") as fh:
                data = json.load(fh)
            with open(log_path, encoding="utf-8") as fh:
                log_data = json.load(fh)
        caps = {
            int(k): v for k, v in data.get("caps", TIER_CAPS).items()
        }
        store = cls(
            log_layer=LogLayer.from_dict(log_data),
            tier_caps=caps,
            case_sensitive=data.get("case_sensitive", False),
        )
        store.verdicts = {k: dict(v) for k, v in data["verdicts"].items()}
        store._v_counter = data.get("v_counter", len(store.verdicts))
        store._seq = data.get("seq", len(store.verdicts))
        store.query_count = data.get("query_count", 0)
        # Backfill defaults for pre-v0.6 saves.
        for idx, v in enumerate(store.verdicts.values(), start=1):
            v.setdefault("scope", "global")
            v.setdefault("scope_key", None)
            v.setdefault("authority", "user-stated")
            v.setdefault("literal", True)
            v.setdefault("priority", 0)
            v.setdefault("seq", idx)
            v.setdefault("contested_with", None)
            v.setdefault("corroborations", [])
        store._rebuild_index()
        # Reconcile caps and repair any broken contested links.
        for tier in (1, 2, 3):
            store._evict_if_needed(tier)
        store._repair_contested_links()
        return store
