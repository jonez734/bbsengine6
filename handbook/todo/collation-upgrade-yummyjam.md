# yummyjam: run the collation upgrade (deferred)

yummyjam is an application database. Its recorded collation version is 2.42; the OS provides 2.44, so it warns on
every connect. Owner `jam`. No open connections at last check.

## Before running

- [ ] Take a backup of yummyjam.
- [ ] Run when no one is using yummyjam.
- [ ] Confirm zoidofficetest and zoid6test were upgraded cleanly first (they were, 2.44 and no skips).

## Run (as jam)

    cd /home/opencode/data/work/bbsengine6
    scripts/collation-upgrade.sh --dry-run yummyjam
    scripts/collation-upgrade.sh yummyjam

The runner rebuilds the collation-dependent indexes, checks index ordering, and refreshes the recorded version only
if both pass with no mismatch and no skipped column. A failure leaves the version at 2.42.

## After

- [ ] Connect and confirm no collation warning is printed.
- [ ] Keep captures/collation-upgrade-yummyjam.log with the record of the run.

## Status

Deferred by the owner. Not run. Still at collation 2.42; run the steps above when it is wanted.
