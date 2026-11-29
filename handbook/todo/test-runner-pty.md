# Running bbsengine6 tests on a pty (done for pager; ptypy/pypty not available)

## What was checked

- `script(1)` (util-linux 2.42) is installed but does not run the command in this sandbox. Under `pexpect` it reports
  `COMMAND_EXIT_CODE=1` even for `echo HELLO; exit 0`, and never prints the output. Running it with `/dev/null` for stdin
  gives `<not executed on terminal>`. It is not used.
- `ptypy` and `pypty` are not on the package index. Neither is installed. Not used.
- `pexpect` (already installed) gives a real pty: a child reports `isatty() == True`.

## What is used

- `py/scripts/run-tests-on-pty.py`: runs a command on a pty with pexpect, prints its output, writes the log to
  `py/captures/`, and returns the command's exit status. A failing command returns its own status (checked: exit 3).

## Result

- Pager and echo_file tests on the pty: 26 passed.
- Full bbsengine6 suite on the pty at 93b0c76: 20 failed, 3353 passed.
- The 20 include `test_bank_exchange` (2), `test_packet_codec` (13, `playingcarddata` missing), `test_inputdate_fallback`,
  and `test_transport_handshake_drops`. These are the known pre-existing failures.

## Baseline caveat

- Running the parent commit in a git worktree made five path-sensitive tests fail (`test_doc_member_refs_current` x2,
  `test_startup_subpackage` x3). They pass in the real checkout. Compare commits in the same real checkout.

## Parent comparison (done, in the real checkout, on the pty)

- Parent `e2f91cc`: 20 failed, 3332 passed.
- Pager commit `93b0c76`: 20 failed, 3353 passed.
- Failing sets identical (`diff` empty). The pager commit adds 21 passing tests and no failures.

## Open

- [ ] Step 8 of the pager work: a live terminal check. This runner gives a pty, but not a BBS session.
