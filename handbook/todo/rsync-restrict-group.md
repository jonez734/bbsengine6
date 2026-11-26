# rsync: restrict the binary to the rsyncusers group (not started)

Status: not started. Nothing has been changed. Needs root.

Current state (checked read-only):

- `/usr/bin/rsync` is owned `root:root`, mode `0755`. Any user can run it.
- The group `rsyncusers` does not exist yet.

Goal: only the owner (root) and members of `rsyncusers` can run the rsync binary. Everyone else is denied.

## Steps

- [ ] Create the group: `groupadd --system rsyncusers` (use `groupadd rsyncusers` if a system group is not wanted).
- [ ] Set the group and mode: `chgrp rsyncusers /usr/bin/rsync` and `chmod 0750 /usr/bin/rsync`.
      Mode `0750` gives the owner read/write/execute, the group read/execute, and others nothing.
- [ ] Add the users who need rsync to the group: `usermod -aG rsyncusers <user>`. Users must log in again.
- [ ] Check the callers still work. Deploy and install paths run rsync through `sudo` (`deploytool/SPECS.md`
      lines 494-510: `sudo rsync` for `install-sysusers`, `install-tmpfiles`, and `install-etc`), and root can
      always run it. Check any caller that runs rsync as a non-root user, such as `deploytool`'s `prod` and `www`
      targets, and add those users to the group.
- [ ] Check package updates: a package update can reset the owner and mode of `/usr/bin/rsync`. Add a check, or
      a `dpkg-statoverride` / `rpm` verify step, so the restriction survives upgrades.

## Verification

- [ ] `ls -l /usr/bin/rsync` shows `root rsyncusers` with mode `-rwxr-x---`.
- [ ] As a user outside the group, `rsync --version` fails with permission denied.
- [ ] As a user in the group, `rsync --version` works.
- [ ] As root (via `sudo`), the deploy install targets still run.

## Notes

- This affects every user on the machine, not only deploy scripts. Confirm no other service runs rsync as a
  non-root user (cron jobs, backup tools such as `backuptools/`) before changing the mode.
- `/usr/bin/rsync` is a system file. Keep a copy of the current owner and mode to revert: `root:root`, `0755`.
