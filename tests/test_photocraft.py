"""Shared transport and module-specific send contracts. All PhotoCraft services are fakes."""

import json
import io
import hashlib
import hmac
import os
import socketserver
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image, ImageCms

from shp_portrait_tools.modules.skin.photocraft_bridge import Bridge as DnbBridge, tagged_rgb16
from shp_portrait_tools.shared.photocraft import Client, ControlError, detect_config
from shp_portrait_tools.shared.photocraft import bridge as B


class FakePhotoCraft:
    def __init__(self, bridge, headless=False, fail_copy=False, retry_mask=False):
        self.bridge = bridge
        self.headless = headless
        self.fail_copy = fail_copy
        self.retry_mask = retry_mask
        self.calls = []
        self.active = 1
        self.documents = [{"index": 1, "name": "portrait:one.png", "width": 64, "height": 48}]
        self.files = []
        self.history = ["Original"]
        self.icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        self.file_profiles = []

    def session(self):
        return {"active": self.active, "documents": self.documents.copy()}

    def call(self, method, **params):
        self.calls.append((method, params))
        if method == "ui.inspect":
            if self.headless:
                raise ControlError("unknown method: ui.inspect")
            return {"session": self.session()}
        if method == "session.list":
            return self.session()
        if method in ("app.save", "doc.save"):
            Image.new("RGB", (64, 48), "red").save(self.bridge.exchange / params["path"], icc_profile=self.icc)
        if method in ("app.open", "doc.open"):
            filename = self.bridge.read_root / params["path"]
            self.files.append(cv2.imread(str(filename), cv2.IMREAD_UNCHANGED))
            with Image.open(filename) as image:
                self.file_profiles.append(image.info.get("icc_profile"))
            self.active = max(d["index"] for d in self.documents) + 1
            self.documents.append({"index": self.active, "name": filename.name})
        return {}

    def run(self, command, **params):
        self.calls.append((command, params))
        if command == "document.activate":
            self.active = params["document"]
        if command == "image.duplicate":
            self.active = max(d["index"] for d in self.documents) + 1
            self.documents.append({"index": self.active, "name": params["name"]})
        if command == "file.close":
            self.documents = [d for d in self.documents if d["index"] != params["document"]]
        if command == "layer.list":
            return {"layers": [{"id": self.active * 10}]}
        if command == "document.inspect":
            return {"history": self.history.copy()}
        if command == "select.loadSelection" and self.retry_mask:
            self.retry_mask = False
            raise ControlError("selection was cleared")
        if command == "layer.copyToDocument":
            if self.fail_copy:
                raise ControlError("copy failed")
            self.history += ["Resize", "Layer"]
            return {"layers": [99]}
        if command == "history.newSnapshot":
            return {"snapshot": 7}
        return {}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def bridge(self, cls, **fake_options):
        b = cls(port=1, token_file=self.root / "no-token", exchange=self.root / "exchange", read_root=self.root)
        b.config_dir = self.root / "config"
        b.client = FakePhotoCraft(b, **fake_options)
        return b

    def test_open_uses_absolute_path_in_gui_and_relative_when_headless(self):
        for headless in (False, True):
            with self.subTest(headless=headless):
                b = self.bridge(DnbBridge, headless=headless)
                b.headless = headless
                b.client.calls.clear()
                rel = "scratch.png"
                Image.new("RGB", (4, 4)).save(b.exchange / rel)
                b._open(rel)
                method, params = next(c for c in b.client.calls if c[0] in ("app.open", "doc.open"))
                if headless:
                    self.assertEqual((method, params["path"]), ("doc.open", "exchange/scratch.png"))
                else:
                    self.assertEqual((method, params["path"]), ("app.open", str(b.exchange / rel)))

    def test_open_refuses_exchange_outside_read_root(self):
        b = self.bridge(DnbBridge)
        b.read_root = self.root / "elsewhere"
        with self.assertRaises(ControlError):
            b._open("scratch.png")
        self.assertFalse(any(c[0] == "app.open" for c in b.client.calls))

    def test_status_preserves_authentication_failure_code(self):
        from shp_portrait_tools.modules.skin import ui_server as skin
        from shp_portrait_tools.shared.photocraft.bridge import AuthenticationError

        for module in (skin,):
            with self.subTest(module=module.__name__), patch.object(module, "bridge") as bridge:
                bridge.return_value.status.side_effect = AuthenticationError("test authentication refused")
                result = module.api_pc_status({})
                self.assertFalse(result["connected"])
                self.assertEqual(result["code"], "authentication")
                self.assertEqual(result["message"], "test authentication refused")

    def test_config_compatible_aliases_and_precedence(self):
        shared = {"SHP_PC_PORT": "1234", "SHP_PC_TOKEN_FILE": str(self.root / "token"),
                  "SHP_PC_EXCHANGE": str(self.root / "exchange"), "SHP_PC_READ_ROOT": str(self.root)}
        with patch.dict(os.environ, shared):
            for prefix, module in (("SHPC", "crop"), ("DNB", "dnb")):
                cfg = detect_config(prefix, module)
                self.assertEqual(cfg["port"], 1234)
                self.assertEqual(cfg["token_file"], self.root / "token")
                self.assertEqual(cfg["exchange"], self.root / "exchange")
                self.assertEqual(cfg["read_root"], self.root)
                self.assertEqual(cfg["config_dir"].parts[-2:], ("shp-photocraft-tools", module))
                with patch.dict(os.environ, {f"{prefix}_PC_PORT": "5678", f"{prefix}_PC_EXCHANGE": str(self.root / module)}):
                    self.assertEqual(detect_config(prefix, module)["port"], 5678)
                    self.assertEqual(detect_config(prefix, module)["exchange"], self.root / module)

    @unittest.skipUnless(sys.platform == "win32", "Windows configuration")
    def test_windows_default_scope_and_launch_require_existing_token(self):
        with patch.dict(os.environ, {"APPDATA": str(self.root)}, clear=False):
            with patch.dict(os.environ, {key: "" for key in ("SHP_PC_TOKEN_FILE", "SHP_PC_EXCHANGE",
                                                              "SHP_PC_READ_ROOT", "DNB_PC_TOKEN_FILE",
                                                              "DNB_PC_EXCHANGE", "DNB_PC_READ_ROOT")}):
                # Omitted overrides, not empty override values.
                for key in ("SHP_PC_TOKEN_FILE", "SHP_PC_EXCHANGE", "SHP_PC_READ_ROOT",
                            "DNB_PC_TOKEN_FILE", "DNB_PC_EXCHANGE", "DNB_PC_READ_ROOT"):
                    del os.environ[key]
                cfg = detect_config("DNB", "dnb")
                self.assertEqual(cfg["config_dir"], self.root / "shp-photocraft-tools" / "dnb")
                self.assertEqual(cfg["read_root"], cfg["exchange"])
        bridge = self.bridge(DnbBridge)
        executable = self.root / "photocraft.exe"
        executable.touch()
        editor_config = self.root / "editor-settings"
        editor_config.mkdir()
        with patch.dict(os.environ, {"PHOTOCRAFT_BIN": str(executable), "PHOTOCRAFT_CONFIG_DIR": str(editor_config)}), \
             patch("shp_portrait_tools.shared.photocraft.bridge.subprocess.Popen") as popen, \
             patch("shp_portrait_tools.shared.photocraft.bridge.socket.create_connection",
                   side_effect=ConnectionRefusedError()), \
             patch.object(bridge, "_verify_windows_editor"):
            with self.assertRaisesRegex(ControlError, "private PhotoCraft control token"):
                bridge.launch()
            popen.assert_not_called()
            bridge.token_file.write_text("a" * 64)
            with patch.dict(os.environ, {"PHOTOCRAFT_CONFIG_DIR": ""}):
                with self.assertRaisesRegex(ControlError, "separate existing PhotoCraft"):
                    bridge.launch()
            popen.assert_not_called()
            popen.return_value.poll.return_value = None
            bridge.launch()
            args = popen.call_args.args[0]
            self.assertEqual(args[0], str(executable))
            self.assertEqual(args[args.index("--automation-read-root") + 1], str(bridge.read_root))
            self.assertEqual(args[args.index("--automation-write-root") + 1], str(bridge.exchange))

    @unittest.skipUnless(sys.platform == "win32", "Windows connection reuse")
    def test_windows_reuses_only_authenticated_desktop(self):
        bridge = self.bridge(DnbBridge)
        bridge.token_file.write_text("a" * 64)
        with patch("shp_portrait_tools.shared.photocraft.bridge.socket.create_connection"), \
             patch("shp_portrait_tools.shared.photocraft.bridge.subprocess.Popen") as popen, \
             patch.object(bridge, "_verify_windows_editor") as verify:
            self.assertTrue(bridge.launch()["reused"])
            verify.side_effect = ControlError("untrusted listener")
            with self.assertRaisesRegex(ControlError, "untrusted listener"):
                bridge.launch()
            popen.assert_not_called()

    @unittest.skipIf(sys.platform == "win32", "Flatpak launch is Linux-only")
    def test_guarded_launch_uses_existing_launcher_without_automation_flags(self):
        launcher = self.root / "guarded-launcher"
        launcher.write_text("#!/bin/sh\n")
        launcher.chmod(0o700)
        bridge = self.bridge(DnbBridge)
        with patch.dict(os.environ, {"SHP_PC_VERIFY_FLATPAK": "1",
                                     "SHP_PC_FLATPAK_LAUNCHER": str(launcher)}), \
             patch("shp_portrait_tools.shared.photocraft.bridge.subprocess.Popen") as popen:
            bridge.launch()
            self.assertEqual(popen.call_args.args[0], [str(launcher)])
        with patch.dict(os.environ, {"SHP_PC_VERIFY_FLATPAK": "1",
                                     "SHP_PC_FLATPAK_LAUNCHER": "/missing"}), \
             patch("shp_portrait_tools.shared.photocraft.bridge.subprocess.Popen") as popen:
            with self.assertRaisesRegex(ControlError, "guarded PhotoCraft"):
                bridge.launch()
            popen.assert_not_called()

    def test_fetch_both_bridges_desktop_and_headless(self):
        for cls in (DnbBridge,):
            for headless in (False, True):
                with self.subTest(module=cls.module, headless=headless):
                    b = self.bridge(cls, headless=headless)
                    path, doc = b.fetch(self.root / "inbox")
                    self.assertEqual(path.name, "portrait_one.png")
                    with Image.open(path) as image:
                        self.assertEqual(image.size, (64, 48))
                    self.assertEqual(doc["index"], 1)
                    self.assertEqual(b.client.active, 1)
                    self.assertEqual(len(b.client.documents), 1)
                    self.assertEqual(list(b.exchange.iterdir()), [])
                    commands = [c for c, p in b.client.calls]
                    self.assertIn("doc.save" if headless else "app.save", commands)
                    self.assertEqual(b.headless, headless)

    def test_dnb_send_exact_pixels_blend_and_mask_retry(self):
        b = self.bridge(DnbBridge, retry_mask=True)
        mask = np.arange(64 * 48, dtype=np.uint8).reshape(48, 64)
        layer = np.full((48, 64, 3), 32768, np.uint16)
        result = b.send(layer, mask, b.client.documents[0])
        self.assertEqual(result["layer"], 99)
        rgba, imported_mask = b.client.files
        self.assertEqual(rgba.dtype, np.uint16)
        np.testing.assert_array_equal(rgba[..., :3], layer)
        np.testing.assert_array_equal(rgba[..., 3], 65535)
        np.testing.assert_array_equal(imported_mask, mask)
        props = [p for c, p in b.client.calls if c == "layer.setProps"]
        self.assertEqual(props[0]["blend"], "Soft Light")
        self.assertEqual(b.client.file_profiles, [b.client.icc, None])
        self.assertEqual(sum(c == "select.loadSelection" for c, p in b.client.calls), 2)
        self.assertEqual(sum(c == "layer.copyToDocument" for c, p in b.client.calls), 1)
        self.assertFalse(any(c in ("image.crop", "history.newSnapshot") for c, p in b.client.calls))
        self.assertEqual(b.client.active, 1)
        self.assertEqual(len(b.client.documents), 1)
        self.assertEqual(list(b.exchange.iterdir()), [])

    def test_tagged_rgb16_is_byte_identical_to_original_encoder(self):
        rng = np.random.default_rng(42)
        layer = rng.integers(0, 65536, (48, 64, 3), dtype=np.uint16)
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        rgba = np.dstack([layer, np.full(layer.shape[:2], 65535, np.uint16)])
        ok, encoded = cv2.imencode(".png", rgba, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        self.assertTrue(ok)
        png = encoded.tobytes()
        chunk = b"iCCP" + b"Destination\0\0" + zlib.compress(icc)
        original = (png[:33] + struct.pack(">I", len(chunk) - 4) + chunk
                    + struct.pack(">I", zlib.crc32(chunk)) + png[33:])
        actual = tagged_rgb16(layer, icc)
        self.assertEqual(actual, original)
        np.testing.assert_array_equal(cv2.imdecode(np.frombuffer(actual, np.uint8), -1), rgba)
        with Image.open(io.BytesIO(actual)) as image:
            self.assertEqual(image.info["icc_profile"], icc)

    def test_dnb_refuses_missing_profile_before_copy_and_cleans_scratch(self):
        b = self.bridge(DnbBridge)
        b.client.icc = None
        with self.assertRaisesRegex(ControlError, "destination ICC profile"):
            b.send(np.full((48, 64, 3), 32768, np.uint16),
                   np.full((48, 64), 255, np.uint8), b.client.documents[0])
        self.assertFalse(any(c == "layer.copyToDocument" for c, p in b.client.calls))
        self.assertEqual(b.client.active, 1)
        self.assertEqual(len(b.client.documents), 1)
        self.assertEqual(list(b.exchange.iterdir()), [])

    def test_failed_send_cleans_scratch_and_reports_error(self):
        for cls in (DnbBridge,):
            with self.subTest(module=cls.module):
                b = self.bridge(cls, fail_copy=True)
                with self.assertRaisesRegex(ControlError, "copy failed"):
                    b.send(np.zeros((48, 64, 3), np.uint16), np.ones((48, 64), np.uint8), b.client.documents[0])
                self.assertEqual(b.client.active, 1)
                self.assertEqual(len(b.client.documents), 1)
                self.assertEqual(list(b.exchange.iterdir()), [])

    def test_mismatch_refused_before_any_document_mutation(self):
        b = self.bridge(DnbBridge)
        with self.assertRaisesRegex(ControlError, "layer and mask sizes differ"):
            b.send(np.zeros((49, 64, 3), np.uint16), np.zeros((48, 64), np.uint8), b.client.documents[0])
        with self.assertRaisesRegex(ControlError, "fetch the picture again"):
            b.send(np.zeros((49, 64, 3), np.uint16), np.zeros((49, 64), np.uint8), b.client.documents[0])
        self.assertFalse(any(c == "app.open" for c, p in b.client.calls))
        self.assertEqual(list(b.exchange.iterdir()), [])


class AgentConnectionTests(unittest.TestCase):
    """PhotoCraft 0.24.1+: the ordinary window publishes agent-connection.json; Tools prefers it."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.settings = self.root / "settings"
        self.settings.mkdir()
        self.documents = self.root / "Documents"
        self.token = self.settings / "agent-control.token"
        self.token.write_text("b" * 64)
        self.env = {"APPDATA": str(self.root / "appdata"), "XDG_CONFIG_HOME": str(self.root / "xdg"),
                    "PHOTOCRAFT_CONFIG_DIR": str(self.settings)}

    def publish(self, pid=4242, **extra):
        data = {"version": 1, "pid": pid, "port": 7979, "tokenFile": str(self.token), "app": "0.24.6"} | extra
        (self.settings / "agent-connection.json").write_text(json.dumps(data))

    def prefs(self, text):
        (self.settings / "config.toml").write_text("[integrations]\n" + text)

    def test_connection_needs_a_live_process_and_a_well_formed_file(self):
        self.assertIsNone(B.agent_connection(self.env, alive=lambda pid: True))
        self.publish()
        found = B.agent_connection(self.env, alive=lambda pid: pid == 4242)
        self.assertEqual((found["port"], found["token_file"], found["settings_dir"]), (7979, self.token, self.settings))
        self.assertIsNone(B.agent_connection(self.env, alive=lambda pid: False))
        for bad in ({"version": 2}, {"port": "7979"}, {"tokenFile": "relative.token"}, {"pid": 0}):
            with self.subTest(bad=bad):
                self.publish(**bad)
                self.assertIsNone(B.agent_connection(self.env, alive=lambda pid: True))
        (self.settings / "agent-connection.json").write_text("{not json")
        self.assertIsNone(B.agent_connection(self.env, alive=lambda pid: True))

    def test_agent_folders_default_set_and_closed(self):
        default = self.documents / "ArtCraft" / "Agents" / "PhotoCraft"
        self.assertEqual(B.agent_folders(self.settings, self.documents), (default, default))
        self.prefs('readRoot = ""\nwriteRoot = ""\n')
        self.assertEqual(B.agent_folders(self.settings, self.documents), (default, default))
        shared = (self.root / "Agent Files").as_posix()
        self.prefs(f'readRoot = "{shared}"\nwriteRoot = "relative"\n')
        self.assertEqual(B.agent_folders(self.settings, self.documents), (Path(shared), None))
        (self.settings / "config.toml").unlink()
        (self.settings / "preferences.json").write_text(json.dumps({"integrations": {"writeRoot": shared}}))
        self.assertEqual(B.agent_folders(self.settings, self.documents), (default, Path(shared)))

    def test_agents_enabled_from_saved_preferences(self):
        self.prefs("connectAgents = true\ncontrolPort = 7878\n")
        self.assertTrue(B.agents_enabled(self.settings))
        self.prefs("allowAgentControl = false\nconnectAgents = true\n")
        self.assertFalse(B.agents_enabled(self.settings))
        self.prefs("connectAgents = false\ncontrolPort = 7878\n")
        self.assertFalse(B.agents_enabled(self.settings))

    def test_agents_off_is_explained_with_the_fix(self):
        with patch.object(B, "photocraft_settings_dirs", return_value=[self.settings]):
            self.prefs("connectAgents = false\ncontrolPort = 7878\n")
            self.assertIn("enable_photocraft_agents", B.agents_off_hint())
            with self.assertRaisesRegex(ControlError, "enable_photocraft_agents.*no control token"):
                Client(1, self.root / "missing.token").call("anything")
            self.prefs("allowAgentControl = false\n")
            self.assertIn("allowAgentControl", B.agents_off_hint())
            self.prefs("connectAgents = true\n")
            self.assertEqual(B.agents_off_hint(), "")
            (self.settings / "config.toml").unlink()
            self.assertEqual(B.agents_off_hint(), "")

    def test_bridge_prefers_the_open_window_and_falls_back_at_the_next_status(self):
        default = self.documents / "ArtCraft" / "Agents" / "PhotoCraft"
        configured = {"SHP_PC_PORT": "1", "SHP_PC_TOKEN_FILE": str(self.root / "own.token"),
                      "SHP_PC_EXCHANGE": str(self.root / "exchange"), "SHP_PC_READ_ROOT": str(self.root / "exchange")}
        real = B.agent_connection
        live = {"on": True}

        def connection(environ=None, alive=None):
            return real(self.env, alive=lambda pid: live["on"])

        with patch.dict(os.environ, self.env | configured), \
             patch.object(B, "_documents_dir", return_value=self.documents), \
             patch.object(B, "agent_connection", side_effect=connection):
            self.publish()
            b = DnbBridge()
            self.assertEqual((b.route, b.port), ("configured", 1))
            b.refresh()
            self.assertEqual((b.route, b.port, b.token_file), ("agents", 7979, self.token))
            self.assertTrue(b.client.challenge)
            self.assertEqual(b.exchange, default / "SHP Skin Tools")
            self.assertTrue(b.exchange.is_dir())
            calls = []
            b.client.call = lambda method, **params: calls.append((method, params))
            b._save("file 1.png", 3)
            self.assertEqual(calls, [("app.save", {"path": "SHP Skin Tools/file 1.png"})])
            # PhotoCraft closes: the next status check goes back to the configured instance.
            live["on"] = False
            b.client.call = lambda method, **params: (_ for _ in ()).throw(ControlError("down"))
            with self.assertRaises(ControlError):
                b.status()
            self.assertEqual((b.route, b.port), ("configured", 1))

    def test_differing_read_and_write_folders_are_refused(self):
        self.prefs(f'readRoot = "{(self.root / "in").as_posix()}"\nwriteRoot = "{(self.root / "out").as_posix()}"\n')
        self.publish()
        with patch.dict(os.environ, self.env), \
             patch.object(B, "agent_connection", return_value={"port": 7979, "token_file": self.token,
                                                                "settings_dir": self.settings, "app": ""}):
            b = DnbBridge()
            with self.assertRaisesRegex(ControlError, "read and write folders differ"):
                b.refresh()

    def test_explicit_settings_pin_the_configured_route(self):
        self.publish()
        with patch.object(B, "agent_connection", return_value={"port": 7979, "token_file": self.token,
                                                                "settings_dir": self.settings, "app": ""}):
            b = DnbBridge(port=1, token_file=self.root / "t", exchange=self.root / "x", read_root=self.root)
            b.refresh()
            self.assertEqual((b.route, b.port), ("configured", 1))

    def test_launch_starts_the_ordinary_app_without_control_flags(self):
        self.prefs("connectAgents = true\ncontrolPort = 7979\n")
        executable = self.root / "photocraft.exe"
        executable.touch()
        published = {"after": 2}

        def connection(environ=None, alive=None):
            published["after"] -= 1
            if published["after"] > 0:
                return None
            return {"port": 7979, "token_file": self.token, "settings_dir": self.settings, "app": ""}

        def dirs(environ=None):
            return [self.settings]

        with patch.dict(os.environ, self.env | {"PHOTOCRAFT_BIN": str(executable),
                                                "PHOTOCRAFT_CONTROL_PORT": "1"}), \
             patch.object(B, "photocraft_settings_dirs", side_effect=dirs), \
             patch.object(B, "_documents_dir", return_value=self.documents), \
             patch.object(B, "agent_connection", side_effect=connection), \
             patch.object(B.subprocess, "Popen") as popen, \
             patch("shp_portrait_tools.shared.windows_process.popen_outside_job") as outside, \
             patch.object(B.time, "sleep"):
            b = DnbBridge()
            b.config_dir = self.root / "config"
            b.client = None
            with patch.object(DnbBridge, "session", return_value={}):
                result = b.launch()
            started = outside if sys.platform == "win32" else popen
            args, kwargs = started.call_args
            self.assertEqual(args[0], [str(executable)])
            self.assertFalse(any(k.startswith("PHOTOCRAFT_CONTROL") or k == "PHOTOCRAFT_CONFIG_DIR"
                                 for k in kwargs["env"]))
            self.assertEqual((result["launched"], result["route"]), (str(executable), "agents"))

    def test_launch_keeps_the_controlled_instance_when_agents_are_off(self):
        self.prefs("connectAgents = false\n")
        with patch.dict(os.environ, self.env), \
             patch.object(B, "photocraft_settings_dirs", return_value=[self.settings]), \
             patch.object(B, "agent_connection", return_value=None):
            b = DnbBridge()
            self.assertIsNone(b._launch_ordinary())


class TransportTests(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "Flatpak peer verification is Linux-only")
    def test_flatpak_guard_checks_each_connection_before_authentication(self):
        requests = []

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    msg = json.loads(line)
                    requests.append(msg["method"])
                    reply = ({"ok": False, "error": "synthetic-token leaked"}
                             if msg["method"] == "error"
                             else {"ok": True, "result": {}})
                    self.wfile.write((json.dumps(reply) + "\n").encode())
                    self.wfile.flush()

        from shp_portrait_tools.shared.photocraft import flatpak_discovery, flatpak_peer
        with tempfile.TemporaryDirectory() as tmp, socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as srv:
            srv.daemon_threads = True
            thread = threading.Thread(target=srv.serve_forever)
            thread.start()
            token = Path(tmp) / "token"
            token.write_text("synthetic-token")
            client = Client(srv.server_address[1], token, timeout=2)
            try:
                with patch.dict(os.environ, {"SHP_PC_VERIFY_FLATPAK": "1"}), \
                     patch.object(flatpak_discovery, "pinned_user_deployment", return_value=(Path("/fake"), "commit")), \
                     patch.object(flatpak_discovery, "find_flatpak_process", return_value=123), \
                     patch.object(flatpak_peer, "verify_flatpak_peer") as verify:
                    verify.side_effect = flatpak_peer.PeerIdentityError("wrong peer")
                    with self.assertRaisesRegex(ControlError, "no token was sent") as failure:
                        client.call("status")
                    self.assertEqual(failure.exception.code, "authentication")
                    self.assertIsNone(client._sock)
                    self.assertEqual(requests, [])
                    verify.side_effect = None
                    client.call("status")
                    client.close()
                    client.call("status")
                    self.assertEqual(verify.call_count, 3)
                    self.assertEqual(requests, ["auth", "status", "auth", "status"])
                    with self.assertRaises(ControlError) as error:
                        client.call("error")
                    self.assertIn("[redacted]", str(error.exception))
                    self.assertNotIn("synthetic-token", str(error.exception))
            finally:
                client.close()
                srv.shutdown()
                thread.join()

    def test_flatpak_guard_rejects_bad_setting_and_never_replays_mutations(self):
        client = Client(1234, "/unused")
        with patch.dict(os.environ, {"SHP_PC_VERIFY_FLATPAK": "invalid"}):
            with self.assertRaisesRegex(ControlError, "verification setting"):
                client.call("status")
        with patch.dict(os.environ, {"SHP_PC_VERIFY_FLATPAK": "1"}), \
             patch.object(client, "_call") as call:
            client.call("app.open", path="/fake")
            call.assert_called_with("app.open", {"path": "/fake"}, 1)
            client.run("layer.copy")
            call.assert_called_with("engine.execute", {"command": "layer.copy", "params": {}}, 1)

    def test_disconnected_warning_uses_configured_control_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            token = Path(tmp) / "control.token"
            token.write_text("test-only\n")
            for port in (7878, 17878):
                with self.subTest(port=port), patch(
                        "shp_portrait_tools.shared.photocraft.bridge.socket.create_connection",
                        side_effect=ConnectionRefusedError("fixture disconnected")):
                    client = Client(port, token, timeout=2)
                    with self.assertRaises(ControlError) as raised:
                        client.call("anything")
                    self.assertEqual(str(raised.exception),
                                     f"PhotoCraft not running or contollable (port {port})")
                    self.assertIsNone(client._sock)

    @unittest.skipIf(sys.platform == "win32", "Windows uses challenge authentication")
    def test_authentication_reconnect_and_refusal(self):
        requests = []
        drop = [True]

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    msg = json.loads(line)
                    requests.append(msg)
                    if msg["method"] == "auth":
                        reply = {"ok": msg["params"]["token"] == "test-only"}
                        if not reply["ok"]:
                            reply["error"] = "bad token"
                    elif msg["method"] == "retry" and drop[0]:
                        drop[0] = False
                        return
                    elif msg["method"] == "refuse":
                        reply = {"ok": False, "error": "test refusal"}
                    else:
                        reply = {"ok": True, "result": msg["params"]}
                    self.wfile.write((json.dumps(reply) + "\n").encode())
                    self.wfile.flush()

        with tempfile.TemporaryDirectory() as tmp, socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as srv:
            srv.daemon_threads = True
            thread = threading.Thread(target=srv.serve_forever)
            thread.start()
            client = None
            try:
                token = Path(tmp) / "control.token"
                token.write_text("test-only\n")
                client = Client(srv.server_address[1], token, timeout=2)
                self.assertEqual(client.run("layer.list", document=1), {"command": "layer.list", "params": {"document": 1}})
                self.assertEqual(client.call("retry", value=42), {"value": 42})
                self.assertEqual(sum(m["method"] == "auth" for m in requests), 2)
                with self.assertRaisesRegex(ControlError, "refuse: test refusal"):
                    client.call("refuse")
                client.close()
                token.write_text("wrong")
                with self.assertRaisesRegex(ControlError, "refused the control token") as refused:
                    client.call("anything")
                self.assertEqual(refused.exception.code, "authentication")
                self.assertIsNone(client._sock)
                token.unlink()
                with self.assertRaisesRegex(ControlError, "no control token"):
                    client.call("anything")
            finally:
                if client:
                    client.close()
                srv.shutdown()
                thread.join()

    @unittest.skipUnless(sys.platform == "win32", "Windows challenge authentication")
    def test_windows_challenge_authentication_and_untrusted_listener(self):
        token_value = "ab" * 32
        requests = []
        valid = [True]

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                client_nonce = None
                server_nonce = "cd" * 32
                def proof(role):
                    message = f"photocraft-control-v1 {role}\n{client_nonce}\n{server_nonce}".encode()
                    return hmac.new(token_value.encode(), message, hashlib.sha256).hexdigest()
                for line in self.rfile:
                    msg = json.loads(line)
                    requests.append(msg)
                    if msg["method"] == "auth.challenge":
                        client_nonce = msg["params"]["clientNonce"]
                        reply = {"ok": True, "result": {"serverNonce": server_nonce,
                                                        "serverProof": proof("server") if valid[0] else "00" * 32}}
                    elif msg["method"] == "auth":
                        reply = {"ok": msg["params"] == {"proof": proof("client")}}
                    else:
                        reply = {"ok": True, "result": msg["params"]}
                    self.wfile.write((json.dumps(reply) + "\n").encode())
                    self.wfile.flush()

        with tempfile.TemporaryDirectory() as tmp, socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as srv:
            srv.daemon_threads = True
            thread = threading.Thread(target=srv.serve_forever)
            thread.start()
            token = Path(tmp) / "token"
            token.write_text(token_value)
            client = Client(srv.server_address[1], token, timeout=2)
            try:
                self.assertEqual(client.call("status", value=42), {"value": 42})
                client.close()
                valid[0] = False
                with self.assertRaisesRegex(ControlError, "could not prove"):
                    client.call("status")
                self.assertEqual([msg["method"] for msg in requests],
                                 ["auth.challenge", "auth", "status", "auth.challenge"])
                self.assertNotIn(token_value, json.dumps(requests))
            finally:
                client.close()
                srv.shutdown()
                thread.join()

    @unittest.skipUnless(sys.platform == "win32", "Windows mutation retry policy")
    def test_windows_mutations_are_not_replayed(self):
        client = Client(1234, "unused")
        with patch.object(client, "_call") as call:
            client.call("app.open", path="test.png")
            call.assert_called_with("app.open", {"path": "test.png"}, 1)
            client.run("layer.copy")
            call.assert_called_with("engine.execute", {"command": "layer.copy", "params": {}}, 1)


if __name__ == "__main__":
    unittest.main()
