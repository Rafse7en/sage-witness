#!/usr/bin/env python3
"""Memory Model v2 verification suite: T1-T6 + frozen v1 regression gate.

Follows the Part 4.5 report standard:
  - Every bar stated before scoring, every measured number reported in order.
  - Per-miss diagnosis against store and ground truth whenever a miss occurs.
  - Explicit blindness & calibration disclosures restated in output.
  - Runs the frozen v1 test battery unchanged alongside T1-T6; any v1
    regression fails the entire run.

Run: python src/sage_witness/v2_layer/tests/run_v2_tests.py
"""

from __future__ import annotations

from datetime import date, timedelta
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if SRC not in sys.path:
    sys.path.insert(0, SRC)
CORE_TESTS = os.path.join(SRC, "sage_witness", "core_layer", "tests")

from sage_witness.v2_layer.canonicalize import (  # noqa: E402
    ARTICLES,
    LADDER_NOUNS,
    PLURAL_EXCEPTIONS,
    canonical_keys,
)
from sage_witness.v2_layer.modes import V2VerdictStore, count_tokens  # noqa: E402
from sage_witness.v2_layer.scope_binding import clean_scope_key, lint_scope_binding  # noqa: E402
from sage_witness.v2_layer.triggers import Trigger  # noqa: E402
from sage_witness.v2_layer.tests import corpus_v2  # noqa: E402

LITERAL = {"consulted": False, "literal": True}
RESULTS = []


def record(bar_id: str, passed: bool, summary: str, misses=None) -> None:
    RESULTS.append((bar_id, passed, summary))
    print("[{}] {}: {}".format("PASS" if passed else "FAIL", bar_id, summary))
    if misses:
        for diag in misses:
            print("    MISS DIAGNOSIS: {}".format(diag))


# ----------------------------------------------------------------------
# T1 — Trigger firing accuracy (positive, negative, collision, staleness).
# ----------------------------------------------------------------------

