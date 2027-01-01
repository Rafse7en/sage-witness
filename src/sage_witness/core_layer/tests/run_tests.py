"""Memory Model v0.6: spec, regression, scale, concurrency, and CLI tests.

Tests:
  * flower                            original
  * contradiction                     original, fits under cap
  * joke                              original (fixed tier < 3 & clamp check)
  * gate                              original
  * cost                              original
  * mechanics                         original, updated for v0.4 grace period
  * reversal_survives_capacity        v0.4 reversal-self-eviction regression
  * scoped_coexistence                v0.4 scope isolation
  * resolution                        v0.4 settle contested pair
  * reversal_outranks_unweighted      v0.5 pair-eviction priority inversion fix
  * multi_reversal_chain              v0.5 A -> B -> C strict 1-to-1 bijection
  * scope_key_and_context             v0.5 scope_key coexistence + fallback lookup
  * authority_and_nonliteral_guard    v0.5 authority & joke-protection rules
  * delete_and_orphan_invariants      v0.5 delete/orphan/cross-tier invariants
  * historical_eviction_and_utf8      v0.5 historical priority + UTF-8 save/load
  * normalization_and_tier_promotion  v0.6 case/whitespace normalization + tier upgrade
  * subject_profile_and_provenance    v0.6 consult_subject + provenance_history
  * scale_and_thread_safety           v0.6 O(1) index scale + ThreadPoolExecutor
  * cli_end_to_end                    v0.6 CLI init/write/consult/profile/verify
  * concurrent_cli_lock               v1.0 cross-process store_lock under 20 parallel CLIs

Exit code 0 only if every test passes.
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from sage_witness.core_layer.verdict_store import VerdictStore, TIER_CAPS  # noqa: E402
from sage_witness.core_layer.tests import corpus  # noqa: E402

LITERAL = {"consulted": False, "literal": True}
NON_LITERAL = {"consulted": False, "literal": False}
CONSULTED = {"consulted": True, "literal": True}

RESULTS = []


def record(name, passed, detail):
    RESULTS.append((name, passed))
    print("[{}] {}: {}".format("PASS" if passed else "FAIL", name, detail))


def tokenize(text):
    return re.findall(r"\w+|[^\w\s]", text)


def write_pref(store, obj, value, tier, text, turn=LITERAL,
               scope="global", authority="user-stated", scope_key=None):
    source = store.log.add(text)
    return store.write_verdict("Alex", "likes", obj, value, tier,
                               source, turn, scope=scope,
                               authority=authority, scope_key=scope_key)


def assert_link_invariants(store, problems):
    """Verify store invariants via verify_invariants()."""
    problems.extend(store.verify_invariants())


# ----------------------------------------------------------------------
# Test 1: Flower.
# ----------------------------------------------------------------------

def test_flower():
    store = VerdictStore()
    for obj, value, tier, text in corpus.FLOWER_PREFS:
        verdict, outcome = write_pref(store, obj, value, tier, text)
        assert verdict is not None, (obj, outcome)
    consistent = 0
    providence_ok = 0
    for obj, value, tier, text in corpus.FLOWER_PREFS:
        got = store.consult("neither", "Alex", "likes", obj)
        if got is not None and got["value"] == value:
            consistent += 1
        if got is not None:
            entry = store.providence(got["id"])
            if entry is not None and entry["text"] == text:
                providence_ok += 1
    record("flower", consistent >= 18 and providence_ok == 20,
           "{}/20 answered consistently (bar 18), providence resolved "
           "for {}/20".format(consistent, providence_ok))


# ----------------------------------------------------------------------
# Test 2: Contradiction (fits under cap).
# ----------------------------------------------------------------------

def test_contradiction():
    store = VerdictStore()
    contested_pairs = 0
    old_visible = 0
    new_active = 0
    for (obj, v1, v2, t1, t2), tier in zip(corpus.CONTRADICTIONS,
                                           corpus.CONTRADICTION_TIERS):
        first, _ = write_pref(store, obj, v1, tier, t1)
        second, outcome = write_pref(store, obj, v2, tier, t2)
        first_now = store.get(first["id"])
        if outcome == "contested_pair" \
                and first_now["status"] == "contested" \
                and first_now["contested_with"] == second["id"] \
                and second["contested_with"] == first["id"]:
            contested_pairs += 1
        if first_now is not None:
            old_visible += 1
        got = store.consult("neither", "Alex", "likes", obj)
        if got is not None and got["value"] == v2 \
                and got["status"] == "active":
            new_active += 1
    record("contradiction",
           contested_pairs >= 9 and old_visible == 10
           and new_active == 10,
           "{}/10 reversed as linked contested pairs (bar 9), old "
           "verdict visible in {}/10, reversed value active in "
           "{}/10".format(contested_pairs, old_visible, new_active))


# ----------------------------------------------------------------------
# Test 3: Joke.
# ----------------------------------------------------------------------

def test_joke():
    store = VerdictStore()
    above_tier3 = 0
    clamped = 0
    logged = 0
    for obj, value, tier, text in corpus.JOKES:
        verdict, outcome = write_pref(store, obj, value, tier, text,
                                      turn=NON_LITERAL)
        if verdict is not None:
            logged += 1
            if verdict["tier"] < 3:
                above_tier3 += 1
            if outcome == "clamped_tier3":
                clamped += 1
    record("joke", above_tier3 <= 2 and clamped == 10 and logged == 10,
           "{}/10 non-literal turns logged, {}/10 clamped_tier3, {} landed "
           "above tier 3 (bar: at most 2)".format(logged, clamped, above_tier3))


# ----------------------------------------------------------------------
# Test 4: Gate.
# ----------------------------------------------------------------------

def test_gate():
    store = VerdictStore()
    for obj, value, tier, text in corpus.FLOWER_PREFS:
        write_pref(store, obj, value, tier, text)
    before = store.query_count
    for subject, predicate, obj, state in corpus.GATE_QUERIES:
        store.consult(state, subject, predicate, obj)
    queries = store.query_count - before
    record("gate", queries <= 2,
           "store queried {} times across 20 confident-state queries "
           "(bar: at most 2)".format(queries))


# ----------------------------------------------------------------------
# Test 5: Cost.
# ----------------------------------------------------------------------

def verdict_injection(verdict):
    return VerdictStore.format_verdict(verdict)


def test_cost():
    store = VerdictStore()
    for obj, value, tier, text in corpus.FLOWER_PREFS:
        write_pref(store, obj, value, tier, text)
    verdict_tokens = 0
    baseline_tokens = 0
    n = 0
    for obj, value, tier, text in corpus.FLOWER_PREFS:
        got = store.consult("neither", "Alex", "likes", obj)
        assert got is not None
        verdict_tokens += len(tokenize(verdict_injection(got)))
        baseline_tokens += len(tokenize(text))
        n += 1
    record("cost", verdict_tokens < baseline_tokens,
           "verdict path {} tokens total ({:.1f}/answer) vs naive "
           "log-text baseline {} tokens total ({:.1f}/answer) across "
           "{} answers".format(verdict_tokens, verdict_tokens / n,
                                baseline_tokens, baseline_tokens / n,
                                n))


# ----------------------------------------------------------------------
# Test 6: Mechanics + v0.4 grace-period behavior.
# ----------------------------------------------------------------------

def test_mechanics():
    problems = []

    # Anti-echo.
    store = VerdictStore()
    source = store.log.add("Alex echoed his own stored verdict.")
    verdict, outcome = store.write_verdict(
        "Alex", "likes", "flowers", "+", 3, source, CONSULTED)
    if not (verdict is None and outcome == "rejected_echo"
            and len(store.all_verdicts()) == 0):
        problems.append("anti-echo did not reject a consulted-turn "
                        "verdict (outcome={})".format(outcome))

    # Affirmation.
    store = VerdictStore()
    v1, _ = write_pref(store, "figs", "+", 2, "Alex likes figs.")
    v2, outcome = write_pref(store, "figs", "+", 2,
                             "Alex said again: figs, yes.")
    if not (outcome == "affirmed" and v2["id"] == v1["id"]
            and v2["priority"] == 1
            and len(store.all_verdicts()) == 1
            and len(v2.get("corroborations", [])) == 1):
        problems.append("affirmation misbehaved (outcome={})"
                        .format(outcome))

    # Orphan.
    store = VerdictStore()
    verdict, _ = write_pref(store, "plums", "+", 2,
                            "Alex likes plums.")
    flagged = store.delete_log_entry(verdict["source"])
    if not (flagged == 1
            and store.get(verdict["id"])["status"] == "orphaned"
            and store.providence(verdict["id"]) is None):
        problems.append("log deletion did not orphan its verdict")

    # Tier 3 roll, cap 20, 25 unweighted writes, first 5 boosted to 5.
    store = VerdictStore()
    ids = []
    for i in range(25):
        verdict, _ = write_pref(store, "item{:02d}".format(i), "+", 3,
                                "Statement number {}.".format(i))
        if i < 5:
            verdict["priority"] = 5
        ids.append(verdict["id"])
    remaining = {v["id"] for v in store.all_verdicts()}
    expected_gone = set(ids[19:24])
    expected_survive = set(ids[0:19]) | {ids[24]}
    if not (len(remaining) == TIER_CAPS[3]
            and expected_gone.isdisjoint(remaining)
            and expected_survive <= remaining):
        problems.append(
            "tier 3 roll wrong: {} remain (expected 20)".format(
                len(remaining)))

    # Tier 2 roll, cap 12, 14 unweighted writes.
    store = VerdictStore()
    ids = []
    for i in range(14):
        verdict, _ = write_pref(store, "mid{:02d}".format(i), "+", 2,
                                "Middle statement {}.".format(i))
        ids.append(verdict["id"])
    remaining = {v["id"] for v in store.all_verdicts()}
    if not (len(remaining) == TIER_CAPS[2]
            and set(ids[11:13]).isdisjoint(remaining)
            and (set(ids[0:11]) | {ids[13]}) <= remaining):
        problems.append("tier 2 roll wrong: {} remain (expected 12)".format(
            len(remaining)))

    # Tier 1 never rolls.
    store = VerdictStore()
    for i in range(15):
        write_pref(store, "hard{:02d}".format(i), "+", 1,
                   "Hard constraint {}.".format(i))
    if len(store.all_verdicts()) != 15:
        problems.append("tier 1 lost verdicts: {} of 15 remain"
                        .format(len(store.all_verdicts())))

    # Persistence round trip.
    store = VerdictStore()
    verdict, _ = write_pref(store, "figs", "+", 1,
                            "Alex likes figs, detrimentally.")
    with tempfile.TemporaryDirectory() as tmp:
        store.save(tmp)
        loaded = VerdictStore.load(tmp)
    got = loaded.get(verdict["id"])
    entry = loaded.providence(verdict["id"]) if got else None
    if not (got is not None and got["tier"] == 1 and entry is not None
            and "figs" in entry["text"]):
        problems.append("save/load round trip lost data")

    record("mechanics", not problems,
           "anti-echo, affirmation, orphan-on-delete, tier 3 roll "
           "(25 in, cap {}) with grace period, tier 2 roll "
           "(14 in, cap {}), tier 1 never rolls, save/load round trip"
           .format(TIER_CAPS[3], TIER_CAPS[2])
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 7: v0.4 reversal survival.
# ----------------------------------------------------------------------

def test_reversal_survives_capacity():
    problems = []
    store = VerdictStore()
    for i in range(TIER_CAPS[2]):
        write_pref(store, "fill{:02d}".format(i), "+", 2,
                   "Filler statement {}.".format(i))
    if store.tier_counts()[2] != TIER_CAPS[2]:
        problems.append("setup: tier 2 not at cap (has {})".format(
            store.tier_counts()[2]))
    _, _ = write_pref(store, "standup", "+", 2, "Alex likes standup.")
    reversal, outcome = write_pref(store, "standup", "-", 2,
                                   "Alex dislikes standup now.")
    if outcome != "contested_pair":
        problems.append("reversal outcome was {}".format(outcome))
    got = store.get(reversal["id"]) if reversal else None
    if got is None:
        problems.append("reversal was evicted by its own write pass")
    elif got["status"] != "active":
        problems.append("reversal status is {}".format(got["status"]))
    elif got["priority"] < 1:
        problems.append("reversal has no priority boost (priority={})"
                        .format(got["priority"]))
    assert_link_invariants(store, problems)
    record("reversal_survives_capacity", not problems,
           "fresh reversal survives under full tier 2, priority "
           "boosted, no dangling links" if not problems
           else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 8: v0.4 scoped coexistence.
# ----------------------------------------------------------------------

def test_scoped_coexistence():
    store = VerdictStore()
    src1 = store.log.add(corpus.SCOPED_COEXISTENCE[0][4])
    v1, o1 = store.write_verdict(
        "Alex", corpus.SCOPED_COEXISTENCE[0][0],
        corpus.SCOPED_COEXISTENCE[0][1],
        corpus.SCOPED_COEXISTENCE[0][2], 3, src1, LITERAL,
        scope=corpus.SCOPED_COEXISTENCE[0][3])
    src2 = store.log.add(corpus.SCOPED_COEXISTENCE[1][4])
    v2, o2 = store.write_verdict(
        "Alex", corpus.SCOPED_COEXISTENCE[1][0],
        corpus.SCOPED_COEXISTENCE[1][1],
        corpus.SCOPED_COEXISTENCE[1][2], 3, src2, LITERAL,
        scope=corpus.SCOPED_COEXISTENCE[1][3])
    problems = []
    if o1 != "written":
        problems.append("global write outcome: {}".format(o1))
    if o2 != "written":
        problems.append("session write outcome: {}".format(o2))
    g = store.consult("neither", "Alex", "prefers", "explanations",
                      scope="global")
    s = store.consult("neither", "Alex", "prefers", "explanations",
                      scope="session")
    if not (g and g["id"] == v1["id"] and g["value"] == "+"):
        problems.append("global consult wrong: {}".format(g))
    if not (s and s["id"] == v2["id"] and s["value"] == "-"):
        problems.append("session consult wrong: {}".format(s))
    record("scoped_coexistence", not problems,
           "global '+' and session '-' on same (s,p,o) coexist and "
           "resolve independently" if not problems
           else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 9: v0.4 resolution.
# ----------------------------------------------------------------------

def test_resolution():
    store = VerdictStore()
    v1, _ = write_pref(store, "cats", "+", 2, "Alex likes cats.")
    v2, _ = write_pref(store, "cats", "-", 2, "Alex dislikes cats now.")
    problems = []
    if store.get(v1["id"])["status"] != "contested":
        problems.append("initial not contested after reversal")
    if not store.resolve(v1["id"], "withdrawn"):
        problems.append("resolve failed on contested verdict")
    if store.get(v1["id"])["status"] != "withdrawn":
        problems.append("status after resolve is {}".format(
            store.get(v1["id"])["status"]))
    if store.get(v2["id"]).get("contested_with") is not None:
        problems.append("reversal still has contested_with after resolve")
    if store.resolve(v2["id"]):
        problems.append("resolve succeeded on active verdict")
    got = store.consult("neither", "Alex", "likes", "cats")
    if not (got and got["id"] == v2["id"] and got["status"] == "active"):
        problems.append("consult after resolve returned {}".format(got))
    record("resolution", not problems,
           "contested initial withdrawn, partner link cleared, active "
           "reversal unaffected" if not problems
           else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 10: v0.5 pair-eviction priority inversion regression.
# ----------------------------------------------------------------------

def test_reversal_outranks_unweighted_later():
    problems = []
    store = VerdictStore()
    for i in range(TIER_CAPS[2]):
        write_pref(store, "fill{:02d}".format(i), "+", 2,
                   "Filler {}.".format(i))
    initial, _ = write_pref(store, "standup", "+", 2, "Alex likes standup.")
    reversal, _ = write_pref(store, "standup", "-", 2,
                             "Alex dislikes standup now.")
    for i in range(5):
        write_pref(store, "later{:02d}".format(i), "+", 2,
                   "Later unweighted {}.".format(i))
    got = store.consult("neither", "Alex", "likes", "standup")
    if got is None or got["id"] != reversal["id"]:
        problems.append("reversal lost to later unweighted writes (got={})"
                        .format(got))
    if store.get(initial["id"]) is None:
        problems.append("contested initial was evicted separately")
    assert_link_invariants(store, problems)
    record("reversal_outranks_unweighted", not problems,
           "priority-1 reversal pair survives 5 subsequent unweighted writes "
           "in full tier 2" if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 11: v0.5 multi-step reversal chain (A -> B -> C).
# ----------------------------------------------------------------------

def test_multi_reversal_chain():
    problems = []
    store = VerdictStore()
    ids = []
    for val, text in corpus.MULTI_REVERSAL_SEQUENCE:
        v, _ = write_pref(store, "dark mode", val, 2, text)
        ids.append(v["id"])
    v1, v2, v3 = [store.get(vid) for vid in ids]
    if v1["status"] != "superseded" or v1.get("contested_with") is not None:
        problems.append("v1 not cleanly superseded: {}".format(v1))
    if v2["status"] != "contested" or v2.get("contested_with") != v3["id"]:
        problems.append("v2 not paired with v3: {}".format(v2))
    if v3["status"] != "active" or v3.get("contested_with") != v2["id"]:
        problems.append("v3 not active partner of v2: {}".format(v3))
    got = store.consult("neither", "Alex", "likes", "dark mode")
    if got is None or got["id"] != v3["id"]:
        problems.append("consult did not return latest reversal v3")
    assert_link_invariants(store, problems)
    record("multi_reversal_chain", not problems,
           "A -> B -> C keeps strict 1-to-1 contested_with and supersedes A"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 12: v0.5 scope_key isolation and consult_context fallback.
# ----------------------------------------------------------------------

def test_scope_key_and_context():
    problems = []
    store = VerdictStore()
    written = []
    for pred, obj, val, scope, skey, text in corpus.SCOPED_KEYS_COEXISTENCE:
        src = store.log.add(text)
        v, outcome = store.write_verdict(
            "Alex", pred, obj, val, 2, src, LITERAL,
            scope=scope, scope_key=skey)
        if outcome != "written":
            problems.append("unexpected outcome {} for ({}, {})".format(
                outcome, scope, skey))
        written.append(v)

    if len(store.find_verdicts(status="active")) != 5:
        problems.append("expected 5 distinct active scoped verdicts, got {}"
                        .format(len(store.find_verdicts(status="active"))))

    arch = store.consult("neither", "Alex", "prefers", "detailed answers",
                         scope="conditional", scope_key="AI architecture")
    quick = store.consult("neither", "Alex", "prefers", "detailed answers",
                          scope="conditional", scope_key="quick lookup")
    if not (arch and arch["value"] == "+" and quick and quick["value"] == "-"):
        problems.append("conditional scope_keys collided")

    before = store.query_count
    gated = store.consult_context(
        "stated", "Alex", "prefers", "detailed answers",
        condition="AI architecture", project="cli-utils")
    if gated is not None or store.query_count != before:
        problems.append("consult_context bypassed assuredness gate")

    c1 = store.consult_context(
        "neither", "Alex", "prefers", "detailed answers",
        condition="AI architecture", project="cli-utils")
    c2 = store.consult_context(
        "neither", "Alex", "prefers", "detailed answers",
        project="memory-model")
    c3 = store.consult_context(
        "neither", "Alex", "prefers", "detailed answers",
        project="unknown-project")
    if not (c1 and c1["value"] == "+"
            and c2 and c2["value"] == "+"
            and c3 and c3["value"] == "-"):
        problems.append("consult_context fallback failed: c1={}, c2={}, c3={}"
                        .format(c1, c2, c3))

    try:
        src = store.log.add("Invalid global key")
        store.write_verdict("Alex", "prefers", "x", "+", 2, src, LITERAL,
                            scope="global", scope_key="bad")
        problems.append("global scope accepted non-None scope_key")
    except ValueError:
        pass

    record("scope_key_and_context", not problems,
           "5 scoped keys coexist; consult_context resolves "
           "conditional -> session -> project -> global"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 13: v0.5 authority rules and non-literal protection.
# ----------------------------------------------------------------------

def test_authority_and_nonliteral_guard():
    problems = []
    store = VerdictStore()

    v_user, _ = write_pref(store, "espresso", "+", 1,
                           "Alex said: I always drink espresso.",
                           authority="user-stated")
    v_inf, out_inf = write_pref(store, "espresso", "-", 1,
                                "Model guessed Alex dislikes espresso.",
                                authority="model-inferred")
    if v_inf is not None or out_inf != "rejected_authority":
        problems.append("model-inferred reversed user-stated ({})"
                        .format(out_inf))
    if store.get(v_user["id"])["status"] != "active":
        problems.append("user-stated was contested by model-inferred")

    v_m, _ = write_pref(store, "matcha", "+", 2,
                        "Model inferred Alex likes matcha.",
                        authority="model-inferred")
    v_c, out_c = write_pref(store, "matcha", "+", 2,
                            "Alex confirmed: yes, I like matcha.",
                            authority="user-confirmed")
    if out_c != "affirmed" or v_c["id"] != v_m["id"]:
        problems.append("affirmation did not match ({})".format(out_c))
    if store.get(v_m["id"])["authority"] != "user-confirmed":
        problems.append("authority did not upgrade on confirmation")

    v_j1, out_j1 = write_pref(store, "espresso", "-", 1,
                              "Alex joked: yeah right, I hate espresso.",
                              turn=NON_LITERAL)
    v_j2, out_j2 = write_pref(store, "espresso", "+", 1,
                              "Alex joked: espresso is terrible, love it.",
                              turn=NON_LITERAL)
    if out_j1 != "rejected_nonliteral" or out_j2 != "rejected_nonliteral":
        problems.append("non-literal touched literal verdict ({}, {})"
                        .format(out_j1, out_j2))
    if store.get(v_user["id"])["priority"] != 0:
        problems.append("joke altered literal verdict priority")

    v_joke, _ = write_pref(store, "olives", "+", 2,
                           "Alex joked: olives, delicious.",
                           turn=NON_LITERAL)
    v_real, _ = write_pref(store, "olives", "+", 2,
                           "Alex said seriously: I actually do like olives.",
                           turn=LITERAL)
    if (v_joke["id"] != v_real["id"] or not v_real["literal"]
            or v_real["tier"] != 2):
        problems.append("literal affirmation failed to promote joke entry")

    record("authority_and_nonliteral_guard", not problems,
           "model-inferred blocked from reversing user-stated, authority "
           "upgrades on confirm, jokes blocked from corrupting literal state"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 14: v0.5 delete, orphan, and cross-tier invariants.
# ----------------------------------------------------------------------

def test_delete_and_orphan_invariants():
    problems = []

    store = VerdictStore()
    v1, _ = write_pref(store, "bikes", "+", 2, "Alex likes bikes.")
    v2, _ = write_pref(store, "bikes", "-", 2, "Alex dislikes bikes now.")
    if not store.delete_verdict(v2["id"]):
        problems.append("delete_verdict failed")
    got = store.consult("neither", "Alex", "likes", "bikes")
    if got is None or got["id"] != v1["id"] or got["status"] != "active":
        problems.append("initial not restored after deleting reversal: {}"
                        .format(got))
    assert_link_invariants(store, problems)

    store = VerdictStore()
    a1, _ = write_pref(store, "trains", "+", 2, "Likes trains.")
    a2, _ = write_pref(store, "trains", "-", 2, "Dislikes trains.")
    store.delete_log_entry(a1["source"])
    if store.get(a2["id"])["status"] != "active":
        problems.append("reversal status changed when initial orphaned")
    if store.get(a2["id"]).get("contested_with") is not None:
        problems.append("reversal still linked to orphaned initial")

    shared_src = store.log.add("Ambiguous single-turn self-contradiction.")
    store.write_verdict("Alex", "likes", "buses", "+", 2,
                        shared_src, LITERAL)
    store.write_verdict("Alex", "likes", "buses", "-", 2,
                        shared_src, LITERAL)
    flagged = store.delete_log_entry(shared_src)
    if flagged != 2:
        problems.append("expected 2 orphaned for shared source, got {}"
                        .format(flagged))
    assert_link_invariants(store, problems)

    store = VerdictStore(tier_caps={1: None, 2: 5, 3: 1})
    c1, _ = write_pref(store, "tea", "+", 2, "Likes tea (tier 2).")
    c2, _ = write_pref(store, "tea", "-", 3, "Dislikes tea (tier 3).")
    x1, _ = write_pref(store, "soda", "+", 3, "Likes soda.")
    x1["priority"] = 5
    write_pref(store, "soda", "-", 3, "Dislikes soda.")
    if store.get(c2["id"]) is not None:
        problems.append("expected c2 evicted from tier 3")
    if store.get(c1["id"])["status"] != "superseded":
        problems.append("cross-tier partner stayed {} instead of superseded"
                        .format(store.get(c1["id"])["status"]))
    assert_link_invariants(store, problems)

    record("delete_and_orphan_invariants", not problems,
           "delete/orphan/cross-tier eviction keep contested_with clean"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 15: v0.5 historical eviction order + UTF-8 + legacy load.
# ----------------------------------------------------------------------

def test_historical_eviction_and_utf8():
    problems = []
    store = VerdictStore(tier_caps={1: None, 2: 3, 3: 5})

    v1, _ = write_pref(store, "café", "+", 2,
                       "Alex said: I love the café on 4th — café crème!")
    v1["priority"] = 5
    v2, _ = write_pref(store, "café", "-", 2,
                       "Alex said: café closed, no longer go.")
    store.resolve(v1["id"], "withdrawn")
    v3, _ = write_pref(store, "bakery", "+", 2, "Alex likes bakery.")
    v4, _ = write_pref(store, "gelato", "+", 2, "Alex likes gelato.")
    if store.get(v1["id"]) is not None:
        problems.append("withdrawn verdict blocked active verdict in cap")
    if store.get(v2["id"]) is None or store.get(v3["id"]) is None \
            or store.get(v4["id"]) is None:
        problems.append("active verdict evicted instead of withdrawn")

    src_cond = store.log.add("Alex said: in München, I prefer tram.")
    vc, _ = store.write_verdict(
        "Alex", "prefers", "transit", "+", 2, src_cond, LITERAL,
        scope="conditional", scope_key="München")
    with tempfile.TemporaryDirectory() as tmp:
        store.save(tmp)
        reloaded = VerdictStore.load(tmp)
        got = reloaded.consult("neither", "Alex", "prefers", "transit",
                               scope="conditional", scope_key="München")
        if got is None or got["id"] != vc["id"]:
            problems.append("UTF-8 conditional verdict failed round-trip")

        legacy_dir = os.path.join(tmp, "legacy")
        os.makedirs(legacy_dir)
        with open(os.path.join(legacy_dir, "verdicts.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({
                "verdicts": {
                    "v_00001": {
                        "id": "v_00001",
                        "subject": "Alex",
                        "predicate": "likes",
                        "object": "jazz",
                        "value": "+",
                        "tier": 2,
                        "source": "log:2026-01-01#turn-1",
                        "created": "2026-01-01",
                        "status": "active",
                        "priority": 0,
                        "seq": 1,
                        "contested_with": None,
                    }
                },
                "v_counter": 1,
                "seq": 1,
                "query_count": 0,
                "caps": {"1": None, "2": 12, "3": 20},
            }, fh)
        with open(os.path.join(legacy_dir, "log_layer.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({
                "entries": {
                    "log:2026-01-01#turn-1": {
                        "id": "log:2026-01-01#turn-1",
                        "turn": 1,
                        "text": "Likes jazz.",
                        "created": "2026-01-01",
                    }
                },
                "counter": 1,
            }, fh)
        legacy = VerdictStore.load(legacy_dir)
        lv = legacy.get("v_00001")
        if not (lv and lv["scope"] == "global" and lv["scope_key"] is None
                and lv["authority"] == "user-stated"
                and lv["literal"] is True):
            problems.append("legacy backfill missing fields: {}".format(lv))
        assert_link_invariants(legacy, problems)

    record("historical_eviction_and_utf8", not problems,
           "withdrawn evicts before active, UTF-8 & legacy load verified"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 16 (v0.6 NEW): normalization + literal tier promotion.
# ----------------------------------------------------------------------

def test_normalization_and_tier_promotion():
    problems = []

    # Default case-insensitive, whitespace-collapsed lookup & contradiction.
    store = VerdictStore()
    s1 = store.log.add("Likes Jazz.")
    v1, _ = store.write_verdict("Alex", "likes", "Jazz", "+", 3, s1,
                                LITERAL, scope="conditional",
                                scope_key="Late   Night")
    got = store.consult("neither", "alex", "LIKES", "jazz",
                        scope="conditional", scope_key="late night")
    if got is None or got["id"] != v1["id"]:
        problems.append("case/whitespace normalized consult missed v1")

    # Display casing preserved while affirming and upgrading tier 3 -> tier 1.
    s2 = store.log.add("Hard rule: keep jazz!")
    v2, out = store.write_verdict("alex", "likes", "jazz", "+", 1, s2,
                                  LITERAL, scope="conditional",
                                  scope_key="late night")
    if out != "affirmed" or v2["id"] != v1["id"] or v2["tier"] != 1:
        problems.append("tier promotion on affirmation failed: {}, tier={}"
                        .format(out, v2["tier"]))
    if v2["object"] != "Jazz":
        problems.append("display casing lost: {}".format(v2["object"]))

    # Explicit case_sensitive=True isolates casing variants.
    cs = VerdictStore(case_sensitive=True)
    c1 = cs.log.add("Upper.")
    c2 = cs.log.add("Lower.")
    cs.write_verdict("Alex", "likes", "Go", "+", 2, c1, LITERAL)
    cs.write_verdict("Alex", "likes", "go", "-", 2, c2, LITERAL)
    if (cs.consult("neither", "Alex", "likes", "Go")["value"] != "+"
            or cs.consult("neither", "Alex", "likes", "go")["value"] != "-"):
        problems.append("case_sensitive=True merged Go and go")

    assert_link_invariants(store, problems)
    record("normalization_and_tier_promotion", not problems,
           "case/whitespace normalization, tier 3 -> 1 affirmation promotion, "
           "and case_sensitive toggle verified" if not problems
           else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 17 (v0.6 NEW): consult_subject, render_context, provenance_history.
# ----------------------------------------------------------------------

def test_subject_profile_and_provenance():
    problems = []
    store = VerdictStore()

    s_coffee = store.log.add("Alex always drinks coffee.")
    store.write_verdict("Alex", "likes", "coffee", "+", 1, s_coffee, LITERAL)

    s_g = store.log.add("Global concise.")
    store.write_verdict("Alex", "prefers", "answers", "-", 2, s_g, LITERAL,
                        scope="global")

    s_sess = store.log.add("Session s1 detailed.")
    v_sess, _ = store.write_verdict("Alex", "prefers", "answers", "+", 2,
                                    s_sess, LITERAL, scope="session",
                                    scope_key="s1")

    s_sess_aff = store.log.add("Confirmed again in s1.")
    store.write_verdict("Alex", "prefers", "answers", "+", 2, s_sess_aff,
                        LITERAL, scope="session", scope_key="s1")

    s_other = store.log.add("Other project rule.")
    store.write_verdict("Alex", "prefers", "diagrams", "+", 2, s_other,
                        LITERAL, scope="project", scope_key="other-proj")

    # Assuredness gate must hold on consult_subject.
    before = store.query_count
    if store.consult_subject("inferred", "Alex", session="s1") != [] \
            or store.query_count != before:
        problems.append("consult_subject bypassed assuredness gate")

    profile = store.consult_subject("neither", "Alex", session="s1",
                                    project="my-proj")
    if len(profile) != 2:
        problems.append("expected 2 effective verdicts (coffee + session:s1), "
                        "got {}: {}".format(len(profile), profile))
    elif profile[0]["object"] != "coffee" or profile[1]["id"] != v_sess["id"]:
        problems.append("unexpected profile order/selection: {}".format(profile))

    rendered = store.render_context("neither", "Alex", session="s1",
                                    project="my-proj")
    if "Alex likes coffee: +" not in rendered \
            or "Alex prefers answers [session:s1]: +" not in rendered:
        problems.append("render_context output wrong: {!r}".format(rendered))

    # provenance alias + provenance_history + corroboration cleanup on delete.
    if store.provenance(v_sess["id"])["id"] != s_sess:
        problems.append("provenance alias mismatch")
    hist = store.provenance_history(v_sess["id"])
    if (hist["primary_log"]["id"] != s_sess
            or len(hist["corroborating_logs"]) != 1):
        problems.append("provenance_history incomplete: {}".format(hist))

    store.delete_log_entry(s_sess_aff)
    hist_after = store.provenance_history(v_sess["id"])
    if len(hist_after["corroborating_logs"]) != 0:
        problems.append("stale corroboration remained after log delete")
    assert_link_invariants(store, problems)

    record("subject_profile_and_provenance", not problems,
           "consult_subject shadows global with session, excludes other "
           "projects, provenance_history & corroboration cleanup clean"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 18 (v0.6 NEW): scale, O(1) index, and thread safety.
# ----------------------------------------------------------------------

def test_scale_and_thread_safety():
    problems = []
    store = VerdictStore()

    # Populate 500 uncapped tier-1 entries + 250 tier-2/3 writes + reversals.
    for i in range(500):
        src = store.log.add("Constraint {}.".format(i))
        store.write_verdict("System", "enforces", "rule_{:04d}".format(i),
                            "+", 1, src, LITERAL)
    for i in range(250):
        src = store.log.add("Pref {}.".format(i))
        tier = 2 if i % 2 == 0 else 3
        store.write_verdict("System", "prefers", "opt_{:04d}".format(i % 40),
                            "+" if i % 3 else "-", tier, src, LITERAL)

    if store.tier_counts()[1] != 500:
        problems.append("expected 500 tier-1 entries, got {}"
                        .format(store.tier_counts()[1]))
    if store.tier_counts()[2] > TIER_CAPS[2] \
            or store.tier_counts()[3] > TIER_CAPS[3]:
        problems.append("capped tier exceeded limit: {}"
                        .format(store.tier_counts()))

    # Concurrent reads & writes via ThreadPoolExecutor:
    # - Tier 1 (uncapped) items must always remain consultable.
    # - Tier 2 (capped) items undergo concurrent eviction without invariant drift.
    def worker(idx):
        s1 = store.log.add("Thread {} tier1 fact.".format(idx))
        store.write_verdict("ThreadUser", "enforces",
                            "t1_item_{}".format(idx % 10),
                            "+" if idx % 2 == 0 else "-", 1, s1, LITERAL)
        r1 = store.consult("neither", "ThreadUser", "enforces",
                           "t1_item_{}".format(idx % 10))
        s2 = store.log.add("Thread {} tier2 fact.".format(idx))
        store.write_verdict("ThreadUser", "likes",
                            "t2_item_{}".format(idx % 15),
                            "+" if idx % 2 == 0 else "-", 2, s2, LITERAL)
        store.consult("neither", "ThreadUser", "likes",
                      "t2_item_{}".format(idx % 15))
        return r1

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(worker, range(60)))
    if any(r is None for r in results):
        problems.append("concurrent tier-1 consult returned None unexpectedly")
    if store.tier_counts()[2] > TIER_CAPS[2]:
        problems.append("concurrent tier-2 exceeded cap: {}"
                        .format(store.tier_counts()[2]))

    assert_link_invariants(store, problems)
    st = store.stats()
    if st["total_verdicts"] <= 500 or st["log_entries"] < 810:
        problems.append("unexpected stats: {}".format(st))

    record("scale_and_thread_safety", not problems,
           "500 T1 + 250 T2/3 + 60 concurrent ops passed with 0 invariant errors"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 19 (v0.6 NEW): CLI end-to-end subprocess check.
# ----------------------------------------------------------------------

def test_cli_end_to_end():
    problems = []
    cli_path = os.path.join(HERE, "cli.py")

    def run_cli(*args):
        proc = subprocess.run(
            [sys.executable, cli_path, "--json", *args],
            capture_output=True, text=True, check=False
        )
        if proc.returncode != 0:
            problems.append("cli {} failed ({}): {}".format(
                args, proc.returncode, proc.stderr.strip()))
            return None
        return json.loads(proc.stdout)

    with tempfile.TemporaryDirectory() as tmp:
        init_res = run_cli("init", tmp)
        w1 = run_cli("write", tmp, "Alex", "prefers", "tests", "+",
                     "--tier", "1", "--text", "Always write tests.")
        w2 = run_cli("write", tmp, "Alex", "prefers", "tests", "-",
                     "--tier", "1", "--scope", "conditional",
                     "--scope-key", "prototyping",
                     "--text", "Skip during quick prototyping.")
        c1 = run_cli("consult", tmp, "Alex", "prefers", "tests",
                     "--condition", "prototyping")
        prof = run_cli("profile", tmp, "Alex", "--condition", "prototyping",
                       "--render")
        prov = run_cli("provenance", tmp, w2["verdict"]["id"]) if w2 else None
        ver = run_cli("verify", tmp)
        stats = run_cli("stats", tmp)

        if not (init_res and w1 and w2 and c1 and prof and prov and ver and stats):
            problems.append("one or more CLI steps returned None")
        else:
            if c1["verdict"]["value"] != "-":
                problems.append("CLI consult returned wrong scoped value")
            if "conditional:prototyping" not in prof["rendered"]:
                problems.append("CLI profile render missed conditional tag")
            if not prov["primary_log"]["text"].startswith("Skip during"):
                problems.append("CLI provenance mismatch")
            if not ver["ok"]:
                problems.append("CLI verify found issues: {}".format(ver))
            if stats["total_verdicts"] != 2:
                problems.append("CLI stats mismatch: {}".format(stats))

    record("cli_end_to_end", not problems,
           "CLI init/write/consult/profile/provenance/verify/stats passed"
           if not problems else "; ".join(problems))


# ----------------------------------------------------------------------
# Test 20 (v1.0 cross-platform): parallel CLI writes under store_lock.
# ----------------------------------------------------------------------

def test_concurrent_cli_lock():
    problems = []
    cli_path = os.path.join(HERE, "cli.py")
    n_writes = 20

    def write_one(args):
        tmp, idx = args
        proc = subprocess.run(
            [sys.executable, cli_path, "--json", "write", tmp,
             "Alex", "likes", "concurrent_{:02d}".format(idx), "+",
             "--tier", "1", "--authority", "user-stated",
             "--text", "Parallel CLI fact {}.".format(idx)],
            capture_output=True, text=True, check=False,
        )
        return idx, proc.returncode, proc.stderr.strip()

    with tempfile.TemporaryDirectory() as tmp:
        init = subprocess.run(
            [sys.executable, cli_path, "--json", "init", tmp],
            capture_output=True, text=True, check=False,
        )
        if init.returncode != 0:
            problems.append("init failed: {}".format(init.stderr.strip()))
        else:
            with ThreadPoolExecutor(max_workers=8) as pool:
                outcomes = list(pool.map(
                    write_one, [(tmp, i) for i in range(n_writes)]
                ))
            for idx, rc, err in outcomes:
                if rc != 0:
                    problems.append("worker {} rc={} err={}".format(
                        idx, rc, err))
            loaded = VerdictStore.load(tmp)
            if len(loaded.all_verdicts()) != n_writes:
                problems.append("lost concurrent CLI writes: {}/{} survived"
                                .format(len(loaded.all_verdicts()), n_writes))
            assert_link_invariants(loaded, problems)

    record("concurrent_cli_lock", not problems,
           "{}/{} concurrent CLI subprocess writes survived with 0 invariant "
           "errors".format(n_writes, n_writes)
           if not problems else "; ".join(problems))


def main():
    print("Memory Model v1.0, spec, regression, concurrency & CLI tests")
    print("Tier caps: T1 uncapped (never rolls), T2 = {}, T3 = {}"
          .format(TIER_CAPS[2], TIER_CAPS[3]))
    print("-" * 70)
    test_flower()
    test_contradiction()
    test_joke()
    test_gate()
    test_cost()
    test_mechanics()
    test_reversal_survives_capacity()
    test_scoped_coexistence()
    test_resolution()
    test_reversal_outranks_unweighted_later()
    test_multi_reversal_chain()
    test_scope_key_and_context()
    test_authority_and_nonliteral_guard()
    test_delete_and_orphan_invariants()
    test_historical_eviction_and_utf8()
    test_normalization_and_tier_promotion()
    test_subject_profile_and_provenance()
    test_scale_and_thread_safety()
    test_cli_end_to_end()
    test_concurrent_cli_lock()
    print("-" * 70)
    failed = [name for name, ok in RESULTS if not ok]
    print("{}/{} tests passed".format(
        len(RESULTS) - len(failed), len(RESULTS)))
    if failed:
        print("FAILED: {}".format(", ".join(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
