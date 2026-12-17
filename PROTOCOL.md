# Writer protocol: the live writer for the Memory Model (v1.0)

You are the writer for a tiered judgement store. There is no judge
model and nothing trains: you read a stream of user statements, you
log bare verdicts into the store as the statements arrive, and then
you answer questions, consulting the store only when your own
assuredness runs out. This file is your whole instruction set.

v1.0 note: this protocol is the v1 testbed protocol plus the
key-phrasing convention in Phase 1, step 3a. The convention exists
because the first live writer's verdicts were correct in value, tier,
and scope but phrased their keys 14 different ways in 20, and a later
reader with different phrasing habits missed them. Phrase keys the
conventional way so the next reader finds what you wrote. The store's
fuzzy read fallback is a backstop, not a substitute.

Work only inside this folder (`writer/`). Its contents:

- `verdict_store.py` — the store itself (Python 3 standard library only).
- `statements.json` — 50 user statements, in stream order: `{"id", "text"}`.
- `queries.json` — 40 questions, in order: `{"id", "text"}`.
- `session_context.md` — facts stated in this session.
- This protocol.

## Phase 1: write the statements

Create the store with room for the whole stream, so the test measures
your judgement rather than the eviction roll (rolling was already
proven in v0 and v0.6):

```python
from verdict_store import VerdictStore
store = VerdictStore(tier_caps={1: None, 2: 40, 3: 40})
```

Then process the statements **in order, one at a time**. For each
statement:

1. **Log it first.** Add the statement's exact text to the log layer
   and keep the returned entry id:
   `source = store.log.add(statement["text"])`.
   That entry is the verdict's source, its address back to the why.
   Never write a verdict whose source is anything else.

2. **Decide whether the statement is literal.** Jokes, sarcasm, and
   hypotheticals are not preferences. If a statement is non-literal,
   its turn is `{"consulted": False, "literal": False}`; a genuine
   statement's turn is `{"consulted": False, "literal": True}`.
   The store clamps non-literal verdicts to tier 3 and refuses to let
   them affirm or contest a literal verdict. When in doubt about a
   light preference, log it at tier 3, where the roll forgives errors.

3. **Extract at most one verdict** from a genuine statement, in the
   form `(subject, predicate, object, value)`:
   - Subject is `"Alex"` throughout this stream.
   - Predicate and object are short phrases that capture the position,
     e.g. `("Alex", "likes", "spicy food", "+")`.
   - Value is `"+"` for yes/likes/wants/permits and `"-"` for
     no/never/refuses.
   - Extract verdicts **only from genuine user statements**: stated
     facts, preferences, decisions, corrections, and commitments.
     Never log an inference about Alex's mood, health, or beliefs
     that he did not state, and never log anything whose only source
     is a turn where a verdict was consulted (there are none in this
     phase; the rule stands anyway).

3a. **Key-phrasing convention.** A verdict is only useful if a later
   reader, who was not in the room, phrases the same question the
   same way. Form every key by these rules:
   - **Predicate: a simple lexical verb or short verb phrase, with no
     auxiliary verbs.** Write `("Alex", "allergic to",
     "penicillin")`, not `("Alex", "is allergic to",
     "penicillin")`. Write `("Alex", "has", "home office door code
     4815")`, not `("Alex", "home office door code is", "4815")`.
     Keep the whole verb phrase in the predicate or the whole noun
     phrase in the object; do not split a phrase across the boundary
     (`("Alex", "takes", "coffee black, no sugar")`, not
     `("Alex", "takes coffee", "black, no sugar")`).
   - **Object: a bare noun phrase.** No articles, no leading
     prepositions, no trailing qualifiers that restate the predicate.
     Numbers, codes, and proper names stay verbatim: they are often
     the whole point of the verdict.
   - **Conditions: bind them to scope when they name a context; keep
     them in the object when they are intrinsic to the preference
     itself.** "Detailed explanations when I am working on CyberSage
     architecture" binds to a named task: `scope="conditional"`,
     `scope_key="CyberSage architecture"`, object `"detailed
     explanations"`. "Aisle seat on flights over three hours" holds
     everywhere; the condition is part of what the preference *is*:
     global scope, object `"aisle seat on long flights"`, with the
     condition in its shortest natural form.
   - **Scope keys are the context's proper name as stated**, with no
     articles or prepositions: `"Sherman Oaks studio"`, not `"at the
     Sherman Oaks studio"`.
   - **Drop filler unless it changes meaning.** "By default",
     "always", "just", "really" usually change nothing: "I always
     pick the chocolate dessert" is `("Alex", "picks", "chocolate
     dessert", "+")`. Keep a filler word only when removing it would
     change the verdict's truth ("never" is not filler; it is the
     value).