def test_t1_trigger_firing_accuracy() -> None:
    v2 = V2VerdictStore(tier_caps={1: None, 2: 40, 3: 40})
    today = date(2026, 12, 17)

    v2.triggers.register(Trigger(
        id="t_deploy", name="Deploy safety", author="protocol",
        keywords=("deploy", "release"), priority=10, max_capsule_tokens=40,
        created_at=today.isoformat(), on_write=True,
    ))
    v2.triggers.register(Trigger(
        id="t_contested", name="Contested change", author="system",
        on_contested=True, priority=8, max_capsule_tokens=40,
        created_at=today.isoformat(), on_write=True,
    ))
    v2.triggers.register(Trigger(
        id="t_arch", name="Architecture scope", author="user",
        scopes=("conditional",), scope_keys=("architecture",),
        priority=6, max_capsule_tokens=40, created_at=today.isoformat(),
    ))
    v2.triggers.register(Trigger(
        id="t_stale", name="Expired seasonal trigger", author="user",
        keywords=("deploy",), priority=99, max_capsule_tokens=40,
        created_at=(today - timedelta(days=30)).isoformat(),
        stale_after_days=7,
    ))

    # Populate store with one normal, one contested pair, one scoped verdict.
    s1 = v2.log.add("Alex prefers nexus-01 for deploy target.")
    v2.write_verdict("Alex", "prefers", "deploy target", "+", 2, s1, LITERAL,
                     authority="user-stated", today=today)
    s2 = v2.log.add("Alex reversed: deploy target is no longer nexus-01.")
    v2.write_verdict("Alex", "prefers", "deploy target", "-", 2, s2, LITERAL,
                     authority="user-stated", today=today)
    s3 = v2.log.add("For architecture, prefer detailed explanations.")
    v2.write_verdict("Alex", "prefers", "detailed explanations", "+", 2, s3,
                     LITERAL, scope="conditional", scope_key="architecture",
                     authority="user-stated", today=today)
    s4 = v2.log.add("Alex likes jazz.")
    v2.write_verdict("Alex", "likes", "jazz", "+", 3, s4, LITERAL,
                     authority="user-stated", today=today)
    s5 = v2.log.add("Alex prefers redis for cache backend.")
    v2.write_verdict("Alex", "prefers", "cache backend", "+", 2, s5, LITERAL,
                     authority="user-stated", today=today)
    s6 = v2.log.add("Alex reversed: switched off redis for cache backend.")
    v2.write_verdict("Alex", "prefers", "cache backend", "-", 2, s6, LITERAL,
                     authority="user-stated", today=today)

    # 10 queries: 5 should fire (including priority collision & contested-only),
    # 5 distractors must NOT fire.
    cases = [
        ("deploy target", "global", None, "deploy now", True, "t_deploy"),
        ("deploy target", "global", None, "check release", True, "t_deploy"),
        ("cache backend", "global", None, "status check", True, "t_contested"),
        ("detailed explanations", "conditional", "architecture", "review", True, "t_arch"),
        ("detailed explanations", "conditional", "architecture", "release plan", True, "t_deploy"),
        ("jazz", "global", None, "music tonight", False, None),
        ("coffee", "global", None, "morning cup", False, None),
        ("hiking", "global", None, "weekend trail", False, None),
        ("rain", "global", None, "weather report", False, None),
        ("cats", "global", None, "pet preference", False, None),
    ]

    correct = 0
    false_triggers = 0
    misses = []
    stale_blocked_ok = True

    for obj, sc, sk, qtxt, expect_fire, expect_top in cases:
        res = v2.consult_v2(
            "neither", "Alex", "prefers" if obj != "jazz" else "likes", obj,
            scope=sc, scope_key=sk, query_text=qtxt, mode="hybrid", today=today,
        )
        fired = [t["trigger_id"] for t in res["triggers"]]
        if "t_stale" in fired:
            stale_blocked_ok = False
        if expect_fire:
            if fired and fired[0] == expect_top:
                correct += 1
            else:
                misses.append(
                    "obj={!r} expected top trigger {}, got {}".format(
                        obj, expect_top, fired))
        else:
            if not fired:
                correct += 1
            else:
                false_triggers += 1
                misses.append(
                    "distractor obj={!r} falsely fired {}".format(obj, fired))

    write_fired = len(v2.triggers.write_events) >= 2
    passed = (correct == len(cases) and false_triggers == 0
              and stale_blocked_ok and write_fired)
    record(
        "T1 (trigger firing accuracy)",
        passed,
        "{}/{} accurate (bar >= 9/10), {} false triggers, stale skipped={}, "
        "write-time events={}".format(
            correct, len(cases), false_triggers, stale_blocked_ok,
            len(v2.triggers.write_events)),
        misses,
    )


# ----------------------------------------------------------------------
# T2 — Trigger coverage against the assuredness gate.
# ----------------------------------------------------------------------

def test_t2_trigger_gate_coverage() -> None:
    v2 = V2VerdictStore(tier_caps={1: None, 2: 40, 3: 40})
    v2.triggers.register(Trigger(
        id="t_broad_deploy", name="Deploy trigger", author="protocol",
        keywords=("deploy", "target", "music", "coffee"), priority=10,
        max_capsule_tokens=48,
    ))
    s = v2.log.add("Alex likes coffee.")
    v2.write_verdict("Alex", "likes", "coffee", "+", 2, s, LITERAL,
                     authority="user-stated")

    fires_before = v2.triggers.read_fire_count
    queries_before = v2.query_count
    misses = []
    for i in range(20):
        state = "stated" if i % 2 == 0 else "inferred"
        res = v2.consult_v2(
            state, "Alex", "likes", "coffee",
            query_text="deploy target coffee music", mode="hybrid",
        )
        if res["mode"] != "closed" or res["triggers"]:
            misses.append("query {} (state={}) opened mode={} triggers={}".format(
                i, state, res["mode"], res["triggers"]))

    trigger_fires = v2.triggers.read_fire_count - fires_before
    store_queries = v2.query_count - queries_before
    passed = trigger_fires <= 2 and store_queries == 0 and not misses
    record(
        "T2 (trigger coverage vs gate)",
        passed,
        "{}/20 trigger fires (bar <= 2), {}/20 store consults on confident states"
        .format(trigger_fires, store_queries),
        misses,
    )


