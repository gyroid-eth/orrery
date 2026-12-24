#!/bin/sh
# Start, stop, or locate a throwaway headless Chrome for CDP browser tests.
#
#   scripts/test-browser.sh start   # prints ORRERY_TEST_CDP_URL=http://127.0.0.1:PORT
#   scripts/test-browser.sh url     # same, starting the browser if needed
#   scripts/test-browser.sh stop    # stops it and removes its temporary profile
#
# The browser always gets a fresh profile under $TMPDIR and the flags
# --use-mock-keychain --password-store=basic, so macOS never asks for the
# Chrome Safe Storage keychain password. The user's Chrome profile is never
# read or written. Ports 8765, 8770, 8781 and 8791 (the live services) are never
# selected. Set ORRERY_TEST_BROWSER_BIN to use a specific browser executable.
# ORRERY_TEST_CDP_TIMEOUT sets the startup deadline in seconds (default 20).
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
CDP_HELPER="$ROOT/tools/browser_startup.py"
STATE_ROOT="${TMPDIR:-/tmp}/orrery-test-browser-$(id -u)"
KEY=$(printf '%s' "$ROOT" | cksum | awk '{print $1}')
STATE="$STATE_ROOT/$KEY"
PID_FILE="$STATE/pid"
PORT_FILE="$STATE/port"
PROFILE_FILE="$STATE/profile"
BIN_FILE="$STATE/bin"
LOG_FILE="$STATE/chrome.log"
START_FILE="$STATE/started"
WRAPPER_PID_FILE="$STATE/wrapper-pid"
WRAPPER_START_FILE="$STATE/wrapper-started"
SUPERVISOR_PID_FILE="$STATE/supervisor-pid"
SUPERVISOR_START_FILE="$STATE/supervisor-started"
LAUNCH_SESSION_FILE="$STATE/launch-group"
CLEANUP_ERROR_FILE="$LAUNCH_SESSION_FILE.cleanup-failed"
CLEANUP_OK_FILE="$LAUNCH_SESSION_FILE.cleanup-ok"
LAUNCH_STOP_FILE="$LAUNCH_SESSION_FILE.stop"
IMMEDIATE_PID=""
CDP_WAITER_PID=""
START_INTERRUPTED=no

usage() {
    printf 'usage: %s start|url|stop\n' "$0" >&2
    exit 2
}

die() {
    printf 'test-browser: %s\n' "$*" >&2
    exit 1
}

valid_pid() {
    case "${1:-}" in
        '' | *[!0-9]*) return 1 ;;
    esac
    [ "$1" -gt 1 ]
}

process_start_time() {
    start_line=$(TZ=UTC0 LC_ALL=C ps -p "$1" -o lstart= 2>/dev/null) || return 1
    start_line=$(printf '%s\n' "$start_line" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')
    [ -n "$start_line" ] || return 1
    printf 'UTC0 %s\n' "$start_line"
}

process_running() {
    # 1 means absent or exited. 2 means the PID exists but ps could not inspect it.
    valid_pid "$1" || return 1
    if state=$(ps -p "$1" -o stat= 2>/dev/null); then
        case "$state" in
            *Z*) return 1 ;;
            *[![:space:]]*) return 0 ;;
        esac
    fi
    if kill -0 "$1" 2>/dev/null; then return 2; fi
    return 1
}

lock_owner_pid() {
    # The PID that the profile's Chrome SingletonLock names, or nothing.
    # Chrome makes "<profile>/SingletonLock" a symlink to "<host>-<pid>";
    # it dangles by design, so -L and not -e is the test that it exists.
    lock=$1/SingletonLock
    [ -L "$lock" ] || return 0
    target=$(readlink "$lock" 2>/dev/null || :)
    case "$target" in
        *-*) printf '%s\n' "${target##*-}" ;;
    esac
}

same_process() {
    # Use the supplied generation for every check, including just before TERM.
    process_running "$1" || return "$?"
    # 3 distinguishes old local-time records from missing/failed ps evidence.
    case "$2" in "UTC0 "*) ;; '') return 2 ;; *) return 3 ;; esac
    observed_start=$(process_start_time "$1") || observed_start=""
    if [ -z "$observed_start" ]; then
        # The process may have exited between the state and start-time probes.
        if kill -0 "$1" 2>/dev/null; then return 2; fi
        return 1
    fi
    [ "$observed_start" = "$2" ]
}

supervisor_running() {
    supervisor_pid=$(cat "$SUPERVISOR_PID_FILE" 2>/dev/null || :)
    supervisor_started=$(cat "$SUPERVISOR_START_FILE" 2>/dev/null || :)
    same_process "$supervisor_pid" "$supervisor_started"
}

