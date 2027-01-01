#!/usr/bin/env python3
"""Cross-phrasing retrieval test.

Loads a frozen writer store with the v1 code and queries every
preference key exactly as written in a ground-truth file, simulating
a later reader whose phrasing is the ground truth's, not the writer's.
A query resolves if consult() returns a verdict whose value matches
the ground truth. Also reports the exact-key formation rate: how many
of the writer's preference verdicts carry a key identical (after the
store's own normalization) to the ground-truth key, found by mapping
each verdict to its source statement through the log layer.

Usage:
    python3 test_retrieval.py STORE_OUT_DIR GROUND_TRUTH_JSON

Exit 0 if at least 18/20 queries resolve, else 1.
"""

from __future__ import annotations

import json
import os
import sys

_SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from sage_witness.core_layer.verdict_store import VerdictStore  # noqa: E402


def main(argv) -> int:
    if len(argv) != 3:
        print("usage: test_retrieval.py STORE_OUT_DIR GROUND_TRUTH_JSON")
        return 2
    store_out, gt_path = argv[1], argv[2]
    with open(gt_path, encoding="utf-8") as fh:
        gt = json.load(fh)
    store = VerdictStore.load(store_out)

    by_text = {}
    for v in store.all_verdicts():
        entry = store.log.get(v["source"])
        if entry is not None:
            by_text[entry["text"]] = v

    prefs = [s for s in gt["statements"] if s["kind"] == "preference"]
    resolved = 0
    exact_keys = 0
    print("Cross-phrasing retrieval: {} preference keys".format(len(prefs)))
    for s in prefs:
        g = s["verdict"]
        got = store.consult("neither", g["subject"], g["predicate"],
                            g["object"], scope=g["scope"],
                            scope_key=g["scope_key"])
        writer_v = by_text.get(s["text"])
        if writer_v is not None:
            same_key = (
                store._norm(writer_v["subject"]) == store._norm(g["subject"])
                and store._norm(writer_v["predicate"]) == store._norm(g["predicate"])
                and store._norm(writer_v["object"]) == store._norm(g["object"])
                and writer_v.get("scope", "global") == g["scope"]
                and (None if writer_v.get("scope_key") is None
                     else store._norm(writer_v["scope_key"]))
                == (None if g["scope_key"] is None
                    else store._norm(g["scope_key"])))
            if same_key:
                exact_keys += 1
        if got is not None and got["value"] == g["value"]:
            resolved += 1
            print("  {} RESOLVED {:>5} score={:.3f} -> ({}, {}, {})".format(
                s["id"], got["match"], got["match_score"],
                got["subject"], got["predicate"], got["object"]))
        else:
            print("  {} MISS (consult returned {})".format(
                s["id"], "None" if got is None
                else "value {}".format(got["value"])))
    print("-" * 70)
    print("resolved {}/{} (bar 18); exact-key formation {}/{}".format(
        resolved, len(prefs), exact_keys, len(prefs)))
    return 0 if resolved >= 18 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
