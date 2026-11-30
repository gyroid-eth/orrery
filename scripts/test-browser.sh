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
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
        cmdline=$(ps -p "$pid" -ww -o command= 2>/dev/null || :)
        bin=""
        if [ -f "$BIN_FILE" ]; then
            bin=$(cat "$BIN_FILE" 2>/dev/null || :)
        fi
        owns_browser=no
        if [ -n "$bin" ]; then
            case "$cmdline" in
                *"$bin"*) owns_browser=yes ;;
            esac
        fi
        if [ -n "$profile" ]; then
            case "$cmdline" in
                *"--user-data-dir=$profile"*) owns_browser=yes ;;
            esac
        fi
        # Never kill a reused PID that is not this state's browser.
        if [ "$owns_browser" = yes ]; then
            kill "$pid" 2>/dev/null || :
            count=0
            while kill -0 "$pid" 2>/dev/null && [ "$count" -lt 50 ]; do
                sleep 0.1
                count=$((count + 1))
            done
            if kill -0 "$pid" 2>/dev/null; then
                kill -9 "$pid" 2>/dev/null || :
            fi
        fi
    fi
    case "$profile" in
        "$STATE_ROOT"/profile.*) rm -rf "$profile" ;;
    esac
    rm -f "$PID_FILE" "$PORT_FILE" "$PROFILE_FILE" "$BIN_FILE" "$LOG_FILE"
    rmdir "$STATE" 2>/dev/null || :
    rmdir "$STATE_ROOT" 2>/dev/null || :
}

launch_browser() {
    bin=$1
    port=$2
    profile=$3
    set -- --headless=new --remote-debugging-address=127.0.0.1 \
        --remote-debugging-port="$port" --user-data-dir="$profile" \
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
    BROWSER_PID=$!
    printf '%s\n' "$BROWSER_PID" > "$PID_FILE"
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
        if [ -n "$pid" ] && [ -n "$port" ] && kill -0 "$pid" 2>/dev/null \
                && cdp_ready "$port"; then
            printf 'ORRERY_TEST_CDP_URL=http://127.0.0.1:%s\n' "$port"
            return
        fi
        stop_browser
        if ! mkdir -p "$STATE"; then
            die "could not create the state directory: $STATE"
        fi
    fi
    port=$(free_port) || die "could not reserve a loopback port"
    bin=$(find_browser) || exit 1
    profile=$(mktemp -d "$STATE_ROOT/profile.XXXXXX") || die "could not create a temporary profile"
    printf '%s\n' "$bin" > "$BIN_FILE"
    printf '%s\n' "$port" > "$PORT_FILE"
    printf '%s\n' "$profile" > "$PROFILE_FILE"
    launch_browser "$bin" "$port" "$profile"
    count=0
    while [ "$count" -lt 100 ]; do
        if ! kill -0 "$BROWSER_PID" 2>/dev/null; then
            stop_browser
            die "browser exited before CDP was ready; see the temporary log"
        fi
        if cdp_ready "$port"; then
            printf 'ORRERY_TEST_CDP_URL=http://127.0.0.1:%s\n' "$port"
            return
        fi
        sleep 0.1
        count=$((count + 1))
    done
    stop_browser
    die "browser did not expose CDP at 127.0.0.1:$port"
}

case "${1:-}" in
    start|url) start_browser ;;
    stop) stop_browser ;;
    *) usage ;;
esac
