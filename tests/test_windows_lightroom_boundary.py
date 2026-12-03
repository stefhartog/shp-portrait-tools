"""Verify PhotoCraft's controlled-instance Lightroom handoff boundary on Windows."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import ImageCms

from shp_photocraft_tools.modules.dnb.photocraft_bridge import tagged_rgb16
from shp_photocraft_tools.shared.photocraft import Client, ControlError


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("PHOTOCRAFT_TEST_GUI"),
                     "set PHOTOCRAFT_TEST_GUI to the installed Windows PhotoCraft")
class LightroomBoundaryTests(unittest.TestCase):
    def test_external_tiff_denied_and_cli_does_not_forward_to_controlled_instance(self):
        executable = Path(os.environ["PHOTOCRAFT_TEST_GUI"])
        with tempfile.TemporaryDirectory(prefix="shp lr boundary ") as tmp:
            root = Path(tmp)
            exchange, settings, photos = (root / name for name in ("exchange", "settings", "photos"))
            for path in (exchange, settings, photos):
                path.mkdir()
            token = root / "token"
            token.write_text(secrets.token_hex(32), encoding="ascii")
            icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
            tiff = photos / "portrait \u00e9 test.tif"
            tiff.write_bytes(tagged_rgb16(np.full((32, 48, 3), 12000, np.uint16),
                                           icc, {"format": "tiff"}))
            second = photos / "second \u00e9 test.tif"
            second.write_bytes(tiff.read_bytes())
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("PHOTOCRAFT_CONTROL", "PHOTOCRAFT_AUTOMATION"))}
            env["PHOTOCRAFT_CONFIG_DIR"] = str(settings)
            process = subprocess.Popen([str(executable), "--control", str(port),
                "--control-token-file", str(token), "--automation-read-root", str(exchange),
                "--automation-write-root", str(exchange), "--", str(tiff)],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            client = Client(port, token, timeout=3)
            launched = None
            try:
                deadline = time.monotonic() + 40
                while True:
                    if process.poll() is not None:
                        self.fail("controlled disposable editor exited")
                    try:
                        state = client.call_once("ui.inspect")["session"]
                        if state.get("documents"):
                            break
                    except ControlError:
                        pass
                    if time.monotonic() >= deadline:
                        self.fail("disposable editor did not open its startup TIFF")
                    time.sleep(0.25)
                self.assertEqual(len(state["documents"]), 1)
                self.assertEqual(state["documents"][0]["name"], tiff.name)
                with self.assertRaisesRegex(ControlError, "ambient filesystem"):
                    client.call_once("ui.menu.invoke", id="file.save")
                with self.assertRaisesRegex(ControlError, "automation|read root"):
                    client.call_once("app.open", path=str(second))
                launched = subprocess.Popen([str(executable), "--", str(second)], env=env,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(4)
                self.assertIsNone(launched.poll(), "second launch unexpectedly forwarded and exited")
                after = client.call_once("ui.inspect")["session"]
                self.assertEqual([d["name"] for d in after["documents"]], [tiff.name])
            finally:
                client.close()
                for child in (launched, process):
                    if child is not None and child.poll() is None:
                        child.terminate()
                        child.wait(timeout=15)
