#!/usr/bin/env python3
"""xdg-open for a host you SSH into: opens links on the machine you are sitting at.

go-dev / go-ops (go_host.py) leave one socket per connected machine in
SOCKET_DIR. The most recent one that answers gets the link. If none does, the
link is printed. This never runs the desktop's own opener: a handler that called
back into xdg-open once filled a host with processes.
"""
import socket
import sys
from pathlib import Path

from links import check

SOCKET_DIR = Path.home() / ".local/state/go-host/links"
READY_TIMEOUT = 3  # a sleeping laptop accepts the connection but says nothing
REPLY_TIMEOUT = 20  # it may have a port to forward first


def _fail(message, url):
    print(f"xdg-open: {message}\nOpen it yourself: {url}", file=sys.stderr)
    return 1


def _newest_first(directory):
    found = []
    for path in directory.glob("*.sock"):
        try:
            found.append((path.stat().st_mtime, path))
        except FileNotFoundError:
            pass  # its connection just closed
    return [path for _, path in sorted(found, reverse=True)]


def _connect(path):
    """A connection whose client has said it is ready, or None."""
    peer = socket.socket(socket.AF_UNIX)
    peer.settimeout(READY_TIMEOUT)
    try:
        peer.connect(str(path))
        if peer.recv(16) == b"ready\n":
            return peer
    except ConnectionRefusedError:
        path.unlink(missing_ok=True)  # left behind by a dropped connection
    except OSError:
        pass
    peer.close()
    return None


def send(url, directory):
    try:
        check(url)
    except ValueError as error:
        return _fail(error, url)
    for path in _newest_first(directory):
        peer = _connect(path)
        if peer is None:
            continue
        # From here on this client has the link; trying another could open it twice.
        with peer:
            peer.settimeout(REPLY_TIMEOUT)
            try:
                peer.sendall(f"{url}\n".encode())
                reply = peer.makefile().readline().strip()
            except OSError as error:
                return _fail(f"lost the connected machine ({error})", url)
        if reply == "ok":
            return 0
        return _fail(reply[len("error "):] if reply.startswith("error ") else "no answer", url)
    return _fail("no machine is connected with go-dev or go-ops", url)


def main(argv):
    if len(argv) != 2:
        print("usage: xdg-open URL", file=sys.stderr)
        return 2
    return send(argv[1], SOCKET_DIR)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
