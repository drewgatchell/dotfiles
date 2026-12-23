#!/usr/bin/env python3
"""go-dev / go-ops: a zellij session on another machine, with links opening here.

    go-dev [SESSION]    dev01, session "dev" unless named
    go-ops [SESSION]    ops01, session "ops" unless named

Host names are SSH aliases (~/.ssh/config.local). The host needs the dotfiles
installed as a remote host. If the connection drops, this reconnects.
"""
import contextlib
import os
import platform
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import namedtuple
from pathlib import Path

from links import browser_command, callback_ports, check, page_port

Target = namedtuple("Target", "host session tunnel")
COMMANDS = {
    "go-dev": Target("dev01", "dev", tunnel=False),
    "go-ops": Target("ops01", "ops", tunnel=True),
}
SESSION_COMMAND = "~/.local/bin/go-session"
DROPPED = 255  # ssh's own exit status, as opposed to the remote command's
NOT_FOUND = 127
RETRY_DELAY = 2
BROWSER_WAIT = 2
SIGN_IN_TIME = 300  # how long a sign-in may take before its port is given back
# Leave the alternate screen, mouse reporting and hidden cursor that a session
# cut off mid-way could not turn off itself.
RESET_TERMINAL = ("\033[?1049l\033[?1000l\033[?1002l\033[?1003l"
                  "\033[?1004l\033[?1006l\033[?1015l\033[?2004l\033[?2031l\033[?25h")


class ConnectFailed(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def say(message):
    print(f"{Path(sys.argv[0]).name}: {message}", file=sys.stderr)


def port_taken(port):
    """Does something here answer on this port? "localhost" can mean either address."""
    for address in ("127.0.0.1", "::1"):
        with contextlib.suppress(OSError):
            socket.create_connection((address, port), 1).close()
            return True
    return False


def open_browser(command):
    """Start the browser; raise RuntimeError if it fails straight away."""
    # Without a desktop, /usr/bin/xdg-open runs $BROWSER. On a host that is our
    # own opener, which would send the link round in circles.
    env = {name: value for name, value in os.environ.items() if name != "BROWSER"}
    try:
        process = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
        status = process.wait(BROWSER_WAIT)
    except subprocess.TimeoutExpired:
        # Still running: it is the browser itself. Collect it when it ends.
        threading.Thread(target=process.wait, daemon=True).start()
        return
    except OSError as error:
        raise RuntimeError(f"cannot start the browser: {error}") from error
    if status:
        raise RuntimeError(f"{command[0]} failed with status {status}")


class LinkServer:
    """Answers link requests from the remote host (see open_link.py)."""

    def __init__(self, path, connection, opener=open_browser):
        self.connection, self.opener = connection, opener
        self.forwarded, self.lock = {}, threading.Lock()  # port: its release timer, or None
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.bind(str(path))
        self.socket.listen()
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self):
        with contextlib.suppress(OSError):  # macOS: "not connected"
            self.socket.shutdown(socket.SHUT_RDWR)  # wakes _accept
        self.socket.close()
        with self.lock:
            for timer in self.forwarded.values():
                if timer:
                    timer.cancel()

    def _accept(self):
        while True:
            try:
                peer, _ = self.socket.accept()
            except OSError:
                return  # closed
            threading.Thread(target=self._answer, args=(peer,), daemon=True).start()

    def _answer(self, peer):
        with peer:
            try:
                peer.settimeout(5)
                peer.sendall(b"ready\n")
                line = peer.makefile("rb").readline(16384)
                if not line:
                    return
                try:
                    self._open(line.decode().rstrip("\n"))
                    reply = "ok"
                except (ValueError, RuntimeError) as error:
                    reply = f"error {error}"
                peer.sendall(f"{reply}\n".encode())
            except OSError:
                pass  # the other side gave up

    def _open(self, url):
        check(url)
        with self.lock:
            for port in callback_ports(url):
                self._forward(port, keep=port == page_port(url))
        self.opener(browser_command(url))

    def _forward(self, port, keep):
        """Forward a port: for good if a page is served on it, else for one sign-in."""
        if port in self.forwarded:
            timer = self.forwarded[port]
            keep = keep or timer is None
            if timer:
                timer.cancel()
        elif port_taken(port):
            raise RuntimeError(f"port {port} is in use on {platform.node()}")
        else:
            try:
                self.connection.forward_port(port)
            except RuntimeError as error:
                raise RuntimeError(f"cannot forward port {port} from {platform.node()}: {error}") from error
        self.forwarded[port] = None if keep else self._release_later(port)

    def _release_later(self, port):
        def release():
            with self.lock:
                if self.forwarded.get(port) is not timer:
                    return  # used again in the meantime
                del self.forwarded[port]
                with contextlib.suppress(RuntimeError):  # the connection has gone
                    self.connection.release_port(port)

        timer = threading.Timer(SIGN_IN_TIME, release)
        timer.daemon = True
        timer.start()
        return timer


