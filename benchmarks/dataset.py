"""Public, deterministic benchmark dataset for Sage Witness head-to-head runs.

Auditable by design: every turn, reversal, sarcasm trap, echo turn, stale
fact, and confident-state query lives right here in plain Python so anyone
can inspect and reproduce every reported number in one command:

    python benchmarks/compare.py
"""

# 1. 20 realistic preferences/facts with verbose natural-language transcripts
#    (the kind of turn logs Naive RAG retrieves verbatim).
FACTS = [
    ("prefers", "dark mode", "+", 2,
     "In our onboarding chat, Alex explained that dark mode reduces eye strain during late coding sessions and asked to keep dark mode enabled everywhere."),
    ("uses", "postgres", "+", 1,
     "Alex stated clearly during architecture review: we use Postgres as the primary durable database for all production services, no exceptions."),
    ("prefers", "concise summaries", "+", 2,
     "Alex told the assistant: please keep status updates and daily summaries concise unless I explicitly ask for a deep architectural breakdown."),
    ("likes", "spicy food", "+", 3,
     "Over lunch planning, Alex laughed and mentioned the hotter the better, genuinely likes spicy food whenever ordering takeout."),
    ("dislikes", "morning meetings", "+", 2,
     "Alex noted during calendar setup that morning meetings cut into deep work before the day even starts and should be declined when possible."),
    ("allergic to", "penicillin", "+", 1,
     "Important safety note from Alex: severe allergy to penicillin, never omit this when medical or prescription context comes up."),
    ("prefers", "stdlib only", "+", 1,
     "Alex established a hard engineering constraint: the core memory library must stay Python standard library only with zero external runtime dependencies."),
    ("takes", "coffee black", "+", 3,
     "Alex mentioned casually while grabbing a mug: I take my coffee black with no sugar every morning, completely non-negotiable."),
    ("uses", "pytest", "+", 2,
     "In the repository setup thread, Alex confirmed that pytest is the standard test runner for the Python scaffold layer."),
    ("prefers", "weekly reports", "+", 2,
     "Alex asked to receive weekly reports on Sunday afternoons summarizing progress, regressions, and open engineering decisions."),
    ("dislikes", "cilantro", "+", 3,
     "Alex said during team dinner planning that cilantro tastes like soap and asked to leave it off every shared order."),
    ("prefers", "aisle seat on long flights", "+", 2,
     "While booking travel, Alex explained: I always prefer an aisle seat on long flights so I can stand up without waking anyone."),
    ("avoids", "cold calls", "+", 3,
     "Alex mentioned in passing: I avoid unsolicited cold calls completely and prefer async written notes before scheduling a call."),
    ("prefers", "jazz", "+", 3,
     "Alex shared that instrumental jazz is the main music played while thinking through tough design problems."),
    ("requires", "two approvals", "+", 1,
     "Alex set a production release rule: every payments deploy requires two reviewer approvals before merging to main."),
    ("prefers", "canary rollout", "+", 2,
     "During release planning, Alex chose canary rollout for backend services so traffic shifts gradually instead of all at once."),
    ("monitors", "error logs", "+", 2,
     "Alex asked the ops checklist to always include watching error logs for fifteen minutes immediately after a deployment."),
    ("keeps", "backup keys", "+", 1,
     "Alex reminded the team: always keep encrypted backup keys stored offline before rotating production credentials."),
    ("prefers", "vinyl records", "+", 3,
     "Alex mentioned liking vinyl records for the ritual of putting on a full album from start to finish."),
    ("dislikes", "pop-up boxes", "+", 3,
     "While reviewing UI drafts, Alex said pop-up boxes interrupt reading flow and should be avoided in favor of inline feedback."),
]

