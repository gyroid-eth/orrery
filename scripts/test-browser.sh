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
# read or written. Ports 8765, 8770 and 8791 (the live services) are never
# selected. Set ORRERY_TEST_BROWSER_BIN to use a specific browser executable.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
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
LAUNCHED_PID=""

usage() {
    printf 'usage: %s start|url|stop\n' "$0" >&2
    exit 2
}

die() {
    printf 'test-browser: %s\n' "$*" >&2
    exit 1
}

free_port() {
    command -v python3 >/dev/null 2>&1 || die "python3 is required"
    python3 - <<'PY'
import socket
skip = {8765, 8770, 8791}
for _ in range(100):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    finally:
        sock.close()
    if port not in skip:
        print(port)
        break
else:
    raise SystemExit("test-browser: no free loopback port")
PY
}

cdp_ready() {
    python3 - "$1" <<'PY' 2>/dev/null
import json
import sys
import urllib.request
try:
    with urllib.request.urlopen(
            "http://127.0.0.1:%s/json/version" % sys.argv[1], timeout=1) as response:
        json.load(response)
except Exception:
    raise SystemExit(1)
PY
}

valid_pid() {
    case "${1:-}" in
        '' | *[!0-9]*) return 1 ;;
    esac
    [ "$1" -gt 1 ]
}

process_start_time() {
    # Start timestamp as the local ps reports it; empty when it cannot tell.
    ps -p "$1" -o lstart= 2>/dev/null \
        | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' || :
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

owned_pid() {
    # Success only when PID $1 is alive, the profile's SingletonLock names it
    # (or this very shell just launched it: "pending"), and its start time
    # equals the recorded one when one was written. The command line is
    # deliberately not inspected: "ps -o command=" is one flattened string and
    # its argument boundaries cannot be recovered, so a path that merely
    # appears inside another argument must never count as ownership.
    pid=$1
    profile=$2
    pending=${3:-no}
    valid_pid "$pid" || return 1
    [ -n "$profile" ] || return 1
    kill -0 "$pid" 2>/dev/null || return 1
    recorded=$(cat "$START_FILE" 2>/dev/null || :)
    if [ -L "$profile/SingletonLock" ]; then
        [ "$(lock_owner_pid "$profile")" = "$pid" ] || return 1
    elif [ "$pending" != yes ]; then
        return 1
    fi
    if [ -n "$recorded" ]; then
        [ "$(process_start_time "$pid")" = "$recorded" ] || return 1
    fi
    return 0
}

stop_pid() {
    target=$1
    valid_pid "$target" || return 0
    kill "$target" 2>/dev/null || :
    count=0
    while kill -0 "$target" 2>/dev/null && [ "$count" -lt 50 ]; do
        sleep 0.1
        count=$((count + 1))
    done
    if kill -0 "$target" 2>/dev/null; then
        kill -9 "$target" 2>/dev/null || :
    fi
}

dump_log() {
    if [ -s "$LOG_FILE" ]; then
        printf 'test-browser: browser log (last 20 lines):\n' >&2
        lines=$(tail -n 20 "$LOG_FILE" 2>/dev/null || :)
        [ -z "$lines" ] || printf '%s\n' "$lines" >&2
    fi
}

interrupted() {
    trap - INT TERM
    printf 'test-browser: interrupted; removing the partial state\n' >&2
    stop_browser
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
            die "browser override is not executable: $override"
        fi
    done
    for candidate in \
        "/Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing" \
        "${HOME:-}/Applications/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing" \
        "${HOME:-}/Library/Caches/ms-playwright"/chromium-*/chrome-mac*/"Google Chrome for Testing.app"/Contents/MacOS/"Google Chrome for Testing" \
        "${HOME:-}/Library/Caches/ms-playwright"/chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium \
        "${HOME:-}/.cache/ms-playwright"/chromium-*/chrome-linux*/chrome \
        "${HOME:-}/.cache/ms-playwright"/chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell \
        "/Applications/Chromium.app/Contents/MacOS/Chromium" \
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
        /usr/bin/google-chrome /usr/bin/google-chrome-stable /usr/bin/chromium \
        /usr/bin/chromium-browser /snap/bin/chromium; do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    for name in google-chrome google-chrome-stable chromium chromium-browser chrome; do
        found=$(command -v "$name" 2>/dev/null || :)
        if [ -n "$found" ] && [ -x "$found" ]; then
            printf '%s\n' "$found"
            return
        fi
    done
    die "no Chrome/Chromium found; set ORRERY_TEST_BROWSER_BIN"
}

stop_browser() {
    if [ ! -d "$STATE" ]; then
        return 0
    fi
    pid=""
    if [ -f "$PID_FILE" ]; then
        pid=$(cat "$PID_FILE" 2>/dev/null || :)
    fi
    profile=""
    if [ -f "$PROFILE_FILE" ]; then
        profile=$(cat "$PROFILE_FILE" 2>/dev/null || :)
    fi
    # With no usable PID or start time, the profile's lock still names the
    # browser: an interrupted launch writes those files after the lock.
    if [ -n "$profile" ]; then
        if ! valid_pid "$pid" || [ ! -s "$START_FILE" ]; then
            lock_pid=$(lock_owner_pid "$profile")
            if valid_pid "$lock_pid"; then
                pid=$lock_pid
            fi
        fi
    fi
    # Never kill a reused PID that is not this state's browser. The one
    # exception is a browser this very shell launched and is stopping before
    # Chrome wrote its SingletonLock.
    pending=no
    if [ -n "${LAUNCHED_PID:-}" ] && [ "$LAUNCHED_PID" = "$pid" ]; then
        pending=yes
    fi
    if owned_pid "$pid" "$profile" "$pending"; then
        stop_pid "$pid"
    fi
    # A wrapper can outlive the browser; stop it too, but only with the start
    # time recorded when it was launched.
    if [ -f "$WRAPPER_PID_FILE" ]; then
        wpid=$(cat "$WRAPPER_PID_FILE" 2>/dev/null || :)
        wstarted=$(cat "$WRAPPER_START_FILE" 2>/dev/null || :)
        if valid_pid "$wpid" && [ "$wpid" != "$pid" ] && [ -n "$wstarted" ] \
                && [ "$(process_start_time "$wpid")" = "$wstarted" ]; then
            stop_pid "$wpid"
        fi
    fi
    case "$profile" in
        "$STATE_ROOT"/profile.*) rm -rf "$profile" ;;
    esac
    rm -f "$PID_FILE" "$PORT_FILE" "$PROFILE_FILE" "$BIN_FILE" "$LOG_FILE" \
        "$START_FILE" "$WRAPPER_PID_FILE" "$WRAPPER_START_FILE"
    rmdir "$STATE" 2>/dev/null || :
    rmdir "$STATE_ROOT" 2>/dev/null || :
}

