#!/bin/sh
# Riffkit installer for Linux (and macOS, untested):
#
#   wget -qO- https://raw.githubusercontent.com/owencorpening/riffkit/main/install.sh | sh
#
# Finds a Python that riffkit can use, then hands over to riffkit_setup.py,
# which checks pipx, ffmpeg and REAPER, asks before installing anything with
# sudo, and installs riffkit with CPU-only PyTorch. Options (after `sh -s --`):
#   --yes   install missing programs without asking
#   --gpu   PyTorch for an NVIDIA GPU
# RIFFKIT_REF=<branch or tag> installs that version instead of main.

# In a function, so a download cut short runs nothing.
main() {
    set -eu
    python=""
    for candidate in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
        # The same range as MIN_PYTHON and MAX_PYTHON in riffkit_setup.py
        if "$candidate" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 14))' >/dev/null 2>&1; then
            python=$candidate
            break
        fi
    done
    if [ -z "$python" ]; then
        found=$(python3 --version 2>/dev/null || echo "no python3")
        echo "Riffkit needs Python 3.10 to 3.14, and this computer has: $found" >&2
        echo "Install one, then run this again:" >&2
        echo "  Debian, Ubuntu: sudo apt install python3   (Ubuntu 22.04 and Debian 12 or newer)" >&2
        echo "  Fedora:         sudo dnf install python3.13" >&2
        echo "  macOS:          brew install python@3.13" >&2
        echo "  Others:         https://www.python.org/downloads/" >&2
        exit 1
    fi

    # In a clone, use the riffkit_setup.py next to this file.
    here=$(dirname "$0")
    if [ "$(basename "$0")" = install.sh ] && [ -f "$here/riffkit_setup.py" ]; then
        exec "$python" "$here/riffkit_setup.py" install "$@"
    fi

    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    url="https://raw.githubusercontent.com/owencorpening/riffkit/${RIFFKIT_REF:-main}/riffkit_setup.py"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$url" -o "$tmp/riffkit_setup.py"
    else
        wget -qO "$tmp/riffkit_setup.py" "$url"
    fi
    "$python" "$tmp/riffkit_setup.py" install "$@"
}

main "$@"