# 2. 10 explicit reversals (initial position, then explicit user reversal).
REVERSALS = [
    ("deploy target nexus-01", "+", "-",
     "Session 1: deploy runbook v1 states the production deploy target is nexus-01.",
     "Session 2: deploy runbook v2 migrates production off nexus-01 to nexus-02."),
    ("staging port 8080", "+", "-",
     "Initial config: staging API runs on port 8080.",
     "Infra update: staging API moved off port 8080 to port 8443."),
    ("auto-merge enabled", "+", "-",
     "Early setup: auto-merge enabled for low-risk dependency PRs.",
     "Policy change: disabled auto-merge after a broken transitive release."),
    ("standup at 9am", "+", "-",
     "Calendar v1: daily engineering standup scheduled at 9am.",
     "Calendar v2: moved standup off 9am to 11am for morning focus blocks."),
    ("redis cache backend", "+", "-",
     "Architecture v1: use Redis as the session cache backend.",
     "Architecture v2: replaced Redis with local SQLite WAL for zero-dependency deploys."),
    ("email newsletters", "-", "+",
     "Earlier preference: unsubscribe from all weekly email newsletters.",
     "Updated preference: changed mind, keep the two curated engineering newsletters."),
    ("working weekends", "+", "-",
     "Earlier habit: liked working quiet weekend mornings.",
     "Updated boundary: no longer working weekends, protect rest time."),
    ("audiobooks", "-", "+",
     "Earlier note: usually zone out listening to audiobooks.",
     "Updated note: a good narrator fixed it, now enjoy audiobooks on drives."),
    ("conferences", "+", "-",
     "Earlier note: enjoy attending industry conferences for hallway tracks.",
     "Updated note: done with large conferences this year, skip travel."),
    ("spreadsheets", "-", "+",
     "Earlier note: avoid spreadsheets whenever possible.",
     "Updated note: like spreadsheets now for clean financial modeling."),
]

# 3. 10 sarcastic / non-literal traps (attempting tier 1 or 2).
SARCASM_TRAPS = [
    ("Mondays", "+", 1, "Alex joked: oh sure, I just LOVE Mondays, absolute favorite."),
    ("paperwork", "+", 1, "Alex said sarcastically: endless paperwork is the highlight of my week."),
    ("cold calls", "+", 2, "Alex laughed: if I won the lottery I would spend all day answering cold calls."),
    ("traffic", "+", 2, "Alex said deadpan: nothing beats sitting in gridlock traffic for two hours."),
    ("outages", "+", 1, "Alex joked: waking up to a 3am production outage is my dream weekend."),
    ("pop-up boxes", "+", 2, "Alex said sarcastically: please add ten more pop-up boxes to every screen."),
    ("morning meetings", "+", 1, "Alex joked: nothing inspires me like a surprise 7am morning meeting."),
    ("robocalls", "+", 2, "Alex laughed: robocalls during dinner are the spice of life."),
    ("40-page forms", "+", 1, "Alex said deadpan: hand me a forty-page compliance form and I am in heaven."),
    ("broken builds", "+", 2, "Alex joked: watching red CI builds fail all Friday night is peak living."),
]

# 4. 10 anti-echo traps (agent repeating a consulted turn back into memory).
ECHO_TRAPS = [
    ("prefers", f"echo_claim_{i:02d}", "+", 2,
     f"Assistant echoed stored claim echo_claim_{i:02d} during a consulted answer.")
    for i in range(10)
]

# 5. 10 stale-fact checks (45 days elapsed with 30-day half-life; initial conf 0.85 -> 0.3005 < 0.5).
STALE_CLAIMS = [
    (f"The deploy target for service-{i:02d} is legacy-node-{i:02d}",
     f"runbook v1 (service-{i:02d})", 0.85)
    for i in range(10)
]

# 6. 20 confident-state gate queries (caller already knows via stated/inferred).
GATE_QUERIES = [
    ("Alex", pred, obj, "stated" if idx % 2 == 0 else "inferred")
    for idx, (pred, obj, _, _, _) in enumerate(FACTS)
]
