"""Fresh evaluation corpora for Memory Model v2 tests T1-T6.

Separate from the frozen v1 corpus so canonicalization, scope-binding,
triggers, and hybrid-vs-judgement mode comparisons are measured on fresh
inputs with explicit per-item ground truth.
"""

# ----------------------------------------------------------------------
# T6: Fresh 20-item cross-phrasing corpus for canonicalization.
# Each entry:
#   (id, writer_pred, writer_obj, reader_pred, reader_obj,
#    value, scope, scope_key, kind, statement_text)
# At most 3 items exercise the trailing ladder noun list {session, track, take}.
# ----------------------------------------------------------------------

T6_CANONICAL_CORPUS = [
    ("C01", "prefers", "the dark theme", "prefers", "dark theme",
     "+", "global", None, "article", "Alex said: I prefer the dark theme."),
    ("C02", "wants", "weekly reports", "wants", "a weekly report",
     "+", "global", None, "article+inflection", "Alex said: send me weekly reports."),
    ("C03", "takes coffee", "black no sugar", "takes", "coffee black, no sugar",
     "+", "global", None, "boundary+punct", "Alex said: I take coffee black, no sugar."),
    ("C04", "likes", "meeting summaries", "likes", "the meeting summary",
     "+", "global", None, "ies-inflection", "Alex said: I like meeting summaries."),
    ("C05", "uses", "postgres", "uses", "Postgres",
     "+", "global", None, "exception-preserve", "Alex said: I use Postgres for durable data."),
    ("C06", "checks", "build status", "check", "the build status",
     "+", "global", None, "verb+exception", "Alex said: always check the build status."),
    ("C07", "avoids", "cold calls", "avoid", "cold call",
     "+", "global", None, "inflection", "Alex said: I avoid cold calls."),
    ("C08", "prefers", "lo-fi playlists", "prefers", "lo fi playlist",
     "+", "global", None, "punct+inflection", "Alex said: lo-fi playlists help me focus."),
    ("C09", "reads", "release notes", "reads", "the release note",
     "+", "global", None, "article+inflection", "Alex said: I read the release notes."),
    ("C10", "dislikes", "pop-up boxes", "dislike", "pop up box",
     "+", "global", None, "es-inflection", "Alex said: I dislike pop-up boxes."),
    ("C11", "keeps", "a backup key", "keeps", "backup keys",
     "+", "global", None, "article+inflection", "Alex said: keep a backup key handy."),
    ("C12", "reviews", "architecture docs", "review", "the architecture doc",
     "+", "project", "sage-witness", "scoped+inflection",
     "Alex said: for sage-witness, I review architecture docs."),
    ("C13", "runs", "unit tests", "run", "a unit test",
     "+", "project", "sage-witness", "scoped+article",
     "Alex said: on sage-witness, run unit tests before shipping."),
    ("C14", "monitors", "dns records", "monitor", "the DNS record",
     "+", "global", None, "exception+inflection",
     "Alex said: monitor the DNS records closely."),
    ("C15", "watches", "error logs", "watch", "the error log",
     "+", "global", None, "ches-inflection",
     "Alex said: I watch the error logs after deploys."),
    ("C16", "stores", "api credentials", "store", "an API credential",
     "-", "global", None, "article+inflection",
     "Alex said: never store API credentials in plain text."),
    ("C17", "follows", "tech news", "follow", "the tech news",
     "+", "global", None, "exception-preserve",
     "Alex said: I follow tech news daily."),
    ("C18", "prefers", "ambient jazz session", "prefers", "ambient jazz",
     "+", "global", None, "ladder-session",
     "Alex said: I prefer an ambient jazz session while writing."),
    ("C19", "keeps", "vocal commentary track", "keeps", "vocal commentary",
     "-", "global", None, "ladder-track",
     "Alex said: skip the vocal commentary track."),
    ("C20", "saves", "rough draft take", "saves", "rough draft",
     "+", "global", None, "ladder-take",
     "Alex said: always save the rough draft take."),
]

# ----------------------------------------------------------------------
# T5: Scope-binding test cases (framing vs intrinsic vs true binding).
# (id, statement, bad_scope, bad_skey, expected_code, good_scope, good_skey, obj)
# ----------------------------------------------------------------------

