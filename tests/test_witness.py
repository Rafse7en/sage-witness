"""Tests for the Sage Witness core. Stdlib + pytest only."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sage_witness import Witness  # noqa: E402
from sage_witness.mcp_server import TOOLS  # noqa: E402

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def witness():
    store = Witness(":memory:", half_life_days=30.0)
    yield store
    store.close()


def test_remember_stamps_source_confidence_and_status(witness):
    m = witness.remember("The deploy target is nexus-01",
                         source="runbook v1", confidence=0.9, now=T0)
    assert m.claim == "The deploy target is nexus-01"
    assert m.source == "runbook v1"
    assert m.confidence == 0.9
    assert m.status == "active"
    assert m.created_at == T0.isoformat()


def test_remember_requires_a_source(witness):
    with pytest.raises(ValueError):
        witness.remember("A fact with no receipts", source="", now=T0)


def test_remember_rejects_out_of_range_confidence(witness):
    with pytest.raises(ValueError):
        witness.remember("Too sure", source="guess", confidence=1.5, now=T0)


def test_recall_matches_query_terms(witness):
    witness.remember("The deploy target is nexus-01", source="runbook v1",
                     now=T0)
    witness.remember("The standup is at 9am", source="team calendar",
                     now=T0)
    hits = witness.recall("deploy target", now=T0)
    assert len(hits) == 1
    assert "nexus-01" in hits[0].claim


def test_verify_fresh_memory_is_still_true(witness):
    m = witness.remember("The API base URL is internal",
                         source="service README", confidence=0.9, now=T0)
    result = witness.verify(m.id, now=T0 + timedelta(days=1))
    assert result["is_still_true"] is True
    assert result["status"] == "active"
    assert result["receipts"]["source"] == "service README"


def test_verify_decays_confidence_and_marks_stale(witness):
    m = witness.remember("The cache TTL is 60 seconds",
                         source="config file", confidence=0.9, now=T0)
    # 60 days at a 30 day half-life: 0.9 * 0.25 = 0.225, below the 0.5
    # stale threshold.
    result = witness.verify(m.id, now=T0 + timedelta(days=60))
    assert result["effective_confidence"] == pytest.approx(0.225)
    assert result["status"] == "stale"
    assert result["is_still_true"] is False
    assert witness.get(m.id).status == "stale"


def test_mark_verified_resets_decay(witness):
    m = witness.remember("The cache TTL is 60 seconds",
                         source="config file", confidence=0.9, now=T0)
    witness.verify(m.id, now=T0 + timedelta(days=60))
    witness.mark_verified(m.id, now=T0 + timedelta(days=60))
    result = witness.verify(m.id, now=T0 + timedelta(days=61))
    assert result["status"] == "active"
    assert result["is_still_true"] is True


def test_contradict_flags_old_memory_instead_of_overwriting(witness):
    old = witness.remember("The deploy target is nexus-01",
                           source="runbook v1", confidence=0.9, now=T0)
    new = witness.contradict("The deploy target is nexus-02",
                             source="runbook v2", confidence=0.95,
                             contradicts_id=old.id,
                             now=T0 + timedelta(days=10))
    old_after = witness.get(old.id)
    assert old_after is not None  # still stored, not overwritten or deleted
    assert old_after.status == "contradicted"
    assert new.id in old_after.contradictions
    assert old.id in new.contradictions

    result = witness.verify(old.id, now=T0 + timedelta(days=10))
    assert result["is_still_true"] is False
    assert result["status"] == "contradicted"
    assert result["contradictions"][0]["claim"] == \
        "The deploy target is nexus-02"
    assert result["contradictions"][0]["source"] == "runbook v2"


def test_supersede_marks_old_memory(witness):
    old = witness.remember("The meeting is on Monday", source="invite v1",
                           now=T0)
    new = witness.remember("The meeting is on Tuesday", source="invite v2",
                           supersedes=old.id, now=T0)
    assert witness.get(old.id).status == "superseded"
    assert witness.get(old.id).superseded_by == new.id
    assert new.supersedes == old.id


def test_forget_removes_memory(witness):
    m = witness.remember("Temporary note", source="scratchpad", now=T0)
    assert witness.forget(m.id) is True
    assert witness.get(m.id) is None
    assert witness.forget(m.id) is False


def test_verify_unknown_memory_raises(witness):
    with pytest.raises(KeyError):
        witness.verify("does-not-exist", now=T0)


def test_mcp_tool_layer_delegates_to_core(witness):
    stored = TOOLS["witness_remember"](witness, "The queue is named jobs",
                                       "infra doc", 0.7)
    hits = TOOLS["witness_recall"](witness, "queue")
    assert hits[0]["id"] == stored["id"]
    result = TOOLS["witness_verify"](witness, stored["id"])
    assert result["receipts"]["source"] == "infra doc"


def test_mcp_mark_verified_resets_decay_and_clears_stale(witness):
    stored = TOOLS["witness_remember"](witness, "The cache TTL is 60 seconds",
                                       "config file", 0.9)
    # Age the memory past the stale threshold using the core clock.
    later = datetime.now(timezone.utc) + timedelta(days=60)
    aged = witness.verify(stored["id"], now=later)
    assert aged["status"] == "stale"
    assert aged["is_still_true"] is False

    updated = TOOLS["witness_mark_verified"](witness, stored["id"])
    assert updated["status"] == "active"
    assert updated["last_verified_at"] is not None

    result = TOOLS["witness_verify"](witness, stored["id"])
    assert result["status"] == "active"
    assert result["is_still_true"] is True
    assert result["effective_confidence"] > 0.85


def test_mcp_forget_removes_memory_from_recall(witness):
    stored = TOOLS["witness_remember"](witness, "Temporary note",
                                       "scratchpad", 0.8)
    assert any(h["id"] == stored["id"]
               for h in TOOLS["witness_recall"](witness, "Temporary"))

    assert TOOLS["witness_forget"](witness, stored["id"]) is True
    assert witness.get(stored["id"]) is None
    assert all(h["id"] != stored["id"]
               for h in TOOLS["witness_recall"](witness, "Temporary"))
    assert TOOLS["witness_forget"](witness, stored["id"]) is False


def test_remember_unknown_supersedes_is_atomic(witness):
    with pytest.raises(KeyError):
        witness.remember("Replacement fact", source="doc v2",
                         supersedes="missing-id", now=T0)
    assert witness.recall("", now=T0) == []


def test_recall_handles_short_query_terms(witness):
    witness.remember("API moved to v2", source="changelog", now=T0)
    witness.remember("Standup is at 9am", source="calendar", now=T0)
    hits = witness.recall("v2", now=T0)
    assert len(hits) == 1
    assert hits[0].claim == "API moved to v2"


def test_forget_clears_supersede_references(witness):
    old = witness.remember("Meeting Monday", source="invite v1", now=T0)
    new = witness.remember("Meeting Tuesday", source="invite v2",
                           supersedes=old.id, now=T0)
    assert witness.forget(new.id) is True
    assert witness.get(old.id).superseded_by is None


def test_rejects_nan_and_bool_numbers(witness):
    with pytest.raises(ValueError):
        witness.remember("NaN test", source="src", confidence=float("nan"),
                         now=T0)
    with pytest.raises(ValueError):
        witness.remember("Bool test", source="src", confidence=True, now=T0)
    with pytest.raises(ValueError):
        Witness(":memory:", half_life_days=float("nan"))


def test_file_persistence_and_multithreaded_access(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    db = tmp_path / "witness.db"
    with Witness(db) as store:
        def write_one(i: int) -> str:
            m = store.remember(f"Service shard-{i} active",
                               source=f"doc-{i}", confidence=0.9, now=T0)
            return store.verify(m.id, now=T0)["id"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(write_one, range(20)))
        assert len(set(ids)) == 20

    with Witness(db) as reopened:
        assert len(reopened.recall("shard", now=T0)) == 20


def test_per_tier_and_per_category_half_lives(witness):
    t1 = witness.remember("Allergic to penicillin", source="medical note",
                          confidence=0.95, tier=1, now=T0)
    t3 = witness.remember("Prefer quiet playlist today", source="chat",
                          confidence=0.9, tier=3, now=T0)
    eph = witness.remember("Staging port is 8081", source="terminal",
                           confidence=0.9, category="ephemeral", now=T0)

    # After 10 days: Tier 1 (half-life 0) does not decay; Tier 3 (7d) and
    # ephemeral (3d) decay below the 0.5 stale threshold.
    later = T0 + timedelta(days=10)
    assert witness.verify(t1.id, now=later)["is_still_true"] is True
    assert witness.verify(t1.id, now=later)["effective_confidence"] == pytest.approx(0.95)
    assert witness.verify(t3.id, now=later)["status"] == "stale"
    assert witness.verify(eph.id, now=later)["status"] == "stale"


def test_confidence_rubric_defaults_and_legacy_db_migration(tmp_path):
    import sqlite3
    from sage_witness import CONFIDENCE_RUBRIC, suggest_confidence

    assert suggest_confidence("user_stated") == CONFIDENCE_RUBRIC["user_stated"]
    assert suggest_confidence("model_inferred") < suggest_confidence("user_stated")

    # Simulate an older v0.1.0 database without category/tier/source_tier columns.
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE memories (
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
        CREATE TABLE contradictions (
            memory_id TEXT NOT NULL,
            contradicts_id TEXT NOT NULL,
            PRIMARY KEY (memory_id, contradicts_id)
        );
        INSERT INTO memories VALUES (
            'legacy01', 'Legacy fact', 'old doc', 0.9,
            '2026-01-01T12:00:00+00:00', '2026-01-01T12:00:00+00:00',
            'active', NULL, NULL
        );
        """
    )
    conn.commit()
    conn.close()

    with Witness(legacy_db) as migrated:
        old = migrated.get("legacy01")
        assert old is not None and old.tier is None and old.category is None
        m = migrated.remember("Inferred preference", source="session log",
                              source_tier="model_inferred", category="preference",
                              now=T0)
        assert m.confidence == pytest.approx(CONFIDENCE_RUBRIC["model_inferred"])
        assert m.source_tier == "model_inferred"
        assert m.category == "preference"


