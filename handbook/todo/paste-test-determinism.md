# Make the bracketed-paste input test deterministic

Status: deferred (low priority).

## Problem

`tests/test_inputstring_editing.py::test_bracketed_paste_is_one_paste_then_typing_continues` drives a pseudo-terminal
through the `term` fixture with a fixed `delay=0.3` between writes. It failed once in a full-suite run and passed on
every other run, alone and in its file. A loaded machine can miss the delay, so the reader sees the paste and the
following keystroke out of order.

The fixture already waits for output to stop growing before it reads (the comment near line 55 of the test). The
flaky part is the fixed delay before the second write.

## Fix when resumed

1. Replace the fixed `delay` with a wait for the prompt's output to settle before writing the next input.
2. Run the test 50 times in a loop on an idle machine and on a loaded one (run the full suite beside it) and confirm
   no failures.
3. Keep the assertion that the paste is one paste and typing continues after it.

## Not caused by

The channel, message and reply changes (checked: the test imports no channel code, and it passed alone with those changes
in place).
