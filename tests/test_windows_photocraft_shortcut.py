"""Disposable tests for the standalone Windows PhotoCraft shortcut helper."""

import json
import os
import runpy
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from shp_photocraft_tools.shared.photocraft import Client, ControlError

HELPER = Path(__file__).resolve().parent.parent / "scripts" / "photocraft_windows_shortcut.pyw"


@unittest.skipUnless(sys.platform == "win32", "Windows shortcut helper")
class ShortcutTests(unittest.TestCase):
    def test_invalid_or_broad_scope_is_refused(self):
        helper = runpy.run_path(str(HELPER))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("exchange", "editor"):
                (root / name).mkdir()
            for name in ("token", "editor.exe"):
                (root / name).touch()
            pc = {"port": 7878, "token_file": str(root / "token"), "exchange": str(root / "exchange"),
                  "read_root": str(root), "executable": str(root / "editor.exe"), "editor_config": str(root / "editor")}
            config = root / "launcher.json"
            config.write_text(json.dumps({"photocraft": pc}))
            with self.assertRaisesRegex(ValueError, "unsafe"):
                helper["load_settings"](config)

    @unittest.skipUnless(os.environ.get("PHOTOCRAFT_TEST_GUI"), "set PHOTOCRAFT_TEST_GUI for isolated GUI test")
    def test_windowless_helper_authenticates_and_reuses_disposable_editor(self):
        exe = Path(os.environ["PHOTOCRAFT_TEST_GUI"])
        with tempfile.TemporaryDirectory(prefix="shp-pc-shortcut-") as temp:
            root = Path(temp)
            private = root / "private"
            private.mkdir()
            script = ("$s=[Security.Principal.WindowsIdentity]::GetCurrent().User;"
                      "$a=New-Object Security.AccessControl.DirectorySecurity;"
                      "$a.SetOwner($s);$a.SetAccessRuleProtection($true,$false);"
                      "$r=New-Object Security.AccessControl.FileSystemAccessRule($s,'FullControl',"
                      "'ContainerInherit,ObjectInherit','None','Allow');$a.AddAccessRule($r);"
                      "Set-Acl -LiteralPath $env:SHP_TEST_PRIVATE -AclObject $a")
            clean_env = {key: value for key, value in os.environ.items() if key.lower() != "psmodulepath"}
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           env={**clean_env, "SHP_TEST_PRIVATE": str(private)}, check=True,
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            exchange, editor = private / "exchange", private / "editor"
            exchange.mkdir()
            editor.mkdir()
            token = private / "token"
            token.write_text(secrets.token_hex(32), encoding="ascii")
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            config = root / "launcher.json"
            config.write_text(json.dumps({"photocraft": {"port": port, "token_file": str(token),
                "exchange": str(exchange), "read_root": str(exchange),
                "executable": str(exe), "editor_config": str(editor)}}))
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("PHOTOCRAFT_", "SHP_PC_", "DNB_PC_"))}
            env["PHOTOCRAFT_CONFIG_DIR"] = str(editor)
            env["APPDATA"] = str(root)
            process = subprocess.Popen([str(exe), "--control", str(port), "--control-token-file", str(token),
                                        "--automation-read-root", str(exchange), "--automation-write-root", str(exchange)],
                                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            client = Client(port, token, timeout=3)
            try:
                deadline = time.monotonic() + 40
                while True:
                    if process.poll() is not None:
                        self.fail("disposable editor exited")
                    try:
                        client.call_once("ui.inspect")
                        break
                    except ControlError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.25)
                wrong = private / "wrong-token"
                wrong.write_text(secrets.token_hex(32), encoding="ascii")
                wrong_config = root / "wrong.json"
                data = json.loads(config.read_text())
                data["photocraft"]["token_file"] = str(wrong)
                wrong_config.write_text(json.dumps(data))
                helper = runpy.run_path(str(HELPER))
                with patch.dict(os.environ, env, clear=True):
                    with self.assertRaises(ControlError):
                        helper["run"](wrong_config)
                self.assertIsNone(process.poll())
                installed = root / "installed"
                target = installed / "shp_photocraft_tools" / "shared"
                (target / "photocraft").mkdir(parents=True)
                source = HELPER.parent.parent / "src" / "shp_photocraft_tools"
                for relative in ("__init__.py", "shared\\__init__.py", "shared\\filelock.py",
                                 "shared\\platform_paths.py", "shared\\photocraft\\__init__.py",
                                 "shared\\photocraft\\bridge.py"):
                    shutil.copy2(source / relative, installed / "shp_photocraft_tools" / relative)
                shutil.copy2(HELPER, installed / HELPER.name)
                result_file = root / "result.json"
                code = ("import ctypes,json,runpy,sys; sys.path.insert(0,sys.argv[1]); "
                        "h=runpy.run_path(sys.argv[1]+'\\\\photocraft_windows_shortcut.pyw'); r=h['run'](sys.argv[2]); "
                        "open(sys.argv[3],'w').write(json.dumps({'reused':r.get('reused'),"
                        "'console':bool(ctypes.windll.kernel32.GetConsoleWindow())}))")
                pythonw = Path(sys._base_executable).with_name("pythonw.exe")
                result = subprocess.run([str(pythonw), "-I", "-c", code, str(installed), str(config), str(result_file)],
                                        env=env, cwd=root, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(json.loads(result_file.read_text()), {"reused": True, "console": False})
                self.assertIsNone(process.poll())
            finally:
                client.close()
                process.terminate()
                process.wait(timeout=15)
