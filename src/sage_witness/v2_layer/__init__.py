"""Memory Model v2.0-alpha: key canonicalization, scope-binding lint,
trigger layer, and three operating modes (judgement, capsule, hybrid)
layered cleanly on top of the frozen v1.0 core store.
"""

from .canonicalize import (
    ARTICLES,
    LADDER_NOUNS,
    PLURAL_EXCEPTIONS,
    CanonicalIndex,
    canonical_keys,
    canonical_tokens,
    fold_inflection,
)
from .scope_binding import (
    clean_scope_key,
    lint_scope_binding,
)
from .triggers import (
    Trigger,
    TriggerHit,
    TriggerRegistry,
)
from .modes import (
    MODES,
    V2VerdictStore,
    select_mode,
)

__all__ = [
    "ARTICLES",
    "LADDER_NOUNS",
    "PLURAL_EXCEPTIONS",
    "CanonicalIndex",
    "canonical_keys",
    "canonical_tokens",
    "fold_inflection",
    "clean_scope_key",
    "lint_scope_binding",
    "Trigger",
    "TriggerHit",
    "TriggerRegistry",
    "MODES",
    "V2VerdictStore",
    "select_mode",
]
