"""Let PhotoCraft's ordinary window accept agents, so Tools can connect to it.

A fresh PhotoCraft 0.24.1+ saves `connectAgents = false`, and its Preferences dialog has no control for it. This sets
that one key in PhotoCraft's own config.toml, keeping a backup and every other byte. PhotoCraft must be closed, because
it rewrites the file while it is open. Safe to run again, for example after resetting PhotoCraft's preferences.
"""

import argparse
import contextlib
import os
import re
import shutil
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from shp_portrait_tools.shared.photocraft.bridge import agents_enabled, photocraft_settings_dirs

CONTROL_VARIABLES = ("PHOTOCRAFT_CONTROL_PORT", "PHOTOCRAFT_CONTROL_TOKEN_FILE",
                     "PHOTOCRAFT_AUTOMATION_READ_ROOT", "PHOTOCRAFT_AUTOMATION_WRITE_ROOT")


class NotChanged(RuntimeError):
    """The setting could not be changed; the message says what to do."""


def _photocraft_process():
    """Whether a PhotoCraft process runs (Linux; also finds one that holds no instance lock)."""
    for name in Path("/proc").glob("[0-9]*/comm"):
        try:
            if name.read_text().strip() == "photocraft" and name.stat().st_uid == os.getuid():
                return True
        except OSError:
            continue
    return False


@contextlib.contextmanager
def photocraft_closed(settings_dir):
    """Hold PhotoCraft's single-instance lock, so it is closed and stays closed while its settings change."""
    running = NotChanged("PhotoCraft is running. Quit it first.")
    if sys.platform.startswith("linux") and _photocraft_process():
        raise running
    try:
        lock = open(settings_dir / "instance.lock", "r+b")
    except FileNotFoundError:
        yield
        return
    with lock:
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise running from error
        try:
            yield
        finally:
            if sys.platform == "win32":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def with_agents(text):
    """config.toml's text with integrations.connectAgents on and nothing else changed."""
    before = tomllib.loads(text)
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    header = next((i for i, line in enumerate(lines) if re.match(r"\s*\[\s*integrations\s*\]", line)), None)
    if header is None:
        if text and not text.endswith("\n"):
            lines.append(newline)
        lines.append(f"{newline}[integrations]{newline}connectAgents = true{newline}")
    else:
        for index in range(header + 1, len(lines)):
            if lines[index].lstrip().startswith("["):
                index = len(lines)
                break
            found = re.match(r"(\s*connectAgents\s*=\s*)[^\s#]+(.*)", lines[index], re.DOTALL)
            if found:
                lines[index] = f"{found[1]}true{found[2]}"
                break
        else:
            index = len(lines)
        if index == len(lines):
            if not lines[header].endswith("\n"):
                lines[header] += newline
            lines.insert(header + 1, f"connectAgents = true{newline}")
    result = "".join(lines)
    expected = {**before, "integrations": {**before.get("integrations", {}), "connectAgents": True}}
    try:
        correct = tomllib.loads(result) == expected
    except tomllib.TOMLDecodeError:
        correct = False
    if not correct:
        raise NotChanged("The file has an unusual layout, so it was left alone. "
                         "Set connectAgents = true under [integrations] yourself.")
    return result


def enable(settings_dir):
    """Turn agents on in this PhotoCraft settings folder; returns what was done. Raises NotChanged."""
    path = settings_dir / "config.toml"
    if not path.is_file():
        # Not created here: PhotoCraft imports an older preferences.json only while there is no config.toml.
        raise NotChanged(f"PhotoCraft has no settings file yet ({path}). Start PhotoCraft once and quit it.")
    path = path.resolve()
    with photocraft_closed(settings_dir):
        original = path.read_bytes()
        try:
            text = original.decode("utf-8")
            integrations = tomllib.loads(text).get("integrations", {})
        except ValueError as error:
            raise NotChanged(f"{path} could not be read ({error}). It was left alone.") from error
        if isinstance(integrations, dict) and integrations.get("allowAgentControl", True) is False:
            raise NotChanged(f"Agent control is turned off in PhotoCraft (allowAgentControl = false in {path}). "
                             "It was left off; turn it on if you want Tools to connect.")
        if agents_enabled(settings_dir):
            return f"PhotoCraft already accepts agents ({path}); nothing changed."
        changed = with_agents(text).encode("utf-8")
        backup = path.with_name(f"{path.name}.shp-backup-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, backup)
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".shp-config-")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(changed)
            shutil.copymode(path, temporary)
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
    return f"Set connectAgents = true in {path} (backup: {backup.name}). Start PhotoCraft to use it with Tools."


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--settings-dir", type=Path, help="PhotoCraft's settings folder (default: this user's)")
    args = parser.parse_args()
    ordinary = photocraft_settings_dirs({k: v for k, v in os.environ.items() if k != "PHOTOCRAFT_CONFIG_DIR"})
    folder = args.settings_dir or (ordinary[0] if ordinary else None)
    if folder is None:
        parser.error("PhotoCraft's settings folder was not found; give --settings-dir")
    present = [name for name in CONTROL_VARIABLES if os.environ.get(name)]
    if present:
        print(f"Note: {', '.join(present)} is set in this session, so PhotoCraft starts in its older control mode. "
              "If you no longer use that, remove it (on Linux often in ~/.config/environment.d/), then log out and in.")
    try:
        print(enable(folder))
    except (NotChanged, OSError) as error:
        print(f"PhotoCraft agents were not turned on. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
