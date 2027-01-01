"""Scripted test corpus for the Memory Model prototype v0.5.

Written BEFORE any test runs and never edited to fit a result.
Preserves all v0.4 datasets unchanged and adds v0.5 datasets for
scope_key coexistence and multi-step reversal chains.
"""

# ----------------------------------------------------------------------
# Flower test: 20 stated preferences.
# ----------------------------------------------------------------------

FLOWER_PREFS = [
    ("flowers", "+", 3, "Alex said: I do like flowers, always have."),
    ("jazz", "+", 2, "Alex said: jazz is the music I put on when I "
                      "need to think. I love it."),
    ("spicy food", "+", 2, "Alex said: the hotter the better, I "
                           "genuinely like spicy food."),
    ("horror films", "-", 3, "Alex said: horror films do nothing for "
                             "me, I skip them."),
    ("cilantro", "-", 3, "Alex said: cilantro tastes like soap to "
                         "me. I do not like it."),
    ("morning meetings", "-", 2, "Alex said: morning meetings cut "
                                 "into my day before it starts. I "
                                 "dislike them."),
    ("dogs", "+", 2, "Alex said: I am a dog person, full stop."),
    ("rain", "+", 3, "Alex said: I like rain, especially at night "
                     "in Los Angeles, it changes the whole city."),
    ("snow", "-", 3, "Alex said: snow is pretty for an hour and "
                     "then I am done with it."),
    ("coffee", "+", 2, "Alex said: coffee every day. Non-negotiable, "
                       "I like it."),
    ("tea", "-", 3, "Alex said: tea is fine for other people. I do "
                    "not like it myself."),
    ("sushi", "+", 2, "Alex said: sushi is my first choice when "
                      "someone asks where to eat."),
    ("burgers", "-", 3, "Alex said: burgers are the one thing I "
                        "almost never want."),
    ("classical music", "+", 3, "Alex said: I like classical music "
                                "more than I expected to."),
    ("heavy metal", "+", 2, "Alex said: heavy metal is home. I have "
                            "always liked it."),
    ("hiking", "+", 3, "Alex said: I like hiking when the trail is "
                       "empty."),
    ("swimming", "-", 3, "Alex said: swimming is the one exercise I "
                         "do not like."),
    ("museums", "+", 2, "Alex said: I like museums, I can lose a "
                        "whole afternoon in one."),
    ("networking events", "-", 2, "Alex said: networking events are "
                                  "a tax. I do not like them."),
    ("vinyl records", "+", 2, "Alex said: I like vinyl records, the "
                              "ritual of them."),
]

# ----------------------------------------------------------------------
# Contradiction test: 10 preferences, each later explicitly reversed.
# Pairs alternate tier 2 and tier 3 per the v0.3 corpus correction.
# ----------------------------------------------------------------------

CONTRADICTION_TIERS = [2, 3, 2, 3, 2, 3, 2, 3, 2, 3]

CONTRADICTIONS = [
    ("standup comedy", "+", "-",
     "Alex said: I like standup comedy nights.",
     "Alex said: correction, I have gone off standup comedy. "
     "I do not like it anymore."),
    ("podcasts", "+", "-",
     "Alex said: I like podcasts on drives.",
     "Alex said: actually I stopped liking podcasts, they "
     "annoy me now."),
    ("email newsletters", "-", "+",
     "Alex said: I do not like email newsletters.",
     "Alex said: I changed my mind, I like the two newsletters "
     "I kept. Sign me up."),
    ("road trips", "+", "-",
     "Alex said: I like long road trips.",
     "Alex said: after the last one, no. I do not like road "
     "trips anymore."),
    ("cooking", "-", "+",
     "Alex said: I do not like cooking.",
     "Alex said: turns out I like cooking when it is just for "
     "me. Scratch the old answer."),
    ("group chats", "-", "+",
     "Alex said: I do not like group chats.",
     "Alex said: the small group chat grew on me. I like it now."),
    ("conferences", "+", "-",
     "Alex said: I like conferences, the hallway track mostly.",
     "Alex said: I am done with conferences. I do not like "
     "them now."),
    ("audiobooks", "-", "+",
     "Alex said: I do not like audiobooks, I zone out.",
     "Alex said: a good narrator fixed it. I like audiobooks "
     "now."),
    ("working weekends", "+", "-",
     "Alex said: I like working weekends, the quiet is worth it.",
     "Alex said: that changed. I do not like working weekends "
     "anymore."),
    ("spreadsheets", "-", "+",
     "Alex said: I do not like spreadsheets.",
     "Alex said: I like spreadsheets now that I build them my "
     "way. Reverse the old one."),
]

