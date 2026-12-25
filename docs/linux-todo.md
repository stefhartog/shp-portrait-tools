# Linux: status and remaining follow-ups

The Windows-first desktop changes (shell/proxy removal, `DesktopHost`, pywebview pickers) left Linux without
a working native window. That gap is closed as of 2026-11-21: the Linux desktop host is
`desktop/qt_controller.py` (pywebview on Qt WebEngine with a `QSystemTrayIcon`), and the GTK controller and its
tests are gone. This page keeps the fresh-install steps and lists what is still open.

## Installing and updating

Users: [Linux (Fedora) install and update](portrait-tools-fresh-linux-setup.md). `CLAUDE.md` uses `python -m uv` (the
Windows machine); on Linux use plain `uv`.

For AI sessions: ask the user before stopping a running Tools instance, before moving or replacing any existing file,
and before anything that needs `sudo` (which needs a real terminal). Check what runs with
`pgrep -af 'shp_photocraft_tools|shp_portrait_tools'` and `ss -ltnp | grep -E ':(18760|18765)\b'`.

- To keep an older `shp-photocraft-tools` install's folders untouched, create the new `shp-portrait-tools` folders
  under `~/.local/share`, `~/.config` and `~/.local/state` first and copy the models across; the launcher and
  installer migrate the old folders only when the new ones do not exist.
- An older install's launcher files stop the installer with "Refusing to overwrite an existing different file". With
  the user's OK, rename the named file to `<file>.bak-YYYYMMDD` and run it again. Not for `launcher.json`: see item 1.
- Test the installer from a checkout with `sh install.sh --source-dir <checkout> --install-dir <scratch> --no-launch`.
  It still writes the real launcher files and settings folders, so also point `HOME` and the `XDG_*` folders at scratch.
- Tests: `uv run --no-sync python tests/run.py`; compare with "Tests" below.

## Done (2026-11-21)

- **Qt host** (`desktop/qt_controller.py`, `tests/test_qt_host.py`): navigation limited to the supervisor
  and worker origins, `about:blank` and their `blob:` URLs; popups blocked; every permission request denied
  (pywebview's own page grants camera/microphone, so its page class is replaced); `__shpOwnedDesktop` and
  `__shpNativeFileDialog` injected at document creation; pickers through `PickerApi`; Qt confirmations;
  tray over the shared model; `QLocalServer` single instance; `/proc` identity for restart. The portal
  platform theme gives GNOME's own (dark-aware) file chooser.
- **Launcher** starts it from the project environment; pywebview, PySide6 and qtpy are Linux dependencies.
- **GTK controller removed**, with `tests/desktop_smoke.py` and the tests that exec'd GTK-only code.
- `shared/filelock.py` honours its timeout on Linux (it blocked forever); `tests/run.py` isolates XDG
  config/state so the user's `settings.json` cannot change results.
- **Verified live** by the user on Fedora/GNOME Wayland: window and tabs, tray menu, hide to tray and Show,
  native pickers (Get Image, Batch) in Standalone, Get Image from a native PhotoCraft 0.23.1.

## Still open

1. **Updating with a changed `launcher.json`.** `install_desktop.py` compares the whole file with a fresh default, so a
   `photocraft` section, ExifTool given only at first install, or the tray's Load on startup makes every
   later update end with "Refusing to overwrite" and no launch. The app is already updated and nothing is lost, but
   the installer should keep an existing valid file, as `install.ps1` does.
2. **First recorded run of `install.sh`** on the Fedora machine, as a new install and as an update.
3. **PhotoCraft agent connection** (0.24.1+, see HANDOFF) on Linux: the code covers `~/.config/photocraft` and the XDG
   Documents folder, but only Windows was checked live.
4. **Live check of the tray's Reload, Force Restart and Quit** on Linux (covered by `test_desktop_host`
   with a fake platform). **Restart** was verified live on 2026-11-21: drain, launcher relaunch from the
   installed wrapper, and a fresh window back on Skin Tools.
5. **Real-window smoke test** for the Qt host, replacing the removed GTK one (opt-in, needs a session).
6. ~~`--browser` mode~~ (Ungoogled Chromium app window): dropped on 2026-11-21. An old `ungoogled_chromium`
   key in `launcher.json` is ignored; use the Qt window or `--no-browser` and a normal browser.
7. **Plain-browser pickers.** Without the pywebview bridge the page falls back to `prompt('SHP_OPEN_*')`,
   which no host answers any more, so a plain browser shows a raw prompt. The image list/path box was removed
   on 2026-11-21, so a plain browser cannot load a local image; decide whether that matters.
8. **Tests** (`tests/run.py` on Linux with `photocraft-cli` installed: 492 tests, 114 failures, 8 errors).
   These look stale rather than Linux-specific: most are in tests that skip without `photocraft-cli`, so
   they never ran on Windows.
   - `test_dnb_transfer`, `test_transfer_options`, `test_skintone_transfer`, `test_directional_blur`
     (`NativeTests`): expect the old `Hue`/`Blur`/`Directional Blur` layers; the stack has a `Corrections`
     group since `7c06cc1` (2026-11-17).
   - `test_dnb`, `test_second_band`: old page title and `/img/<key>` routes (404).
   - `test_skintone`: predates the connection choice ("Selected editor differs from the fetched source").
   - `test_pose_backend` (`prepare_loaded_image` arguments), `test_fs_toggle`, `test_fs_pipeline` (fails the
     same way on `main`; the overlap test is timing-sensitive).
   - `test_dnb_progress` (JavaScriptCore harness) and `test_status_layout` (`renderTabs is not defined`;
     re-add a layout check for the in-page tab bar and Settings & Info).
9. **Migration on a real install.** `migrate_legacy_roots()` has not run on Linux (fresh installs create the
   new folders first). It moves `~/.local/share|~/.config|~/.local/state/shp-photocraft-tools` app entries to
   `shp-portrait-tools`, renames `data/dnb` to `data/skin` and rewrites `launcher.json` paths; the per-module
   PhotoCraft control folders and AI Fill's `crop` stay by design.
10. **App identity strings** (`.desktop` name, `StartupWMClass`, icon names `shp-photocraft-tools*`, the Qt
   host's `APP_ID`) are unchanged; rename them together if wanted.
11. **LightCraft hand-off** (`scripts/install_editor_handoff.py`, `photocraft-dnb`/`photocraft-lightcraft`)
   assumes `~/.local/bin/photocraft` and LightCraft's settings; not set up or checked against the Qt host.
