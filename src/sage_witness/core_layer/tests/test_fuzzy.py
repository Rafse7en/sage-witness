#!/usr/bin/env python3
"""Unit tests for the v1.0 fuzzy read fallback.

Covers: exact-wins, fuzzy resolution of a rephrased key, below-threshold
refusal, tie refusal, contested verdicts never returned as current,
gate intactness, no pollution of stored records, consult_subject
unchanged, and the near-miss guard: pairs of close sibling keys stored
together; every query (exact or rephrased) must return its own verdict
or None, never the sibling. Bar for the guard: 0 false retrievals.

Run: python src/sage_witness/core_layer/tests/test_fuzzy.py   (exit 0 = all pass)
"""

from __future__ import annotations

import os
import sys

_SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from sage_witness.core_layer.verdict_store import VerdictStore  # noqa: E402

LITERAL = {"consulted": False, "literal": True}
CAPS = {1: None, 2: 40, 3: 40}

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("[PASS] {}".format(name))
    else:
        print("[FAIL] {} {}".format(name, detail))
        FAILURES.append(name)


def write(store, predicate, obj, value="+", tier=3, scope="global",
          scope_key=None):
    src = store.log.add("stmt: {} {}".format(predicate, obj))
    v, outcome = store.write_verdict(
        "Alex", predicate, obj, value, tier, src, LITERAL,
        scope=scope, authority="user-stated", scope_key=scope_key)
    assert outcome in ("written", "contested_pair"), outcome
    return v


def test_exact_wins():
    store = VerdictStore(tier_caps=CAPS)
    a = write(store, "likes", "spicy food", "+")
    write(store, "likes", "spicy drinks", "-")
    got = store.consult("neither", "Alex", "likes", "spicy food")
    check("exact-wins", got is not None and got["id"] == a["id"]
          and got["match"] == "exact" and got["match_score"] == 1.0,
          "got {}".format(got))
    check("exact-no-pollution", "match" not in store.get(a["id"])
          and "match_score" not in store.get(a["id"]))


def test_fuzzy_resolves_rephrased():
    store = VerdictStore(tier_caps=CAPS)
    w = write(store, "prefers", "aisle seat on flights over three hours")
    got = store.consult("neither", "Alex", "prefers",
                        "aisle seat on long flights")
    check("fuzzy-rephrased", got is not None and got["id"] == w["id"]
          and got["match"] == "fuzzy"
          and 0.55 <= got["match_score"] < 1.0,
          "got {}".format(got))
    store2 = VerdictStore(tier_caps=CAPS)
    w2 = write(store2, "home office door code is", "4815")
    got2 = store2.consult("neither", "Alex", "has",
                          "home office door code 4815")
    check("fuzzy-token-equal", got2 is not None and got2["id"] == w2["id"]
          and got2["match"] == "fuzzy" and got2["match_score"] == 1.0,
          "got {}".format(got2))


def test_below_threshold_refusal():
    store = VerdictStore(tier_caps=CAPS)
    write(store, "likes", "spicy drinks", "-")
    got = store.consult("neither", "Alex", "likes", "spicy food")
    check("below-threshold-refusal", got is None, "got {}".format(got))


def test_tie_refusal():
    store = VerdictStore(tier_caps=CAPS)
    write(store, "prefers", "mint tea over chamomile")
    write(store, "prefers", "mint tea over ginger")
    got = store.consult("neither", "Alex", "prefers", "mint tea")
    check("tie-refusal", got is None, "got {}".format(got))


def test_contested_never_current():
    store = VerdictStore(tier_caps=CAPS)
    initial = write(store, "prefers", "dark mode editors", "+")
    write(store, "prefers", "dark mode editors", "-")
    got = store.consult("neither", "Alex", "prefers",
                        "dark mode editors")
    check("contested-pair-consult-active",
          got is not None and got["value"] == "-"
          and got["status"] == "active",
          "got {}".format(got))
    # White-box: force a lone contested verdict (the store's invariants
    # normally prevent this); neither exact nor fuzzy may return it.
    store2 = VerdictStore(tier_caps=CAPS)
    lone = write(store2, "prefers", "mint tea", "+")
    write(store2, "likes", "green salads", "+")
    store2.verdicts[lone["id"]]["status"] = "contested"
    got2 = store2.consult("neither", "Alex", "prefers", "mint tea")
    got3 = store2.consult("neither", "Alex", "prefers",
                          "mint tea over chamomile")
    check("lone-contested-never-returned", got2 is None and got3 is None,
          "got {} / {}".format(got2, got3))
    check("contested-initial-id", initial["status"] == "contested")


