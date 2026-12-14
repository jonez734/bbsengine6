# bbsengine6 test status: flaky and startup-subpackage failures

Recorded while adding bank helpers (has_pool, set_currency_guarded). Both lists are from full `py/tests` runs.

## Flaky (order-dependent): passes alone, fails only in some full runs

- [ ] `tests/test_inputstring_editing.py::test_bracketed_paste_is_one_paste_then_typing_continues`
  - passes alone (3 of 3 runs) and alongside the bank tests
  - failed in one full run on 300af7a; the previous commit's full run did not fail it
  - cause not found. Candidate: shared terminal or input state left by an earlier test. Fix or isolate, then remove here.

## Startup subpackage (pre-existing, in the runmodule-on-startup work)

- [ ] `tests/test_startup_subpackage.py::TestCLIStartupInvocation::test_main_access_does_not_cascade_to_check_failure`
- [ ] `tests/test_startup_subpackage.py::TestModuleRunOnSubpackage::test_module_run_does_not_raise_on_subpackage_access`
- [ ] `tests/test_startup_subpackage.py::TestModuleRunOnSubpackage::test_module_run_passes_check_and_invokes_subpackage_main`
  - these fail on the commit before the bank helpers too (11 failures in that run)
  - they test running a startup subpackage through the module runner, which is the `runmodule("startup")` work
  - resolve together with the empyre startup export (see empyre sidebar item: export init/main/access/buildargs)
