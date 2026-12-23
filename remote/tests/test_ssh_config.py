import subprocess
import tempfile
import unittest
from pathlib import Path

CONFIG = Path(__file__).parents[2] / "ssh/config"


class LocalHosts(unittest.TestCase):
    def test_config_local_defines_hosts_and_wins(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp) / "config.local"
            local.write_text("Host dev01\n    HostName dev01.example\n    ServerAliveInterval 7\n")
            config = Path(temp) / "config"
            config.write_text(CONFIG.read_text().replace("~/.ssh/config.local", str(local)))
            shown = subprocess.run(["ssh", "-G", "-F", config, "dev01"], capture_output=True,
                                   text=True, check=True).stdout.splitlines()
        self.assertIn("hostname dev01.example", shown)
        self.assertIn("serveraliveinterval 7", shown)
        self.assertIn("identitiesonly yes", shown)
