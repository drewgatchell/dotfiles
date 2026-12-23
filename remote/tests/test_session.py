import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "session.sh"
# Records each call as: arguments|BROWSER|TERM
ZELLIJ = '#!/bin/sh\necho "$*|$BROWSER|$TERM" >> "$HOME/calls"\ncase "$*" in "$FAIL_ON"*) echo broken layout >&2; exit 1;; esac\n'


class Session(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        stub = self.home / "bin/zellij"
        stub.parent.mkdir()
        stub.write_text(ZELLIJ)
        stub.chmod(0o755)

    def go(self, *args, term="xterm-256color", fail_on="nothing"):
        env = {"HOME": str(self.home), "PATH": f"{self.home}/bin:{os.environ['PATH']}",
               "TERM": term, "FAIL_ON": fail_on}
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