owned_pid() {
    # The isolated profile lock plus the originally recorded start time prove
    # ownership. A process mentioning the path in its arguments does not.
    [ -n "$2" ] && [ "$(lock_owner_pid "$2")" = "$1" ] || return 1
    same_process "$1" "$3" || return "$?"
    kill -0 "$1" 2>/dev/null || return 1
    if [ -f "$SUPERVISOR_PID_FILE" ]; then
        supervisor_running && python3 "$CDP_HELPER" owns "$1" "$LAUNCH_SESSION_FILE" || return 1
    fi
}

cannot_verify_process() {
    printf '%s\n' 'test-browser: cannot verify the recorded process identity with ps. Browser state was preserved' >&2
}

cannot_verify_legacy_process() {
    printf '%s\n' 'test-browser: cannot verify the legacy local-time process record. Browser state was preserved' >&2
}

lock_owner_may_be_live() {
    [ -n "$1" ] && [ -L "$1/SingletonLock" ] || return 1
    lock_pid=$(lock_owner_pid "$1")
    valid_pid "$lock_pid" || return 0
    lock_status=0
    process_running "$lock_pid" || lock_status=$?
    [ "$lock_status" -ne 1 ]
}

stop_pid() {
    target=$1
    target_started=$2
    stop_attempts=${3:-50}
    stop_forced=no
    count=0
    while :; do
        probe_status=0
        same_process "$target" "$target_started" || probe_status=$?
        case "$probe_status" in
            1) return 0 ;;
            2) cannot_verify_process; return 1 ;;
            3)
                # Old supervisors already watch this control file. Never
                # signal a PID based only on a legacy local-time record.
                if [ -z "${4:-}" ] || [ "$count" -ge "$stop_attempts" ]; then
                    cannot_verify_legacy_process
                    return 1
                fi
                : > "$4"
                ;;
            0)
                if [ "$count" -eq 0 ]; then
                    kill "$target" 2>/dev/null || :
                elif [ "$count" -ge "$stop_attempts" ]; then
                    stop_forced=yes
                    kill -9 "$target" 2>/dev/null || :
                    return 0
                fi
                ;;
        esac
        sleep 0.1
        count=$((count + 1))
    done
}

interrupted() {
    trap - INT TERM
    if [ -n "$CDP_WAITER_PID" ]; then
        kill "$CDP_WAITER_PID" 2>/dev/null || :
        wait "$CDP_WAITER_PID" 2>/dev/null || :
    fi
    printf 'test-browser: interrupted during browser startup\n' >&2
    stop_browser
    exit 1
}

start_failed() {
    trap - INT TERM
    printf 'test-browser: %s\n' "$1" >&2
    if [ "${2:-}" != exited ] && process_running "$IMMEDIATE_PID"; then
        printf 'test-browser: browser launcher still running at failure\n' >&2
    fi
    stop_browser diagnose
    exit 1
}

find_browser() {
    for override in "${ORRERY_TEST_BROWSER_BIN:-}" "${CHROME_BIN:-}" \
            "${CHROME_PATH:-}" "${GOOGLE_CHROME_BIN:-}"; do
        if [ -n "$override" ]; then
            if [ -x "$override" ]; then
                printf '%s\n' "$override"
                return
            fi
            die "browser executable override is not executable"
        fi
    done
    python3 "$CDP_HELPER" find-chrome || die "no Chrome for Testing or Chromium found; install one (npx playwright install chromium) or set ORRERY_TEST_BROWSER_BIN"
}

