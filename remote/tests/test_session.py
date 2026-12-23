import contextlib
import fcntl
import os
import pty
import select
import shutil
import struct
import subprocess
import tempfile
import termios
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "session.sh"
# Records each call as: arguments|BROWSER|TERM
# Like zellij 0.45.1, "attach -b" fails if the session is running, and
# "list-sessions" fails if there are none.
ZELLIJ = '''#!/bin/sh
if [ "$1" = list-sessions ]; then
    [ -n "$SESSIONS" ] || exit 1
    printf '%s\\n' "$SESSIONS"
    exit
fi
echo "$*|$BROWSER|$TERM" >> "$HOME/calls"
case "$*" in "$FAIL_ON"*) echo broken layout >&2; exit 1;; esac
if [ "$1 $2" = "attach -b" ] && printf '%s\\n' "$SESSIONS" | grep -v EXITED | grep -q "^$3 "; then
    echo "Session already exists" >&2
    exit 1
fi
'''


class Session(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        stub = self.home / "bin/zellij"
        stub.parent.mkdir()
        stub.write_text(ZELLIJ)
        stub.chmod(0o755)

    def go(self, *args, term="xterm-256color", fail_on="nothing", sessions=""):
        env = {"HOME": str(self.home), "PATH": f"{self.home}/bin:{os.environ['PATH']}",
               "TERM": term, "FAIL_ON": fail_on, "SESSIONS": sessions}
        return subprocess.run([SCRIPT, *args], env=env, capture_output=True, text=True)

    def calls(self):
        log = self.home / "calls"
        return [line.split("|") for line in log.read_text().splitlines()] if log.exists() else []

    def test_dir_is_private(self):
        path = self.home / ".local/state/go-host/links"
        self.assertEqual(self.go("dir").stdout, f"{path}\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_dir_tightens_an_existing_directory(self):
        path = self.home / ".local/state/go-host/links"
        path.mkdir(parents=True, mode=0o755)
        self.go("dir")
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_attach_uses_the_layout_of_that_name(self):
        layout = self.home / ".config/zellij/layouts/dev.kdl"
        layout.parent.mkdir(parents=True)
        layout.touch()
        self.assertEqual(self.go("attach", "dev").returncode, 0)
        self.assertEqual([c[0] for c in self.calls()],
                         [f"attach -b dev options --default-layout {layout}", "attach dev"])

    def test_attach_without_a_layout(self):
        self.go("attach", "foo")
        self.assertEqual([c[0] for c in self.calls()], ["attach -b foo", "attach foo"])

    def test_running_session_is_joined(self):
        result = self.go("attach", "dev", sessions="other [Created 1h ago] \ndev [Created 7h ago] ")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual([c[0] for c in self.calls()], ["attach dev"])

    def test_saved_session_is_brought_back(self):
        self.go("attach", "dev", sessions="dev [Created 7h ago] (EXITED - attach to resurrect)")
        self.assertEqual([c[0] for c in self.calls()], ["attach -b dev", "attach dev"])

    def test_similar_name_is_not_the_same_session(self):
        self.go("attach", "dev", sessions="dev2 [Created 7h ago] \nmy-dev [Created 7h ago] ")
        self.assertEqual([c[0] for c in self.calls()], ["attach -b dev", "attach dev"])

    def test_links_in_the_session_use_our_opener(self):
        self.go("attach", "dev")
        self.assertEqual({c[1] for c in self.calls()}, {f"{self.home}/.local/bin/xdg-open"})

    def test_unknown_terminal_type_is_replaced(self):
        self.go("attach", "dev", term="no-such-terminal")
        self.assertEqual({c[2] for c in self.calls()}, {"xterm-256color"})

    def test_known_terminal_type_is_kept(self):
        self.go("attach", "dev", term="vt100")
        self.assertEqual({c[2] for c in self.calls()}, {"vt100"})

    def test_failed_creation_is_shown_and_stops(self):
        result = self.go("attach", "dev", fail_on="attach -b")
        self.assertEqual(result.returncode, 1)
        self.assertIn("broken layout", result.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_bad_arguments(self):
        for args in ([], ["attach"], ["attach", "a;b"], ["attach", "-x"], ["other"]):
            with self.subTest(args=args):
                self.assertEqual(self.go(*args).returncode, 2)
        self.assertEqual(self.calls(), [])


@unittest.skipUnless(shutil.which("zellij"), "needs zellij")
class RealZellij(unittest.TestCase):
    """Separate HOME and socket directory: cannot see or touch real sessions."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/tmp", prefix="gz-")
        self.addCleanup(temp.cleanup)
        self.env = {"HOME": temp.name, "ZELLIJ_SOCKET_DIR": f"{temp.name}/s", "SHELL": "/bin/sh",
                    "PATH": os.environ["PATH"], "TERM": "xterm-256color", "XDG_RUNTIME_DIR": temp.name}
        self.addCleanup(self.zellij, "delete-session", "--force", "t")

    def zellij(self, *args):
        return subprocess.run(["zellij", *args], env=self.env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=10)

    def attached(self, seconds=2.5):
        """Run go-session in a terminal; is it still attached after a while?"""
        terminal, inside = pty.openpty()
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
        client = subprocess.Popen([SCRIPT, "attach", "t"], env=self.env, stdin=inside,
                                  stdout=inside, stderr=inside, start_new_session=True)
        os.close(inside)
        end, shown = time.time() + seconds, b""
        while time.time() < end:
            if select.select([terminal], [], [], 0.1)[0]:
                with contextlib.suppress(OSError):
                    shown += os.read(terminal, 65536)
        running = client.poll() is None
        client.kill()
        client.wait()
        os.close(terminal)
        return running, shown[-300:]

    def test_create_leave_and_rejoin(self):
        self.assertEqual(self.attached()[0], True)
        self.assertIn("t [Created", self.zellij("list-sessions", "-n").stdout)
        self.assertEqual(self.attached()[0], True)