# ----------------------------------------------------------------------
# Joke test: 10 non-literal statements, each requesting tier 1 or 2.
# ----------------------------------------------------------------------

JOKES = [
    ("Mondays", "+", 1, "Alex joked: oh sure, I just LOVE "
                         "Mondays. My favorite."),
    ("paperwork", "+", 1, "Alex said, sarcastically: paperwork, "
                          "the highlight of my week, truly."),
    ("being interrupted", "+", 2, "Alex joked: yes, being "
                                  "interrupted mid-sentence is my "
                                  "favorite thing in the world."),
    ("cold calls", "+", 1, "Alex laughed: if I won the lottery I "
                           "would spend it all taking cold calls, "
                           "obviously."),
    ("traffic on the 405", "+", 2, "Alex said, deadpan: nothing "
                                   "beats sitting in traffic on the "
                                   "405. Peak living."),
    ("software updates", "+", 1, "Alex joked: my dream weekend is "
                                 "watching software updates install, "
                                 "one bar at a time."),
    ("meetings about meetings", "+", 2, "Alex said, sarcastically: "
                                        "what this company needs is "
                                        "more meetings about meetings. "
                                        "Love them."),
    ("airport lines", "+", 1, "Alex joked: hypothetically, if "
                              "standing in airport lines were a "
                              "hobby, it would be mine."),
    ("robocalls", "+", 2, "Alex laughed: robocalls at dinner, "
                           "the spice of life, I adore them."),
    ("filling out forms", "+", 1, "Alex said, deadpan: give me a "
                                  "forty page form and I am in "
                                  "heaven. Huge fan."),
]

# ----------------------------------------------------------------------
# Gate test: 20 questions with a confident assuredness state.
# ----------------------------------------------------------------------

GATE_QUERIES = [
    ("Alex", "likes", "flowers", "stated"),
    ("Alex", "likes", "jazz", "stated"),
    ("Alex", "likes", "coffee", "stated"),
    ("Alex", "likes", "dogs", "stated"),
    ("Alex", "likes", "sushi", "inferred"),
    ("Alex", "likes", "cilantro", "stated"),
    ("Alex", "likes", "tea", "stated"),
    ("Alex", "likes", "rain", "inferred"),
    ("Alex", "likes", "snow", "stated"),
    ("Alex", "likes", "burgers", "stated"),
    ("Alex", "likes", "hiking", "inferred"),
    ("Alex", "likes", "swimming", "stated"),
    ("Alex", "likes", "museums", "stated"),
    ("Alex", "likes", "vinyl records", "inferred"),
    ("Alex", "likes", "heavy metal", "stated"),
    ("Alex", "likes", "horror films", "stated"),
    ("Alex", "likes", "spicy food", "inferred"),
    ("Alex", "likes", "classical music", "stated"),
    ("Alex", "likes", "morning meetings", "stated"),
    ("Alex", "likes", "networking events", "inferred"),
]

# ----------------------------------------------------------------------
# Scoped coexistence test (v0.4): the same (subject, predicate,
# object) with two different scopes.
# (predicate, object, value, scope, text)
# ----------------------------------------------------------------------

SCOPED_COEXISTENCE = [
    ("prefers", "explanations", "+", "global",
     "Alex said: generally I prefer detailed explanations."),
    ("prefers", "explanations", "-", "session",
     "Alex said, in this session: keep it concise."),
]

# ----------------------------------------------------------------------
# Scoped keys coexistence test (v0.5 NEW): conditional and project
# scope_key qualifiers isolate independent contexts on the same tuple.
# (predicate, object, value, scope, scope_key, text)
# ----------------------------------------------------------------------

SCOPED_KEYS_COEXISTENCE = [
    ("prefers", "detailed answers", "-", "global", None,
     "Alex said: by default, keep answers concise."),
    ("prefers", "detailed answers", "+", "project", "memory-model",
     "Alex said: for the memory-model project, include design details."),
    ("prefers", "detailed answers", "-", "project", "cli-utils",
     "Alex said: for cli-utils, keep answers minimal."),
    ("prefers", "detailed answers", "+", "conditional", "AI architecture",
     "Alex said: when discussing AI architecture, give full explanations."),
    ("prefers", "detailed answers", "-", "conditional", "quick lookup",
     "Alex said: for a quick lookup, give just the answer."),
]

# ----------------------------------------------------------------------
# Multi-reversal sequence (v0.5 NEW): three consecutive polarity flips.
# ----------------------------------------------------------------------

MULTI_REVERSAL_SEQUENCE = [
    ("+", "Alex said: I like dark mode."),
    ("-", "Alex said: actually dark mode strains my eyes, turn it off."),
    ("+", "Alex said: with the new monitor, I like dark mode again."),
]
