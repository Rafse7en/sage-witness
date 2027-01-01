"""Command-line interface for the Memory Model v1.0 verdict store."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, List, Optional

from .verdict_store import (
    ASSURED_STATES,
    AUTHORITIES,
    RESOLUTIONS,
    SCOPES,
    TIER_CAPS,
    VerdictStore,
    store_lock,
)


def _load_or_init(store_dir: str) -> VerdictStore:
    verdicts_path = os.path.join(store_dir, "verdicts.json")
    if os.path.exists(verdicts_path):
        return VerdictStore.load(store_dir)
    return VerdictStore()


def _emit(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    elif isinstance(data, str):
        print(data)
    else:
        print(json.dumps(data, indent=2, ensure_ascii=False))


def _cmd_init(args: argparse.Namespace) -> int:
    caps = {
        1: None,
        2: args.tier2_cap,
        3: args.tier3_cap,
    }
    store = VerdictStore(tier_caps=caps, case_sensitive=args.case_sensitive)
    store.save(args.store_dir)
    _emit({"initialized": os.path.abspath(args.store_dir), "caps": caps},
          args.json)
    return 0


def _cmd_log(args: argparse.Namespace) -> int:
    store = _load_or_init(args.store_dir)
    entry_id = store.log.add(args.text)
    store.save(args.store_dir)
    _emit({"entry_id": entry_id, "entry": store.log.get(entry_id)}, args.json)
    return 0


def _cmd_write(args: argparse.Namespace) -> int:
    store = _load_or_init(args.store_dir)
    source = args.source
    if source is None:
        if not args.text:
            raise SystemExit("error: either --source or --text is required")
        source = store.log.add(args.text)
    turn = {
        "consulted": bool(args.consulted),
        "literal": not bool(args.non_literal),
    }
    verdict, outcome = store.write_verdict(
        args.subject,
        args.predicate,
        args.object,
        args.value,
        args.tier,
        source,
        turn,
        scope=args.scope,
        authority=args.authority,
        scope_key=args.scope_key,
    )
    store.save(args.store_dir)
    if args.json or verdict is None:
        _emit({"outcome": outcome, "verdict": verdict}, args.json)
    else:
        print("[{}] {} ({})".format(
            outcome, VerdictStore.format_verdict(verdict), verdict["id"]))
    return 0


def _cmd_consult(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    if any(x is not None for x in (args.condition, args.session, args.project)):
        verdict = store.consult_context(
            args.assuredness,
            args.subject,
            args.predicate,
            args.object,
            condition=args.condition,
            session=args.session,
            project=args.project,
        )
    else:
        verdict = store.consult(
            args.assuredness,
            args.subject,
            args.predicate,
            args.object,
            scope=args.scope,
            scope_key=args.scope_key,
        )
    store.save(args.store_dir)
    if args.json or verdict is None:
        _emit({"verdict": verdict}, args.json)
    else:
        print("{} ({}, status={})".format(
            VerdictStore.format_verdict(verdict),
            verdict["id"],
            verdict["status"],
        ))
    return 0


def _cmd_profile(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    if args.render:
        text = store.render_context(
            args.assuredness,
            args.subject,
            predicate=args.predicate,
            condition=args.condition,
            session=args.session,
            project=args.project,
        )
        store.save(args.store_dir)
        if args.json:
            _emit({"rendered": text}, True)
        elif text:
            print(text)
        return 0
    verdicts = store.consult_subject(
        args.assuredness,
        args.subject,
        predicate=args.predicate,
        condition=args.condition,
        session=args.session,
        project=args.project,
    )
    store.save(args.store_dir)
    if args.json:
        _emit({"verdicts": verdicts}, True)
    else:
        for v in verdicts:
            print("{} (tier={}, id={})".format(
                VerdictStore.format_verdict(v), v["tier"], v["id"]))
    return 0


def _cmd_resolve(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    ok = store.resolve(args.verdict_id, args.resolution)
    store.save(args.store_dir)
    _emit({"resolved": ok, "verdict_id": args.verdict_id,
           "resolution": args.resolution}, args.json)
    return 0 if ok else 1


def _cmd_provenance(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    history = store.provenance_history(args.verdict_id)
    _emit(history, args.json)
    return 0 if history is not None else 1


def _cmd_delete_verdict(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    ok = store.delete_verdict(args.verdict_id)
    store.save(args.store_dir)
    _emit({"deleted": ok, "verdict_id": args.verdict_id}, args.json)
    return 0 if ok else 1


def _cmd_delete_log(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    orphaned = store.delete_log_entry(args.entry_id)
    store.save(args.store_dir)
    _emit({"entry_id": args.entry_id, "orphaned_verdicts": orphaned}, args.json)
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    _emit(store.stats(), args.json)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    store = VerdictStore.load(args.store_dir)
    issues = store.verify_invariants()
    _emit({"ok": not issues, "issues": issues}, args.json)
    return 0 if not issues else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="CLI for the Memory Model tiered verdict store."
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit JSON output."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize an empty store directory.")
    p_init.add_argument("store_dir")
    p_init.add_argument("--tier2-cap", type=int, default=TIER_CAPS[2])
    p_init.add_argument("--tier3-cap", type=int, default=TIER_CAPS[3])
    p_init.add_argument("--case-sensitive", action="store_true")
    p_init.set_defaults(func=_cmd_init)

    p_log = sub.add_parser("log", help="Add a raw entry to the log layer.")
    p_log.add_argument("store_dir")
    p_log.add_argument("text")
    p_log.set_defaults(func=_cmd_log)

    p_write = sub.add_parser("write", help="Write a verdict to the store.")
    p_write.add_argument("store_dir")
    p_write.add_argument("subject")
    p_write.add_argument("predicate")
    p_write.add_argument("object")
    p_write.add_argument("value", choices=("+", "-"))
    p_write.add_argument("--tier", type=int, choices=(1, 2, 3), default=2)
    p_write.add_argument("--scope", choices=SCOPES, default="global")
    p_write.add_argument("--scope-key", default=None)
    p_write.add_argument("--authority", choices=AUTHORITIES,
                         default="model-inferred")
    p_write.add_argument("--source", default=None,
                         help="Existing log entry id (or provide --text).")
    p_write.add_argument("--text", default=None,
                         help="Log text to record alongside the verdict.")
    p_write.add_argument("--non-literal", action="store_true")
    p_write.add_argument("--consulted", action="store_true")
    p_write.set_defaults(func=_cmd_write)

    p_consult = sub.add_parser("consult", help="Consult a verdict.")
    p_consult.add_argument("store_dir")
    p_consult.add_argument("subject")
    p_consult.add_argument("predicate")
    p_consult.add_argument("object")
    p_consult.add_argument("--assuredness", choices=ASSURED_STATES,
                           default="neither")
    p_consult.add_argument("--scope", choices=SCOPES, default="global")
    p_consult.add_argument("--scope-key", default=None)
    p_consult.add_argument("--condition", default=None)
    p_consult.add_argument("--session", default=None)
    p_consult.add_argument("--project", default=None)
    p_consult.set_defaults(func=_cmd_consult)

    p_prof = sub.add_parser("profile",
                            help="Consult all effective verdicts for a subject.")
    p_prof.add_argument("store_dir")
    p_prof.add_argument("subject")
    p_prof.add_argument("--assuredness", choices=ASSURED_STATES,
                        default="neither")
    p_prof.add_argument("--predicate", default=None)
    p_prof.add_argument("--condition", default=None)
    p_prof.add_argument("--session", default=None)
    p_prof.add_argument("--project", default=None)
    p_prof.add_argument("--render", action="store_true",
                        help="Emit prompt-ready verdict lines only.")
    p_prof.set_defaults(func=_cmd_profile)

    p_res = sub.add_parser("resolve", help="Resolve a contested verdict.")
    p_res.add_argument("store_dir")
    p_res.add_argument("verdict_id")
    p_res.add_argument("--resolution", choices=RESOLUTIONS,
                       default="resolved")
    p_res.set_defaults(func=_cmd_resolve)

    p_prov = sub.add_parser("provenance",
                            help="Inspect full log provenance for a verdict.")
    p_prov.add_argument("store_dir")
    p_prov.add_argument("verdict_id")
    p_prov.set_defaults(func=_cmd_provenance)

    p_dv = sub.add_parser("delete-verdict", help="Delete a verdict.")
    p_dv.add_argument("store_dir")
    p_dv.add_argument("verdict_id")
    p_dv.set_defaults(func=_cmd_delete_verdict)

    p_dl = sub.add_parser("delete-log",
                          help="Delete a log entry and orphan linked verdicts.")
    p_dl.add_argument("store_dir")
    p_dl.add_argument("entry_id")
    p_dl.set_defaults(func=_cmd_delete_log)

    p_stats = sub.add_parser("stats", help="Print store statistics.")
    p_stats.add_argument("store_dir")
    p_stats.set_defaults(func=_cmd_stats)

    p_verify = sub.add_parser("verify", help="Verify store invariants.")
    p_verify.add_argument("store_dir")
    p_verify.set_defaults(func=_cmd_verify)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        # Serialize the whole load-modify-save cycle across processes:
        # each CLI invocation is its own process, and without the lock
        # two concurrent commands would overwrite each other's writes.
        with store_lock(args.store_dir):
            return args.func(args)
    except (FileNotFoundError, ValueError, TypeError) as exc:
        print("error: {}".format(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