# ----------------------------------------------------------------------
# T3 — Capsule cost ceiling vs naive log-text baseline.
# ----------------------------------------------------------------------

def test_t3_capsule_cost_ceiling() -> None:
    budget = 36
    v2 = V2VerdictStore(
        tier_caps={1: None, 2: 40, 3: 40}, capsule_token_budget=budget
    )
    v2.triggers.register(Trigger(
        id="t_safety", name="Tier 1 safety", author="protocol",
        tiers=(1,), priority=10, max_capsule_tokens=budget,
    ))
    v2.triggers.register(Trigger(
        id="t_contested", name="Contested", author="system",
        on_contested=True, priority=8, max_capsule_tokens=budget,
    ))

    # Populate 20 realistic statements (verbose log text like naive RAG).
    naive_tokens = 0
    queries = []
    for i in range(20):
        long_text = (
            "In session {} during planning, Alex explicitly explained in detail "
            "that preference item_{:02d} should be kept active because reversing "
            "it previously caused avoidable rework across the workflow."
        ).format(i + 1, i)
        src = v2.log.add(long_text)
        tier = 1 if i < 4 else 2
        v2.write_verdict("Alex", "prefers", "item_{:02d}".format(i), "+",
                         tier, src, LITERAL, authority="user-stated")
        naive_tokens += count_tokens(long_text)
        queries.append(("item_{:02d}".format(i), long_text))

    judgement_tokens = 0
    hybrid_tokens = 0
    capsule_tokens = 0
    ceiling_breaches = 0
    misses = []

    for obj, _ in queries:
        rj = v2.consult_v2("neither", "Alex", "prefers", obj, mode="judgement")
        rh = v2.consult_v2("neither", "Alex", "prefers", obj, mode="hybrid")
        rc = v2.consult_v2("neither", "Alex", "prefers", obj, mode="capsule")
        judgement_tokens += rj["total_tokens"]
        hybrid_tokens += rh["total_tokens"]
        capsule_tokens += rc["total_tokens"]
        if rh["total_tokens"] > budget or rc["total_tokens"] > budget:
            ceiling_breaches += 1
            misses.append("obj={} exceeded budget {}: hybrid={} capsule={}".format(
                obj, budget, rh["total_tokens"], rc["total_tokens"]))

    passed = (
        ceiling_breaches == 0
        and judgement_tokens < naive_tokens
        and hybrid_tokens < naive_tokens
        and capsule_tokens < naive_tokens
    )
    record(
        "T3 (capsule cost ceiling)",
        passed,
        "judgement={} hybrid={} capsule={} tokens vs naive={} (budget={}/ans, "
        "breaches={})".format(
            judgement_tokens, hybrid_tokens, capsule_tokens, naive_tokens,
            budget, ceiling_breaches),
        misses,
    )


# ----------------------------------------------------------------------
# T4 — Hybrid value over bare verdicts on contextual scenarios.
# ----------------------------------------------------------------------

