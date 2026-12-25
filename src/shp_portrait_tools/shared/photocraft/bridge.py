"""Compatible PhotoCraft JSON-lines transport, session handling and merged-document fetch."""

import itertools
import hashlib
import hmac
import errno
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import tomllib
from pathlib import Path

from shp_portrait_tools.shared.platform_paths import photocraft_config_dir
from shp_portrait_tools.shared.filelock import file_lock

OPENFILL = Path.home() / ".config" / "openfill-photocraft"


class ControlError(RuntimeError):
    """PhotoCraft refused a request or could not be reached."""

    code = "control"


class AuthenticationError(ControlError):
    """A running PhotoCraft rejected authentication, not a local-open request."""

    code = "authentication"


def detect_config(prefix, module, environ=None):
    """Module-specific env overrides shared SHP_PC_*; existing OpenFill auth is reused."""
    environ = os.environ if environ is None else environ
    # PhotoCraft is configured against these token/exchange folders, so they keep the pre-rename name.
    own = (photocraft_config_dir() if sys.platform == "win32"
           else Path.home() / ".config" / "shp-photocraft-tools") / module

    def env(key, default=None):
        return environ.get(f"{prefix}_PC_{key}", environ.get(f"SHP_PC_{key}", default))

    port = int(env("PORT", "7878"))
    token = env("TOKEN_FILE")
    exchange = env("EXCHANGE")
    of_token = OPENFILL / "control.token"
    if token is None and sys.platform != "win32":
        token = of_token if of_token.exists() else own / "control.token"
    elif token is None:
        token = own / "control.token"
    token = Path(token).expanduser()
    if exchange is None:
        exchange = OPENFILL / "exchange" if token == of_token else own / "exchange"
    exchange = Path(exchange).expanduser()
    home = Path.home().resolve()
    read_root = env("READ_ROOT")
    if read_root is None and sys.platform == "win32":
        read_root = exchange
    elif read_root is None:
        try:
            exchange.resolve().relative_to(home)
            read_root = home
        except ValueError:
            read_root = exchange
    return {"port": port, "token_file": token, "exchange": exchange,
            "read_root": Path(read_root).expanduser(), "config_dir": own}


# PhotoCraft 0.24.1+ serves agents from the ordinary open window (Preferences › AI Integrations, or the ArtCraft
# Launcher's agent switch) and publishes where in `agent-connection.json` in its settings folder; see its
# docs/control-protocol.md "Without --control". Tools prefers that window and keeps its exchange files in a subfolder
# of PhotoCraft's agent folder, which the window lets agents read and write.
AGENT_SUBFOLDERS = {"dnb": "SHP Skin Tools", "crop": "SHP AI Fill"}
DEFAULT_AGENT_FOLDER = ("ArtCraft", "Agents", "PhotoCraft")


def photocraft_settings_dirs(environ=None):
    """PhotoCraft's settings folders to look in: its platform default, then PHOTOCRAFT_CONFIG_DIR when set."""
    environ = os.environ if environ is None else environ
    found = []
    if sys.platform == "win32":
        if environ.get("APPDATA"):
            found.append(Path(environ["APPDATA"]) / "Photocraft")
    elif sys.platform == "darwin":
        found.append(Path.home() / "Library" / "Application Support" / "Photocraft")
    else:
        xdg = environ.get("XDG_CONFIG_HOME")
        found.append((Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".config") / "photocraft")
    if environ.get("PHOTOCRAFT_CONFIG_DIR"):
        found.append(Path(environ["PHOTOCRAFT_CONFIG_DIR"]))
    unique = []
    for folder in found:
        if folder not in unique:
            unique.append(folder)
    return unique