launch_browser() {
    bin=$1
    port=$2
    profile=$3
    # Keep compositor input within the native window at the desktop fixture size.
    set -- --headless=new --remote-debugging-address=127.0.0.1 \
        --remote-debugging-port="$port" --user-data-dir="$profile" \
        --window-size=1600,1000 \
        --use-mock-keychain --password-store=basic \
        --no-first-run --no-default-browser-check --disable-sync \
        --disable-background-networking --disable-component-update \
        --disable-default-apps --disable-extensions
    if [ "$(id -u)" = "0" ]; then
        set -- "$@" --no-sandbox
    fi
    case "$(uname -s)" in
        Linux) set -- "$@" --disable-dev-shm-usage ;;
    esac
    nohup "$bin" "$@" >"$LOG_FILE" 2>&1 &
    # $! is the wrapper when one is in front of the browser (WSL's
    # ~/.local/bin/chromium, for instance). Take its start time now, before
    # any wait, so a reused PID cannot supply a fresh timestamp later.
    IMMEDIATE_PID=$!
    LAUNCHED_PID=$IMMEDIATE_PID
    BROWSER_PID=$IMMEDIATE_PID
    printf '%s\n' "$BROWSER_PID" > "$PID_FILE"
    started=$(process_start_time "$BROWSER_PID")
    if [ -n "$started" ]; then
        printf '%s\n' "$started" > "$START_FILE"
    fi
    # Only the lock can tell wrapper and browser apart; keep the immediate
    # child as the wrapper candidate until adopt_owner looks at it.
    printf '%s\n' "$IMMEDIATE_PID" > "$WRAPPER_PID_FILE"
    if [ -n "$started" ]; then
        printf '%s\n' "$started" > "$WRAPPER_START_FILE"
    fi
}

adopt_owner() {
    # Chrome writes SingletonLock before it opens DevTools, so a CDP-ready
    # browser has one. Record the PID it names as the browser; without a lock
    # there is no way to tell a wrapper from the browser it started.
    owner=$(lock_owner_pid "$1")
    if ! valid_pid "$owner"; then
        return 1
    fi
    BROWSER_PID=$owner
    LAUNCHED_PID=$owner
    printf '%s\n' "$owner" > "$PID_FILE"
    started=$(process_start_time "$owner")
    if [ -n "$started" ]; then
        printf '%s\n' "$started" > "$START_FILE"
    fi
    if [ "$owner" = "$IMMEDIATE_PID" ]; then
        rm -f "$WRAPPER_PID_FILE" "$WRAPPER_START_FILE"
    fi
    return 0
}

start_browser() {
    command -v python3 >/dev/null 2>&1 || die "python3 is required"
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
                && owned_pid "$pid" "$profile" && cdp_ready "$port"; then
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
    port=$(free_port) || die "could not reserve a loopback port"
    bin=$(find_browser) || exit 1
    profile=$(mktemp -d "$STATE_ROOT/profile.XXXXXX") || die "could not create a temporary profile"
    # Record the profile first: if this shell dies before launching, the next
    # start (or a signal) can still remove it.
    printf '%s\n' "$profile" > "$PROFILE_FILE"
    printf '%s\n' "$bin" > "$BIN_FILE"
    printf '%s\n' "$port" > "$PORT_FILE"
    trap interrupted INT TERM
    launch_browser "$bin" "$port" "$profile"
    count=0
    while [ "$count" -lt 100 ]; do
        if ! kill -0 "$BROWSER_PID" 2>/dev/null; then
            trap - INT TERM
            printf 'test-browser: browser exited before CDP was ready\n' >&2
            dump_log
            stop_browser
            exit 1
        fi
        if cdp_ready "$port"; then
            if ! adopt_owner "$profile"; then
                trap - INT TERM
                printf 'test-browser: browser did not write a SingletonLock\n' >&2
                dump_log
                stop_browser
                exit 1
            fi
            trap - INT TERM
            printf 'ORRERY_TEST_CDP_URL=http://127.0.0.1:%s\n' "$port"
            return
        fi
        sleep 0.1
        count=$((count + 1))
    done
    trap - INT TERM
    printf 'test-browser: browser did not expose CDP at 127.0.0.1:%s\n' "$port" >&2
    dump_log
    stop_browser
    exit 1
}

case "${1:-}" in
    start|url) start_browser ;;
    stop) stop_browser ;;
    *) usage ;;
esac
