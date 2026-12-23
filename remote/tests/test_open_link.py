import contextlib
import io
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import open_link

URL = "https://a.example/x?y=1&z=2"


class Client:
    """One connected machine: a socket that speaks the protocol."""

    def __init__(self, path, age, ready=True, reply=b"ok\n"):
        self.links, self.ready, self.reply = [], ready, reply
        self.path = path
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(path))
        self.server.listen()
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        held = []
        while True:
            try:
                peer, _ = self.server.accept()
            except OSError:
                return
            held.append(peer)
            if self.ready:
                peer.sendall(b"ready\n")
                line = peer.makefile("rb").readline()
                if line:
                    self.links.append(line.decode().rstrip("\n"))
                    peer.sendall(self.reply)
                peer.close()

    def die(self):
        self.server.shutdown(socket.SHUT_RDWR)
        self.server.close()


class Send(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def client(self, name, age, **kwargs):
        client = Client(self.dir / f"{name}.sock", age, **kwargs)
        self.addCleanup(client.server.close)
        return client

    def send(self, url=URL):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            status = open_link.send(url, self.dir)
        return status, err.getvalue()

    def test_newest_live_client_gets_the_link(self):
        new, old = self.client("a", age=1), self.client("b", age=100)
        self.assertEqual(self.send(), (0, ""))
        self.assertEqual((new.links, old.links), ([URL], []))

    def test_dead_socket_is_removed_and_skipped(self):
        dead, live = self.client("a", age=1), self.client("b", age=100)
        dead.die()
        self.assertEqual(self.send()[0], 0)
        self.assertEqual(live.links, [URL])
        self.assertFalse(dead.path.exists())

    def test_silent_client_is_skipped(self):
        silent, live = self.client("a", age=1, ready=False), self.client("b", age=100)
        with mock.patch.object(open_link, "READY_TIMEOUT", 0.2):
            self.assertEqual(self.send()[0], 0)
        self.assertEqual(live.links, [URL])
        self.assertTrue(silent.path.exists())

    def test_nothing_connected_prints_link(self):
        status, err = self.send()
        self.assertEqual(status, 1)
        self.assertIn(URL, err)

    def test_missing_directory_prints_link(self):
        self.dir = self.dir / "never-created"
        status, err = self.send()
        self.assertEqual(status, 1)
        self.assertIn(URL, err)

    def test_client_error_is_shown(self):
        new = self.client("a", age=1, reply=b"error port 8085 is in use\n")
        old = self.client("b", age=100)
        status, err = self.send()
        self.assertEqual(status, 1)
        self.assertIn("port 8085 is in use", err)
        self.assertIn(URL, err)
        self.assertEqual((new.links, old.links), ([URL], []))

    def test_refuses_non_web_link(self):
        client = self.client("a", age=1)
        self.assertEqual(self.send("file:///etc/passwd")[0], 1)
        self.assertEqual(client.links, [])


class Main(unittest.TestCase):
    def test_needs_exactly_one_link(self):
        for args in ([], [URL, URL]):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(open_link.main(["xdg-open", *args]), 2)

    def test_waits_three_seconds_for_a_client(self):
        self.assertEqual(open_link.READY_TIMEOUT, 3)
