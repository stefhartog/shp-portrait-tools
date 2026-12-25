"""Install a distinct per-user launcher/icon; never edits existing PhotoCraft launchers."""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "shp-photocraft-tools"


def refresh_display_metadata(paths):
    """Update only recognized managed display fields, retaining launch identity/custom fields."""
    updates = {}
    for path in paths:
        if path.is_symlink():
            raise ValueError(f"Refusing to update a symlink: {path}")
        if not path.exists():
            continue
        content = path.read_text()
        fields = {}
        section = None
        lines = content.splitlines(keepends=True)
        for index, line in enumerate(lines):
            if line.startswith("["):
                section = line.strip()
            elif section == "[Desktop Entry]" and "=" in line:
                key, value = line.rstrip("\r\n").split("=", 1)
                if key in fields:
                    raise ValueError(f"Duplicate desktop field {key}: {path}")
                fields[key] = (index, value)
        expected = {"Name": ("SHP PhotoCraft Tools", "SHP Portrait Tools"),
                    "Comment": ("Show the PhotoCraft Tools window and tray controller",
                                "Show the Portrait Tools window and tray controller")}
        if fields.get("Icon", (None, None))[1] != NAME or fields.get("StartupWMClass", (None, None))[1] != NAME:
            raise ValueError(f"Not a recognized Tools shortcut: {path}")
        for key, (old, new) in expected.items():
            if fields.get(key, (None, None))[1] not in (old, new):
                raise ValueError(f"Custom {key} needs manual review: {path}")
            index = fields[key][0]
            ending = "\r\n" if lines[index].endswith("\r\n") else "\n" if lines[index].endswith("\n") else ""
            lines[index] = f"{key}={new}{ending}"
        updates[path] = "".join(lines)
    if not updates:
        raise ValueError("No installed Tools shortcuts found")
    for path, content in updates.items():
        path.write_text(content)
    return list(updates)


def desktop_config(path, models, exiftool=None):
    """launcher.json's text: a new default, or the existing file with only this run's model/ExifTool paths applied, so
    an update keeps the PhotoCraft connection, startup choice and ports. Unchanged settings keep the file's own text."""
    if not path.exists():
        config = {"models": str(models), "ports": {"skin": 18765}}
        if exiftool:
            config["exiftool"] = str(exiftool)
        return json.dumps(config, indent=2) + "\n"
    text = path.read_text()
    try:
        config = json.loads(text)
    except ValueError as error:
        raise ValueError(f"{path} is not valid JSON ({error}); correct it and run this again") from error
    if not isinstance(config, dict):
        raise ValueError(f"{path} must hold a JSON object; correct it and run this again")
    changed = False
    for key, value in (("models", models), ("exiftool", exiftool)):
        current = config.get(key)
        if value and not (isinstance(current, str) and Path(current).expanduser().resolve() == value):
            config[key], changed = str(value), True
    return json.dumps(config, indent=2) + "\n" if changed else text