stop_browser() {
    if [ ! -d "$STATE" ]; then
        return 0
    fi
    cleanup_status=0
    stop_unverified=no
    stop_forced=no
    profile=$(cat "$PROFILE_FILE" 2>/dev/null || :)
    if [ -n "$IMMEDIATE_PID" ]; then
        # Only the shell that launched the supervisor may request cleanup
        # without a recorded generation. Use its control file and reap the
        # actual child job, without signaling a numeric PID.
        : > "$LAUNCH_STOP_FILE"
        if wait "$IMMEDIATE_PID" 2>/dev/null; then
            exit_code=0
        else
            exit_code=$?
        fi
        if [ "${1:-}" = retry ] && [ ! -f "$CLEANUP_OK_FILE" ]; then
            die "cannot verify cleanup before retrying browser startup"
        fi
    elif [ -f "$SUPERVISOR_PID_FILE" ]; then
        # Only the verified supervisor can signal the session it created.
        # This works even after the launcher exits or loses its profile lock.
        supervisor_pid=$(cat "$SUPERVISOR_PID_FILE" 2>/dev/null || :)
        supervisor_started=$(cat "$SUPERVISOR_START_FILE" 2>/dev/null || :)
        stop_pid "$supervisor_pid" "$supervisor_started" 65 "$LAUNCH_STOP_FILE" || stop_unverified=yes
    else
        # Recover a browser created before supervised launches were added.
        pid=$(cat "$PID_FILE" 2>/dev/null || :)
        expected=$(cat "$START_FILE" 2>/dev/null || :)
        if [ -n "$profile" ] && { ! valid_pid "$pid" || [ -z "$expected" ]; }; then
            if lock_owner_may_be_live "$profile"; then
                # The lock alone cannot distinguish a recycled PID from
                # the browser that created this profile.
                printf '%s\n' "test-browser: cannot verify the profile lock owner's launch generation" >&2
                return 1
            fi
        fi
        if owned_pid "$pid" "$profile" "$expected"; then
            stop_pid "$pid" "$expected" || return 1
        else
            case "$?" in
                2) cannot_verify_process; return 1 ;;
                3) cannot_verify_legacy_process; return 1 ;;
            esac
        fi
        wpid=$(cat "$WRAPPER_PID_FILE" 2>/dev/null || :)
        wstarted=$(cat "$WRAPPER_START_FILE" 2>/dev/null || :)
        if [ "$wpid" != "$pid" ]; then
            stop_pid "$wpid" "$wstarted" || return 1
        fi
    fi
    if [ -f "$SUPERVISOR_PID_FILE" ] && { [ "$stop_forced" = yes ] || [ -f "$CLEANUP_ERROR_FILE" ]; }; then
        printf 'test-browser: could not verify browser session cleanup\n' >&2
        cleanup_status=1
    fi
    if [ -n "$IMMEDIATE_PID" ]; then
        if [ "${1:-}" = diagnose ]; then
            printf 'test-browser: browser launcher exit code: %s\n' "$exit_code" >&2
            printf 'test-browser: chrome.log tail (last 20 lines):\n' >&2
            python3 "$CDP_HELPER" tail "$LOG_FILE" "$STATE_ROOT" "$profile" "$ROOT" \
                "$(cat "$BIN_FILE" 2>/dev/null || :)" >&2 || :
        fi
    fi
    [ "$stop_unverified" = no ] || return 1
    if [ -z "$IMMEDIATE_PID" ] && [ "$cleanup_status" -ne 0 ]; then return "$cleanup_status"; fi
    if [ -f "$SUPERVISOR_PID_FILE" ]; then
        browser_pid=$(cat "$PID_FILE" 2>/dev/null || :)
        supervisor_pid=$(cat "$SUPERVISOR_PID_FILE" 2>/dev/null || :)
        browser_started=$(cat "$START_FILE" 2>/dev/null || :)
        if valid_pid "$browser_pid" && [ "$browser_pid" != "$supervisor_pid" ]; then
            browser_status=0
            same_process "$browser_pid" "$browser_started" || browser_status=$?
            case "$browser_status" in
                0) printf '%s\n' 'test-browser: browser is still running after supervisor exit. Browser state was preserved' >&2
                   return 1 ;;
                2) cannot_verify_process; return 1 ;;
                3) cannot_verify_legacy_process; return 1 ;;
            esac
        elif { [ -z "$IMMEDIATE_PID" ] || [ ! -f "$CLEANUP_OK_FILE" ]; } && lock_owner_may_be_live "$profile"; then
            # No adopted owner survived in the records. Reaping a child
            # supervisor alone does not prove its browser session ended.
            # Keep the lock as evidence, never signal it.
            printf '%s\n' "test-browser: cannot verify the profile lock owner's launch generation. Browser state was preserved" >&2
            return 1
        fi
    fi
    case "$profile" in
        "$STATE_ROOT"/profile.*) rm -rf "$profile" ;;
    esac
    rm -f "$PID_FILE" "$PORT_FILE" "$PROFILE_FILE" "$BIN_FILE" "$LOG_FILE" \
        "$START_FILE" "$WRAPPER_PID_FILE" "$WRAPPER_START_FILE" "$SUPERVISOR_PID_FILE" \
        "$SUPERVISOR_START_FILE" "$LAUNCH_SESSION_FILE" "$CLEANUP_ERROR_FILE" "$CLEANUP_OK_FILE" "$LAUNCH_STOP_FILE"
    rmdir "$STATE" 2>/dev/null || :
    rmdir "$STATE_ROOT" 2>/dev/null || :
    return "$cleanup_status"
}

launch_browser() {
    bin=$1
    port=$2
    profile=$3
    deadline=$4
    nohup python3 "$CDP_HELPER" launch "$LAUNCH_SESSION_FILE" "$SUPERVISOR_START_FILE" \
        "$profile" "$PID_FILE" "$deadline" "$bin" "$port" \
        >"$LOG_FILE" 2>&1 &
    IMMEDIATE_PID=$!
    printf '%s\n' "$IMMEDIATE_PID" > "$SUPERVISOR_PID_FILE"
    printf '%s\n' "$IMMEDIATE_PID" > "$PID_FILE"
}