def _pid_alive(pid):
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def agent_connection(environ=None, alive=_pid_alive):
    """The open PhotoCraft window that accepts agents: {"port", "token_file", "settings_dir", "app"}, or None.
    The file holds no secret; it is used only when well formed and its process is still running."""
    for folder in photocraft_settings_dirs(environ):
        try:
            data = json.loads((folder / "agent-connection.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("version") != 1:
            continue
        pid, port, token = data.get("pid"), data.get("port"), data.get("tokenFile")
        if (type(pid) is not int or pid <= 0 or type(port) is not int or not 1 <= port <= 65535
                or not isinstance(token, str) or not Path(token).is_absolute()):
            continue
        if not alive(pid):
            continue
        return {"port": port, "token_file": Path(token), "settings_dir": folder, "app": str(data.get("app") or "")}
    return None


def _documents_dir():
    """The system Documents folder, as PhotoCraft finds it (its default agent folder lives there)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

        documents = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(documents), 0, None, ctypes.byref(out)) == 0:
            try:
                return Path(out.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(out)
        return Path.home() / "Documents"
    if sys.platform != "darwin":
        config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        try:
            for line in (Path(config) / "user-dirs.dirs").read_text(encoding="utf-8").splitlines():
                key, _, value = line.partition("=")
                if key.strip() == "XDG_DOCUMENTS_DIR":
                    value = value.strip().strip('"').replace("$HOME", str(Path.home()))
                    if Path(value).is_absolute() and Path(value) != Path.home():
                        return Path(value)
        except OSError:
            pass
    return Path.home() / "Documents"


def _integrations(settings_dir):
    """PhotoCraft's saved [integrations] preferences (config.toml, else the older preferences.json)."""
    try:
        with open(settings_dir / "config.toml", "rb") as file:
            section = tomllib.load(file).get("integrations")
        return section if isinstance(section, dict) else {}
    except FileNotFoundError:
        pass
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    try:
        section = json.loads((settings_dir / "preferences.json").read_text(encoding="utf-8")).get("integrations")
    except (OSError, ValueError, AttributeError):
        return {}
    return section if isinstance(section, dict) else {}


def agent_folders(settings_dir, documents=None):
    """(read, write) folders PhotoCraft lets agents use: its AI Integrations folders, or for one left empty the
    default `Documents/ArtCraft/Agents/PhotoCraft`. A folder that is set but not absolute is None (PhotoCraft
    leaves that direction closed)."""
    prefs = _integrations(settings_dir)
    default = (documents or _documents_dir()).joinpath(*DEFAULT_AGENT_FOLDER)

    def folder(key):
        value = prefs.get(key) or ""
        if not isinstance(value, str):
            return None
        if not value:
            return default
        return Path(value) if Path(value).is_absolute() else None

    return folder("readRoot"), folder("writeRoot")


def agents_enabled(settings_dir):
    """Whether PhotoCraft's saved preferences let its ordinary window serve agents (without the suite's launcher
    switch, which this cannot see)."""
    prefs = _integrations(settings_dir)
    return prefs.get("allowAgentControl", True) is not False and (
        prefs.get("connectAgents") is True or (type(prefs.get("controlPort")) is int and prefs["controlPort"] > 0
                                               and "connectAgents" not in prefs))


def enable_agents_command():
    """The command that lets PhotoCraft's ordinary window accept agents, ready to paste in a terminal."""
    if sys.platform == "win32":
        return f'& "{Path(sys.prefix) / "Scripts" / "python.exe"}" -m shp_portrait_tools.enable_photocraft_agents'
    return f'"{Path(sys.prefix) / "bin" / "python"}" -m shp_portrait_tools.enable_photocraft_agents'


def agents_off_hint(environ=None):
    """Why PhotoCraft's ordinary window does not accept agents and how to fix it; "" when its saved preferences allow
    it or there are none. A fresh PhotoCraft saves `connectAgents = false` and its dialog cannot change that."""
    environ = os.environ if environ is None else environ
    folders = photocraft_settings_dirs({k: v for k, v in environ.items() if k != "PHOTOCRAFT_CONFIG_DIR"})
    if not folders or not _integrations(folders[0]) or agents_enabled(folders[0]):
        return ""
    if _integrations(folders[0]).get("allowAgentControl", True) is False:
        return (f"Agent control is turned off in PhotoCraft (allowAgentControl = false in "
                f"{folders[0] / 'config.toml'}). ")
    return ("PhotoCraft does not accept agents yet, and its Preferences cannot turn this on. Quit PhotoCraft, run "
            f"this in a terminal, then start PhotoCraft again: {enable_agents_command()} . ")


def _redact(value, secret):
   if isinstance(value, str):
       return value.replace(secret, "[redacted]") if secret else value
   if isinstance(value, list):
       return [_redact(item, secret) for item in value]
   if isinstance(value, dict):
       return {_redact(key, secret): _redact(item, secret) for key, item in value.items()}
   return value


class Client:
    """One authenticated JSON-lines connection (reconnects when it drops)."""

    def __init__(self, port, token_file, host="127.0.0.1", timeout=180.0, challenge=None):
        self.host, self.port, self.token_file, self.timeout = host, port, Path(token_file), timeout
        # Challenge authentication never sends the token: always on Windows and for PhotoCraft's own connection file.
        self.challenge = sys.platform == "win32" if challenge is None else challenge
        self._sock = self._file = None
        self._redaction_token = None
        self._id = itertools.count(1)

    def _connect(self):
        self.close()
        guard = os.environ.get("SHP_PC_VERIFY_FLATPAK")
        if guard not in (None, "1"):
            raise AuthenticationError("Invalid PhotoCraft Flatpak verification setting")
        if guard and sys.platform == "win32":
            raise AuthenticationError("PhotoCraft Flatpak verification is not available on Windows")
        if guard and self.host != "127.0.0.1":
            raise AuthenticationError("PhotoCraft Flatpak verification requires IPv4 loopback")
        try:
            token = self.token_file.read_text(encoding="utf-8").strip()
        except OSError as e:
            hint = agents_off_hint()
            if hint:
                raise ControlError(f"{hint}(The older control-server setup has no control token either.)") from e
            raise ControlError(f"no control token at {self.token_file}: {e}") from e
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as e:
            raise ControlError(f"PhotoCraft not running or contollable (port {self.port})") from e
        if guard:
            from .flatpak_discovery import DiscoveryError, find_flatpak_process, pinned_user_deployment
            from .flatpak_peer import PeerIdentityError, verify_flatpak_peer

            try:
                executable, commit = pinned_user_deployment()
                pid = find_flatpak_process(executable, commit, Path(f"/run/user/{os.getuid()}"))
                verify_flatpak_peer(self._sock, pid, executable)
            except (DiscoveryError, PeerIdentityError, OSError) as e:
                self.close()
                raise AuthenticationError("PhotoCraft process identity could not be verified; no token was sent") from e
        self._redaction_token = token if guard or self.challenge else None
        try:
            self._file = self._sock.makefile("rwb")
            if self.challenge:
                reply = self._challenge_auth(token)
            else:
                reply = self._exchange({"id": "auth", "method": "auth", "params": {"token": token}})
        except AuthenticationError:
            self.close()
            raise
        except (OSError, ConnectionError, ValueError) as e:
            self.close()
            raise ControlError("PhotoCraft authentication connection failed") from e
        if not isinstance(reply, dict):
            self.close()
            raise AuthenticationError("PhotoCraft sent an invalid authentication reply")
        if not reply.get("ok"):
            self.close()
            error = str(reply.get("error"))
            if token:
                error = error.replace(token, "[redacted]")
            raise AuthenticationError(f"PhotoCraft refused the control token: {error}")

    def _challenge_auth(self, token):
        if not re.fullmatch(r"[0-9a-fA-F]{64}", token):
            raise AuthenticationError("PhotoCraft control token must contain 64 hexadecimal characters")
        client_nonce = secrets.token_hex(32)
        reply = self._exchange({"id": "challenge", "method": "auth.challenge",
                                "params": {"clientNonce": client_nonce}})
        result = reply.get("result") if isinstance(reply, dict) and reply.get("ok") else None
        if not isinstance(result, dict):
            raise AuthenticationError("PhotoCraft did not provide an authentication challenge; no token was sent")
        nonce, proof = result.get("serverNonce"), result.get("serverProof")
        if not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", nonce):
            raise AuthenticationError("PhotoCraft sent an invalid authentication challenge; no token was sent")
        def signature(role):
            message = f"photocraft-control-v1 {role}\n{client_nonce}\n{nonce.lower()}".encode("ascii")
            return hmac.new(token.lower().encode("ascii"), message, hashlib.sha256).hexdigest()
        if (not isinstance(proof, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", proof)
                or not hmac.compare_digest(signature("server"), proof.lower())):
            raise AuthenticationError("PhotoCraft could not prove its control token; no token was sent")
        return self._exchange({"id": "auth", "method": "auth", "params": {"proof": signature("client")}})

    def close(self):
        for t in (self._file, self._sock):
            try:
                if t is not None:
                    t.close()
            except OSError:
                pass
        self._file = self._sock = None
        self._redaction_token = None

    def _exchange(self, msg):
        self._file.write((json.dumps(msg) + "\n").encode())
        self._file.flush()
        line = self._file.readline()
        if not line:
            raise ConnectionError("PhotoCraft closed the control connection")
        reply = json.loads(line)
        if self._redaction_token and isinstance(reply, dict) and "error" in reply:
            reply["error"] = _redact(reply["error"], self._redaction_token)
        return reply

    def call(self, method, **params):
        if (os.environ.get("SHP_PC_VERIFY_FLATPAK") or sys.platform == "win32") and method in (
                "app.open", "app.save", "doc.open", "doc.save", "doc.close"):
            return self.call_once(method, **params)
        return self._call(method, params, 2)

    def call_once(self, method, **params):
        """Do not replay an operation if its acknowledgement is lost."""
        return self._call(method, params, 1)

    def _call(self, method, params, attempts):
        for attempt in range(1, attempts + 1):
            if self._sock is None:
                self._connect()
            try:
                reply = self._exchange({"id": next(self._id), "method": method, "params": params})
            except (OSError, ConnectionError, ValueError) as e:
                self.close()
                if attempt == attempts:
                    note = "; command may have executed; it was not retried" if attempts == 1 else ""
                    raise ControlError(f"lost the connection to PhotoCraft: {e}{note}") from e
                continue
            if not reply.get("ok"):
                raise ControlError(f"{method}: {reply.get('error')}")
            return reply.get("result")

    def run(self, command, **params):
        if os.environ.get("SHP_PC_VERIFY_FLATPAK") or sys.platform == "win32":
            return self.run_once(command, **params)
        return self.call("engine.execute", command=command, params=params)

    def run_once(self, command, **params):
        """Do not replay a possibly executed mutation after losing its reply."""
        return self._call("engine.execute", {"command": command, "params": params}, 1)


class Bridge:
    """Common session and file exchange operations; applying results belongs to each module."""

    env_prefix = ""
    module = ""
    app_name = ""

    def __init__(self, port=None, token_file=None, exchange=None, read_root=None):
        cfg = detect_config(self.env_prefix, self.module)
        self.config_dir = cfg["config_dir"]
        # Explicit arguments pin the configured route; otherwise an open PhotoCraft window that accepts agents wins.
        self._pinned = any(value is not None for value in (port, token_file, exchange, read_root))
        exchange = Path(exchange) if exchange else cfg["exchange"]
        self._configured = {"route": "configured", "port": port or cfg["port"],
                            "token_file": Path(token_file) if token_file else cfg["token_file"],
                            "exchange": exchange, "read_root": Path(read_root) if read_root else cfg["read_root"],
                            "write_root": exchange, "challenge": None}
        self.client = None
        self.headless = False
        self._names = itertools.count(1)
        self._use(self._configured)

    def _route(self):
        """Where to reach PhotoCraft now: its published agent connection when one is live, else the configured
        controlled instance (the older --control launch)."""
        if self._pinned or os.environ.get("SHP_PC_VERIFY_FLATPAK"):
            return self._configured
        connection = agent_connection()
        if connection is None:
            return self._configured
        read, write = agent_folders(connection["settings_dir"])
        if write is None or read is None:
            raise ControlError("PhotoCraft accepts agents but has no usable agent folder; check Preferences › "
                               "AI Integrations › Automation Read/Write Folder (leave both empty for the default)")
        exchange = write / AGENT_SUBFOLDERS.get(self.module, f"SHP {self.module}")
        if not exchange.is_relative_to(read):
            raise ControlError("PhotoCraft's agent read and write folders differ; set Preferences › AI Integrations "
                               "› Automation Read and Write Folder to the same folder, or leave both empty")
        return {"route": "agents", "port": connection["port"], "token_file": connection["token_file"],
                "exchange": exchange, "read_root": read, "write_root": write, "challenge": True}

    def _use(self, route):
        if self.client is not None and route == self._current:
            return
        if self.client is not None:
            self.client.close()
        self._current = route
        self.route, self.port, self.token_file = route["route"], route["port"], route["token_file"]
        self.exchange, self.read_root, self.write_root = route["exchange"], route["read_root"], route["write_root"]
        self.client = Client(self.port, self.token_file, challenge=route["challenge"])
        self.headless = False
        self.exchange.mkdir(parents=True, exist_ok=True)

    def refresh(self):
        """Pick the route again. Called only where an operation starts (status, Get Image, launch), so a send in
        progress keeps its connection and exchange folder."""
        self._use(self._route())

    def session(self):
        if not self.headless:
            try:
                return self.client.call("ui.inspect").get("session") or {}
            except ControlError as e:
                if "unknown" not in str(e).lower():
                    raise
                self.headless = True
        return self.client.call("session.list")

    def active_doc(self):
        s = self.session()
        for d in s.get("documents") or []:
            if d.get("index") == s.get("active"):
                return d
        return None

    def status(self):
        self.refresh()
        doc = self.active_doc()
        return {"connected": True, "doc": doc, "port": self.port, "headless": self.headless, "route": self.route}

    def _find(self, index, name):
        docs = self.session().get("documents") or []
        for d in docs:
            if d.get("index") == index and d.get("name") == name:
                return d
        for d in docs:
            if d.get("name") == name:
                return d
        raise ControlError(f"the document '{name}' is no longer open in PhotoCraft")

    def _activate(self, index):
        self.client.run("document.activate", document=int(index))

    def _file(self, stem):
        return f"{self.module} {stem} {os.getpid()}-{next(self._names)}.png"

    def _open(self, rel):
        full = Path(os.path.abspath(self.exchange / rel))
        root = Path(os.path.abspath(self.read_root))
        if not full.is_relative_to(root):
            raise ControlError("the exchange folder is outside the PhotoCraft read root")
        if self.headless:
            self.client.call("doc.open", path=full.relative_to(root).as_posix())
        else:
            # Absolute, so PhotoCraft does not remember a cwd-relative folder for its Open dialog.
            self.client.call("app.open", path=str(full))
        return int(self.session()["active"])

    def _save(self, rel, index):
        # PhotoCraft saves relative to its write root; the exchange may be a subfolder of it.
        path = Path(os.path.relpath(os.path.abspath(self.exchange / rel), os.path.abspath(self.write_root))).as_posix()
        if path.startswith("../"):
            raise ControlError("the exchange folder is outside the PhotoCraft write root")
        if self.headless:
            self.client.call("doc.save", path=path, index=index)
        else:
            self.client.call("app.save", path=path)

    def _close(self, index):
        try:
            self.client.run("file.close", document=int(index))
        except ControlError:
            try:
                self.client.call("doc.close", index=int(index))
            except ControlError:
                pass

    def fetch(self, dest_dir):
        """Save the active document, merged, as PNG (Get Image). Returns (path, document info)."""
        self.refresh()
        return self._fetch(dest_dir)

    def _fetch(self, dest_dir):
        orig = self.active_doc()
        if orig is None:
            raise ControlError("PhotoCraft has no open document")
        self.client.run("image.duplicate", name=f"{self.app_name} export", mergedOnly=True)
        dup = int(self.session()["active"])
        rel = self._file("export")
        try:
            self._save(rel, dup)
        finally:
            self._close(dup)
            self._activate(orig["index"])
        src = self.exchange / rel
        for _ in range(100):
            if src.is_file():
                break
            time.sleep(0.05)
        if not src.is_file():
            raise ControlError("PhotoCraft did not write the exported picture")
        stem = Path(str(orig.get("name") or "photocraft")).stem or "photocraft"
        stem = "".join(c if c.isalnum() or c in "-_ ." else "_" for c in stem)
        dest = Path(dest_dir)
        dest.mkdir(parents=True, exist_ok=True)
        out = dest / f"{stem}.png"
        shutil.move(str(src), str(out))
        return out, orig

    def launch(self):
        """Start PhotoCraft for Tools: the ordinary app when its preferences let it serve agents (it then publishes
        its connection), else a controlled instance with the control channel on, as the OpenFill launcher does."""
        ordinary = self._launch_ordinary()
        if ordinary is not None:
            return ordinary
        if sys.platform == "win32":
            return self._launch_windows()
        guard = os.environ.get("SHP_PC_VERIFY_FLATPAK")
        if guard not in (None, "1"):
            raise ControlError("Invalid PhotoCraft Flatpak verification setting")
        if guard and sys.platform == "win32":
            raise ControlError("PhotoCraft Flatpak verification is not available on Windows")
        if guard:
            cmd = os.environ.get("SHP_PC_FLATPAK_LAUNCHER", "")
            if not Path(cmd).is_absolute() or not Path(cmd).is_file() or not os.access(cmd, os.X_OK):
                raise ControlError("Cannot find the guarded PhotoCraft Flatpak launcher")
            args = [cmd]
        else:
            fallback = (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PhotoCraft" / "photocraft.exe"
                        if sys.platform == "win32" else Path.home() / ".local" / "bin" / "photocraft")
            cmd = os.environ.get("PHOTOCRAFT_BIN") or shutil.which("photocraft") or str(fallback)
            if not Path(cmd).exists() and not shutil.which(cmd):
                raise ControlError("cannot find PhotoCraft (set PHOTOCRAFT_BIN)")
            if sys.platform == "win32" and not self.token_file.is_file():
                raise ControlError("create a private PhotoCraft control token file before launching; see Windows setup")
            self.token_file.parent.mkdir(parents=True, exist_ok=True)
            args = [cmd, "--control", str(self.port), "--control-token-file", str(self.token_file),
                    "--automation-read-root", str(self.read_root), "--automation-write-root", str(self.exchange)]
        env = {k: v for k, v in os.environ.items() if not k.startswith("PHOTOCRAFT_CONTROL") and not k.startswith("PHOTOCRAFT_AUTOMATION")}
        self.config_dir.mkdir(parents=True, exist_ok=True)
        with open(self.config_dir / "photocraft.log", "ab") as log:
            subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=sys.platform != "win32")
        return {"launched": cmd, "port": self.port}

    def _launch_ordinary(self):
        """Reuse or start the ordinary PhotoCraft window that accepts agents; None to use the controlled launch."""
        if self._pinned or os.environ.get("SHP_PC_VERIFY_FLATPAK"):
            return None
        if agent_connection() is not None:
            self.refresh()
            self.session()
            return {"reused": True, "port": self.port, "route": self.route}
        settings = photocraft_settings_dirs({k: v for k, v in os.environ.items() if k != "PHOTOCRAFT_CONFIG_DIR"})
        if not settings or not agents_enabled(settings[0]):
            return None
        fallback = (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PhotoCraft" / "photocraft.exe"
                    if sys.platform == "win32" else Path.home() / ".local" / "bin" / "photocraft")
        cmd = os.environ.get("PHOTOCRAFT_BIN") or shutil.which("photocraft") or str(fallback)
        if not Path(cmd).is_file() and not shutil.which(cmd):
            raise ControlError("cannot find PhotoCraft (set PHOTOCRAFT_BIN)")
        # The ordinary app: no control flags, and none of the controlled instance's settings or automation variables.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PHOTOCRAFT_CONTROL", "PHOTOCRAFT_AUTOMATION"))
               and k != "PHOTOCRAFT_CONFIG_DIR"}
        self.config_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.config_dir / "photocraft.log"
        with log_path.open("ab") as log:
            if sys.platform == "win32":
                from shp_portrait_tools.shared.windows_process import popen_outside_job
                process = popen_outside_job([cmd], stdout=log, stderr=subprocess.STDOUT, env=env)
            else:
                process = subprocess.Popen([cmd], stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if agent_connection() is not None:
                self.refresh()
                self.session()
                return {"launched": cmd, "port": self.port, "route": self.route}
            if process.poll() is not None and process.returncode != 0:
                raise ControlError(f"PhotoCraft exited before accepting agents; see {log_path}")
            time.sleep(0.25)
        raise ControlError("PhotoCraft started but does not accept agents. " + (agents_off_hint() or
                           "If you use the ArtCraft Launcher, turn on its AI agents switch; otherwise see "
                           "Preferences › AI Integrations for the reason. ") + "No process was stopped.")

    def _launch_windows(self):
        if os.environ.get("SHP_PC_VERIFY_FLATPAK") is not None:
            raise ControlError("PhotoCraft Flatpak verification is not available on Windows")
        if not self.token_file.is_file():
            raise ControlError(agents_off_hint() or
                               "create a private PhotoCraft control token file before launching; see Windows setup")
        self.config_dir.mkdir(parents=True, exist_ok=True)
        with file_lock(self.config_dir / "photocraft-launch.lock", timeout=40):
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=3):
                    occupied = True
            except OSError as error:
                if isinstance(error, ConnectionRefusedError) or error.errno in (errno.ECONNREFUSED, 10061):
                    occupied = False
                else:
                    raise ControlError(f"Cannot check PhotoCraft port {self.port}: {error}") from error
            if occupied:
                self._verify_windows_editor()
                return {"reused": True, "port": self.port}
            fallback = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PhotoCraft" / "photocraft.exe"
            cmd = os.environ.get("PHOTOCRAFT_BIN") or shutil.which("photocraft") or str(fallback)
            if not Path(cmd).is_file() and not shutil.which(cmd):
                raise ControlError("cannot find PhotoCraft (set PHOTOCRAFT_BIN)")
            editor_config = os.environ.get("PHOTOCRAFT_CONFIG_DIR")
            if not editor_config or not Path(editor_config).is_absolute() or not Path(editor_config).is_dir():
                raise ControlError("configure a separate existing PhotoCraft editor settings directory before launching")
            args = [cmd, "--control", str(self.port), "--control-token-file", str(self.token_file),
                    "--automation-read-root", str(self.read_root), "--automation-write-root", str(self.exchange)]
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("PHOTOCRAFT_CONTROL") and not k.startswith("PHOTOCRAFT_AUTOMATION")}
            log_path = self.config_dir / "photocraft.log"
            with log_path.open("ab") as log:
                from shp_portrait_tools.shared.windows_process import popen_outside_job
                process = popen_outside_job(args, stdout=log, stderr=subprocess.STDOUT, env=env)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise ControlError(f"PhotoCraft exited before connecting; see {log_path}")
                try:
                    self._verify_windows_editor()
                    return {"launched": cmd, "port": self.port}
                except AuthenticationError:
                    raise
                except ControlError:
                    time.sleep(0.25)
            raise ControlError(f"PhotoCraft did not become ready; see {log_path}. No process was stopped.")

    def _verify_windows_editor(self):
        client = Client(self.port, self.token_file, timeout=3)
        try:
            result = client.call_once("ui.inspect")
            if not isinstance(result, dict) or not isinstance(result.get("session"), dict):
                raise ControlError("The authenticated listener is not a PhotoCraft desktop session")
        finally:
            client.close()
