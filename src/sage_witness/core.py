"""Sage Witness core: memory that carries its own doubt.

Local-first, stdlib-only. Storage is SQLite. No telemetry, no network.

Every memory is stamped with its source, a confidence score, timestamps,
a status, and links to memories it contradicts or supersedes. Recall is
not treated as truth: callers are expected to verify, and verify()
returns the receipts.

Confidence decay (the staleness rule)
-------------------------------------
A memory's effective confidence decays exponentially with age since it
was last verified:

    effective = confidence * 0.5 ** (age_days / half_life_days)

The default half-life is 30 days. Re-verifying a memory (mark_verified)
resets its clock. If a memory's effective confidence falls below 0.5
while its status is still "active", verify() marks it "stale".
Decay never deletes anything and never changes the stored confidence;
it only changes what verify() reports and whether status flips to stale.
"""

from __future__ import annotations

import math
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

STATUSES = ("active", "contradicted", "stale", "superseded")
STALE_THRESHOLD = 0.5
DEFAULT_HALF_LIFE_DAYS = 30.0

# Calibration defaults (Part 4.6): half-life by consequence tier or fact
# category (0.0 disables decay for durable hard constraints).
DEFAULT_TIER_HALF_LIVES: dict[int, float] = {
    1: 0.0,
    2: 30.0,
    3: 7.0,
}

DEFAULT_CATEGORY_HALF_LIVES: dict[str, float] = {
    "constraint": 0.0,
    "identity": 365.0,
    "decision": 60.0,
    "preference": 30.0,
    "status": 7.0,
    "ephemeral": 3.0,
}

# Source-tier confidence rubric: calibrated defaults for writer-stamped
# confidence so floats reflect evidence strength instead of clustering.
CONFIDENCE_RUBRIC: dict[str, float] = {
    "primary_source": 0.95,
    "user_confirmed": 0.95,
    "user_stated": 0.90,
    "tool_output": 0.85,
    "secondary_doc": 0.75,
    "model_inferred": 0.55,
    "unverified": 0.35,
}


def suggest_confidence(source_tier: str) -> float:
    """Return the calibrated default confidence for a named source tier."""
    if source_tier not in CONFIDENCE_RUBRIC:
        raise ValueError(
            f"unknown source_tier {source_tier!r}; expected one of "
            f"{tuple(CONFIDENCE_RUBRIC)}"
        )
    return CONFIDENCE_RUBRIC[source_tier]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


@dataclass
class Memory:
    id: str
    claim: str
    source: str
    confidence: float
    created_at: str
    last_verified_at: str | None
    status: str = "active"
    contradictions: list[str] = field(default_factory=list)
    supersedes: str | None = None
    superseded_by: str | None = None
    category: str | None = None
    tier: int | None = None
    source_tier: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "claim": self.claim,
            "source": self.source,
            "confidence": self.confidence,
            "created_at": self.created_at,
            "last_verified_at": self.last_verified_at,
            "status": self.status,
            "contradictions": list(self.contradictions),
            "supersedes": self.supersedes,
            "superseded_by": self.superseded_by,
            "category": self.category,
            "tier": self.tier,
            "source_tier": self.source_tier,
        }


