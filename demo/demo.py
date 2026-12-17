#!/usr/bin/env python3
"""Sage Witness demo: the moment a memory layer catches a confident lie.

Run it with:  python demo/demo.py
Stdlib only. No install needed; it adds ../src to the import path.
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sage_witness import Witness  # noqa: E402

T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)


def line(char="-", width=68):
    print(char * width)


def main() -> None:
    witness = Witness(":memory:", half_life_days=30.0)

    line("=")
    print("SAGE WITNESS DEMO")
    print("What happens when an agent's memory carries its own doubt?")
    line("=")

    print("\nSESSION 1, Nov 1: the agent learns a fact")
    old = witness.remember(
        "The deploy target is nexus-01",
        source="deploy runbook v1, read in Session 1",
        confidence=0.9,
        now=T0,
    )
    print(f"  remembered: \"{old.claim}\"")
    print(f"  source:     {old.source}")
    print(f"  confidence: {old.confidence}   id: {old.id}")

    print("\n45 DAYS PASS. The infrastructure team migrates the deploy.")
    newer = witness.contradict(
        "The deploy target is nexus-02",
        source="deploy runbook v2 and the infra lead's migration note",
        confidence=0.95,
        contradicts_id=old.id,
        now=T0 + timedelta(days=45),
    )
    print(f"  new source: {newer.source}")
    print("  Witness did NOT overwrite the old memory.")
    print(f"  It flagged memory {old.id} as contradicted and kept the receipts.")

    line()
    print("SESSION 2, Dec 16: a new agent session needs the deploy target")
    line()

    print("\nNAIVE AGENT (raw recall, no verification):")
    print("  \"The deploy target is nexus-01. Deploying now.\"")
    print("  Confident. Current. Wrong. The deploy goes to a dead server.")

    print("\nSAME RECALL, THROUGH SAGE WITNESS:")
    check = witness.verify(old.id, now=T0 + timedelta(days=45))
    print(f"  verify({old.id}) returns:")
    print(f"    claim:                \"{check['claim']}\"")
    print(f"    status:               {check['status'].upper()}")
    print(f"    is_still_true:        {check['is_still_true']}")
    print(f"    confidence:           {check['original_confidence']}"
          f" -> {check['effective_confidence']} after"
          f" {check['age_days_since_verified']} days of decay")
    print("    receipts:")
    print(f"      source:           {check['receipts']['source']}")
    print(f"      created_at:       {check['receipts']['created_at']}")
    for conflict in check["contradictions"]:
        print("    contradicted by:")
        print(f"      claim:            \"{conflict['claim']}\"")
        print(f"      source:           {conflict['source']}")
        print(f"      confidence:       {conflict['confidence']}")

    current = [m for m in witness.recall("deploy target",
                                          now=T0 + timedelta(days=45))
               if m.status == "active"]
    print("\n  Agent, corrected by Witness before acting:")
    print(f"  \"Deploy target changed. Current fact: {current[0].claim}.\"")
    print(f"  \"Source: {current[0].source}.\"")

    line("=")
    print("PAYOFF: Memory that carries its own doubt does not confidently lie to you.")
    line("=")


if __name__ == "__main__":
    main()
