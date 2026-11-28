# atlas: collation upgrade (deferred)

Deferred by the owner. Not run. atlas is still at collation 2.42 while the OS provides 2.44, so it warns on every
connect. When wanted, follow the same steps as zoidofficeprod: backup, quiet period, then
`scripts/collation-upgrade.sh atlas` as jam, and verify the version reads 2.44 with no warning.
