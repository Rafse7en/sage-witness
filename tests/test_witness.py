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
