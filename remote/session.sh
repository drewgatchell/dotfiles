#!/bin/sh
# go-session: the remote half of go-dev / go-ops (go_host.py runs it over SSH).
#
#   go-session dir           print the private directory for link sockets
#   go-session attach NAME   attach to the zellij session NAME, creating it from
#                            ~/.config/zellij/layouts/NAME.kdl if there is one
set -eu

usage() {
    echo "usage: go-session dir | attach NAME" >&2
    exit 2
}

case "$#:${1-}" in
1:dir)
    dir="$HOME/.local/state/go-host/links"
    mkdir -p "$dir"
    chmod 700 "$dir"
    echo "$dir"
    ;;
2:attach)
    name=$2
    case "$name" in "" | -* | *[!A-Za-z0-9_-]*) usage ;; esac
    # The local terminal's type may be unknown here (Ghostty's, for one).
    infocmp "$TERM" >/dev/null 2>&1 || export TERM=xterm-256color
    # For programs in a new session; see open_link.py.
    export BROWSER="$HOME/.local/bin/xdg-open"
    layout="$HOME/.config/zellij/layouts/$name.kdl"
    # Create it, or bring back a saved ("EXITED") one. "attach -b" fails if the
    # session is already running.
    if ! zellij list-sessions -n 2>/dev/null | grep -v EXITED | grep -q "^$name "; then
        set -- attach -b "$name"
        [ ! -f "$layout" ] || set -- "$@" options --default-layout "$layout"
        created=$(zellij "$@" 2>&1) || {
            printf '%s\n' "$created" >&2
            exit 1
        }
    fi
    exec zellij attach "$name"
    ;;
*) usage ;;
esac
