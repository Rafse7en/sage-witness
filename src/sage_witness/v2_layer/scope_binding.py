"""Scope-binding guidance linter and normalizer (v2, Part 4.4).

Core rule: framing is not binding.
- Conversational framing ("by the way", "for what it's worth", "in passing",
  "today I mentioned...") is decoration, not a scope binding -> global.
- Intrinsic preference conditions ("on flights over three hours",
  "at night", "in hot weather") belong inside the object under global scope.
- Genuine context bindings (named projects, sessions, tasks, locations)
  use bare proper-name scope_keys without leading prepositions/articles.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

SCOPES = ("global", "project", "session", "conditional")

# Leading prepositions/articles/fillers that should not open a scope_key.
_LEADING_FILLER_RE = re.compile(
    r"^(?:(?:at|in|on|for|during|while|when|with|working\s+on|working\s+at|"
    r"discussing|about|regarding)\s+)?(?:(?:the|a|an|this|my|our)\s+)+|"
    r"^(?:at|in|on|for|during|while|when|with|working\s+on|working\s+at|"
    r"discussing|about|regarding)\s+",
    re.IGNORECASE,
)

# Conversational framing markers that indicate decoration, not a scope.
FRAMING_KEYS = frozenset({
    "general", "generally", "default", "by default", "usually", "normally",
    "always", "in passing", "by the way", "btw", "for what it's worth",
    "just thinking", "off the top of my head", "right now", "lately",
    "recently", "these days", "conversation", "chat", "discussion",
})

# Intrinsic condition patterns that describe what the preference *is*
# rather than binding it to an external context/task/project.
_INTRINSIC_PATTERNS = (
    re.compile(r"\bflights?\b.*\b(hours?|long|overnight|red[- ]?eye)\b", re.I),
    re.compile(r"\blong\s+flights?\b", re.I),
    re.compile(r"\b(hot|cold|rainy|snowy)\s+weather\b", re.I),
    re.compile(r"^(at\s+night|in\s+the\s+morning|on\s+weekends|when\s+empty)$", re.I),
    re.compile(r"\bwhen\s+the\s+trail\s+is\s+empty\b", re.I),
    re.compile(r"\bwhen\s+(cooking|eating)\s+alone\b", re.I),
)


def clean_scope_key(scope: str, scope_key: Optional[str]) -> Optional[str]:
    """Strip leading prepositions/articles from a non-global scope_key."""
    if scope == "global" or scope_key is None:
        return None
    cleaned = " ".join(scope_key.split())
    # Apply iteratively in case of stacked fillers ("while working on the X").
    for _ in range(3):
        updated = _LEADING_FILLER_RE.sub("", cleaned).strip()
        if not updated or updated == cleaned:
            break
        cleaned = updated
    return cleaned


def lint_scope_binding(statement: str, scope: str,
                       scope_key: Optional[str],
                       obj: str = "") -> List[Dict[str, str]]:
    """Diagnose scope-binding issues against the 'framing is not binding' rule.

    Returns a list of structured findings; empty list means clean binding.
    """
    findings: List[Dict[str, str]] = []
    if scope not in SCOPES:
        findings.append({
            "code": "INVALID_SCOPE",
            "severity": "error",
            "message": "Unknown scope {!r}.".format(scope),
            "suggestion": "Use one of {}.".format(SCOPES),
        })
        return findings

    if scope == "global":
        if scope_key is not None:
            findings.append({
                "code": "GLOBAL_WITH_KEY",
                "severity": "error",
                "message": "Global scope must not carry scope_key {!r}.".format(scope_key),
                "suggestion": "Set scope_key=None or pick a non-global scope.",
            })
        return findings

    if scope in ("conditional", "project") and (
            scope_key is None or not scope_key.strip()):
        findings.append({
            "code": "MISSING_SCOPE_KEY",
            "severity": "warning",
            "message": "Scope {!r} should name its context via scope_key.".format(scope),
            "suggestion": "Provide the bare proper name of the condition or project.",
        })
        return findings

    if scope_key is None:
        return findings

    normalized = " ".join(scope_key.split())
    lowered = normalized.casefold()

    # 1. Leading prepositions or articles in scope_key.
    stripped = clean_scope_key(scope, normalized)
    if stripped and stripped.casefold() != lowered:
        findings.append({
            "code": "SCOPE_KEY_PREPOSITION",
            "severity": "warning",
            "message": "scope_key {!r} has leading preposition/article filler.".format(
                scope_key),
            "suggestion": "Use bare proper name {!r}.".format(stripped),
        })

    # 2. Conversational framing mistakenly promoted to a scope binding.
    candidate_check = (stripped or normalized).casefold()
    if lowered in FRAMING_KEYS or candidate_check in FRAMING_KEYS:
        findings.append({
            "code": "FRAMING_OVERBIND",
            "severity": "warning",
            "message": "Framing phrase {!r} is decoration, not a scope binding.".format(
                scope_key),
            "suggestion": "Use scope='global', scope_key=None.",
        })

    # 3. Intrinsic preference condition split out as conditional scope.
    if scope == "conditional":
        for pat in _INTRINSIC_PATTERNS:
            if pat.search(normalized):
                findings.append({
                    "code": "INTRINSIC_OVERBIND",
                    "severity": "warning",
                    "message": "Condition {!r} is intrinsic to the preference, not a context scope.".format(
                        scope_key),
                    "suggestion": "Keep the condition inside object under scope='global'.",
                })
                break

    return findings
