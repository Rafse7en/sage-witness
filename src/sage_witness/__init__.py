"""Sage Witness: memory that carries its own doubt.

A CyberSage Technologies project. Local-first, stdlib-only core.
"""

from .core import (
    CONFIDENCE_RUBRIC,
    DEFAULT_CATEGORY_HALF_LIVES,
    DEFAULT_TIER_HALF_LIVES,
    Memory,
    Witness,
    suggest_confidence,
)

__all__ = [
    "CONFIDENCE_RUBRIC",
    "DEFAULT_CATEGORY_HALF_LIVES",
    "DEFAULT_TIER_HALF_LIVES",
    "Memory",
    "Witness",
    "suggest_confidence",
]
__version__ = "0.1.2"
