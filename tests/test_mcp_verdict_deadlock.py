"""Regression test: MCP verdict tools must not deadlock (issue #1).

The verdict bridge and v2 modes once imported the verdict store under
two module names (core.verdict_store and top-level verdict_store),
giving each its own store_lock registry. The MCP wrapper held the
outer lock while save() tried to take the inner one, and the call
hung forever. This test runs the nested-lock path in a subprocess
with a hard timeout so a regression fails instead of hanging CI.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_mcp_verdict_nested_lock_does_not_deadlock(tmp_path):
    script = (
        "import sys\n"
        "sys.path.insert(0, {src!r})\n"
        "sys.path.insert(0, {root!r})\n"
        "from sage_witness.verdict_bridge import (\n"
        "    log_verdict, open_verdict_store, store_lock)\n"
        "vdir = {vdir!r}\n"
        "with store_lock(vdir):\n"
        "    vs = open_verdict_store(vdir)\n"
        "    r = log_verdict(vs, subject='Claudio', predicate='prefiere',\n"
        "                    obj='corazones azules', value='+', tier=2,\n"
        "                    text='test', authority='user-stated')\n"
        "    vs.save(vdir)\n"
        "    assert r['outcome'] == 'written', r\n"
        "print('RETURNED')\n"
    ).format(src=str(ROOT / "src"), root=str(ROOT),
             vdir=str(tmp_path / "verdicts"))
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, timeout=20,
    )
    assert proc.returncode == 0, proc.stderr
    assert "RETURNED" in proc.stdout
