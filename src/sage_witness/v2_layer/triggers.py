"""Trigger layer for Memory Model v2 (Part 4.3).

Defines authored triggers, read-time firing (strictly gated by the
assuredness gate so triggers cannot become a second always-on retrieval
path), write-time firing, deterministic collision resolution, and
staleness handling.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
from typing import Any, Dict, List, Optional, Tuple

TRIGGER_AUTHORS = ("user", "system", "protocol")
_WORD_RE = re.compile(r"[0-9a-z]+")


def _today_str() -> str:
    return date.today().isoformat()


def _parse_day(text: str) -> date:
    return date.fromisoformat(text)


def _norm_words(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.casefold()))


@dataclass(frozen=True)
class Trigger:
    """A declarative rule specifying when a context capsule should fire."""

    id: str
    name: str
    author: str = "system"
    keywords: Tuple[str, ...] = ()
    subjects: Tuple[str, ...] = ()
    scopes: Tuple[str, ...] = ()
    scope_keys: Tuple[str, ...] = ()
    tiers: Tuple[int, ...] = ()
    on_contested: bool = False
    on_write: bool = False
    priority: int = 0
    max_capsule_tokens: int = 48
    created_at: str = ""
    stale_after_days: Optional[int] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("trigger id must be non-empty")
        if self.author not in TRIGGER_AUTHORS:
            raise ValueError(
                "trigger author must be one of {}".format(TRIGGER_AUTHORS)
            )
        if self.max_capsule_tokens < 0:
            raise ValueError("max_capsule_tokens must be non-negative")
        if self.stale_after_days is not None and self.stale_after_days < 0:
            raise ValueError("stale_after_days must be non-negative or None")
        if not self.created_at:
            object.__setattr__(self, "created_at", _today_str())


@dataclass(frozen=True)
class TriggerHit:
    """A fired trigger with deterministic ranking metadata."""

    trigger_id: str
    name: str
    author: str
    priority: int
    specificity: int
    max_capsule_tokens: int
    reason: str


class TriggerRegistry:
    """Manages trigger authoring, gated read firing, write firing, and staleness."""

    def __init__(self) -> None:
        self._triggers: Dict[str, Trigger] = {}
        self.read_fire_count: int = 0
        self.write_events: List[Dict[str, Any]] = []

    def register(self, trigger: Trigger) -> None:
        self._triggers[trigger.id] = trigger

    def unregister(self, trigger_id: str) -> bool:
        return self._triggers.pop(trigger_id, None) is not None

    def get(self, trigger_id: str) -> Optional[Trigger]:
        return self._triggers.get(trigger_id)

    def list_triggers(self) -> List[Trigger]:
        return list(self._triggers.values())

    @staticmethod
    def is_stale(trigger: Trigger, today: Optional[date] = None) -> bool:
        if trigger.stale_after_days is None:
            return False
        ref = today or date.today()
        age_days = (ref - _parse_day(trigger.created_at)).days
        return age_days > trigger.stale_after_days

    def _matches(self, trigger: Trigger, *, subject: str, scope: str,
                 scope_key: Optional[str], tier: Optional[int],
                 text_blob: str, is_contested: bool) -> Tuple[bool, int, str]:
        """Return (matched, specificity, reason)."""
        specificity = 0
        reasons: List[str] = []

        has_any_criterion = bool(
            trigger.subjects or trigger.scopes or trigger.scope_keys
            or trigger.tiers or trigger.keywords or trigger.on_contested
        )
        if not has_any_criterion:
            return False, 0, ""

        if trigger.subjects:
            norm_s = subject.casefold()
            if not any(s.casefold() == norm_s for s in trigger.subjects):
                return False, 0, ""
            specificity += 1
            reasons.append("subject")

        if trigger.scopes:
            if scope not in trigger.scopes:
                return False, 0, ""
            specificity += 1
            reasons.append("scope={}".format(scope))

        if trigger.scope_keys:
            if scope_key is None:
                return False, 0, ""
            norm_sk = " ".join(scope_key.split()).casefold()
            if not any(" ".join(k.split()).casefold() == norm_sk
                       for k in trigger.scope_keys):
                return False, 0, ""
            specificity += 2
            reasons.append("scope_key={}".format(scope_key))

        if trigger.tiers:
            if tier is None or tier not in trigger.tiers:
                return False, 0, ""
            specificity += 1
            reasons.append("tier={}".format(tier))

        if trigger.on_contested:
            if not is_contested:
                return False, 0, ""
            specificity += 2
            reasons.append("contested")

        if trigger.keywords:
            lowered = text_blob.casefold()
            words = _norm_words(text_blob)
            matched_kw = None
            for kw in trigger.keywords:
                kw_low = kw.casefold().strip()
                if " " in kw_low:
                    if kw_low in lowered:
                        matched_kw = kw
                        break
                elif kw_low in words:
                    matched_kw = kw
                    break
            if matched_kw is None:
                return False, 0, ""
            specificity += 2
            reasons.append("keyword={}".format(matched_kw))

        return True, specificity, ",".join(reasons)

    def evaluate_read(
        self,
        *,
        assuredness: str,
        subject: str,
        predicate: str,
        obj: str,
        query_text: str = "",
        scope: str = "global",
        scope_key: Optional[str] = None,
        verdict: Optional[Dict[str, Any]] = None,
        has_contested: bool = False,
        today: Optional[date] = None,
    ) -> Tuple[List[TriggerHit], List[str]]:
        """Evaluate read-time triggers. Strictly gated by assuredness == 'neither'.

        Returns (ordered_hits, skipped_stale_trigger_ids).
        Collision resolution is deterministic: (-priority, -specificity, id).
        """
        if assuredness != "neither":
            return [], []

        text_blob = " ".join(
            part for part in (predicate, obj, query_text, scope_key or "") if part
        )
        tier = verdict.get("tier") if verdict is not None else None
        is_contested = bool(
            has_contested
            or (verdict is not None and verdict.get("contested_with") is not None)
        )

        hits: List[TriggerHit] = []
        stale_ids: List[str] = []
        for trig in self._triggers.values():
            if not trig.enabled:
                continue
            if self.is_stale(trig, today=today):
                stale_ids.append(trig.id)
                continue
            matched, spec, reason = self._matches(
                trig,
                subject=subject,
                scope=scope,
                scope_key=scope_key,
                tier=tier,
                text_blob=text_blob,
                is_contested=is_contested,
            )
            if matched:
                hits.append(TriggerHit(
                    trigger_id=trig.id,
                    name=trig.name,
                    author=trig.author,
                    priority=trig.priority,
                    specificity=spec,
                    max_capsule_tokens=trig.max_capsule_tokens,
                    reason=reason,
                ))

        hits.sort(key=lambda h: (-h.priority, -h.specificity, h.trigger_id))
        if hits:
            self.read_fire_count += 1
        return hits, stale_ids

    def evaluate_write(
        self,
        *,
        verdict: Optional[Dict[str, Any]],
        outcome: str,
        today: Optional[date] = None,
    ) -> List[TriggerHit]:
        """Evaluate write-time triggers (e.g. Tier 1 constraint or contest)."""
        if verdict is None:
            return []
        text_blob = " ".join(
            part for part in (
                verdict["predicate"],
                verdict["object"],
                verdict.get("scope_key") or "",
            ) if part
        )
        is_contested = outcome == "contested_pair" or verdict.get("contested_with") is not None
        hits: List[TriggerHit] = []
        for trig in self._triggers.values():
            if not trig.enabled or not trig.on_write:
                continue
            if self.is_stale(trig, today=today):
                continue
            matched, spec, reason = self._matches(
                trig,
                subject=verdict["subject"],
                scope=verdict.get("scope", "global"),
                scope_key=verdict.get("scope_key"),
                tier=verdict.get("tier"),
                text_blob=text_blob,
                is_contested=is_contested,
            )
            if matched:
                hits.append(TriggerHit(
                    trigger_id=trig.id,
                    name=trig.name,
                    author=trig.author,
                    priority=trig.priority,
                    specificity=spec,
                    max_capsule_tokens=trig.max_capsule_tokens,
                    reason=reason,
                ))
        hits.sort(key=lambda h: (-h.priority, -h.specificity, h.trigger_id))
        if hits:
            self.write_events.append({
                "verdict_id": verdict["id"],
                "outcome": outcome,
                "triggers": [h.trigger_id for h in hits],
            })
        return hits
