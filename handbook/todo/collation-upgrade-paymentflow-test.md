# paymentflow_test: collation upgrade (deferred)

Deferred by the owner. Not run. paymentflow_test is still at collation 2.42 while the OS provides 2.44. When wanted,
follow the same steps as zoidofficeprod: backup, quiet period, then
`scripts/collation-upgrade.sh paymentflow_test` as jam, and verify the version reads 2.44 with no warning.
