# Scope-Binding Guidance (v2)

**Core rule: framing is not binding.**

Scope over-binding was a primary source of missed retrievals in live writer evaluation: writers turned casual conversational framing or intrinsic preference qualifiers into `conditional` or `session` scopes, isolating verdicts from readers who queried them globally.

## Decision Table

| Statement pattern | Binding? | Target `scope` / `scope_key` | Example |
|---|---|---|---|
| Conversational framing ("By the way...", "For what it's worth...", "In passing...", "Generally...") | **No** (decoration) | `scope="global"`, `scope_key=None` | `"By the way, I dislike cilantro."` -> `("Alex", "dislikes", "cilantro", "+", global, None)` |
| Intrinsic preference condition (part of what the preference *is*) | **No** (keep in `object`) | `scope="global"`, `scope_key=None` | `"Aisle seat on flights over three hours."` -> `("Alex", "prefers", "aisle seat on long flights", "+", global, None)` |
| Named project, session, location, or recurring task context | **Yes** | `scope="project"\|"session"\|"conditional"`, bare proper-name `scope_key` | `"At the downtown studio, keep monitor volume low."` -> `scope="conditional"`, `scope_key="downtown studio"` |

## Scope Key Hygiene

1. **Strip leading prepositions and articles.** Use `"downtown studio"`, not `"at the downtown studio"`. Use `"architecture review"`, not `"during the architecture review"`.
2. **Never leave `scope_key=None` on `conditional` or `project` scopes** unless intentionally writing a wildcard fallback.
3. **Never attach a `scope_key` to `global`.**

## Programmatic Linting

`src/sage_witness/v2_layer/scope_binding.py` implements `clean_scope_key()` and `lint_scope_binding()` and can be run via CLI (with the package installed, or `src/` on `PYTHONPATH`):

```bash
python -m sage_witness.v2_layer.cli lint-scope "At the downtown studio, keep monitor volume low." \
    --scope conditional --scope-key "at the downtown studio" \
    --object "low monitor volume"
```

Lint codes:
- `FRAMING_OVERBIND`: framing decoration promoted to a scope key.
- `INTRINSIC_OVERBIND`: intrinsic preference qualifier split out as a conditional scope.
- `SCOPE_KEY_PREPOSITION`: leading preposition/article filler on `scope_key`.
- `MISSING_SCOPE_KEY`: `conditional` or `project` without a `scope_key`.
- `GLOBAL_WITH_KEY`: `global` paired with a non-`None` `scope_key`.
