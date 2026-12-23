import unittest

from links import browser_command, callback_ports, check


class Check(unittest.TestCase):
    def test_accepts_web_links_unchanged(self):
        for url in ("https://a.example/x?y=1&z=2", "http://localhost:8085/"):
            self.assertEqual(check(url), url)

    def test_refuses_everything_else(self):
        for url in (
            "file:///etc/passwd",
            "javascript:alert(1)",
            "-a",
            "https://",
            "https://a.example/\nx",
            "https://a.example/ x",
            "https://a.example:notaport/",
            "https://a.example/" + "x" * 8192,
        ):
            with self.subTest(url=url[:40]), self.assertRaises(ValueError):
                check(url)


class CallbackPorts(unittest.TestCase):
    def test_finds_loopback_ports(self):
        cases = {
            "http://localhost:8085/": [8085],
            "http://127.0.0.1:9000/x": [9000],
            "http://[::1]:7000/": [7000],
            "https://id.example/auth?redirect_uri=http%3A%2F%2Flocalhost%3A8250%2Foidc": [8250],
            "https://id.example/auth?redirect_uri=http%3A%2F%2F127.0.0.1%3A1%2F&next=http://localhost:2": [1, 2],
            "https://id.example/?redirect_uri=https%3A%2F%2Fapp.example%3A8443": [],
            "http://localhost/": [],
            "https://localhost.evil.example:81/": [],
            "https://id.example/?redirect_uri=http%3A%2F%2Flocalhost%3Abad": [],
        }
        for url, ports in cases.items():
            with self.subTest(url=url):
                self.assertEqual(callback_ports(url), ports)


class BrowserCommand(unittest.TestCase):
    def test_absolute_paths_so_our_own_xdg_open_is_never_found(self):
        url = "https://a.example"
        self.assertEqual(browser_command(url, "darwin"), ["/usr/bin/open", url])
        self.assertEqual(browser_command(url, "linux"), ["/usr/bin/xdg-open", url])