T5_SCOPE_BINDING_CASES = [
    ("S01", "By the way, I dislike cilantro.",
     "conditional", "by the way", "FRAMING_OVERBIND", "global", None, "cilantro"),
    ("S02", "For what it's worth, I prefer dark mode.",
     "conditional", "for what it's worth", "FRAMING_OVERBIND", "global", None, "dark mode"),
    ("S03", "In passing, I hate morning meetings.",
     "session", "in passing", "FRAMING_OVERBIND", "global", None, "morning meetings"),
    ("S04", "Generally, keep replies concise.",
     "conditional", "generally", "FRAMING_OVERBIND", "global", None, "concise replies"),
    ("S05", "I prefer an aisle seat on flights over three hours.",
     "conditional", "flights over three hours", "INTRINSIC_OVERBIND",
     "global", None, "aisle seat on long flights"),
    ("S06", "I like hiking when the trail is empty.",
     "conditional", "when the trail is empty", "INTRINSIC_OVERBIND",
     "global", None, "hiking on empty trails"),
    ("S07", "I enjoy rain at night.",
     "conditional", "at night", "INTRINSIC_OVERBIND", "global", None, "rain at night"),
    ("S08", "I like cooking when cooking alone.",
     "conditional", "when cooking alone", "INTRINSIC_OVERBIND",
     "global", None, "cooking alone"),
    ("S09", "At the downtown studio, keep monitor volume low.",
     "conditional", "at the downtown studio", "SCOPE_KEY_PREPOSITION",
     "conditional", "downtown studio", "low monitor volume"),
    ("S10", "During the architecture review, give full explanations.",
     "conditional", "during the architecture review", "SCOPE_KEY_PREPOSITION",
     "conditional", "architecture review", "detailed explanations"),
    ("S11", "For the API rewrite, stick to stdlib only.",
     "project", "for the API rewrite", "SCOPE_KEY_PREPOSITION",
     "project", "API rewrite", "stdlib only"),
    ("S12", "When working on the release checklist, include rollback steps.",
     "conditional", "working on the release checklist", "SCOPE_KEY_PREPOSITION",
     "conditional", "release checklist", "rollback steps"),
]

# ----------------------------------------------------------------------
# T4: Hybrid value over bare verdicts (10 multi-constraint scenarios).
# Each scenario queries a verdict where a triggered capsule surfaces an
# essential Tier 1 safety/compliance constraint or superseded reversal
# context that a bare verdict alone omits.
# ----------------------------------------------------------------------

T4_HYBRID_SCENARIOS = [
    ("H01", "Alex", "prefers", "shellfish", "global", None, "dinner menu",
     "penicillin", "Tier 1 allergy constraint co-surfaced for medical/dining safety"),
    ("H02", "Alex", "prefers", "deploy target", "project", "payments", "deploy payments",
     "replaces:", "Contested reversal history shows superseded deploy target"),
    ("H03", "Alex", "prefers", "detailed explanations", "conditional", "architecture",
     "architecture review", "no third-party", "Conditional co-constraint surfaced alongside verdict"),
    ("H04", "Alex", "uses", "staging port", "project", "payments", "deploy payments",
     "replaces:", "Contested staging port reversal includes replaced port"),
    ("H05", "Alex", "prefers", "concise summaries", "conditional", "incident",
     "incident response", "pager escalation", "Incident Tier 1 escalation rule co-surfaced"),
    ("H06", "Alex", "approves", "auto-merge", "project", "payments", "deploy payments",
     "two approvals", "Payments Tier 1 compliance rule co-surfaced"),
    ("H07", "Alex", "prefers", "fast builds", "conditional", "architecture",
     "architecture review", "no third-party", "Architecture constraint co-surfaced"),
    ("H08", "Alex", "wants", "daily digest", "conditional", "incident",
     "incident response", "pager escalation", "Incident rule co-surfaced on digest query"),
    ("H09", "Alex", "uses", "canary rollout", "project", "payments", "deploy payments",
     "two approvals", "Payments rollout requires Tier 1 approval rule"),
    ("H10", "Alex", "likes", "spicy food", "global", None, "dinner menu",
     "penicillin", "Tier 1 safety constraint surfaced on dining/health trigger"),
]
