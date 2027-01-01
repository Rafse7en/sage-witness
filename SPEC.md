# The Memory Model: a judgement store

Spec v1.0, December 12, 2026.
From Alex's idea in the design thread, December 10, 2026, 3:58 PM, and the design session that followed it the same afternoon. Advanced by Alex through v0.4 to v0.6 (December 12, 2026), reviewed the same day, measured against two blind live writers, and finalized as v1.0.

Status: finalized. v1.0 supersedes v0.3. The design from v0.3 stands unchanged except for what Alex's v0.4 to v0.6 added (scope and scope_key, authority ranks, the resolution lifecycle, normalization; section 15) and what v1.0 adds (key canonicalization, section 16, and the decisions addendum, section 17). The core store implementation and test suites live in `src/sage_witness/core_layer/` and `src/sage_witness/core_layer/tests/`.

## What changed from v0.1, and whose change it was

1. **No judge model (Alex, 4:10 PM).** v0.1 had a separate small model distilling verdicts. Alex removed it: the main model logs the verdicts itself, the way it already logs memories. Nothing trains, so the self-training failure mode is deleted by construction, not managed.
2. **The trigger is the main model's assuredness (Alex, 4:05 PM).** v0.1 injected matching verdicts at answer time, gated by the verdict's own confidence. Alex's version: the store is only consulted when the main model is below a threshold of assuredness about its own answer. The verdict proposes; the main model can always override.
3. **The why lives outside the store (Alex, 4:05 PM).** v0.1 paired every verdict with provenance and a quote inside the store. Alex split it: the store holds bare yes/no, plus/minus verdicts with no context as to why. The why is kept at the log layer, the MEMORY.md layer, and is pulled only when provenance is required.
4. **Three tiers, sorted by cost of error (Alex, 4:12 PM and 4:15 PM).** v0.1 had a single store with an eviction ladder. Alex's design: verdicts are logged in priority, in three tiers, with a rolling window. Important verdicts sit at the front and never roll off; less important ones roll away at the end. Tier placement can be dictated by the user if they please; for users who trust their models, the model decides by consequence: a yes or no that would be detrimental if wrong goes high, one that would be a quick five minute fix if wrong goes low. The tiers are customizable.
5. **Correction of record.** Early v0.1 review commentary framed the rolling window as recency-based and warned against it. Alex corrected this at 4:12 PM: he never said recency. The window rolls by tier and priority, not by how recently a verdict was touched. The warning is withdrawn; the tier design answers the underlying concern by construction.
6. **One addition proposed in review, decided by Alex (4:24 PM):** tier one also catches verdicts that would be detrimental if *missing*, not only detrimental if wrong. His words: "detrimental if missing is just as much of a failure mode as wrong. Same tier." See section 5.

## 1. The idea, in his words

> "I wonder why instead of speculative decoding we can make a 'memory model' one that stores memories in hyper compressed cryptographic language, the side car would have a limit to how much it can keep in memory, but it would be in some type of binary like JEV, so essentially a judgement model that trains itself as context rolls in, so when the user asks 'do you like flowers?' & the model has said before it does like flowers, the judge mode sidecar would inject a yes & send to the model for review. IT is a far cry from perfect memory but I think would help a ton."

The refinements that reshaped it are also his, from the same afternoon: the gate at 4:05 PM, the removal of the judge at 4:10 PM, the tiers at 4:12 PM and 4:15 PM.

## 2. The thesis, in one line

Store judgements, not transcripts. The main model writes down its conclusions as bare verdicts, in tiers set by what an error would cost, and consults them only when its own assuredness runs low. RAG makes the model re-read the transcript and re-derive the conclusion every time, at full price. The store skips the re-derivation. It also matches how human memory actually works, which is Alex's own argument: nobody recalls the conversation, they recall the repaint. This design stops apologizing for the repaint and engineers it on purpose, with the repaint kept as a first-class, correctable object, and the original kept in the logs for when provenance is demanded.

## 3. Architecture

Three parts. Nothing else. Notably, there is no second model.

1. **The writer is the main model.** As context rolls in, the main model logs verdicts the way it already logs memories: as part of its normal work, or in a consolidation pass. It does not train. It writes records.
2. **The verdict store.** A hard-capped store of bare verdicts, organized in three tiers (section 5), rolling by priority inside the tiers that roll (section 6). The store holds no reasons. A verdict in the store is a conclusion and an address, nothing more.
3. **The log layer.** The ordinary memory logs, the MEMORY.md layer, hold the why: what was said, when, in what context. The store's records point at log entries. Provenance is an escalation to this layer, not a property of the store.