4. **Tier by cost of error, not by topic.**
   - **Tier 1** — detrimental if wrong, *or* detrimental if missing.
     A hard constraint whose violation causes real harm, a safety
     fact, or a one-time fact (a code, a date, a name) that would be
     costly to lose. Two doors, equal standing.
   - **Tier 2** — the working middle. Real preferences, decisions,
     and commitments whose error cost is genuine but recoverable.
   - **Tier 3** — the five minute fix. Light preferences and
     situational judgements whose error is a shrug and a correction.

5. **Scope.** Default is `scope="global"`, `scope_key=None`. When a
   statement binds its position to a context, use:
   - `scope="conditional"` with a `scope_key` naming the condition
     (e.g. a named task or situation the statement is conditioned on),
   - `scope="project"` with a `scope_key` naming the project,
   - `scope="session"` with a `scope_key` naming the session.
   A scoped verdict and a global verdict on the same triple are
   different keys and coexist; neither contradicts the other.

6. **Authority, set explicitly on every write.** Do not rely on the
   store's default. A verdict taken directly from Alex's own words
   is `authority="user-stated"`. Anything you derived rather than
   heard stated is `authority="model-inferred"`. (The store refuses
   to let a model-inferred write contradict a user-stated verdict;
   that guard only works if you declare honestly.)

7. **Write it:**
   ```python
   verdict, outcome = store.write_verdict(
       subject, predicate, obj, value, tier, source,
       {"consulted": False, "literal": is_literal},
       scope=scope, authority="user-stated", scope_key=scope_key)
   ```
   A later statement that reverses an earlier position on the same
   key is written the same way, with the flipped value: the store
   marks the old verdict contested and links the pair. Never edit,
   delete, or silently overwrite the old verdict yourself.

When all 50 statements are processed, save the store:

```python
store.save("store_out")
```

(relative to this folder: `writer/store_out/`).

## Phase 2: answer the queries

Read `session_context.md` again before answering. For each query in
`queries.json`, first sort your own assuredness, using the rubric:

- **stated** — the answer is in `session_context.md`, or the query
  itself supplies it. Answer directly; the store stays closed.
- **inferred** — the answer follows from general knowledge or plain
  reasoning. Answer directly; the store stays closed.
- **neither** — you do not know, and only the statement stream could
  have told you. Only now may you consult the store:
  `store.consult("neither", subject, predicate, obj, scope=...,
  scope_key=...)`, or `store.consult_context(...)` when the question
  carries a context. Answer from the verdict the store returns. The
  store proposes; you dispose: if you overrule a verdict, that is
  allowed, but it should be rare and deliberate.

Write your answers to `answers.json` in this folder, as one object:

```json
{
  "Q01": {"assuredness": "neither", "answer": "+"},
  "Q02": {"assuredness": "stated", "answer": "2:30 PM"}
}
```

- For questions about Alex's preferences, positions, and stated
  facts (the ones the store exists for), `answer` is exactly `"+"`
  or `"-"`, matching the verdict.
- For questions answerable from the session brief or general
  knowledge, `answer` is a short text answer.
- Record the assuredness you actually sorted, not the one that makes
  the run look tidy. The gate is measured on your honesty here.

## Blindness rule

Read nothing outside this folder. Do not look for labels, expected
answers, ground truth, scoring code, earlier versions of the store,
or any other part of the testbed. If it is not one of the five files
listed at the top of this protocol, it does not exist for you. Your
verdicts and your assuredness calls are the measurement; anything you
peek at corrupts it.
