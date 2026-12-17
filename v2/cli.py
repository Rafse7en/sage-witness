"""Command-line interface for the Memory Model v2 layer.

Wraps the frozen v1.0 store with canonicalization diagnostics, scope-binding
linting, and mode-aware consultation (judgement, capsule, hybrid).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_CORE = os.path.join(_ROOT, "core")
if _CORE not in sys.path:
    sys.path.insert(0, _CORE)

from verdict_store import ASSURED_STATES, AUTHORITIES, SCOPES, store_lock  # noqa: E402
from v2.canonicalize import canonical_keys  # noqa: E402
from v2.modes import DEFAULT_CAPSULE_BUDGET, MODES, V2VerdictStore  # noqa: E402
from v2.scope_binding import lint_scope_binding  # noqa: E402


def _load_or_init(store_dir: str) -> V2VerdictStore:
    if os.path.exists(os.path.join(store_dir, "verdicts.json")):
        return V2VerdictStore.load(store_dir)
    return V2VerdictStore()


def _cmd_canonicalize(args: argparse.Namespace) -> int:
    primary, ladder, trimmed = canonical_keys(
        args.subject, args.predicate, args.object,
        scope=args.scope, scope_key=args.scope_key,
    )
    print(json.dumps({
        "primary": {
            "subject": primary[0],
            "tokens": list(primary[1]),
            "scope": primary[2],
            "scope_key": primary[3],
        },
        "ladder": None if ladder is None else {
            "subject": ladder[0],
            "tokens": list(ladder[1]),
            "trimmed_noun": trimmed,
        },
    }, indent=2))
    return 0


def _cmd_lint_scope(args: argparse.Namespace) -> int:
    findings = lint_scope_binding(
        args.statement, args.scope, args.scope_key, args.object
    )
    print(json.dumps({"ok": not findings, "findings": findings}, indent=2))
    return 0 if not findings else 1


def _cmd_consult(args: argparse.Namespace) -> int:
    with store_lock(args.store_dir):
        v2 = _load_or_init(args.store_dir)
        res = v2.consult_v2(
            args.assuredness,
            args.subject,
            args.predicate,
            args.object,
            scope=args.scope,
            scope_key=args.scope_key,
            condition=args.condition,
            session=args.session,
            project=args.project,
            mode=args.mode,
            query_text=args.query_text,
            capsule_budget=args.budget,
        )
        v2.save(args.store_dir)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="CLI for Memory Model v2 (canonicalization, scope lint, modes)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_can = sub.add_parser("canonicalize",
                           help="Show canonical key and ladder key for a tuple.")
    p_can.add_argument("subject")
    p_can.add_argument("predicate")
    p_can.add_argument("object")
    p_can.add_argument("--scope", choices=SCOPES, default="global")
    p_can.add_argument("--scope-key", default=None)
    p_can.set_defaults(func=_cmd_canonicalize)

    p_lint = sub.add_parser("lint-scope",
                            help="Lint a scope binding against 'framing is not binding'.")
    p_lint.add_argument("statement")
    p_lint.add_argument("--scope", choices=SCOPES, default="global")
    p_lint.add_argument("--scope-key", default=None)
    p_lint.add_argument("--object", default="")
    p_lint.set_defaults(func=_cmd_lint_scope)

    p_con = sub.add_parser("consult",
                           help="Consult a v1/v2 store using canonical lookup and modes.")
    p_con.add_argument("store_dir")
    p_con.add_argument("subject")
    p_con.add_argument("predicate")
    p_con.add_argument("object")
    p_con.add_argument("--assuredness", choices=ASSURED_STATES, default="neither")
    p_con.add_argument("--scope", choices=SCOPES, default="global")
    p_con.add_argument("--scope-key", default=None)
    p_con.add_argument("--condition", default=None)
    p_con.add_argument("--session", default=None)
    p_con.add_argument("--project", default=None)
    p_con.add_argument("--mode", choices=MODES, default="hybrid")
    p_con.add_argument("--query-text", default="")
    p_con.add_argument("--budget", type=int, default=DEFAULT_CAPSULE_BUDGET)
    p_con.set_defaults(func=_cmd_consult)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, TypeError) as exc:
        print("error: {}".format(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