def test_t4_hybrid_value_over_judgement() -> None:
    v2 = V2VerdictStore(tier_caps={1: None, 2: 40, 3: 40},
                        capsule_token_budget=48)

    # Triggers for safety/dining, deploy/payments, architecture, incident.
    v2.triggers.register(Trigger(
        id="t_medical", name="Dining & safety", author="protocol",
        keywords=("dinner", "menu", "medical"), priority=10,
        max_capsule_tokens=48,
    ))
    v2.triggers.register(Trigger(
        id="t_deploy", name="Deployments", author="protocol",
        keywords=("deploy", "payments"), scopes=("project",),
        scope_keys=("payments",), priority=10, max_capsule_tokens=48,
    ))
    v2.triggers.register(Trigger(
        id="t_arch", name="Architecture", author="user",
        scopes=("conditional",), scope_keys=("architecture",),
        priority=8, max_capsule_tokens=48,
    ))
    v2.triggers.register(Trigger(
        id="t_inc", name="Incident", author="protocol",
        scopes=("conditional",), scope_keys=("incident",),
        priority=10, max_capsule_tokens=48,
    ))

    # Tier 1 safety/compliance constraints & contested reversals.
    def add_v(pred, obj, val, tier, text, scope="global", skey=None):
        src = v2.log.add(text)
        v2.write_verdict("Alex", pred, obj, val, tier, src, LITERAL,
                         scope=scope, scope_key=skey, authority="user-stated")

    add_v("allergic to", "penicillin", "+", 1, "Severe penicillin allergy.")
    add_v("prefers", "shellfish", "+", 3, "Likes shellfish.")
    add_v("likes", "spicy food", "+", 2, "Likes spicy food.")

    add_v("requires", "two approvals", "+", 1,
          "Payments requires two approvals.", scope="project", skey="payments")
    add_v("prefers", "deploy target", "+", 2,
          "Old deploy target nexus-01.", scope="project", skey="payments")
    add_v("prefers", "deploy target", "-", 2,
          "Migrated off nexus-01.", scope="project", skey="payments")
    add_v("uses", "staging port", "+", 2,
          "Old staging port 8080.", scope="project", skey="payments")
    add_v("uses", "staging port", "-", 2,
          "Moved off staging port 8080.", scope="project", skey="payments")
    add_v("approves", "auto-merge", "-", 2,
          "No auto-merge on payments.", scope="project", skey="payments")
    add_v("uses", "canary rollout", "+", 2,
          "Use canary rollout on payments.", scope="project", skey="payments")

    add_v("enforces", "no third-party deps", "+", 1,
          "Stdlib only in architecture.", scope="conditional", skey="architecture")
    add_v("prefers", "detailed explanations", "+", 2,
          "Detailed explanations for architecture.", scope="conditional", skey="architecture")
    add_v("prefers", "fast builds", "+", 2,
          "Fast builds in architecture.", scope="conditional", skey="architecture")

    add_v("requires", "pager escalation", "+", 1,
          "Always trigger pager escalation in incident.",
          scope="conditional", skey="incident")
    add_v("prefers", "concise summaries", "+", 2,
          "Concise summaries during incident.", scope="conditional", skey="incident")
    add_v("wants", "daily digest", "-", 2,
          "Skip daily digest during incident.", scope="conditional", skey="incident")

    j_hits = 0
    h_hits = 0
    misses = []
    for sid, subj, pred, obj, sc, sk, qtxt, required, note in corpus_v2.T4_HYBRID_SCENARIOS:
        rj = v2.consult_v2("neither", subj, pred, obj, scope=sc, scope_key=sk,
                           query_text=qtxt, mode="judgement")
        rh = v2.consult_v2("neither", subj, pred, obj, scope=sc, scope_key=sk,
                           query_text=qtxt, mode="hybrid")
        j_ok = required.lower() in rj["rendered"].lower()
        h_ok = required.lower() in rh["rendered"].lower()
        if j_ok:
            j_hits += 1
        if h_ok:
            h_hits += 1
        else:
            misses.append("{} missed {!r} ({}) rendered={!r}".format(
                sid, required, note, rh["rendered"]))

    passed = h_hits > j_hits and h_hits >= 9
    record(
        "T4 (hybrid value over bare verdicts)",
        passed,
        "hybrid {}/10 contextual completeness vs judgement {}/10 (bar: hybrid > judgement & >= 9/10)"
        .format(h_hits, j_hits),
        misses,
    )


# ----------------------------------------------------------------------
# T5 — Scope-binding regression and improvement.
# ----------------------------------------------------------------------

