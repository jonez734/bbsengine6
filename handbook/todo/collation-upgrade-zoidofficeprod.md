# zoidofficeprod: run the collation upgrade (done)

zoidofficeprod is a production database. Its recorded collation version is 2.42; the OS provides 2.44, so it
warns on every connect. Owner `jam`. No open connections at last check.

## Before running

- [ ] Take a backup of zoidofficeprod.
- [ ] Run when no one is using zoidofficeprod (the rebuild takes locks on its indexes).
- [ ] Confirm zoidofficetest was upgraded cleanly first (it was, 2.44 and no skips).

## Run (as jam)

    cd /home/opencode/data/work/bbsengine6
    scripts/collation-upgrade.sh --dry-run zoidofficeprod
    scripts/collation-upgrade.sh zoidofficeprod

The runner rebuilds the collation-dependent indexes, checks index ordering, and refreshes the recorded version only
if both pass with no mismatch and no skipped column. A failure leaves the version at 2.42.

## After

- [ ] Log in and confirm no collation warning is printed.
- [ ] Keep captures/collation-upgrade-zoidofficeprod.log with the record of the run.

## Result

- Backup taken before the run (by the operator).
- Upgrade run as jam. Rebuild: 10 indexes reindexed, no errors. Ordering check: 7 columns, 0 mismatches, 0 skipped.
  Version changed 2.42 to 2.44 only after the check passed.
- Verified: recorded version 2.44; a fresh connection prints no collation warning.
- Log: captures/collation-upgrade-zoidofficeprod.log.