Read path, the flower example:

- Session 12: Alex says he likes flowers. The main model logs a verdict: likes flowers, plus, tier set by consequence (low; a wrong answer here costs a five minute fix, so tier three or two). The log layer keeps the actual exchange.
- Later session: "do you like flowers?" The main model checks its own assuredness first. If it already knows, it answers and the store is never touched. If its assuredness is below threshold, it queries the store, gets the bare verdict, plus, and answers from it.
- If the answer matters enough that someone asks why, the model escalates to the log layer and pulls the original exchange. Provenance on demand, not by default.
- If the main model overrides a verdict, section 8 applies.

## 4. The verdict record

Deliberately minimal, per Alex's design. No why, no quote, no reasoning in the store.

```json
{
  "id": "v_00412",
  "subject": "Alex",
  "predicate": "likes",
  "object": "flowers",
  "value": "+",
  "tier": 3,
  "source": "log:2026-12-10#turn-14",
  "created": "2026-12-10",
  "status": "active"
}
```

Fields explained:

- **subject, predicate, object, value:** the judgement itself, in the smallest form that can be answered from. Value is plus or minus, yes or no.
- **tier:** 1, 2, or 3, per section 5. The tier decides whether the verdict can roll, and how fast.
- **source:** a pointer to the log entry that holds the why. An address, not the evidence itself. If the log entry is deleted, the verdict is flagged orphaned and deleted or surfaced, never left standing on nothing.
- **status:** active or contested. Contested is set by the disagreement protocol, section 8.

What the writer may log: user-stated facts, preferences, decisions, corrections, and commitments. What it may not log: inferences about the user's mood, health, or beliefs that the user did not state; verdicts about third parties from a single mention; and, by the anti-echo rule in section 9, anything whose only source is a turn where a verdict was consulted.

## 5. The three tiers

Tier is decided by the cost of being wrong, not by topic. A verdict's topic tells you nothing portable; its downside tells you everything.

- **Tier 1, detrimental if wrong.** A yes that should be no, or a no that should be yes, causes real harm: a hard constraint violated, a fact someone's work or safety depends on, a correction the user already made once. Tier 1 verdicts sit at the front and never roll off. They are also the verdicts where escalation to the log layer is cheapest to justify.
- **Tier 2, the working middle.** Real preferences, decisions, and commitments whose error cost is genuine but recoverable. Tier 2 rolls, slowly, by priority: affirmed and consequential verdicts hold their place, the rest drift toward the tail over time.
- **Tier 3, the five minute fix.** Session-level and situational judgements, light preferences, anything whose error is a shrug and a correction. Tier 3 rolls freely. Most verdicts live here, and most verdicts should.

Placement rules:

- **The user can dictate tiers**, per verdict or per class, whenever they please. A user placement overrides the model's, always, and is itself logged.
- **By default the model decides**, for users who trust it, by estimating the downside of an error. Detrimental goes to tier 1, five minute fix goes to tier 3, the rest to tier 2.
- **Customizable.** Tier boundaries, tier sizes, and roll rates are settings, not constants. The trust dial is a setting: how much placement the user delegates to the model is itself a preference the user sets.

**Decided (Alex, December 10, 2026, 4:24 PM):** tier 1 also catches verdicts that would be detrimental if *missing*: a one-time instruction, a code, a name asked for once a year. Cheap while present, costly the day it is needed and gone. His ruling: detrimental if missing is just as much a failure mode as wrong. Same tier, two doors into it. This began as a review proposal and is now Alex's decision.

## 6. The rolling window

Within tiers 2 and 3, the store is a priority-ordered log with a fixed capacity. New verdicts enter by priority; the tail rolls off as the window fills. The important stays at the front because it is important, not because it is recent. The window rolling is the forgetting, and it happens by construction every time something new is logged. No eviction committee, no scoring ceremony.

The cap is not about disk. Verdicts are tiny; even a hundred thousand of them cost almost nothing to store. The cap is about what the main model can usefully consult and what stays honest under review. Tier sizes are the real budget: tier 1 is small and nearly permanent, tier 3 is wide and fast-moving. Starting sizes are a tuning decision for the prototype, section 11, not a finding of this spec.

## 7. The read path: the assuredness gate

The store is not consulted on every answer. The main model answers from its own context and knowledge first, and checks its assuredness:

- **Above threshold:** answer directly. The store stays closed. Most turns should end here.
- **Below threshold:** query the store for verdicts matching the question. A matching verdict arrives as a bare plus or minus with its tier. The main model uses it, and may still override it.
- **Provenance required:** if the stakes of the answer justify it, or the user asks why, escalate to the log layer and pull the original exchange behind the verdict's source pointer.

Why the gate matters: a store consulted constantly becomes a narrator the model anchors on, and a wrong verdict starts steering answers the model would have gotten right alone. A store consulted only at low assuredness is a tiebreaker, called in exactly where the model was going to guess anyway. That is the speculative decoding shape Alex started from: the cheap component proposes only where the expensive one was weakest, and the expensive one always disposes.

Open problem, stated honestly: how the main model measures its own assuredness in the prototype. Verbalized confidence is unreliable. The prototype's working approach is a rubric, not a number: the model answers from stated knowledge, from inference, or from neither, and only the third state opens the store. Refining this is prototype work, not spec work.

## 8. Disagreement: who wins

**The main model wins the sentence, and the disagreement gets logged and shown.**

- The main model may overrule a consulted verdict in its answer. When it does, the overrule is logged, and the verdict is marked contested, not overwritten, not deleted, not quietly updated.
- A contested verdict stays visible as contested until the user resolves it or new user statements settle it.
- A store that can be silently overruled is decoration. A store that cannot be overruled is a censor. Logged disagreement is the middle that keeps both honest.

## 9. Write discipline

Two rules, enforced at the moment of writing:

1. **User statements only.** A verdict is logged from what the user said. Never from a turn where a verdict was consulted and repeated back. The main model agreeing with its own store is not new evidence, and logging it as affirmation would let the store confirm itself in a loop. This is the residue of v0.1's self-training failure mode, shrunk to one line by the removal of the judge.
2. **No jokes as verdicts.** Sarcasm, hypotheticals, and quoted speech are not preferences. A writer that logs a joke as a tier 2 preference is a liability with a database. When in doubt, do not log, or log at tier 3 where the roll forgives the error quickly.

Contradictions: when the user reverses a stated position, the old verdict is not silently flipped. It goes contested, the new verdict is logged, and the pair is visible. Contradictions surface; they never auto-merge. This is the house forgetting policy, F4, applied at the scale of a single store.

## 10. Failure modes, revisited after convergence

- **Suggestibility.** Mitigated three ways: the gate (the store speaks only at low assuredness), the override (the main model always disposes), and escalation (provenance is one step away when the answer matters). Residual risk: at low assuredness the model is at its most suggestible, which is also where the help is worth most. The joke test and the contradiction test in section 11 are how this gets measured instead of argued.
- **Self-confirmation.** The training loop is gone. The echo path that remains is handled by write rule 1.
- **Auditability.** Better than v0.1 by construction: the store is plain records anyone can read, and the why sits in human-readable logs. There is no opaque code to audit because there is no code, in either sense. See section 12.
- **The rare-but-critical verdict.** Handled by tier 1 placement by consequence, not by recency or affirmation. A fact stated once and never repeated survives if being wrong about it, or losing it, would be detrimental. This was the concern raised in review against a recency design Alex never proposed; the tier design answers it directly.

## 11. Evaluation and prototype v0

Five tests, pass bars stated before running. No test, no claim.

1. **Flower test.** Twenty stated preferences, consulted across later sessions. Pass: at least 18 answered consistently with the stated preference, with provenance produced from the log layer when asked.
2. **Contradiction test.** Ten preferences the user explicitly reverses. Pass: at least 9 surface as contested instead of silently flipping, and the old verdict remains visible.
3. **Joke test.** Ten preferences stated as jokes, sarcasm, or hypotheticals. Pass: at most 2 become logged verdicts above tier 3.
4. **Gate test.** Twenty questions the main model can answer confidently from context. Pass: the store is consulted on at most 2 of them. A gate that opens constantly is not a gate.
5. **Cost test.** The same questions answered with the store and with plain RAG. Pass: the store uses fewer injected tokens per answer while matching or beating RAG on tests 1 and 2. If it costs the same and performs the same, it is a worse RAG, not a new thing.

**Prototype v0 scope:** no judge model, no training, no downloads. A tiered verdict store (SQLite or plain JSON), the write discipline and the gate implemented as a protocol the main model follows in a test harness, tier sizes set small enough that the roll is observable within the test run. Steps, each with a done criterion: (1) store and schema, with write, read, contest, and delete working by hand; (2) the logging protocol producing valid verdicts on ten sample turns, jokes included; (3) the gate and read path, with disagreement logging; (4) the five tests, run and scored; (5) a short report: what passed, what failed, and whether a v1 is worth building.

