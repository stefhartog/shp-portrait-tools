"""Windowless, standalone launcher for the saved controlled PhotoCraft instance."""

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

from shp_photocraft_tools.shared.photocraft import Bridge, ControlError


ACL_CHECK = r"""
$ErrorActionPreference = 'Stop'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().User
$paths = @($env:SHP_CHECK_ROOT, $env:SHP_CHECK_TOKEN, $env:SHP_CHECK_EXCHANGE, $env:SHP_CHECK_EDITOR)
foreach ($path in $paths) {
    $item = Get-Item -LiteralPath $path -Force
    for ($p = $item; $null -ne $p; $p = $p.Parent) {
        if ($p.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'A configured path contains a reparse point' }
    }
    $acl = Get-Acl -LiteralPath $path
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    if ($rules.Count -ne 1 -or $rules[0].IdentityReference -ne $user -or
        $rules[0].AccessControlType -ne 'Allow' -or
        ($rules[0].FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -ne
        [Security.AccessControl.FileSystemRights]::FullControl) { throw 'Private PhotoCraft permissions are not user-only' }
    if ($path -eq $env:SHP_CHECK_ROOT -and
        (-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]) -ne $user)) {
        throw 'Private PhotoCraft directory ownership or inheritance is unsafe'
    }
}
foreach ($path in @($env:SHP_CHECK_EXE, $env:SHP_CHECK_CONFIG)) {
    for ($p = Get-Item -LiteralPath $path -Force; $null -ne $p; $p = $p.Parent) {
        if ($p.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'A configured path contains a reparse point' }
    }
}
"""


class ShortcutBridge(Bridge):
    env_prefix = "DNB"
    module = "dnb"
    app_name = "SHP Portrait Tools"


def load_settings(config_path):
    config_path = Path(config_path)
    if not config_path.is_absolute() or not config_path.is_file():
        raise ValueError("The Tools launcher configuration is missing.")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    pc = config.get("photocraft") if isinstance(config, dict) else None
    keys = {"port", "token_file", "exchange", "read_root", "executable", "editor_config"}
    if (not isinstance(pc, dict) or set(pc) != keys or type(pc["port"]) is not int
            or not 1024 <= pc["port"] <= 65535
            or any(not isinstance(pc[key], str) or not Path(pc[key]).is_absolute() for key in keys - {"port"})):
        raise ValueError("The saved PhotoCraft connection settings are invalid.")
    token, exchange, read_root, exe, editor = (Path(pc[key]) for key in
        ("token_file", "exchange", "read_root", "executable", "editor_config"))
    if (not token.is_file() or not exchange.is_dir() or not editor.is_dir() or not exe.is_file()
            or os.path.normcase(os.path.abspath(exchange)) != os.path.normcase(os.path.abspath(read_root))
            or token.parent != exchange.parent or editor.parent != exchange.parent or editor == exchange):
        raise ValueError("The configured private token, exchange, editor settings or executable is missing or unsafe.")
    return pc


def check_permissions(config_path, pc):
    checks = {"SHP_CHECK_ROOT": str(Path(pc["token_file"]).parent), "SHP_CHECK_TOKEN": pc["token_file"],
              "SHP_CHECK_EXCHANGE": pc["exchange"], "SHP_CHECK_EDITOR": pc["editor_config"],
              "SHP_CHECK_EXE": pc["executable"], "SHP_CHECK_CONFIG": str(config_path)}
    executable = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    env = {key: value for key, value in os.environ.items() if key.lower() != "psmodulepath"}
    result = subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-Command", ACL_CHECK],
                            env={**env, **checks}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
    if result.returncode:
        raise ValueError("PhotoCraft paths or private directory permissions are unsafe; setup was not changed.")


def run(config_path):
    pc = load_settings(config_path)
    check_permissions(config_path, pc)
    os.environ["PHOTOCRAFT_BIN"] = pc["executable"]
    os.environ["PHOTOCRAFT_CONFIG_DIR"] = pc["editor_config"]
    bridge = ShortcutBridge(port=pc["port"], token_file=pc["token_file"],
                            exchange=pc["exchange"], read_root=pc["read_root"])
    return bridge.launch()


def main():
    try:
        if len(sys.argv) != 2:
            raise ValueError("Missing Tools launcher configuration path.")
        run(sys.argv[1])
    except (OSError, ValueError, ControlError, subprocess.SubprocessError, TimeoutError) as error:
        ctypes.windll.user32.MessageBoxW(None, str(error), "PhotoCraft for Skin Tools", 0x10)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
