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

import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

STATUSES = ("active", "contradicted", "stale", "superseded")
STALE_THRESHOLD = 0.5
DEFAULT_HALF_LIFE_DAYS = 30.0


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
        }


class Witness:
    """A Sage Witness store backed by a single SQLite file (or memory)."""

    def __init__(self, db_path: str | Path = ":memory:",
                 half_life_days: float = DEFAULT_HALF_LIFE_DAYS):
        self.db_path = str(db_path)
        self.half_life_days = float(half_life_days)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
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
                superseded_by TEXT
            );
            CREATE TABLE IF NOT EXISTS contradictions (
                memory_id TEXT NOT NULL,
                contradicts_id TEXT NOT NULL,
                PRIMARY KEY (memory_id, contradicts_id)
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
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

    def effective_confidence(self, memory: Memory,
                              now: datetime | None = None) -> float:
        """Confidence after decay. See the module docstring for the rule."""
        now = now or _now()
        anchor = memory.last_verified_at or memory.created_at
        age_days = max(0.0, (now - _parse(anchor)).total_seconds() / 86400.0)
        if self.half_life_days <= 0:
            return memory.confidence
        return memory.confidence * (0.5 ** (age_days / self.half_life_days))

    # -- operations ------------------------------------------------------
    def remember(self, claim: str, source: str, confidence: float = 0.8,
                 supersedes: str | None = None,
                 now: datetime | None = None) -> Memory:
        """Store a new memory, stamped with source and confidence."""
        if not claim or not claim.strip():
            raise ValueError("claim must not be empty")
        if not source or not source.strip():
            raise ValueError("source must not be empty: a memory without a"
                             " source has no receipts")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        now = now or _now()
        memory_id = uuid.uuid4().hex[:16]
        self._conn.execute(
            "INSERT INTO memories (id, claim, source, confidence, created_at,"
            " last_verified_at, status, supersedes, superseded_by)"
            " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, NULL)",
            (memory_id, claim, source, confidence, _iso(now), _iso(now),
             supersedes),
        )
        self._conn.commit()
        if supersedes is not None:
            old = self._load(supersedes)
            if old is None:
                raise KeyError(f"cannot supersede unknown memory: {supersedes}")
            self._conn.execute(
                "UPDATE memories SET superseded_by = ?, status = 'superseded'"
                " WHERE id = ?",
                (memory_id, supersedes),
            )
            self._conn.commit()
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
        rows = self._conn.execute("SELECT id FROM memories").fetchall()
        memories = [self._load(r["id"]) for r in rows]
        if query and query.strip():
            terms = [t.lower() for t in query.split() if len(t) > 2]
            if terms:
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
            "half_life_days": self.half_life_days,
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
        memory = self._load(memory_id)
        if memory is None:
            raise KeyError(f"unknown memory: {memory_id}")
        now = now or _now()
        self._conn.execute(
            "UPDATE memories SET last_verified_at = ? WHERE id = ?",
            (_iso(now), memory_id),
        )
        self._conn.commit()
        if memory.status == "stale":
            self._set_status(memory_id, "active")
        return self._load(memory_id)

    def contradict(self, new_claim: str, source: str, confidence: float,
                   contradicts_id: str,
                   now: datetime | None = None) -> Memory:
        """Record a claim that conflicts with an existing memory.

        The old memory is NOT overwritten or deleted. It is flagged
        "contradicted", the new memory is stored as active, and the two
        are linked in both directions so either one, when verified,
        surfaces the conflict with receipts.
        """
        old = self._load(contradicts_id)
        if old is None:
            raise KeyError(f"cannot contradict unknown memory: {contradicts_id}")
        new_memory = self.remember(new_claim, source, confidence, now=now)
        self._link_contradiction(new_memory.id, contradicts_id)
        self._set_status(contradicts_id, "contradicted")
        return self._load(new_memory.id)

    def forget(self, memory_id: str) -> bool:
        """Delete a memory and its contradiction links. Returns True if
        a memory was removed."""
        cur = self._conn.execute(
            "DELETE FROM memories WHERE id = ?", (memory_id,)
        )
        self._conn.execute(
            "DELETE FROM contradictions WHERE memory_id = ?"
            " OR contradicts_id = ?",
            (memory_id, memory_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def get(self, memory_id: str) -> Memory | None:
        return self._load(memory_id)
