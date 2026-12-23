"""What counts as a link, and how this machine opens one."""
import sys
from urllib.parse import parse_qsl, urlsplit

LOOPBACK = {"localhost", "127.0.0.1", "::1"}
MAX_LENGTH = 8192


def check(url):
    """Return url if it is a plain web link; raise ValueError if not.

    Links come from any program on the remote host, so only http(s) is
    accepted: other schemes can start local applications or read files.
    """
    if len(url) > MAX_LENGTH:
        raise ValueError("link is too long")
    if any(c.isspace() or not c.isprintable() for c in url):
        raise ValueError("link contains spaces or control characters")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not an http or https link")
    parts.port  # raises ValueError if it is not a port number
    return url


def _loopback_port(url):
    try:
        parts = urlsplit(url)
        return parts.port if parts.hostname in LOOPBACK else None
    except ValueError:
        return None


def page_port(url):
    """The port of a page served by the remote host itself, or None."""
    return _loopback_port(url)


def callback_ports(url):
    """Local ports the page will need: its own, or a sign-in's return address."""
    values = [value for _, value in parse_qsl(urlsplit(url).query)]
    return sorted({port for port in map(_loopback_port, [url, *values]) if port})


def browser_command(url, platform=sys.platform):
    # Absolute paths: on a Linux machine, PATH may find our own xdg-open first.
    opener = "/usr/bin/open" if platform == "darwin" else "/usr/bin/xdg-open"
    return [opener, url]