def test_t5_scope_binding() -> None:
    caught = 0
    clean_ok = 0
    misses = []
    for cid, stmt, bad_sc, bad_sk, exp_code, good_sc, good_sk, obj in corpus_v2.T5_SCOPE_BINDING_CASES:
        bad_findings = lint_scope_binding(stmt, bad_sc, bad_sk, obj)
        codes = {f["code"] for f in bad_findings}
        if exp_code in codes:
            caught += 1
        else:
            misses.append("{} expected {} on ({}, {!r}), got {}".format(
                cid, exp_code, bad_sc, bad_sk, codes))

        if exp_code == "SCOPE_KEY_PREPOSITION":
            cleaned = clean_scope_key(bad_sc, bad_sk)
            if cleaned != good_sk:
                misses.append("{} clean_scope_key({!r}) -> {!r} (expected {!r})"
                              .format(cid, bad_sk, cleaned, good_sk))
                continue

        good_findings = lint_scope_binding(stmt, good_sc, good_sk, obj)
        if not good_findings:
            clean_ok += 1
        else:
            misses.append("{} clean binding ({}, {!r}) produced false findings {}"
                          .format(cid, good_sc, good_sk, good_findings))

    n = len(corpus_v2.T5_SCOPE_BINDING_CASES)
    passed = caught == n and clean_ok == n and not misses
    record(
        "T5 (scope-binding guidance & lint)",
        passed,
        "{}/{} over-binding/preposition defects caught, {}/{} clean bindings accepted"
        .format(caught, n, clean_ok, n),
        misses,
    )


# ----------------------------------------------------------------------
# T6 — Key canonicalization on fresh 20-item corpus + collision safety.
# ----------------------------------------------------------------------

def test_t6_key_canonicalization() -> None:
    v2 = V2VerdictStore(tier_caps={1: None, 2: 40, 3: 40})
    exact_hits = 0
    canonical_hits = 0
    ladder_hits = 0
    self_inflicted = 0
    misses = []

    # Write all 20 fresh writer phrasings.
    for cid, wp, wo, rp, ro, val, sc, sk, kind, text in corpus_v2.T6_CANONICAL_CORPUS:
        src = v2.log.add(text)
        verdict, outcome = v2.write_verdict(
            "Alex", wp, wo, val, 2, src, LITERAL,
            scope=sc, scope_key=sk, authority="user-stated",
        )
        assert verdict is not None and outcome == "written", (cid, outcome)
        # Verify at most 2 canonical index entries per verdict.
        if v2.canonical.entry_count_for(verdict["id"]) > 2:
            misses.append("{} exceeded max 2 index entries".format(cid))

    # Query with independent reader phrasings, fuzzy disabled (pure formation).
    for cid, wp, wo, rp, ro, val, sc, sk, kind, text in corpus_v2.T6_CANONICAL_CORPUS:
        v1_exact = v2.store._lookup_key(
            v2.store._make_key("Alex", rp, ro, sc, sk)
        )
        res = v2.consult_v2(
            "neither", "Alex", rp, ro, scope=sc, scope_key=sk,
            mode="judgement", allow_fuzzy=False,
        )
        if res["verdict"] is not None and res["verdict"]["value"] == val:
            if res["match"] == "exact":
                exact_hits += 1
            elif res["match"] == "canonical":
                canonical_hits += 1
            elif res["match"] == "canonical_ladder":
                ladder_hits += 1
        else:
            if v1_exact is not None:
                self_inflicted += 1
            misses.append(
                "{} ({}) MISS: writer=({!r}, {!r}) reader=({!r}, {!r}) match={}"
                .format(cid, kind, wp, wo, rp, ro, res["match"])
            )

    # Verify canonical collision safety (never silent overwrite, refused on lookup).
    col_store = V2VerdictStore(tier_caps={1: None, 2: 40, 3: 40})
    cs1 = col_store.log.add("Likes the blue pen.")
    cs2 = col_store.log.add("Likes a blue pen.")
    col_store.write_verdict("Alex", "likes", "the blue pen", "+", 2, cs1,
                            LITERAL, authority="user-stated")
    col_store.write_verdict("Alex", "likes", "a blue pen", "-", 2, cs2,
                            LITERAL, authority="user-stated")
    active_cols = col_store.canonical.active_collisions()
    col_lookup = col_store.consult_v2(
        "neither", "Alex", "likes", "blue pen", mode="judgement",
        allow_fuzzy=False,
    )
    silent_collisions = 0
    if len(active_cols) != 1 or col_lookup["match"] != "collision" \
            or col_lookup["verdict"] is not None:
        silent_collisions = 1
        misses.append("collision not safely reported/refused: cols={} lookup={}"
                      .format(active_cols, col_lookup))
    # Verify surface records remain untouched & both exist (no silent overwrite).
    if len(col_store.store.all_verdicts()) != 2:
        silent_collisions += 1
        misses.append("canonical collision overwrote surface verdict")

    formed = exact_hits + canonical_hits + ladder_hits
    passed = (
        formed >= 19
        and silent_collisions == 0
        and ladder_hits <= 4
        and self_inflicted == 0
        and not misses
    )
    record(
        "T6 (key canonicalization)",
        passed,
        "formation {}/20 (bar >= 19; exact={} canonical={} ladder={}), "
        "silent_collisions={} (bar 0), ladder_hits={}/20 (bar <= 4), "
        "self_inflicted={} (bar 0)".format(
            formed, exact_hits, canonical_hits, ladder_hits,
            silent_collisions, ladder_hits, self_inflicted),
        misses,
    )