class Connection:
    """One SSH connection that carries the session, the links and any ports."""

    def __init__(self, host, ssh=("ssh",), session_command=SESSION_COMMAND, opener=open_browser):
        self.host, self.ssh = host, list(ssh)
        self.session_command, self.opener = session_command, opener
        self.directory = self.links = None

    def _over_master(self, *args):
        # ProxyCommand makes ssh fail when the connection is gone. Otherwise it
        # would dial a new one, without the links.
        return [*self.ssh, "-S", str(self.directory / "cm"), "-o", "ControlMaster=no",
                "-o", "ProxyCommand=/usr/bin/false", *args]

    def _control(self, action, *args):
        result = subprocess.run(self._over_master("-O", action, *args, self.host),
                                stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip())

    def open(self):
        # /tmp, not $TMPDIR: macOS limits a socket's path to 104 bytes.
        self.directory = Path(tempfile.mkdtemp(prefix="go-", dir="/tmp"))
        status = subprocess.run([
            *self.ssh, "-M", "-S", str(self.directory / "cm"), "-fN",
            "-o", "ControlPersist=no", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", self.host]).returncode
        if status:
            raise ConnectFailed("", status)  # ssh has said why
        asked = subprocess.run(self._over_master(self.host, f"{self.session_command} dir"),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
        if asked.returncode:
            raise ConnectFailed(self.explain(asked.returncode), asked.returncode)
        local = self.directory / "links.sock"
        self.links = LinkServer(local, self, self.opener)
        remote = f"{asked.stdout.strip()}/{secrets.token_hex(8)}.sock"
        try:
            self._control("forward", "-R", f"{remote}:{local}")
        except RuntimeError as error:
            raise ConnectFailed(f"cannot forward links from {self.host}: {error}", DROPPED) from error

    def explain(self, status):
        if status == NOT_FOUND:
            return f"{self.host} has no go-session: install the dotfiles there as a remote host"
        return f"go-session failed on {self.host} (status {status})"

    def forward_port(self, port):
        self._control("forward", "-L", f"127.0.0.1:{port}:localhost:{port}")

    def release_port(self, port):
        self._control("cancel", "-L", f"127.0.0.1:{port}:localhost:{port}")

    def run(self, command):
        return subprocess.run(self._over_master("-t", self.host, command)).returncode

    def close(self):
        if self.directory is None:
            return
        subprocess.run(self._over_master("-O", "exit", self.host), stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if self.links:
            self.links.close()
        shutil.rmtree(self.directory, ignore_errors=True)
        self.directory = self.links = None


def stay_connected(host, session, connection=Connection, wait=time.sleep):
    """Run the session, reconnecting after a drop. Returns its exit status."""
    connected_before = False
    while True:
        link = connection(host)
        try:
            link.open()
            connected_before = True
            status = link.run(f"{link.session_command} attach {session}")
        except ConnectFailed as error:
            if str(error):
                say(error)
            if not connected_before or error.status != DROPPED:
                return error.status
            status = DROPPED
        finally:
            link.close()
        if status == NOT_FOUND:
            say(f"{host} could not start the session: is go-session installed there?")
        if status != DROPPED:
            return status
        if sys.stdout.isatty():
            print(RESET_TERMINAL, end="", flush=True)
        say(f"connection to {host} lost; reconnecting (Ctrl-C to stop)")
        wait(RETRY_DELAY)


def end_on_signals():
    """Closing the terminal window must still end the SSH connection."""
    for number in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(number, lambda received, _: sys.exit(128 + received))


def main(argv):
    target = COMMANDS[Path(argv[0]).name]
    sessions = argv[1:] or [target.session]
    if len(sessions) != 1 or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", sessions[0]):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    if target.tunnel:
        say("the admin tunnel is not set up yet; connecting directly")
    return stay_connected(target.host, sessions[0])


if __name__ == "__main__":
    end_on_signals()
    try:
        sys.exit(main(sys.argv))
    except KeyboardInterrupt:
        sys.exit(130)
