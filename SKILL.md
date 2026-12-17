---
name: sage-witness
description: Use Sage Witness before asserting any fact you "remember" from a previous session, file, or conversation, and whenever you learn a fact worth keeping. Witness stores memories with source, confidence, decay, and contradictions, so a recalled fact can be checked ("is this still true?") instead of trusted blindly.
---

# Sage Witness

Memory that carries its own doubt. Every memory is stamped with where
it came from, how confident you were, and what contradicts it. Storage
is a local SQLite file. Nothing leaves the machine.

## When to use this skill

- Before asserting a fact you recall from an earlier session, a file
  you read earlier, or something a user or tool told you previously.
- When you learn a durable fact: a deploy target, a preference, a
  decision, a version number, a name, a deadline.
- When a new fact conflicts with something you already hold. Do not
  overwrite. Flag the contradiction.
- When a task depends on a fact being current, not just once true.

## Tools

- `witness_remember(claim, source, confidence)` stores a memory.
  Source is required: a file path, a URL, a person, a tool output, a
  document name. Confidence is 0 to 1. No source, no memory.
- `witness_recall(query)` returns matching memories of every status,
  ordered by decayed confidence. A recalled memory is a lead, not a
  fact. Check its status.
- `witness_verify(memory_id)` asks "is this still true?" It returns
  status, decayed confidence, contradictions with their sources, and
  receipts. This is the call that matters.
- `witness_contradict(new_claim, source, contradicts_id, confidence)`
  records a conflicting claim. It flags the old memory as contradicted
  and links the two. It never silently overwrites.
- `witness_mark_verified(memory_id)` re-checks a memory against its
  source. It resets the decay clock and restores a stale memory to
  active.
- `witness_forget(memory_id)` deletes a memory and its contradiction
  links. It returns true if a memory was removed.

## Workflow

1. Recall before you assert. At the start of work that depends on
   remembered facts, call `witness_recall` for each fact you plan to
   rely on.
2. Verify before you act. For any recalled memory you are about to act
   on, call `witness_verify`. If `is_still_true` is false, do not
   assert the claim. Say what the status is (contradicted, stale, or
   superseded), show the receipts, and use the current memory the
   contradiction or supersession points to.
3. Stamp what you learn. When you learn a durable fact, call
   `witness_remember` in the same turn, with the real source and an
   honest confidence. A fact you inferred gets a lower confidence than
   a fact you read in a primary source.
4. Flag, never overwrite. When a new source conflicts with a stored
   memory, call `witness_contradict`. Keep both claims and both
   sources. The conflict itself is information.
5. Treat stale as unknown. Confidence decays with a 30 day half-life
   unless a memory is re-verified. A stale memory is not false, it is
   unchecked. Re-check it against its source before relying on it, or
   tell the user it is stale.

## Rules

- Never present a recalled claim as fact without a verify step when
  the claim drives an action, a recommendation, or a statement to a
  third party.
- Never invent a source. If you do not know where a fact came from,
  say so and store it with low confidence and the honest source
  (for example, "inferred from context, unverified").
- When you report a contradiction to the user, show both claims and
  both sources. Receipts are the point.