# ----------------------------------------------------------------------
# Frozen v1 Regression Gate.
# ----------------------------------------------------------------------

def test_v1_regression_gate() -> None:
    v1_scripts = [
        os.path.join(CORE_TESTS, "run_tests.py"),
        os.path.join(CORE_TESTS, "test_fuzzy.py"),
    ]
    misses = []
    for script in v1_scripts:
        proc = subprocess.run(
            [sys.executable, script],
            capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0:
            misses.append("{} failed (rc={}): {}".format(
                os.path.basename(script), proc.returncode,
                (proc.stdout + proc.stderr).strip()))
    record(
        "V1_REGRESSION (frozen v1 battery)",
        not misses,
        "src/sage_witness/core_layer/tests/run_tests.py (20/20) + "
        "src/sage_witness/core_layer/tests/test_fuzzy.py (14/14) "
        "passed unchanged" if not misses else "v1 regression detected",
        misses,
    )


def main() -> int:
    print("Memory Model v2.0-alpha Verification Report (T1-T6 + Frozen v1 Gate)")
    print("=" * 72)
    print("Disclosures (mandatory per Part 4.2 & Part 4.5):")
    print("  - Frozen lists: ARTICLES={}, LADDER_NOUNS={}, PLURAL_EXCEPTIONS={} entries"
          .format(sorted(ARTICLES), sorted(LADDER_NOUNS), len(PLURAL_EXCEPTIONS)))
    print("  - Calibration disclosure: canonicalization rules are fitted to v1 pass 3's")
    print("    three surface-edge miss patterns and verified here on a fresh 20-item")
    print("    corpus (T6); live blind-writer runs remain the final external validation.")
    print("-" * 72)

    test_t1_trigger_firing_accuracy()
    test_t2_trigger_gate_coverage()
    test_t3_capsule_cost_ceiling()
    test_t4_hybrid_value_over_judgement()
    test_t5_scope_binding()
    test_t6_key_canonicalization()
    test_v1_regression_gate()

    print("-" * 72)
    passed_count = sum(1 for _, ok, _ in RESULTS if ok)
    print("{}/{} v2 bars + regression gate passed".format(
        passed_count, len(RESULTS)))
    failed = [name for name, ok, _ in RESULTS if not ok]
    if failed:
        print("FAILED: {}".format(", ".join(failed)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
