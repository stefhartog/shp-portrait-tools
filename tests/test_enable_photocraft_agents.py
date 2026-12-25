import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from shp_portrait_tools import enable_photocraft_agents as E

# As a fresh PhotoCraft 0.24.6 saves it.
FRESH = ('[general]\nlanguage = "nl"  # keep\n\n[integrations]\nallowAgentControl = true\nconnectAgents = false\n'
         'controlPort = 0\nreadRoot = ""\n\n[interface]\nconnectAgents = false\n')


class EnableAgentsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Path(folder.name)
        self.config = self.settings / "config.toml"
        process = patch.object(E, "_photocraft_process", return_value=False)
        process.start()
        self.addCleanup(process.stop)

    def backups(self):
        return list(self.settings.glob("config.toml.shp-backup-*"))

    def test_only_the_one_setting_changes_and_a_backup_is_kept(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                original = FRESH.replace("\n", newline).encode()
                self.config.write_bytes(original)
                self.assertIn("Set connectAgents", E.enable(self.settings))
                self.assertEqual(self.config.read_bytes(),
                                 original.replace(b"connectAgents = false", b"connectAgents = true", 1))
                self.assertEqual(self.backups()[0].read_bytes(), original)
                changed = self.config.read_bytes()
                self.backups()[0].unlink()
                self.assertIn("nothing changed", E.enable(self.settings))
                self.assertEqual(self.config.read_bytes(), changed)
                self.assertEqual(self.backups(), [])

    def test_missing_key_or_table_is_added(self):
        for text in ("", "a = 1", "[integrations]", "[integrations]\ncontrolPort = 0\n[x]\nconnectAgents = false\n"):
            with self.subTest(text=text):
                before = tomllib.loads(text)
                after = tomllib.loads(E.with_agents(text))
                self.assertIs(after["integrations"].pop("connectAgents"), True)
                self.assertEqual(after.get("integrations"), before.get("integrations", {}))
                self.assertEqual({**after, "integrations": 0}, {**before, "integrations": 0})

    def test_unusual_layout_disabled_control_and_missing_file_are_left_alone(self):
        for text in ("integrations = {connectAgents = false}\n", "[integrations]\nallowAgentControl = false\n", "[broken\n"):
            with self.subTest(text=text):
                self.config.write_text(text)
                with self.assertRaises(E.NotChanged):
                    E.enable(self.settings)
                self.assertEqual(self.config.read_text(), text)
                self.assertEqual(self.backups(), [])
        self.config.unlink()
        with self.assertRaisesRegex(E.NotChanged, "Start PhotoCraft once"):
            E.enable(self.settings)
        self.assertFalse(self.config.exists())

    def test_running_photocraft_is_refused(self):
        self.config.write_text(FRESH)
        (self.settings / "instance.lock").write_bytes(b"")
        # Another process holds the lock over the whole file, as PhotoCraft (Rust's File::try_lock) does.
        holder = subprocess.Popen([sys.executable, "-c", (
            "import sys\nf = open(sys.argv[1], 'r+b')\n"
            "if sys.platform == 'win32':\n"
            " import ctypes, msvcrt\n from ctypes import wintypes\n"
            " o = (ctypes.c_byte * 32)()\n"
            " k = ctypes.WinDLL('kernel32')\n"
            " assert k.LockFileEx(wintypes.HANDLE(msvcrt.get_osfhandle(f.fileno())), 3, 0, 0xffffffff, 0xffffffff, o)\n"
            "else:\n import fcntl\n fcntl.flock(f, fcntl.LOCK_EX)\n"
            "print('held', flush=True)\nsys.stdin.read()\n"), str(self.settings / "instance.lock")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            with self.assertRaisesRegex(E.NotChanged, "running"):
                E.enable(self.settings)
            self.assertEqual(self.config.read_text(), FRESH)
        finally:
            holder.communicate("")
        self.assertIn("Set connectAgents", E.enable(self.settings))


if __name__ == "__main__":
    unittest.main()