adopt_owner() {
    # Accept a verified lock holder anywhere in the dedicated launch session.
    owner=$(lock_owner_pid "$1")
    process_running "$owner" || return 1
    started=$(process_start_time "$owner") || return 1
    supervisor_running && python3 "$CDP_HELPER" owns "$owner" "$LAUNCH_SESSION_FILE" || return 1
    [ -n "$started" ] && [ "$(lock_owner_pid "$1")" = "$owner" ] || return 1
    same_process "$owner" "$started" || return 1
    printf '%s\n' "$owner" > "$PID_FILE"
    printf '%s\n' "$started" > "$START_FILE"
}

start_browser() {
    command -v python3 >/dev/null 2>&1 || die "python3 is required"
    timeout=$(python3 "$CDP_HELPER" timeout) || exit $?
    if ! mkdir -p "$STATE"; then
        die "could not create the state directory: $STATE"
    fi
    chmod 700 "$STATE_ROOT" "$STATE" 2>/dev/null || :
    if [ -f "$PID_FILE" ]; then
        pid=$(cat "$PID_FILE" 2>/dev/null || :)
        port=$(cat "$PORT_FILE" 2>/dev/null || :)
        profile=""
        if [ -f "$PROFILE_FILE" ]; then
            profile=$(cat "$PROFILE_FILE" 2>/dev/null || :)
        fi
        if [ -n "$pid" ] && [ -n "$port" ] \
                && owned_pid "$pid" "$profile" "$(cat "$START_FILE" 2>/dev/null || :)" \
                && python3 "$CDP_HELPER" ready "$port"; then
            printf 'ORRERY_TEST_CDP_URL=http://127.0.0.1:%s\n' "$port"
            return
        fi
    fi
    # A missing PID file is not the only leftover. An interrupted start can
    # leave a profile (or a port/bin record) with no PID at all, and reusing
    # the directory would strand that profile forever. Clear every leftover
    # before creating a new one.
    if [ -n "$(ls -A "$STATE" 2>/dev/null)" ]; then
        stop_browser
        if ! mkdir -p "$STATE"; then
            die "could not create the state directory: $STATE"
        fi
        chmod 700 "$STATE_ROOT" "$STATE" 2>/dev/null || :
    fi
    port=$(python3 "$CDP_HELPER" free-port "${2:-}") || die "could not reserve a loopback port"
    bin=$(find_browser) || exit 1
    profile=$(mktemp -d "$STATE_ROOT/profile.XXXXXX") || die "could not create a temporary profile"
    # Record the profile first: if this shell dies before launching, the next
    # start (or a signal) can still remove it.
    printf '%s\n' "$profile" > "$PROFILE_FILE"
    printf '%s\n' "$bin" > "$BIN_FILE"
    printf '%s\n' "$port" > "$PORT_FILE"
    if [ -n "${1:-}" ]; then
        deadline=$1
        retry=done
    else
        deadline=$(python3 "$CDP_HELPER" deadline "$timeout") || exit $?
        retry=retry
    fi
    trap 'START_INTERRUPTED=yes' INT TERM
    launch_browser "$bin" "$port" "$profile" "$deadline"
    trap interrupted INT TERM
    if [ "$START_INTERRUPTED" = yes ]; then interrupted; fi
    python3 "$CDP_HELPER" wait "$port" "$IMMEDIATE_PID" "$LAUNCH_SESSION_FILE" "$deadline" "$retry" &
    CDP_WAITER_PID=$!
    if wait "$CDP_WAITER_PID"; then
        result=0
    else
        result=$?
    fi
    CDP_WAITER_PID=""
    case "$result" in
        0)
            adopt_owner "$profile" || start_failed "browser did not write a SingletonLock for a live owner"
            trap - INT TERM
            printf 'ORRERY_TEST_CDP_URL=http://127.0.0.1:%s\n' "$port"
            ;;
        4)
            trap 'START_INTERRUPTED=yes' INT TERM
            printf '%s\n' 'test-browser: no CDP response yet, retrying within the original deadline' >&2
            stop_browser retry || exit 1
            IMMEDIATE_PID=""
            if [ "$START_INTERRUPTED" = yes ]; then exit 1; fi
            start_browser "$deadline" "$port"
            ;;
        3) start_failed "browser exited before CDP was ready" exited ;;
        1) start_failed "timed out after ${timeout}s waiting for CDP on loopback port $port" ;;
        *) start_failed "CDP readiness check failed (exit code $result)" ;;
    esac
}

case "${1:-}" in
    start|url) start_browser ;;
    stop) stop_browser ;;
    *) usage ;;
esac
