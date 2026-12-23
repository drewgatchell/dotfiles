import contextlib
import io
import platform
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import go_host
import open_link
from links import browser_command

SIGN_IN = "https://id.example/auth?redirect_uri=http%3A%2F%2Flocalhost%3A8250%2Foidc"


class FakeConnection:
    def __init__(self, log, busy=()):
        self.log, self.busy = log, busy

    def forward_port(self, port):
        self.log.append(("forward", port))
        if port in self.busy:
            raise RuntimeError("bind failed")

    def release_port(self, port):
        self.log.append(("release", port))


class Links(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.log = []
        taken = mock.patch.object(go_host, "port_taken", return_value=False)
        self.port_taken = taken.start()
        self.addCleanup(taken.stop)

    def serve(self, **kwargs):
        server = go_host.LinkServer(
            self.dir / "a.sock", FakeConnection(self.log, **kwargs),
            opener=lambda command: self.log.append(("open", command)))
        self.addCleanup(server.close)

    def send(self, url):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return open_link.send(url, self.dir), err.getvalue()

    def test_link_opens(self):
        self.serve()
        self.assertEqual(self.send("https://a.example/"), (0, ""))
        self.assertEqual(self.log, [("open", browser_command("https://a.example/"))])

    def test_callback_port_is_forwarded_before_opening(self):
        self.serve()
        self.assertEqual(self.send(SIGN_IN)[0], 0)
        self.assertEqual(self.log, [("forward", 8250), ("open", browser_command(SIGN_IN))])

    def test_port_in_use(self):
        self.serve(busy={8250})
        status, err = self.send(SIGN_IN)
        self.assertEqual(status, 1)
        self.assertIn("port 8250", err)
        self.assertIn("bind failed", err)
        self.assertEqual(self.log, [("forward", 8250)])

    def test_port_answering_here_is_not_forwarded(self):
        self.serve()
        self.port_taken.return_value = True
        status, err = self.send(SIGN_IN)
        self.assertEqual(status, 1)
        self.assertIn(f"port 8250 is in use on {platform.node()}", err)
        self.assertEqual(self.log, [])

    def test_sign_in_port_is_released_later(self):
        with mock.patch.object(go_host, "SIGN_IN_TIME", 0.2):
            self.serve()
            self.send(SIGN_IN)
            self.assertNotIn(("release", 8250), self.log)
            time.sleep(0.5)
            self.assertEqual(self.log[-1], ("release", 8250))
            self.send(SIGN_IN)  # and can be used again
        self.assertEqual(self.log.count(("forward", 8250)), 2)

    def test_page_on_the_host_stays_reachable(self):
        # A dev server's own page, not a sign-in: it must not stop working.
        with mock.patch.object(go_host, "SIGN_IN_TIME", 0.1):
            self.serve()
            self.send("http://localhost:3000/")
            time.sleep(0.3)
        self.assertNotIn(("release", 3000), self.log)

    def test_same_port_twice_forwards_once(self):
        self.serve()
        self.send(SIGN_IN)
        self.send(SIGN_IN)
        self.assertEqual([kind for kind, _ in self.log], ["forward", "open", "open"])

    def test_bad_link_refused(self):
        self.serve()
        with socket.socket(socket.AF_UNIX) as peer:  # not through open_link, which checks too
            peer.connect(str(self.dir / "a.sock"))
            answer = peer.makefile("rw")
            self.assertEqual(answer.readline(), "ready\n")
            answer.write("file:///etc/passwd\n")
            answer.flush()
            self.assertTrue(answer.readline().startswith("error "))
        self.assertEqual(self.log, [])

    def test_browser_failure_is_reported(self):
        def broken(command):
            raise RuntimeError("no browser")
        server = go_host.LinkServer(self.dir / "a.sock", FakeConnection(self.log), opener=broken)
        self.addCleanup(server.close)
        status, err = self.send("https://a.example/")
        self.assertEqual(status, 1)
        self.assertIn("no browser", err)


class PortTaken(unittest.TestCase):
    def test_sees_listeners_on_both_loopback_addresses(self):
        for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            with self.subTest(address=address), socket.socket(family) as server:
                server.bind((address, 0))
                port = server.getsockname()[1]
                self.assertFalse(go_host.port_taken(port))
                server.listen()
                self.assertTrue(go_host.port_taken(port))


class OpenBrowser(unittest.TestCase):
    def test_browser_variable_is_not_passed_on(self):
        # /usr/bin/xdg-open runs $BROWSER without a desktop. On a host that is
        # our own opener, which would send the link straight back here.
        with mock.patch.dict("os.environ", BROWSER="/x/xdg-open"):
            go_host.open_browser(["sh", "-c", 'test -z "$BROWSER"'])

    def test_failure_raises_and_slow_start_does_not(self):
        with self.assertRaises(RuntimeError):
            go_host.open_browser(["false"])
        go_host.open_browser(["true"])
        with mock.patch.object(go_host, "BROWSER_WAIT", 0.1):
            go_host.open_browser(["sleep", "1"])


class Names(unittest.TestCase):
    def run_main(self, *argv):
        with mock.patch.object(go_host, "stay_connected", return_value=0) as stay, \
                contextlib.redirect_stderr(io.StringIO()):
            status = go_host.main(list(argv))
        return status, stay.call_args and stay.call_args.args

    def test_names(self):
        self.assertEqual(self.run_main("/x/go-dev"), (0, ("dev01", "dev")))
        self.assertEqual(self.run_main("/x/go-dev", "foo"), (0, ("dev01", "foo")))
        self.assertEqual(self.run_main("/x/go-ops"), (0, ("ops01", "ops")))

    def test_refuses_odd_session_names(self):
        for name in ("a;b", "-x", "", "a b"):
            self.assertEqual(self.run_main("/x/go-dev", name), (2, None))


class StayConnected(unittest.TestCase):
    def connections(self, *results):
        """Each result is a session exit status, or an exception from open()."""
        made = []

        class Fake:
            session_command = "go-session"

            def __init__(self, host):
                self.result = results[len(made)]
                made.append(self)
                self.closed = False

            def open(self):
                if isinstance(self.result, Exception):
                    raise self.result

            def run(self, command):
                self.command = command
                return self.result

            def close(self):
                self.closed = True

        return made, Fake

    def stay(self, *results):
        made, fake = self.connections(*results)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            status = go_host.stay_connected("dev01", "dev", connection=fake, wait=lambda s: None)
        self.assertTrue(all(c.closed for c in made))
        return status, len(made), err.getvalue()

    def test_leaving_ends_it(self):
        self.assertEqual(self.stay(0)[:2], (0, 1))

    def test_reconnects_after_a_drop(self):
        self.assertEqual(self.stay(255, 0)[:2], (0, 2))

    def test_keeps_trying_while_the_host_is_away(self):
        away = go_host.ConnectFailed("", 255)
        self.assertEqual(self.stay(255, away, away, 0)[:2], (0, 4))

    def test_first_failure_is_final(self):
        self.assertEqual(self.stay(go_host.ConnectFailed("", 255))[:2], (255, 1))

    def test_missing_dotfiles_are_named(self):
        status, _, err = self.stay(127)
        self.assertEqual(status, 127)
        self.assertIn("go-session", err)
        self.assertIn("dev01", err)