def test_gate_and_subject_unchanged():
    store = VerdictStore(tier_caps=CAPS)
    write(store, "prefers", "aisle seat on flights over three hours")
    got = store.consult("stated", "Alex", "prefers",
                        "aisle seat on long flights")
    check("gate-still-closed", got is None and store.query_count == 0)
    rows = store.consult_subject("neither", "Alex")
    check("consult-subject-unannotated",
          len(rows) == 1 and "match" not in rows[0],
          "rows {}".format(rows))


def test_consult_context_fuzzy():
    store = VerdictStore(tier_caps=CAPS)
    w = write(store, "prefers", "detailed explanations", scope="conditional",
              scope_key="CyberSage architecture")
    write(store, "prefers", "short answers")
    got = store.consult_context("neither", "Alex", "prefers",
                                "very detailed explanations",
                                condition="CyberSage architecture")
    check("context-fuzzy-scoped", got is not None and got["id"] == w["id"]
          and got["match"] == "fuzzy", "got {}".format(got))
    # Fuzzy never crosses scope: a global-only query must not reach the
    # conditional verdict when a dissimilar global verdict is the pool.
    got2 = store.consult("neither", "Alex", "prefers",
                         "very detailed explanations")
    check("fuzzy-never-crosses-scope", got2 is None,
          "got {}".format(got2))


# (A_pred, A_obj, B_pred, B_obj, A'_pred, A'_obj, B'_pred, B'_obj)
NEAR_MISS = [
    ("likes", "spicy food", "likes", "spicy drinks",
     "likes", "spicy foods", "likes", "spicy drink"),
    ("prefers", "mint tea", "prefers", "green tea",
     "prefers", "mint teas", "prefers", "green teas"),
    ("wants", "weekly reports", "wants", "monthly reports",
     "wants", "report every week", "wants", "report every month"),
    ("prefers", "dark mode code editors", "prefers", "light mode code editors",
     "prefers", "dark mode in code editors", "prefers",
     "light mode in code editors"),
    ("likes", "lo-fi playlists during paperwork",
     "likes", "lo-fi playlists during driving",
     "likes", "lo-fi playlists while doing paperwork",
     "likes", "lo-fi playlists while driving"),
    ("takes", "coffee black, no sugar", "takes", "coffee with milk",
     "takes coffee", "black, no sugar", "takes", "coffee with milk and sugar"),
    ("prefers", "aisle seat on long flights",
     "prefers", "window seat on long flights",
     "prefers", "aisle seat on flights over three hours",
     "prefers", "window seat on flights over three hours"),
    ("wants", "same-day meeting summaries", "wants", "weekly meeting summaries",
     "wants meeting summaries", "sent the same day",
     "wants meeting summaries", "sent every week"),
    ("uses", "work email for CyberSage", "uses", "personal email for CyberSage",
     "uses", "his work email for CyberSage",
     "uses", "his personal email for CyberSage"),
    ("prefers", "morning contract review", "prefers", "evening contract review",
     "prefers to review contracts", "in the morning",
     "prefers to review contracts", "in the evening"),
    ("picks", "chocolate dessert", "picks", "fruit dessert",
     "always picks", "the chocolate dessert",
     "always picks", "the fruit dessert"),
    ("likes", "jazz records", "likes", "jazz radio",
     "likes", "jazz records on vinyl", "likes", "jazz radio in the car"),
]


def test_near_miss_guard():
    false_retrievals = 0
    queries = 0
    for (ap, ao, bp, bo, ap2, ao2, bp2, bo2) in NEAR_MISS:
        store = VerdictStore(tier_caps=CAPS)
        a = write(store, ap, ao, "+")
        b = write(store, bp, bo, "+")
        for pred, obj, own, sibling in (
                (ap, ao, a, b), (bp, bo, b, a),
                (ap2, ao2, a, b), (bp2, bo2, b, a)):
            queries += 1
            got = store.consult("neither", "Alex", pred, obj)
            if got is not None and got["id"] == sibling["id"]:
                false_retrievals += 1
                print("  false retrieval: query ({}, {}) returned "
                      "sibling {}".format(pred, obj, sibling["id"]))
    check("near-miss-guard ({} pairs, {} queries)".format(
        len(NEAR_MISS), queries), false_retrievals == 0,
        "{} false retrievals".format(false_retrievals))


def main() -> int:
    test_exact_wins()
    test_fuzzy_resolves_rephrased()
    test_below_threshold_refusal()
    test_tie_refusal()
    test_contested_never_current()
    test_gate_and_subject_unchanged()
    test_consult_context_fuzzy()
    test_near_miss_guard()
    print("-" * 70)
    if FAILURES:
        print("FAILED: {}".format(", ".join(FAILURES)))
        return 1
    print("all fuzzy tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