def refresh_icon_cache(hicolor):
    """Make GTK notice the new icons: it trusts an existing cache until the hicolor folder itself changes."""
    if (hicolor / "icon-theme.cache").exists():
        for tool in ("gtk-update-icon-cache", "gtk4-update-icon-cache"):
            # -t: a user's hicolor folder has no index.theme.
            if shutil.which(tool) and not subprocess.run([tool, "-f", "-t", str(hicolor)], capture_output=True).returncode:
                return
    os.utime(hicolor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, help="existing ONNX model directory (read-only; not copied)")
    parser.add_argument("--update-display-only", action="store_true",
                        help="update installed shortcut display names only; leave launcher/config/icons unchanged")
    parser.add_argument("--exiftool", type=Path, help="optional existing Perl ExifTool executable (not copied)")
    parser.add_argument("--desktop-dir", type=Path, help="override xdg-user-dir DESKTOP")
    args = parser.parse_args()
    if args.update_display_only:
        home = Path.home()
        data = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
        desktop = args.desktop_dir.expanduser() if args.desktop_dir else Path(
            subprocess.run(["xdg-user-dir", "DESKTOP"], check=True, capture_output=True, text=True).stdout.strip())
        if not desktop.is_absolute() or desktop == home:
            parser.error("A distinct absolute desktop folder is required (use --desktop-dir)")
        try:
            updated = refresh_display_metadata([data / "applications" / f"{NAME}.desktop", desktop / f"{NAME}.desktop"])
        except ValueError as error:
            parser.error(str(error))
        if shutil.which("update-desktop-database"):
            subprocess.run(["update-desktop-database", str(data / "applications")], check=True)
        print(json.dumps({"updated": [str(path) for path in updated]}, indent=2))
        return
    if args.models is None:
        parser.error("--models is required unless --update-display-only is used")
    python = ROOT / ".venv" / "bin" / "python"
    if not python.is_file():
        parser.error("Run uv sync --extra gpu in this repository first")
    models = args.models.expanduser().resolve()
    for filename in ("yunet.onnx", "face_landmarks.onnx", "selfie_multiclass_256x256.onnx"):
        if not (models / filename).is_file():
            parser.error(f"Missing model {models / filename}; weights are not copied by this installer")
    if args.exiftool and not args.exiftool.is_file():
        parser.error(f"ExifTool does not exist: {args.exiftool}")
    from shp_portrait_tools.shared.platform_paths import global_config_dir, migrate_legacy_roots

    # Move a pre-rename install's folders first so the new launcher.json lands beside its settings.
    migrate_legacy_roots()
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
    launcher = home / ".local" / "bin" / NAME
    config_path = global_config_dir() / "launcher.json"
    icon = data / "icons" / "hicolor" / "scalable" / "apps" / f"{NAME}.svg"
    application = data / "applications" / f"{NAME}.desktop"
    if args.desktop_dir:
        desktop = args.desktop_dir.expanduser()
    else:
        result = subprocess.run(["xdg-user-dir", "DESKTOP"], check=True, capture_output=True, text=True)
        desktop = Path(result.stdout.strip())
    if not desktop.is_absolute() or desktop == home:
        parser.error("A distinct absolute desktop folder is required (use --desktop-dir)")
    try:
        config = desktop_config(config_path, models, args.exiftool.resolve() if args.exiftool else None)
    except ValueError as error:
        parser.error(str(error))
    wrapper = ("#!/bin/sh\n# Managed by SHP PhotoCraft Tools scripts/install_desktop.py\n"
               f"exec {shlex.quote(str(python))} -m shp_portrait_tools.launcher "
               f"--config {shlex.quote(str(config_path))} \"$@\"\n")
    quoted_launcher = '"' + str(launcher).replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%") + '"'
    entry = (ROOT / "desktop" / f"{NAME}.desktop.in").read_text().replace("@LAUNCHER@", quoted_launcher)
    files = {launcher: wrapper, config_path: config,
             application: entry, desktop / f"{NAME}.desktop": entry, icon: (ROOT / "desktop" / f"{NAME}.svg").read_text()}
    files[icon.with_name(f"{NAME}-tray.svg")] = (ROOT / "desktop" / f"{NAME}-tray.svg").read_text()
    # The two icons are only ever written by this installer, so a new logo replaces them, and launcher.json already
    # carries the existing settings (desktop_config). Any other file that differs (a user-edited wrapper or launcher)
    # still stops the install.
    replaceable = {icon, icon.with_name(f"{NAME}-tray.svg"), config_path}
    for path, content in files.items():
        if path not in replaceable and path.exists() and path.read_text() != content:
            parser.error(f"Refusing to overwrite an existing different file: {path}. Review/remove that specific new-tools file to reinstall.")
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    launcher.chmod(0o755)
    shortcut = desktop / f"{NAME}.desktop"
    shortcut.chmod(0o755)
    if shutil.which("desktop-file-validate"):
        subprocess.run(["desktop-file-validate", str(application), str(shortcut)], check=True)
    refresh_icon_cache(data / "icons" / "hicolor")
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(application.parent)])
    if shutil.which("gio"):
        trusted = subprocess.run(["gio", "set", str(shortcut), "metadata::trusted", "true"], capture_output=True, text=True)
        if trusted.returncode:
            print(f"Desktop trust could not be set: {trusted.stderr.strip()}. If needed, use Allow Launching on the shortcut.", file=sys.stderr)
    # The window and tray come from the project environment (pywebview + PySide6/Qt WebEngine); no system
    # GUI packages are needed. Report a broken runtime now rather than at the first launch.
    runtime = subprocess.run([str(python), "-m", "shp_portrait_tools.desktop.qt_controller", "--check",
                              "--url", "http://127.0.0.1:18760/", "--data-dir", str(home)],
                             capture_output=True, text=True, timeout=60)
    if runtime.returncode:
        print("Desktop window runtime unavailable: " + (runtime.stderr or runtime.stdout).strip() +
              ". Run `uv sync --locked`, or start Tools with --no-browser and open http://127.0.0.1:18760/.",
              file=sys.stderr)
    print(json.dumps({"launcher": str(launcher), "application": str(application), "desktop": str(shortcut),
                      "icon": str(icon), "config": str(config_path)}, indent=2))


if __name__ == "__main__":
    main()