class Witness:
    """A Sage Witness store backed by a single SQLite file (or memory)."""

    def __init__(self, db_path: str | Path = ":memory:",
                 half_life_days: float = DEFAULT_HALF_LIFE_DAYS,
                 tier_half_lives: dict[int, float] | None = None,
                 category_half_lives: dict[str, float] | None = None):
        if isinstance(half_life_days, bool) or not math.isfinite(float(half_life_days)):
            raise ValueError("half_life_days must be a finite number")
        self.db_path = str(db_path)
        self.half_life_days = float(half_life_days)
        self.tier_half_lives = dict(DEFAULT_TIER_HALF_LIVES)
        if tier_half_lives is not None:
            for k, v in tier_half_lives.items():
                if int(k) not in (1, 2, 3):
                    raise ValueError(f"invalid tier key: {k}")
                if isinstance(v, bool) or not math.isfinite(float(v)):
                    raise ValueError(f"invalid half-life for tier {k}: {v}")
                self.tier_half_lives[int(k)] = float(v)
        self.category_half_lives = dict(DEFAULT_CATEGORY_HALF_LIVES)
        if category_half_lives is not None:
            for k, v in category_half_lives.items():
                if not isinstance(k, str) or not k.strip():
                    raise ValueError("category key must be a non-empty string")
                if isinstance(v, bool) or not math.isfinite(float(v)):
                    raise ValueError(f"invalid half-life for category {k!r}: {v}")
                self.category_half_lives[k.strip().lower()] = float(v)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout = 5000")
        if self.db_path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self._init_schema()

    # -- lifecycle -----------------------------------------------------
    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                claim TEXT NOT NULL,
                source TEXT NOT NULL,
                confidence REAL NOT NULL,
                created_at TEXT NOT NULL,
                last_verified_at TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                supersedes TEXT,
                superseded_by TEXT,
                category TEXT,
                tier INTEGER,
                source_tier TEXT
            );
            CREATE TABLE IF NOT EXISTS contradictions (
                memory_id TEXT NOT NULL,
                contradicts_id TEXT NOT NULL,
                PRIMARY KEY (memory_id, contradicts_id)
            );
            """
        )
        # Transparently migrate pre-calibration SQLite files.
        cols = {
            r["name"]
            for r in self._conn.execute("PRAGMA table_info(memories)").fetchall()
        }
        for col, col_type in (
            ("category", "TEXT"),
            ("tier", "INTEGER"),
            ("source_tier", "TEXT"),
        ):
            if col not in cols:
                self._conn.execute(
                    f"ALTER TABLE memories ADD COLUMN {col} {col_type}"
                )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "Witness":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- internal helpers ----------------------------------------------
    def _load(self, memory_id: str) -> Memory | None:
        row = self._conn.execute(
            "SELECT * FROM memories WHERE id = ?", (memory_id,)
        ).fetchone()
        if row is None:
            return None
        links = self._conn.execute(
            "SELECT contradicts_id FROM contradictions WHERE memory_id = ?",
            (memory_id,),
        ).fetchall()
        return Memory(
            id=row["id"], claim=row["claim"], source=row["source"],
            confidence=row["confidence"], created_at=row["created_at"],
            last_verified_at=row["last_verified_at"], status=row["status"],
            contradictions=[r["contradicts_id"] for r in links],
            supersedes=row["supersedes"], superseded_by=row["superseded_by"],
            category=row["category"], tier=row["tier"],
            source_tier=row["source_tier"],
        )

    def _set_status(self, memory_id: str, status: str) -> None:
        if status not in STATUSES:
            raise ValueError(f"unknown status: {status}")
        self._conn.execute(
            "UPDATE memories SET status = ? WHERE id = ?", (status, memory_id)
        )
        self._conn.commit()

    def _link_contradiction(self, a: str, b: str) -> None:
        self._conn.executemany(
            "INSERT OR IGNORE INTO contradictions (memory_id, contradicts_id)"
            " VALUES (?, ?)",
            [(a, b), (b, a)],
        )
        self._conn.commit()

    def effective_half_life(self, memory: Memory) -> float:
        """Resolve decay half-life: category override -> tier override -> store default."""
        if memory.category is not None:
            cat = memory.category.strip().lower()
            if cat in self.category_half_lives:
                return self.category_half_lives[cat]
        if memory.tier is not None and memory.tier in self.tier_half_lives:
            return self.tier_half_lives[memory.tier]
        return self.half_life_days

    def effective_confidence(self, memory: Memory,
                              now: datetime | None = None) -> float:
        """Confidence after decay. See the module docstring for the rule."""
        now = now or _now()
        anchor = memory.last_verified_at or memory.created_at
        age_days = max(0.0, (now - _parse(anchor)).total_seconds() / 86400.0)
        half_life = self.effective_half_life(memory)
        if half_life <= 0:
            return memory.confidence
        return memory.confidence * (0.5 ** (age_days / half_life))

    def _validate_write_args(self, claim: str, source: str,
                             confidence: float | None,
                             category: str | None = None,
                             tier: int | None = None,
                             source_tier: str | None = None
                             ) -> tuple[float, str | None, int | None, str | None]:
        if not isinstance(claim, str) or not claim.strip():
            raise ValueError("claim must not be empty")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("source must not be empty: a memory without a"
                             " source has no receipts")
        norm_source_tier: str | None = None
        if source_tier is not None:
            suggest_confidence(source_tier)  # validates membership
            norm_source_tier = source_tier
        resolved_conf = (
            suggest_confidence(norm_source_tier)
            if confidence is None and norm_source_tier is not None
            else (0.8 if confidence is None else confidence)
        )
        if (isinstance(resolved_conf, bool)
                or not isinstance(resolved_conf, (int, float))
                or not math.isfinite(resolved_conf)
                or not 0.0 <= resolved_conf <= 1.0):
            raise ValueError("confidence must be between 0 and 1")
        norm_cat: str | None = None
        if category is not None:
            if not isinstance(category, str) or not category.strip():
                raise ValueError("category must be a non-empty string or None")
            norm_cat = category.strip().lower()
        if tier is not None:
            if isinstance(tier, bool) or tier not in (1, 2, 3):
                raise ValueError("tier must be 1, 2, or 3")
        return float(resolved_conf), norm_cat, tier, norm_source_tier

    # -- operations ------------------------------------------------------
    def remember(self, claim: str, source: str,
                 confidence: float | None = None,
                 supersedes: str | None = None,
                 now: datetime | None = None,
                 category: str | None = None,
                 tier: int | None = None,
                 source_tier: str | None = None) -> Memory:
        """Store a new memory, stamped with source and confidence."""
        resolved_conf, norm_cat, norm_tier, norm_source_tier = (
            self._validate_write_args(
                claim, source, confidence,
                category=category, tier=tier, source_tier=source_tier,
            )
        )
        now = now or _now()
        memory_id = uuid.uuid4().hex[:16]
        with self._lock:
            if supersedes is not None and self._load(supersedes) is None:
                raise KeyError(f"cannot supersede unknown memory: {supersedes}")
            with self._conn:
                self._conn.execute(
                    "INSERT INTO memories (id, claim, source, confidence,"
                    " created_at, last_verified_at, status, supersedes,"
                    " superseded_by, category, tier, source_tier)"
                    " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, NULL, ?, ?, ?)",
                    (memory_id, claim, source, resolved_conf,
                     _iso(now), _iso(now), supersedes,
                     norm_cat, norm_tier, norm_source_tier),
                )
                if supersedes is not None:
                    self._conn.execute(
                        "UPDATE memories SET superseded_by = ?,"
                        " status = 'superseded' WHERE id = ?",
                        (memory_id, supersedes),
                    )
            return self._load(memory_id)

    def recall(self, query: str = "",
               now: datetime | None = None) -> list[Memory]:
        """Return memories whose claim matches any term in the query.

        An empty query returns all memories. Results are ordered by
        effective (decayed) confidence, highest first. Recall returns
        memories of every status, including contradicted and superseded
        ones: hiding them would be the silent-overwrite failure this
        library exists to prevent. Callers should check status, or call
        verify() before asserting a recalled claim as fact.
        """
        with self._lock:
            rows = self._conn.execute("SELECT id FROM memories").fetchall()
            memories = [self._load(r["id"]) for r in rows]
        if query and query.strip():
            tokens = [t.lower() for t in query.split()]
            terms = [t for t in tokens if len(t) > 2] or tokens
            memories = [
                m for m in memories
                if any(t in m.claim.lower() for t in terms)
            ]
        now = now or _now()
        memories.sort(key=lambda m: self.effective_confidence(m, now),
                      reverse=True)
        return memories

    def verify(self, memory_id: str, now: datetime | None = None) -> dict:
        """The "is this still true?" check.

        Returns status, decayed confidence, age, contradictions with
        their claims and sources, and a receipts dict (the source chain).
        A memory is reported still true only if it is active and its
        effective confidence is at or above the stale threshold.
        """
        now = now or _now()
        with self._lock:
            memory = self._load(memory_id)
            if memory is None:
                raise KeyError(f"unknown memory: {memory_id}")
            effective = self.effective_confidence(memory, now)
            status = memory.status
            if status == "active" and effective < STALE_THRESHOLD:
                status = "stale"
                self._set_status(memory_id, "stale")
                memory = self._load(memory_id)
            anchor = memory.last_verified_at or memory.created_at
            age_days = max(0.0, (now - _parse(anchor)).total_seconds() / 86400.0)
            contradictions = []
            for other_id in memory.contradictions:
                other = self._load(other_id)
                if other is not None:
                    contradictions.append(other.to_dict())
            return {
                "id": memory.id,
                "claim": memory.claim,
                "status": status,
                "is_still_true": status == "active"
                                   and effective >= STALE_THRESHOLD,
                "original_confidence": memory.confidence,
                "effective_confidence": round(effective, 4),
                "age_days_since_verified": round(age_days, 2),
                "half_life_days": self.effective_half_life(memory),
                "category": memory.category,
                "tier": memory.tier,
                "source_tier": memory.source_tier,
                "contradictions": contradictions,
                "supersedes": memory.supersedes,
                "superseded_by": memory.superseded_by,
                "receipts": {
                    "source": memory.source,
                    "created_at": memory.created_at,
                    "last_verified_at": memory.last_verified_at,
                },
            }

    def mark_verified(self, memory_id: str,
                      now: datetime | None = None) -> Memory:
        """Re-verify a memory against its source: resets the decay clock
        and restores a stale memory to active."""
        with self._lock:
            memory = self._load(memory_id)
            if memory is None:
                raise KeyError(f"unknown memory: {memory_id}")
            now = now or _now()
            new_status = "active" if memory.status == "stale" else memory.status
            with self._conn:
                self._conn.execute(
                    "UPDATE memories SET last_verified_at = ?, status = ?"
                    " WHERE id = ?",
                    (_iso(now), new_status, memory_id),
                )
            return self._load(memory_id)

    def contradict(self, new_claim: str, source: str,
                   confidence: float | None,
                   contradicts_id: str,
                   now: datetime | None = None,
                   category: str | None = None,
                   tier: int | None = None,
                   source_tier: str | None = None) -> Memory:
        """Record a claim that conflicts with an existing memory.

        The old memory is NOT overwritten or deleted. It is flagged
        "contradicted", the new memory is stored as active, and the two
        are linked in both directions so either one, when verified,
        surfaces the conflict with receipts.
        """
        resolved_conf, norm_cat, norm_tier, norm_source_tier = (
            self._validate_write_args(
                new_claim, source, confidence,
                category=category, tier=tier, source_tier=source_tier,
            )
        )
        now = now or _now()
        memory_id = uuid.uuid4().hex[:16]
        with self._lock:
            old = self._load(contradicts_id)
            if old is None:
                raise KeyError(f"cannot contradict unknown memory: {contradicts_id}")
            with self._conn:
                self._conn.execute(
                    "INSERT INTO memories (id, claim, source, confidence,"
                    " created_at, last_verified_at, status, supersedes,"
                    " superseded_by, category, tier, source_tier)"
                    " VALUES (?, ?, ?, ?, ?, ?, 'active', NULL, NULL, ?, ?, ?)",
                    (memory_id, new_claim, source, resolved_conf,
                     _iso(now), _iso(now),
                     norm_cat, norm_tier, norm_source_tier),
                )
                self._conn.executemany(
                    "INSERT OR IGNORE INTO contradictions"
                    " (memory_id, contradicts_id) VALUES (?, ?)",
                    [(memory_id, contradicts_id), (contradicts_id, memory_id)],
                )
                self._conn.execute(
                    "UPDATE memories SET status = 'contradicted' WHERE id = ?",
                    (contradicts_id,),
                )
            return self._load(memory_id)

    def forget(self, memory_id: str) -> bool:
        """Delete a memory, its contradiction links, and supersede refs.
        Returns True if a memory was removed."""
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "DELETE FROM memories WHERE id = ?", (memory_id,)
                )
                self._conn.execute(
                    "DELETE FROM contradictions WHERE memory_id = ?"
                    " OR contradicts_id = ?",
                    (memory_id, memory_id),
                )
                self._conn.execute(
                    "UPDATE memories SET superseded_by = NULL"
                    " WHERE superseded_by = ?",
                    (memory_id,),
                )
                self._conn.execute(
                    "UPDATE memories SET supersedes = NULL"
                    " WHERE supersedes = ?",
                    (memory_id,),
                )
            return cur.rowcount > 0

    def get(self, memory_id: str) -> Memory | None:
        with self._lock:
            return self._load(memory_id)