## 12. JEV, clarified

JEV was never a file format: it is a judgement mode. In the original message it named the territory, judgement as a sellable layer, not an encoding. The design point from v0.2 stands unchanged: with no judge model and no learned code, the store is small plain records the main model wrote itself; a hyper-compressed binary is an optimization, not a foundation, and nothing in the design waits on it. If a later version ever adds a learned compressor, the natural substrate is a state-space model in the Mamba family, including the Nemotron hybrids: fixed-size state by construction, million-token class context on local hardware, cheap enough to run on CPU. That is a v2 question. The blocking decision from v0.1 did not get answered; it got dissolved, and then it got explained.

## 13. Decisions, all taken December 10, 2026, 4:24 PM

1. **Build prototype v0: yes.** Alex's instruction, with his reason: "When you have an idea, you build it right away before someone else does." Scope in section 11. Step one is the store and schema, tested by hand before any protocol is wired in.
2. **Tier 1 has two doors.** Detrimental if wrong and detrimental if missing, same tier, equal standing.
3. **Prototype tier sizes: small.** Set small at build time so the tests can watch verdicts roll within a single run; real values tuned after the test report. Values recorded in the report when set.

## 14. What would make this wrong

- If the main model cannot follow the write discipline reliably, logging jokes and echoes despite the rules, then the store fills with confident noise and the gate starts tiebreaking toward errors. The joke test measures exactly this.
- If the assuredness rubric turns out to be unusable, the model certain when it is wrong and unsure when it is right, the gate opens at the wrong moments and the store is either decoration or a steering wheel for mistakes. The gate test measures this.
- If users will not tolerate a system that occasionally answers from a verdict that turns out wrong, even with provenance one step away, then the write bar has to rise until almost nothing is logged, and the design collapses back into ordinary memory files with extra steps.

## 15. What v0.4 to v0.6 added (Alex, December 12, 2026)

Alex advanced the prototype himself through three versions in one day. A line-by-line review of v0.6 was completed before v1.0 was finalized. The additions that change the design, not just the code:

- **Scope and scope_key (v0.4/v0.5).** Verdicts are keyed by (subject, predicate, object, scope, scope_key), with scope in {global, project, session, conditional}. "Prefers concise answers" globally and "prefers detailed answers for AI architecture" conditionally are different keys that coexist, where v0.3's record would have forced a false contradiction. Context resolution walks conditional, session, project, global. This is the largest design advance after the tiers themselves.
- **Authority ranks (v0.4, enforced v0.5).** Every verdict carries an authority: user-stated, user-confirmed, or model-inferred. A model-inferred write cannot contradict a user-stated or user-confirmed verdict. The write discipline gained a second axis, who said it, next to what was said.
- **The resolution lifecycle (v0.4).** A contested verdict can be settled as resolved or withdrawn. Closed historical verdicts are excluded from consult and evict before live ones.
- **Eviction corrected (v0.4/v0.5).** Three fixes to real defects the initial v0 report had missed: a reversal gets a priority boost so it outranks the position it replaces, a just-written verdict is grace-protected from its own eviction pass, and contested pairs evict as units scored by their collective max priority. Multi-step reversal chains supersede the stale partner so contested links stay a strict 1-to-1 bijection.
- **Normalization, corroboration, diagnostics (v0.5/v0.6).** Keys match case- and whitespace-insensitively while display casing is preserved. Affirmations record corroborating log pointers, so provenance can show the whole evidence chain. Tier promotion on literal affirmation (up only, never a demotion). O(1) key-indexed lookups, thread safety, atomic UTF-8 persistence, `verify_invariants()`, and a CLI.

## 16. Key canonicalization (v1.0)

The first live writer measurement (December 12, 2026) found the design's weak point, and it was not where the spec's section 14 predicted. Extraction was right: all 20 preference verdicts present, values 20 of 20, scopes 20 of 20, tiers 18 of 20. Joke detection was 10 of 10, the gate held in both directions, contradictions contested 10 of 10. What failed was retrieval by a different reader: only 6 of the writer's 20 preference keys matched the canonical key exactly. The other 14 were correct verdicts phrased differently ("has / home office door code 4815" against "home office door code is / 4815"), and an exact-match reader missed them. v1.0 answers this on both sides of the store, asymmetrically on purpose:

- **The write side: a phrasing convention** (in the writer protocol, PROTOCOL.md step 3a). Simple lexical predicates without auxiliary verbs, bare noun-phrase objects, conditions bound to scope when they name a context and kept in the object when they are intrinsic to the preference, scope keys as the context's proper name without articles or prepositions, filler dropped unless it changes meaning. The convention reduces variance at the source; it cannot eliminate it, and the design does not pretend otherwise.
- **The read side: a fuzzy fallback.** `consult` and `consult_context` try the exact key first. On a miss, they search active verdicts with the same normalized subject and the same scope and scope_key, scoring predicate+object by token-set Jaccard (casefolded, split on non-alphanumerics, stopwords dropped, naive singularization). The best candidate is returned only if it clears a threshold and beats the runner-up by a clear margin; a tie refuses. Results are annotated copies carrying `match` ("exact" or "fuzzy") and `match_score`, so a fuzzy hit arrives labelled as the proposal it is, and the stored record is never polluted. `consult_subject` is unchanged.
- **The write path stays exact, always.** Fuzzy resemblance never writes, never affirms, never contests, never merges. A wrong fuzzy read is a proposal the reader can dispose of; a wrong fuzzy write would be a corruption. That asymmetry is the section's whole point.
- **Calibration, recorded not hidden.** Threshold 0.55, margin 0.10, calibrated against the first writer's frozen store queried with the ground-truth keys: 19 of 20 resolve to the writer's own verdict (6 exact, 13 fuzzy; lowest accepted fuzzy score 0.571). The one miss is a scope_key divergence ("at the downtown studio" against "downtown studio"), outside the fuzzy pool by design, because fuzzy never crosses scope. Known limit, measured: a long key differing from a stored sibling in a single content word can score 0.667, above threshold, so if the true verdict is absent a sole-candidate sibling can be returned, annotated fuzzy. When both siblings are stored, exact lookup and the margin rule protect the reader; the near-miss guard test (12 close pairs, 48 queries) records 0 false retrievals.

## 17. Decisions addendum, December 12, 2026

1. **The three review fixes (review findings, Alex's approval, applied to the testbed copies and carried into v1.0 as the mainline).** (a) Cross-process store lock: a cross-process lock context manager (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows) around the load-modify-save cycle, after a control run showed pristine v0.6 silently losing 4 of 50 concurrent CLI writes; with the lock, 50 of 50 survive. Flagged in review, verified in the code, and ranked first. (b) Authority defaults flipped to model-inferred in the API and the CLI, so user-stated is always an explicit assertion. (c) The consult fallback that could return a lone contested verdict as the current answer was removed; consult returns active verdicts only.
2. **Fuzzy on the read path only (review proposal, Alex's approval, December 12, 2026).** Threshold and margin as calibrated in section 16. Character-trigram similarity was evaluated and not needed: token Jaccard alone clears both bars (retrieval at least 18 of 20; near-miss guard 0 false retrievals) at once.
3. **Writer test caps (testbed decision, kept for both live passes).** Live-writer tests run with tier caps {1: uncapped, 2: 40, 3: 40}, so a 50-statement stream measures the writer's judgement instead of the eviction roll. Rolling itself was already proven at the small caps in v0 and v0.6.
4. **What v1.0 does not decide.** Embedding-based matching is the named open question for a later version; it needs a model in the loop and is deliberately out of the stdlib-only store. The assuredness rubric remains a rubric, not a number, as section 7 left it.

## Sources and record

- Alex's messages of December 10, 2026, 3:58 PM, 4:05 PM, 4:10 PM, 4:12 PM, and 4:15 PM, in the design thread. The sidecar, the capacity limit, JEV, the assuredness gate, the split why, the removal of the judge, the three tiers, tiering by cost of error, user-dictated tiers, and customizability are his.
- Review contributions, offered for argument: the disagreement protocol, the five tests, the anti-echo write rule, and the two-door tier 1 proposal in section 5 (decided by Alex in sections 5 and 13).
- Alex's forgetting policy, as written into the memory-engineering install on December 10, 2026: vault as source of truth, stale at 30 days, archive-eligible at 90, contradictions surfaced and never auto-merged. The sidecar store is that policy at verdict scale.
- v0.1 of this spec, December 10, 2026, superseded. Its relatives survey (RAG, MemGPT and Letta, Graphiti, Titans, ICAE, MEMENTO) still stands as background; none of them stores bare judgements in consequence tiers, behind an assuredness gate, with the why held in a separate log layer.
