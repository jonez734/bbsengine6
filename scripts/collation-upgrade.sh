#!/usr/bin/env bash
# Upgrade the recorded collation version of one or more databases after a glibc collation change.
#
# For each database, in the order given:
#   1. rebuild every collation-dependent index (collation-rebuild.sql), ON_ERROR_STOP;
#   2. check index ordering against a sequential sort (collation-order-check.sql);
#   3. ONLY if both pass cleanly, refresh the recorded version (alter database ... refresh collation version).
#
# Stops at the first database that fails. A failed database is never refreshed, so its recorded version stays
# at the old value and the mismatch warning keeps showing until it is fixed.
#
# Run as a superuser (jam). Take a backup first. Run when the databases are quiet.
#
# Usage:
#   collation-upgrade.sh --dry-run zoid6test zoidofficetest     # show the plan, change nothing
#   collation-upgrade.sh zoid6test zoidofficetest               # do it, in order
#
# Options:
#   --dry-run     print what would run; no changes
#   --host H      (default localhost)
#   --port P      (default 5432)
#   --user U      connect as U (default: the OS user, peer auth)
#   --allow-skip  treat columns the check could not read as a pass (default: a skip fails the database)
#
# Logs go to captures/collation-upgrade-<db>.log next to this script's repo.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REBUILD="$SCRIPT_DIR/collation-rebuild.sql"
CHECK="$SCRIPT_DIR/collation-order-check.sql"
LOGDIR="$SCRIPT_DIR/../captures"
PROTECTED_DBS="postgres template0 template1"

dry_run=0
allow_skip=0
host="localhost"
port="5432"
user=""
dbs=()

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) dry_run=1 ;;
        --allow-skip) allow_skip=1 ;;
        --host) host="$2"; shift ;;
        --port) port="$2"; shift ;;
        --user) user="$2"; shift ;;
        -h|--help) sed -n '2,25p' "$0"; exit 0 ;;
        -*) echo "unknown option: $1" >&2; exit 2 ;;
        *) dbs+=("$1") ;;
    esac
    shift
done

if [ "${#dbs[@]}" -eq 0 ]; then
    echo "no databases given (see --help)" >&2
    exit 2
fi

for d in "${dbs[@]}"; do
    case " $PROTECTED_DBS " in
        *" $d "*)
            echo "refusing to run against '$d': it is a server database, not an application database" >&2
            exit 2 ;;
    esac
done

for f in "$REBUILD" "$CHECK"; do
    [ -r "$f" ] || { echo "missing script: $f" >&2; exit 2; }
done

psql_args=(-X -h "$host" -p "$port")
[ -n "$user" ] && psql_args+=(-U "$user")

mkdir -p "$LOGDIR"

if [ "$dry_run" -eq 1 ]; then
    echo "dry run: nothing will change"
    for d in "${dbs[@]}"; do
        echo "  $d: 1) rebuild collation indexes  2) ordering check  3) refresh version if both pass"
    done
    exit 0
fi

failed=()
for d in "${dbs[@]}"; do
    log="$LOGDIR/collation-upgrade-$d.log"
    echo "== $d (log: $log)"
    : > "$log"

    echo "   1/3 rebuild indexes"
    if ! psql "${psql_args[@]}" -d "$d" -v ON_ERROR_STOP=1 -f "$REBUILD" >>"$log" 2>&1; then
        echo "   FAILED at rebuild; not refreshed. See $log"
        failed+=("$d (rebuild)")
        break
    fi

    echo "   2/3 check index ordering"
    check_out="$(psql "${psql_args[@]}" -d "$d" -v ON_ERROR_STOP=1 -f "$CHECK" 2>&1)"
    printf '%s\n' "$check_out" >>"$log"
    if [ $? -ne 0 ]; then
        echo "   FAILED: the ordering check itself errored; not refreshed. See $log"
        failed+=("$d (check error)")
        break
    fi
    mismatches="$(printf '%s\n' "$check_out" | grep -c 'MISMATCH ')"
    skips="$(printf '%s\n' "$check_out" | grep -c 'skip ')"
    summary="$(printf '%s\n' "$check_out" | grep -o 'checked [0-9]* column(s), mismatches [0-9]*' | tail -1)"
    echo "   ${summary:-no summary line}"
    if [ "$mismatches" -gt 0 ]; then
        echo "   FAILED: $mismatches mismatch(es); not refreshed. See $log"
        failed+=("$d (mismatch)")
        break
    fi
    if [ "$skips" -gt 0 ] && [ "$allow_skip" -eq 0 ]; then
        echo "   FAILED: $skips column(s) could not be checked (run as a superuser, or pass --allow-skip); not refreshed."
        failed+=("$d (unverified columns)")
        break
    fi

    echo "   3/3 refresh recorded collation version"
    if ! psql "${psql_args[@]}" -d "$d" -v ON_ERROR_STOP=1 -c "alter database \"$d\" refresh collation version;" >>"$log" 2>&1; then
        echo "   FAILED at refresh; see $log"
        failed+=("$d (refresh)")
        break
    fi
    echo "   done"
done

if [ "${#failed[@]}" -gt 0 ]; then
    echo "stopped: ${failed[*]}"
    exit 1
fi
echo "all ${#dbs[@]} database(s) upgraded"
exit 0
