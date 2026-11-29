#!/usr/bin/env python3
"""Run a test command on a real pseudo-terminal and record the result.

Some tests need a tty: the terminal reader, getch, and the pager check stdin and stdout for one. Running them under
plain pipes skips or changes that path. This runs the command on a pty with pexpect, prints its output, and writes a
log to py/captures/ (the shared capture folder, not /tmp).

script(1) was tried first. In this sandbox it fails before running the command (it reports COMMAND_EXIT_CODE=1 even for
"echo"), so it is not used here.

Usage (from py/):
    python scripts/run-tests-on-pty.py -- python -m pytest tests/test_pager.py -q
    python scripts/run-tests-on-pty.py --log captures/pager.log -- python -m pytest tests/test_pager.py -q

The exit status of the command is the exit status of this script.

Baseline caveat: run the parent commit from a git worktree and the path-sensitive tests (test_doc_member_refs_current,
test_startup_subpackage) fail, because they read files relative to the checkout. Compare two commits in the same real
checkout (for example by checking out the parent in place), not in a worktree.
"""

import argparse
import os
import pathlib
import shlex
import sys

try:
    import pexpect
except ImportError:  # pragma: no cover - reported to the user
    sys.exit("run-tests-on-pty: pexpect is required (pip install pexpect)")

PY_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_LOG = PY_ROOT / "captures" / "pty-run.log"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", default=str(DEFAULT_LOG), help="where to write the run log (default captures/pty-run.log)")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds before the run is killed")
    parser.add_argument("--rows", type=int, default=24)
    parser.add_argument("--cols", type=int, default=80)
    parser.add_argument("command", nargs=argparse.REMAINDER, help="the command, after --")
    args = parser.parse_args(argv)

    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("give a command after --")

    env = dict(os.environ)
    env.setdefault("PYTHONPATH", "src")
    env.setdefault("TERM", "xterm")

    log_path = pathlib.Path(args.log)
    if not log_path.is_absolute():
        log_path = PY_ROOT / log_path
    log_path.parent.mkdir(parents=True, exist_ok=True)

    shell_cmd = " ".join(shlex.quote(part) for part in command)
    child = pexpect.spawn(
        "/bin/sh",
        ["-c", shell_cmd],
        cwd=str(PY_ROOT),
        env=env,
        encoding="utf-8",
        codec_errors="replace",
        timeout=args.timeout,
        dimensions=(args.rows, args.cols),
    )

    chunks = []
    try:
        child.expect(pexpect.EOF)
        chunks.append(child.before or "")
    except pexpect.TIMEOUT:
        chunks.append(child.before or "")
        child.terminate(force=True)
        chunks.append(f"\n[run-tests-on-pty: killed after {args.timeout}s]\n")
    finally:
        child.close()

    output = "".join(chunks)
    status = child.exitstatus if child.exitstatus is not None else (128 + (child.signalstatus or 0))
    header = f"$ {shell_cmd}\n"
    footer = f"\n[exit {status}]\n"
    log_path.write_text(header + output + footer, encoding="utf-8")

    sys.stdout.write(output)
    sys.stdout.write(footer)
    sys.stdout.write(f"[log: {log_path}]\n")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