def test_mcp_unified_verdict_tools():
    from sage_witness.mcp_server import VERDICT_TOOLS
    from sage_witness.verdict_bridge import V2VerdictStore

    vstore = V2VerdictStore()
    res = VERDICT_TOOLS["witness_log_verdict"](
        vstore, "Alex", "prefers", "the dark theme", "+", 2,
        "Alex said: prefer the dark theme.", authority="user-stated",
    )
    assert res["outcome"] == "written"
    vid = res["verdict"]["id"]

    # Gate closed on confident state.
    gated = VERDICT_TOOLS["witness_consult"](
        vstore, "stated", "Alex", "prefers", "dark theme"
    )
    assert gated["mode"] == "closed" and gated["verdict"] is None

    # Gate open resolves via v2 canonicalization.
    hit = VERDICT_TOOLS["witness_consult"](
        vstore, "neither", "Alex", "prefers", "dark theme"
    )
    assert hit["verdict"]["id"] == vid and hit["match"] == "canonical"

    prof = VERDICT_TOOLS["witness_profile"](vstore, "neither", "Alex")
    assert "Alex prefers the dark theme: +" in prof["rendered"]

    prov = VERDICT_TOOLS["witness_verdict_provenance"](vstore, vid)
    assert prov["primary_log"]["text"] == "Alex said: prefer the dark theme."


def test_reproducible_benchmark_passes():
    import subprocess
    bench = Path(__file__).resolve().parent.parent / "benchmarks" / "compare.py"
    proc = subprocess.run(
        [sys.executable, str(bench), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    import json
    data = json.loads(proc.stdout)
    assert data["stale_detection"]["sage_witness"] == 10
    assert data["contradiction_with_receipts"]["sage_witness"] == 10
    assert data["sarcasm_leaked_above_tier3"]["sage_witness"] == 0
    assert data["anti_echo_blocked"]["sage_witness"] == 10
    assert data["gate_unnecessary_consults"]["sage_witness"] == 0
    assert (data["retrieval_tokens_20_queries"]["sage_witness"]
            < data["retrieval_tokens_20_queries"]["naive_rag"])
