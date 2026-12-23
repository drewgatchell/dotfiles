"""The real thing, against a throwaway sshd on this machine."""
import contextlib
import getpass
import http.server
import io
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import go_host
import open_link

SSHD = Path("/usr/sbin/sshd")


def free_port(family, address):
    with socket.socket(family) as probe:
        probe.bind((address, 0))
        return probe.getsockname()[1]


class V6Server(http.server.ThreadingHTTPServer):
    address_family = socket.AF_INET6


class Callback(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"signed in")

    def log_message(self, *args):
        pass


@unittest.skipUnless(SSHD.exists(), "needs sshd")
class OverSsh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.dir = Path(temp.name)
        for key in ("host", "client"):
            subprocess.run(["ssh-keygen", "-qt", "ed25519", "-N", "", "-f", cls.dir / key], check=True)
        port = free_port(socket.AF_INET, "127.0.0.1")
        (cls.dir / "sshd_config").write_text(
            f"Port {port}\nListenAddress 127.0.0.1\nHostKey {cls.dir}/host\n"
            f"AuthorizedKeysFile {cls.dir}/client.pub\nPidFile none\nUsePAM no\nStrictModes no\n")
        daemon = subprocess.Popen([SSHD, "-D", "-f", cls.dir / "sshd_config", "-E", cls.dir / "log"])
        cls.addClassCleanup(daemon.wait)
        cls.addClassCleanup(daemon.terminate)
        for _ in range(50):
            with contextlib.suppress(OSError):
                socket.create_connection(("127.0.0.1", port), 1).close()
                break
            time.sleep(0.05)
        cls.ssh = ["ssh", "-F", "none", "-p", str(port), "-i", str(cls.dir / "client"),
                   "-l", getpass.getuser(), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                   "-o", "StrictHostKeyChecking=no", "-o", "LogLevel=ERROR",
                   "-o", f"UserKnownHostsFile={cls.dir}/known_hosts"]

    def setUp(self):
        self.links = Path(tempfile.mkdtemp(dir=self.dir))
        script = self.links / "go-session"
        script.write_text(f'#!/bin/sh\ncase $1 in dir) echo {self.links};; attach) sleep 30;; esac\n')
        script.chmod(0o755)
        self.script = str(script)
        self.opened = []
        self.connection = go_host.Connection(
            "127.0.0.1", ssh=self.ssh, session_command=str(script), opener=self.opened.append)
        self.addCleanup(self.connection.close)

    def send(self, url):
        with contextlib.redirect_stderr(io.StringIO()):
            return open_link.send(url, self.links)

    def test_link_reaches_this_machine(self):
        self.connection.open()
        self.assertEqual(self.send("https://a.example/"), 0)
        self.assertEqual([c[-1] for c in self.opened], ["https://a.example/"])

    def test_sign_in_callback_reaches_the_remote_host(self):
        # Listens on ::1 only, so "localhost" on the remote side works while
        # 127.0.0.1 is free for this side to forward from.
        server = V6Server(("::1", 0), Callback)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        # Both ends are this machine, so the "remote" listener looks local.
        patch = mock.patch.object(go_host, "port_taken", return_value=False)
        patch.start()
        self.addCleanup(patch.stop)
        self.connection.open()
        self.assertEqual(self.send(f"http://localhost:{port}/"), 0)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as page:
            self.assertEqual(page.read(), b"signed in")
        self.connection.release_port(port)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), 1)

    def test_port_already_used_here(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            self.connection.open()
            self.assertEqual(self.send(f"http://localhost:{taken.getsockname()[1]}/"), 1)
        self.assertEqual(self.opened, [])

    def test_nothing_is_left_after_close(self):
        self.connection.open()
        local = self.connection.directory
        self.assertEqual(local.stat().st_mode & 0o777, 0o700)
        self.connection.close()
        self.assertEqual(self.send("https://a.example/"), 1)
        self.assertFalse(local.exists())

    def test_session_status_comes_back(self):
        self.connection.open()
        self.assertEqual(self.connection.run("exit 7"), 7)

    def test_a_dropped_connection_ends_the_session(self):
        # It must not quietly dial again without the link socket.
        self.connection.open()
        subprocess.run([*self.ssh, "-S", str(self.connection.directory / "cm"), "-O", "exit",
                        "127.0.0.1"], check=True, stderr=subprocess.DEVNULL)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.connection.run("true"), 255)

    def test_drop_while_connecting_can_be_retried(self):
        with mock.patch.object(self.connection, "_control", side_effect=RuntimeError("gone")):
            with self.assertRaises(go_host.ConnectFailed) as caught:
                self.connection.open()
        self.assertEqual(caught.exception.status, go_host.DROPPED)

    def test_unreachable_host(self):
        ssh = [*self.ssh, "-o", f"Port={free_port(socket.AF_INET, '127.0.0.1')}"]
        ssh[ssh.index("-p"):ssh.index("-p") + 2] = []
        connection = go_host.Connection("127.0.0.1", ssh=ssh)
        self.addCleanup(connection.close)
        with self.assertRaises(go_host.ConnectFailed) as caught:
            connection.open()
        self.assertEqual(caught.exception.status, 255)

    def test_closing_the_terminal_ends_the_connection(self):
        code = ("import sys, go_host; go_host.end_on_signals(); "
                "sys.exit(go_host.stay_connected('127.0.0.1', 'dev', connection=lambda host: "
                f"go_host.Connection(host, ssh={self.ssh!r}, session_command={self.script!r})))")
        client = subprocess.Popen([sys.executable, "-c", code], cwd=Path(go_host.__file__).parent,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(client.kill)
        for _ in range(100):
            if list(self.links.glob("*.sock")):
                break
            time.sleep(0.05)
        self.assertEqual(self.ssh_processes() > 0, True)
        client.send_signal(signal.SIGHUP)
        self.assertEqual(client.wait(5), 128 + signal.SIGHUP)
        for _ in range(40):
            if not self.ssh_processes():
                break
            time.sleep(0.05)
        self.assertEqual(self.ssh_processes(), 0)

    def ssh_processes(self):
        found = subprocess.run(["pgrep", "-fc", f"^ssh .*{self.dir}"], capture_output=True, text=True)
        return int(found.stdout)
