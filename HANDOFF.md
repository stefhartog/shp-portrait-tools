# SHP Portrait Tools handoff

Current reproducible implementation. The dated sections at the top (2026-11-21 and later) are current; the
sections from "Scope, ownership and activation" on were written for **2026-11-10** and are kept as
history where the dated sections changed them. This file describes completed Tools code, not
incidental experiments or planned features.
Use [README.md](README.md) for operation/setup, [MODELS.md](MODELS.md) for external weights
and nodes, and [PROVENANCE.md](PROVENANCE.md) for the migration sources.
`docs/source/` is deliberately frozen historical context, not current installation guidance.
The [Windows port handoff](docs/windows-handoff.md) records Windows status: Skin Tools,
the pywebview/pystray desktop host and the Photoshop 28.0 connector preview are implemented. Unverified items are listed there and in
[docs/photoshop.md](docs/photoshop.md).

## PhotoCraft agent connection (2026-12-11)

PhotoCraft 0.24.1+ serves agents from its ordinary window and publishes `agent-connection.json` in its
settings folder. The PhotoCraft bridge prefers that window whenever the file names a running process
(checked at status, Get Image and Launch; never mid-send), with challenge authentication, PhotoCraft's
own token and an exchange subfolder of PhotoCraft's agent folder (`SHP Skin Tools`; AI Fill: `SHP AI Fill`).
Without it, the configured controlled instance (`launcher.json` `photocraft`, `SHP_PC_*`) works as before.
Launch starts the ordinary app when its saved preferences enable agents. A fresh PhotoCraft saves
`integrations.connectAgents = false` with no control for it in its dialog; `shp_portrait_tools/enable_photocraft_agents.py`
(run by both installers, opt out with `--no-photocraft`/`-NoPhotoCraft`) sets that key while PhotoCraft is closed, and
`bridge.agents_off_hint()` names the command in errors. Details: [docs/windows-handoff.md](docs/windows-handoff.md).

## SAM 3 skin mask (2026-12-08; renamed and made the default 2026-12-25)

Called "Proposed" up to v0.3.0; the old mask, then "Standard", is now "Classic". Saved `proposed`/`standard` settings,
`fetch_models --proposed` and `-ProposedMask` still work.

`modules/skin/sam3_mask.py` builds the skin mask's parts (`A`, `features`, `colour`, `rect`, as
`skin_mask.skin_mask()`) another way, ported from the skin lab's "Proposed" pipeline: BiRefNet person cut-out
(`> 0.5`) minus non-skin from Sapiens2, gated with MediaPipe (`gated_nonskin`, confident 0.8), blob clean-up,
upscaled and refined with the standard `_refine_crop`; features = the standard face mesh features, the whole nose from SAM 3 "nose" (0.5) on a full-resolution face crop
(`face_crop`/`sam3_nose`: best hit under 4000 mm2, grown and feathered; the nostril detector marked cheek shadow on
the lab photos and finds nothing on profiles, so it is only the fallback when SAM 3 finds no
nose), plus SAM 3 eyes/eyebrows/lips for a subject face the mesh rejects (YuNet box, threshold 0.3, eye/brow hits over
1000 mm2 dropped), Sapiens2's mouth, and SAM 3 "tattoo" (0.5); colour = the standard `colour_keep`. Models run on a
copy with a 1536 px long side, load with `local_files_only` and stay resident (one image at a time). With SAM 3
chosen they load in a background thread when Skin Tools starts and when SAM 3 is selected (`preload()`, under
the image lock, so a mask asked for meanwhile waits for it; `sam3_mask_status()` reports `models`:
idle/loading/ready/failed); a failed preload is logged and the first mask retries.
Global setting `skin_mask_method` (`sam3` default | `classic`; never chosen and the packages missing means Classic without a note, `active_mask_method()`), Settings & Info > skin mask; it is read in
`finish_loaded_image` via `ui_server.generate_skin_mask()`, which falls back to the Classic mask with a note
(`mask_method`/`mask_note` in the load response, shown in Details and the Log) when the add-on or models are
missing or the method fails. `/api/global-settings` reports `sam3_mask` availability. Caches stay apart through
`full_mask_key`'s content digests of the parts. Extra `sam3-mask` (PyTorch from the
CUDA 13.0 index on Windows and CUDA 13.4 on Linux, so it shares onnxruntime-gpu's CUDA 13/cuDNN 9; checked in one
process on both). On Linux its pins hold cuBLAS at 13.8.1.7 or lower for every install (one lock),
`fetch_models --sam3`, installer question or `-Sam3Mask`/`--sam3-mask` (kept on update; a "no" is remembered in
`.venv/.sam3-mask-declined`). Measured on the lab's 13 photos (RTX 3090):
first photo about 20 s (model load), then 2.6-4 s per photo against 1-2.5 s for the Classic mask. Licences and
setup: MODELS.md.

## Subject scale figure replaces the S box and landmark editor (2026-11-21)

Image analysis shows the scale S as a stick figure in a frame shaped like the photo: an average adult (1700 mm) drawn with the pose
estimate's proportions (oval head about 150 × 230 mm with two eye dots exactly S apart; shoulders 18%, hip joints
47%, knees 72%, ankles 96% down from the top of the head, so it lines up with the Analysis pose skeleton), whose
drawn height is `S × 1700/63 / image height` of the frame, starting with its head at the
analysed subject's head (`head`, new in the load response: face-box centre, else the nose keypoint, else the
subject centre, as image fractions; null when nothing was found). Scrolling over the figure resizes it and
commits S once the wheel settles (one recalculation); dragging moves it for the eye only and is never sent.
The readout is **eye distance** in pixels, which is S itself (63 mm is the average distance between the
pupils). A dashed outline of the estimate and an **Auto** button appear after a manual change; Auto restores
the exact estimate. Without an estimate the figure starts full-length and S stays unset until it is resized.
S still travels as the hidden `#S` value in every request, so processing, presets and batch are unchanged.
Layout: the figure (at most 98 × 115 px) sits at the top of Image analysis with the eye distance, the automatic
value and Auto stacked beside it; the analysis summary text (`#info`) is collapsed under **Details**, above **Log**.
The full-resolution skin-mask and layer status rows and the plain-browser image list/path box with **Load** are
gone: cache readiness shows on the tab indicators (a layer-preparation RAM warning is logged once), and loading
is Get Image only. `/api/images` and `shp-skin-tools --dir` remain on the server but nothing in the page uses them.

Removed: the typed **px / 63 mm** box, the **Adjust scale landmarks** editor (subject/point editing, missing
points, excluded segments), `/api/landmarks`, `/api/landmarks/estimate`, `/img/landmarks` and the source's
`landmark_overrides`. Automatic pose detection is unchanged (it feeds the estimate and Directional Blur).

## One-command installers and v0.2.0 (2026-11-21)

`install.ps1` (Windows) and `install.sh` (Linux) at the repository root are attached to each GitHub Release and
install that release for the current user: NVIDIA GPU check (at least 8 GB, i.e. >= 7800 MiB reported, and driver
>= 580 for CUDA 13), WebView2 check on Windows, uv if missing, the tagged source archive into
`%LOCALAPPDATA%\Programs\shp-portrait-tools` / `~/.local/share/shp-portrait-tools-app` (a marker file guards
the folder; an update keeps `.venv` and refuses while Tools runs from it), `uv python install 3.13 --no-bin`,
`uv sync --locked --extra gpu`, then `python -m shp_portrait_tools.fetch_models` (the three ONNX files from
their pinned upstream URLs with SHA-256 checks, plus the rtmlib pose weights; nothing is redistributed), then
`launcher.json` (`--init-config`) and the Start Menu shortcut on Windows or `scripts/install_desktop.py` on
Linux, and starts Tools. Existing shortcuts/launcher files are never replaced. `-SourceDir`/`--source-dir`
install from a local checkout for testing. Not yet: the first-launch check page, an uninstall script, an
in-app Update button. The Windows installer was tested end to end and as an update into an isolated folder;
`install.sh` ran as install and update in WSL Ubuntu and as a fresh install on Fedora 45 on 2026-12-25.

`--browser` (Ungoogled Chromium app mode) was removed; an old `ungoogled_chromium` launcher.json key is ignored.
Version 0.2.0 was the first tagged release, 0.3.0 (2026-12) the second, 0.4.0 (2026-12-25) a pre-release, 0.4.1 (2026-12-25) the same plus the tab line fix (not yet checked on Fedora); the old command aliases (`shp-photocraft-tools`,
`shp-photocraft-dnb`, `shpdnb`) are still in it and can go after it.

## Linux Qt desktop host (2026-11-21)

`desktop/qt_controller.py` `Host(DesktopHost)` is the Linux window and tray; the GTK3/WebKit2
`desktop/controller.py` is removed. The launcher starts it from the project environment
(`background_python() -m shp_portrait_tools.desktop.qt_controller`, `--check` first); pywebview, PySide6 and qtpy
are Linux dependencies. It creates the `QApplication` before `webview.start(gui="qt")`, so the
`QSystemTrayIcon`, the `QLocalServer` single instance (`$XDG_RUNTIME_DIR/shp-portrait-tools-<hash>`) and the
GUI-thread `Invoker` exist before the event loop; worker threads show Qt message boxes through it, and tray
actions run pywebview calls on a worker thread because those block on the GUI thread. pywebview's
`BrowserView.WebPage` is replaced by a `QWebEnginePage` subclass: main- and sub-frame navigation only to the
supervisor and worker origins, `about:blank` and their `blob:` URLs (credentials refused); `createWindow`
returns nothing; feature and `QWebEnginePermission` requests are denied (pywebview's page granted
camera/microphone); `__shpOwnedDesktop`/`__shpNativeFileDialog` are injected at document creation as on
Windows. JS alert/confirm use Qt's own dialogs; prompts are not bridged. Restart uses `/proc` start ticks
(`owned_process.process_identity`) for both `--wait-for-exit` identities. `QT_QPA_PLATFORMTHEME` defaults to
`xdgdesktopportal` for the desktop's native file chooser and colour scheme. Without a tray (GNOME without
AppIndicator) closing the window asks to quit, as `DesktopHost` already did. `shared/filelock.py` now
honours its timeout on Linux. Open items: `docs/linux-todo.md`.

## Watch folder removed (2026-11-21)

The PhotoCraft export inbox ("watch folder") is gone: `shared/watch_folder.py`, the Skin Tools routes
`/api/watch-folder` and `/api/watch-folder/load`, the page's 3 s poll and auto-load, the desktop hosts'
wake-to-show poll (`DesktopHost` and the since-removed GTK controller), `platform_paths.watch_directory()`,
`LINUX_INBOX_ROOT` and the `SKIN_WATCH_DIRECTORY`/`DNB_WATCH_DIRECTORY`/`WATCH_DIRECTORY` variables, with
their tests. Images come in only through Get Image (editor, or a local file in the desktop window) and Standalone batches. The folder migration still moves an old `watchfolder` data entry so the old folder
empties, but nothing reads it. `ROOT/inbox` stays: it is the PhotoCraft Get exchange folder.

## Connection: Photoshop / PhotoCraft / Standalone (2026-11-21)

Settings & Info's **connection** select (`source_editor` in global settings, `/api/editor`) is now
`photoshop`, `photocraft` or `standalone` (default still `photocraft`). The page's bar shows **Get Image**
plus, for Photoshop/PhotoCraft, **Send Layers** on every tab (the Skin Mask tab sends the mask layer; the
flattened RGB16 Send Result to an editor is no longer offered), or, for Standalone, **Send Result** (one
numbered PNG beside the source). Get Image in PhotoCraft mode reads only a running controlled PhotoCraft
window and reports an error otherwise (no local-file fallback, no PhotoCraft/launch button; `/api/pc/launch`
remains for the live test). Standalone Get Image opens a local file through the desktop picker; Batch
Processing (Combine tab) is shown only in Standalone. In Standalone the server has no editor bridge:
`/api/pc/status` reports `code: "standalone"`, and `/api/pc/fetch`/`launch` refuse before touching the
loaded image.

## AI Fill split (2026-11-21)

AI Fill (`modules/crop`, Crop & Expand and Patch Fill), `comfy.py` (Tools-managed ComfyUI) and
the `seam-color-correct` ComfyUI node moved to the separate **shp-ai-fill** repository as a
standalone web app (`shp-photocraft-crop`). Its internal IDs, `SHPC_*` variables, ports and data
folder (`shp-photocraft-tools/crop`) are unchanged there, so existing AI Fill data keeps working.

Here, `crop` is gone from the launcher, supervisor, shell tabs, desktop tray menus and
`install_desktop.py` (no `--comfy-dir`). Existing `launcher.json` files that still list `crop`
ports/startup or a `comfy` block load normally; those entries are ignored. The tray shows only
PhotoCraft reachability for Skin Tools. AI Fill and ComfyUI statements in the sections below
describe the pre-split app and are kept as history. The editor handoff still resolves its
PhotoCraft settings through the `SHPC`/`crop` configuration namespace for compatibility.

## Shell removed; the window loads Skin Tools directly (2026-11-21, Windows first)

The `shell/` package and the supervisor's `/skin/` proxy are gone. The Skin Tools page owns the tab bar and
the Settings & Info view (theme, source editor/Photoshop pairing, timings, About) and is loaded straight from
the worker origin. The supervisor serves only health/status/controls/native quit/UI leases plus a status page
at `/` that moves on to the page once Skin Tools runs; it also hands the old origin's theme and `dnb-*` view
preferences to the page once. The desktop host shows that status page again after Stop/Restart. Browser tabs
opened directly on the worker page hold the supervisor up through the worker's tab count. The desktop window
still opens on Skin Mask and a standalone page on its saved default mode. Older sections below that describe
shell tabs, iframes, `shp-tools-*` messages or the proxy are history. Linux runs this through the Qt host
(see "Linux Qt desktop host" above).

## App logo (2026-12-08)

The app, window/taskbar, tray and Photoshop panel icons are the aperture-and-portrait logo (the user's "set 2",
cheek twinkle enlarged 1.3x), traced to one even-odd path in `desktop/portrait-icon.svg` (1024 box) and drawn by
`desktop/icons.py` with 4x supersampling at every size (the .ico holds 16-256 px frames drawn separately). Inks:
white for dark backgrounds, black for light; `system_ink()` (Windows `SystemUsesLightTheme`) picks the tray and
.ico ink at start, `qt_ink()` the Linux one from the Qt palette; Photoshop's `light*.png` is white, `dark*.png`
black. `desktop/shp-photocraft-tools{,-tray}.svg` (Linux installer) carry the same path in white; `IconTests` keep
them in step. A theme change while running applies at the next start.

## Interface size (2026-12-08)

Settings & Info > Appearance > interface size (80/90/100/110/125%) zooms the whole desktop window natively
(WebView2 `ZoomFactor` on Windows, `QWebEnginePage.setZoomFactor` on Linux) through `PickerApi.get_zoom`/`set_zoom`
(`host.ZOOM_LEVELS`; anything else is refused). The level is saved as `zoom` in `window.json` next to the geometry
(left out at 100%; an invalid saved value is ignored without losing the window size) and re-applied after every page
load, because both engines keep zoom per site (status page and Skin Tools page are different ports). A plain browser
tab has no bridge: the row stays hidden and a hint points to Ctrl + minus/plus. Covered by `test_desktop_host`
(`test_interface_zoom_...`) and `test_skin_tabs` (Node).

## File pickers through pywebview's JS API (2026-11-21)

Local Open and the batch source now call `window.top.pywebview.api.pick_image()`, `pick_images()` and
`pick_folder()`, served by `host.PickerApi` (the window's only `js_api` object; it exposes nothing else)
and `host.Picker` (pywebview's native dialogs). The host refuses a second picker while a tray dialog is
open and reports picker errors as a notice. The Folder-or-Images choice moved from a Win32 Yes/No/Cancel
box into the page (`#batchSourceDialog`). Pages without the bridge keep the `prompt('SHP_OPEN_*')` path,
which no host answers since the GTK controller was removed; plain browsers still see the "needs the Tools
desktop window" message. On Windows the WebView2 ScriptDialogOpening hook no longer answers prompts (all prompts are
cancelled) and only renders alert/confirm as native message boxes.

## Shared desktop host core (2026-11-21)

`desktop/host.py` `DesktopHost` holds the platform-neutral host: geometry persistence, status/watch
polling, the tray model (titles, enabled states, Load on startup, window actions), module controls with
confirmation/revision retry, and the quit/restart/reload flow including the busy/changed-work checks,
the acknowledged native-quit, the 90 s drain wait and the single detached relaunch. `windows_controller.Host`
subclasses it with MessageBox dialogs, the pywebview picker, WebView2 hooks and prompt bridge, the pystray
widget, foreground focus, single-instance handling and `webview.start`. Behaviour is unchanged. On Linux,
`qt_controller.Host` is the second subclass (see above).

## Single-worker supervisor (2026-11-21)

`supervisor.SkinWorker` replaces the multi-module `Modules` registry: one process, token, phase,
lifecycle lock and ownership check, with unchanged start/stop/restart/startup semantics, the 40 s
start wait, busy/confirmation/revision guards, 30 s busy drain and force-restart pinning. The launcher
has `MODULE`/`SERVER_MODULE` instead of module dictionaries; `current_keys()` still maps legacy
`dnb`/`crop` launcher.json keys. The shell proxy and the `/api/status` / `/api/modules/skin/<action>`
shapes are kept, because the shell embeds the Skin Tools page same-origin and moves its settings
into Settings & Info; removing the proxy belongs with the Phase 3 desktop-host rewrite.

## Skin Tools module ID (2026-11-21)

The module formerly called `dnb` is `skin`: package `modules/skin`, shell route `/skin/`, launcher.json
keys, health identity, tray/status names (`photocraft_skin`), data subfolder `<data>/skin` and
`SKIN_DATA`/`SKIN_MODELS`/`SKIN_EXIFTOOL` (`SKIN_WATCH_DIRECTORY` was removed with the watch folder). Fallbacks: launcher.json `dnb` keys
are read as `skin`, the `DNB_*` variables are honoured when the new ones are unset, and `<data>/dnb` is
used until `migrate_legacy_roots()` renames it (and rewrites launcher.json paths). Unchanged on purpose:
the Dodge & Burn feature name (`dnb` mode/tab, `shpdnb` outputs, `DNB_LAYER_BACKEND`, `dnb-*` UI
preferences) and the PhotoCraft namespace (`DNB_PC_*`, `<config>/shp-photocraft-tools/dnb`,
`photocraft-dnb`).

## Folder rename (2026-11-21)

Data, config and (Linux) state folders are now `shp-portrait-tools`. `shared/platform_paths.py` prefers
the new folder and falls back to an existing `shp-photocraft-tools` one. `migrate_legacy_roots()` runs
at the start of the launcher, `shp-skin-tools` and `install_desktop.py`: it moves only `dnb`, `state`,
`webview`, `watchfolder` (data) and `launcher.json*`, `settings.json`, `photoshop`, the icon and the
Chromium profile (config), all or nothing, then rewrites `launcher.json` paths that named moved data.
A `--config` still naming the old folder is followed to the new file. Kept in the old folders: AI Fill's
`crop`, the per-module PhotoCraft control folders (`<config>/shp-photocraft-tools/<module>`), and files
Tools did not create. If any entry is in use the move is undone and the old folders stay in use.

---

> **Before 2026-11-21.** The sections below describe the app as of 2026-11-10. Where they mention
> in-app selectors for pose backend, output format, mask placement or precache (no longer in the UI), the
> Tools shell (its tabs, iframe, `postMessage` and the `/dnb/` or `/skin/` proxy routes), AI Fill/`crop`/
> ComfyUI, the module ID `dnb`, the `shp-photocraft-*` package/commands/folders, prompt-based native
> pickers, the PhotoCraft launch button, the "source editor" choice, the flattened Send Result to an
> editor, Batch Processing outside Standalone, or the watch folder / PhotoCraft export inbox (removed), the
> dated sections above are what is current.

## Scope, ownership and activation

The public monorepo is [`stefhartog/shp-portrait-tools`](https://github.com/stefhartog/shp-portrait-tools)
(renamed from `shp-photocraft-tools`), local checkout `/home/stef/shp-photocraft-tools`, branch `main`. The migration used the original Crop/D&B
sources read-only; those checkouts are not runtime dependencies. No personal photos,
presets, credentials, environments or model binaries are shipped.

Publication does **not** restart Tools, reload a live view, reinstall desktop assets,
start inference, or change PhotoCraft documents. Already-running backends/controller
retain their loaded Python: activate changes only through a later explicitly authorized
Tools restart after dealing with loaded/unsent work. HTML refresh alone is insufficient.
Existing installed launchers/resources are not modified by a commit.

Unrelated Blemish/ClearFrame prototypes, local research/data and desktop-tooltip edits
are excluded from this publication. They may remain dirty in the development checkout;
the committed application neither imports nor requires an excluded prototype module.
There is no Blemish tab/API in this state. (Windows support was added later; see the Windows port handoff.)

Public branding is **SHP Portrait Tools**, with **Skin Tools** (`dnb`) and **AI Fill**
(`crop`) module display names. All internal IDs, GTK application identity, routes,
commands, data/config/preset locations and watch-folder paths remain unchanged.
PhotoCraft names the host editor; exported `SkinTools` folder names remain compatible.
`scripts/install_desktop.py --update-display-only` updates recognized desktop Name/
Comment fields without touching Exec, icon, identity, config or launcher target.
Custom display names are refused rather than overwritten; running window/tray titles
need a user-driven restart. Historical source manuals retain their original names.
Integration caveat (PhotoCraft 0.22.0): GUI control port preferences do not supply
Tools' shared token file or automation filesystem roots. Tray reachability is TCP
only. Rejected authentication now carries `code: authentication` through both
module status APIs; Get surfaces it rather than opening a local chooser. Other
disconnected local-open routing is unchanged. Explicit control AND root flags
bypass PhotoCraft single-instance forwarding; do not restore an automation
wrapper or remove only its control flag as an assumed LightCraft handoff fix.
Opt-in combined integration is now available in `editor_handoff.py` and
`scripts/install_editor_handoff.py`: permissioned launcher at `photocraft-dnb`,
LightCraft-specific authenticated helper at `photocraft-lightcraft`. Existing
listener must authenticate; absent listener can be started only by the launcher.
One-shot acknowledged `app.open` calls never replay after ambiguous transport loss.
See README for targeted backups, configuration/restart order and rollback.
Defer saved LightCraft edits while it runs: its on-exit save overwrites them.
No live handoff or image/catalog operation was used to validate this integration.
Shell grouping: matching 1px `--line` dividers with an extra 9px margin before
Crop & Expand when both modules are visible, and before Settings & Info whenever
any module is visible. No hue changes or changes to active/disabled tab geometry.
On initial Tools WebUI load, Skin Mask is selected whenever Skin Tools is not
stopped. The embedded child initializes and applies its saved default settings
in mask mode before announcing ready; saved preset modes are not rewritten.
Standalone Skin Tools retains its existing default-mode behavior. With Skin Tools
stopped, startup falls back to Crop & Expand, then Settings & Info. Later status
polls/restarts preserve a still-available user selection; watch import routing is unchanged.
Skin Tools retouch preview defaults to Result at startup/new source (Skin Mask
keeps its Original-only pane without overwriting that preference). Ctrl-primary
hold in either image pane temporarily flips Original/Result and restores on
release/cancel/lost capture/blur without persisting the temporary choice. Landmark
editing/color picking/busy/mask mode exclude comparison. Preview requests load
into detached images, decode, then atomically replace the current frame; per-pane
revision caches make loaded switches immediate. Pane request sequences reject
stale completions; failed images report an error while keeping a valid prior frame.

## Architecture and entrypoints

For the newer Skin Tools module split, use the [Skin Tools developer guide](docs/skin-tools-architecture.md).
The table below gives the broader application context from this handoff.

| Surface | Responsibility |
|---|---|
| `modules/crop/` | AI Fill HTTP UI/server: Crop & Expand and Patch Fill, Comfy graphs, generated RGBA insertion. Only expansion resizes/crops the target canvas. |
| `modules/skin/` | Skin Mask, FS & Tone, Dodge & Burn and Combine share one HTTP service. Source state, previews, background preparation, full-resolution assembly, and transfers have separate modules; Combine reuses the same engines. |
| `shared/ui/` | Packaged local CSS, theme and lifecycle scripts, served identically by both modules. No Git CSS dependency/CDN. |
| `shared/photocraft/` | Auth/config/env precedence, JSON-lines transport, reconnect/errors, document/session negotiation and merged-document fetch. Module-specific application remains separate. |
| `launcher.py`, `supervisor.py`, `shell/` | Identity-verified owned startup, fixed proxy, mounted views, mode handshake, controls and lifecycle. |
| `shared/health.py`, `supervision.py`, `lifecycle.py` | Private ownership capabilities, work admission/draining, revision guards and leases. |
| `shared/local_output.py`, `owned_process.py` | Exclusive numbered outputs and identity-pinned explicit Force Restart cleanup. |
| `desktop/host.py`, `qt_controller.py`, `windows_controller.py` | Shared window/tray/quit core and the Linux (pywebview Qt WebEngine, QSystemTrayIcon) and Windows (WebView2, pystray) hosts. |
| `comfy.py` | Dedicated existing ComfyUI runtime watchdog, listener ownership and queue-aware shutdown. |

Standalone commands are `shp-photocraft-crop` / `shpcrop` (port **8768**) and
`shp-skin-tools` (old aliases `shp-photocraft-dnb` / `shpdnb`, port **8765**). The supervised shell uses **18760**
and owned backends **18768 / 18765**, plus optional owned Comfy **18788**.
Skin Mask, FS & Tone, Dodge & Burn, Combine, Crop & Expand, Patch Fill, Settings & Info is the shell DOM/keyboard order.
The four Skin Tools tabs share one iframe/service. Skin Mask is initially selected
whenever that service is available; if stopped, startup falls back to Crop & Expand,
then Settings & Info. Later polling never overrides manual selection.
Crop and Patch Fill share one mounted Crop iframe/service and use origin/source-checked
`shp-tools-crop-mode` requests with matching sequence acknowledgements. Busy transfers,
generation, settings/preset writes and mode loads lock shell navigation immediately.
Crop watch imports explicitly switch back to expand mode before selecting the Crop tab.
Exception: a selected service reaching `stopped` falls back to available Skin Mask,
Crop & Expand, then Settings & Info so no hidden tab owns an inaccessible view. Only `stopped` hides module
tabs (all four for Skin Tools, both Crop & Expand/Patch Fill for AI Fill); starting/stopping/error/busy remain visible.
Unavailable status preserves last known visibility. Keyboard navigation skips hidden
tabs, hidden-tab selection is rejected, and restart restores tabs without stealing
the current view. The existing full processing navigation lock still applies.

## Shared source, settings and current UI

Get/load captures one source, analysis image, selected-subject pose, segmentation,
scale S and provenance. FS/Combine retain the original native numeric samples and ICC;
D&B retains its existing processing colour-space contract. A local load clears the
fetched PhotoCraft identity. Mode changes do not refetch, rerun inference or reset settings.

Optional Google pose implementation: global `pose` settings default to rtmlib; the
experimental selector and separate Python/model paths live in Settings & Info and
are excluded from presets. They apply on next source analysis, not by mutating a
loaded source. Each source records `pose_backend`; normal load generations/cache
clearing handle backend transitions. Batch snapshots the backend/config once, retains
the editor state, and records the backend in its manifest. Failures do not replace
the current source, run unrestricted, or fall back silently.
`pose_backend.py` validates the official Full float16 v1 size/hash, rechecks a private
snapshot and launches only a bubblewrap user/network/PID-isolated CPU worker.
Read-only mounts contain `/usr`, runtime/interpreter, CPU topology, font config,
worker code and the verified model; normal home/config/photos/desktop sockets are
absent. Stdin is bounded downscaled RGB8, output is one size/shape/range-validated
result file, inherited FDs are closed, environment is cleared and deadline is 90s.
Parent loopback services remain usable. `google_pose_worker.py` verifies Python 3.13,
MediaPipe 1.2.2 and isolated networking before import, uses CPU IMAGE `num_poses=2`,
and never imports MediaPipe into the parent. See MODELS for explicit provisioning
and the separate hash-pinned worker requirements; no default-dependency changes.
The Google 33-to-COCO17 mapping uses min(visibility,presence), both >= .5 and finite
in-bounds x/y. Missing joints get score zero and non-finite geometry, not invented
whole-body observations. Length-aware eye-corner/hand cues preserve rtmlib's extras
without indexing a 17-point Google result; independent face/iris cues remain intact.
Google face/body assignment is one-to-one; AF and skin crop use that selected subject.
Directional Blur checks Google joint scores in addition to geometry; legacy score
handling is deliberately unchanged. Confidence thresholds are conservative policy,
not calibration or portrait validation.
MediaPipe NOTICE discloses metrics transmission, with no verified public opt-out.
Network isolation blocks egress, not telemetry generation/queues. Real-worker
validation is procedural non-person IMAGE inference only; adapter/multi-person/
cropped/low-confidence/subject association tests use synthetic observations.
No user photos, live app restart or positive portrait accuracy evaluation was performed.

Optional OpenCV Zoo implementation: `opencv_zoo_pose.py` adapts the pinned
OpenCV Zoo MediaPipe detector/pose wrappers and validates both local model files
against exact hashes/sizes. It uses the existing OpenCV DNN package with explicit
CPU target, in the app process; no Google Tasks runtime or new dependency is
imported, and no model download occurs. `MODELS.md` records exact artifacts,
directory path, current smoke-test scope and Apache attribution.
The detector and pose outputs are matched by tensor shape, not positional order;
the adapter uses XYWH rectangles for NMS, restores original-image coordinates,
maps 33 landmarks to COCO17 and invalidates absent/low-confidence geometry.
Settings use the same global `pose` object and source-generation/cache path;
batch captures the model directory/backend once. Face/body association remains
one-to-one, independent face/iris cues remain, and Directional Blur requires
scores for both experimental backends. No 68-point face/21-point hand data is
fabricated. The exact model pair is locally provisioned in this workstation's
`SKIN_MODELS/opencv-zoo`; the selected backend remains unchanged. OpenCV 5.0.0
CPU DNN passed synthetic blank-image inference and adapter tests only. OpenCV
4.x/ORT/CUDA and positive portrait quality/performance remain unverified; this
family is not known to improve on either default rtmlib or Google Full.

Presets save the entire bundle, including hidden mask/FS/D&B/Directional/Combine settings.
The preset star excludes navigation mode and S-derived FS pixel radii. Legacy `skintone`
normalizes to `frequency`; absent new controls receive defaults in memory, not file rewrites.
Saturation correction is removed; legacy fields are ignored rather than reinterpreted.
A manual scale (the Image analysis figure, formerly landmark edits) belongs to the source, clears on new load,
and adjusts scale only: it does not rebuild segmentation or change the selected skin region.

| Mode | Processing controls | Left previews | Right previews |
|---|---|---|---|
| Skin Mask | Shared skin/feather, structure, light and colour range; Image analysis/scale figure | Original | Mask, Analysis |
| FS & Tone | Frequency Separation & Skin Tone, Blur, Directional Blur, Skintone Correction | Original, Result | Color, Detail, Region when Directional enabled |
| D&B | BAND 1, BAND 2, SHARED CONTROLS | Original, Result | Band 1, Band 1 + mask; Band 2 and Band 2 + mask always available |
| Combine | **FS mix and D&B mix**, plus local batch controls; edit ingredients in their individual tabs. Image analysis is hidden. | Original, Combined | FS result, D&B result, Mask |

Shared mask values remain active while panels are hidden. S/source access is through
Skin Mask > Image analysis and common Get Image. Combine does not duplicate controls.
Remembered invalid preview tabs fall back to the first available tab; both pane images
remain mounted through changes. Image analysis/Log are visible only in Skin Mask.
The rightmost general Settings & Info page holds Theme Selection, PhotoCraft layer-transfer
options, precache preference and calculation timings, plus About. Existing image-analysis
details, the cache-status badge, non-timing notes and operation/status messages stay put.
The shell adopts the existing controls into its own panel after the origin/source-checked
skin-ready handshake; scoped ID lookup keeps handlers bound to the same source state.
Layer-transfer options now persist globally in the app config `settings.json`, migrating
the old default once; module presets no longer save or restore them. Existing legacy
preset records remain intact. Theme/precache remain global browser preferences and the
calculation log is temporary.
Exclude opaque alpha defaults on for new globals; persisted `exclude_opaque_alpha`
inverts legacy `opaque_alpha` without changing saved preferences. Encoders still use
the include-alpha contract internally.
Native disabled setters are restored on adoption so busy gating still works. Repeated ready
messages do not clear mounted controls; source reload replaces them, and stopping the service
hides them. Theme/About remain usable without a running skin service. Standalone skin views
retain the controls in their own general section. Settings navigation never requests a skin
mode or overrides it when a delayed mode acknowledgement arrives.
Skin Tools busy signals disable all shell navigation, including Crop & Expand/Settings & Info, immediately;
supervisor busy status provides a fallback. Disabled tabs have no hover/press affordance.
Busy mode requests are discarded rather than queued, and obsolete acknowledgements ignored.
Directional informational text is hidden, but its handler target and switch/parent
geometry-reason tooltips remain intact.

Themes are Current and PhotoCraft (default absent a valid saved choice), per-origin
`shp-tools-theme`, reapplied by an origin/source-checked iframe handshake. Shared 74px
labels, 42px transparent readouts, grey-off/blue-on switches and equal-width workflow
buttons preserve keyboard/focus behavior. Disabled range/readout backgrounds match
ordinary Blur: grey switch backgrounds target checkboxes only. Header switches remain
clickable while their panel controls are off; operation busy gating is independent.
Responsive centred status/header rows avoid action/preset overlap. Busy progress is a
muted-blue indeterminate background, static with reduced motion, never a click interceptor.

Slider values/readouts update during pointer movement, but image computation waits for
release, cancel, lost capture or blur; keyboard changes retain debouncing. Gain graphs
can update independently. Quiet recalculation blocks conflicting input immediately,
with visible busy feedback delayed 150 ms. Stale generation/settings/epoch responses
are discarded. Completion waits for visible image load events, not screen paint.
The bounded in-memory log records stages/timings/errors; reload clears browser-only state.

## D&B bands and diagnostic exaggeration

`dodge_burn.band_stack` generates enabled bands independently from the original, then
applies band 1 followed by band 2 through the shared final mask. Band 1 defaults on;
band 2 off, preserving legacy band-1-only output. Each has range, taper, Strength and
its own gain-by-feature-size graph. Band 2 invert changes only its neutral-grey raster
to `1 - layer`, not band 1 or the corrected photograph. Layer blur, edge, tau and
maximum EV remain shared. Disabled bands skip analysis.

Layer blur is Gaussian sigma **0-20 px at S181**, step 0.1, default 0; full-resolution
sigma is value * S / 181 and preview sigma also uses view scale. It never blurs the mask.
Tau's slider is 0.01-0.4, step 0.01; positive legacy values such as default 1 retain
their actual readout/request value until moved. Lower tau suppresses large deviations;
edge instead changes guided-filter smoothing.

Diagnostic band panes are **always exaggerated x8 about neutral 0.5**:
`clip(0.5 + (layer - 0.5) * 8)`, also after masking for "+ mask".
Band 1 routes to `layerx` / `layermx`, band 2 to `layer2x` / `layer2mx`.
No toggle remains; obsolete browser storage cannot turn it off. Result, Combine's
D&B result, processing, Save/export and sent layers remain actual strength.
Two-band compositing quantizes RGB16 layers/PNG8 masks for native agreement; the
original single-band path keeps its legacy calculation.

## Frequency separation, Blur and Hue

`frequency_separation` provides Gaussian, Median and Median Fast Color/Detail.
Color is ordinary full-image filtering; Detail is `(source - Color) / 2 + 0.5`.
Unmasked Color plus Linear Light Detail reconstructs the source within RGB16 rounding.
Core separation has no off switch. `frequency.on` controls only additional Blur.

Radius calibration defaults 6 px at S181, slider 0.5-30, step 0.1.
Actual full-image radius is rounded calibration * S / 181, clamped 1-100.
Blur is 100-500% of that rounded radius (default 200), up to 500 px.
Gaussian uses sigma; Median uses square radius with float medians internally quantized.
Median Fast uses an optimized uniformly quantized median, not identical output to Median.
Preview scales radii; final outputs stay full-resolution.

Optional Blur filters Color using normalized skin-weighted Gaussian support, not
black premultiplication; no support retains Color. Strength 0-100 controls layer opacity.
Skin mask off uses whole-image support and sends Blur unmasked for later painting
in per-layer export mode. Default folder mode masks the whole SkinTools stack.
Turning Blur off skips its calculation/encoding/import but retains Color/Detail.

Skintone is one masked Hue Color Lookup between low-frequency effects and Detail.
Hue centre/width/softness and amount persist; off skips estimation/LUT/correction.
The 33-cube LUT is inline, trilinear, dither off; neutral pixels are protected.
Source must be opaque with supported finite SDR samples; missing ICC/invalid samples
fail explicitly. Skin-weighted additional filters cannot undo colour mixing already
introduced by the ordinary Color split. No native-FS test button/HTTP route remains.

## Directional Blur: geometry, effective selections and overlap

`directional_blur.py` owns eight limb selections plus torso. Upper legs are hip->knee
(COCO 11->13 / 12->14); lower legs knee->ankle (13->15 / 14->16); upper arms
shoulder->elbow (5->7 / 6->8); forearms elbow->wrist (7->9 / 8->10).
Four full-width symmetric rows put anatomical right on viewer left and anatomical left
on viewer right for camera-facing correspondence. IDs/meaning stay anatomical.
Directionality is off by default; legacy `left/right` upper legs default selected,
the six additional limbs and torso default off. No extra pose inference on edits.

Coordinates must be finite, in-image and nondegenerate. Low/absent confidence scores
do not prohibit valid geometry. Requested preset selections remain unchanged.
`effective_settings` makes a per-image copy and catches only typed `GeometryUnavailable`,
skipping unavailable selected limbs/torso. A wholly missing selection bypasses Directional,
omits its raster/mask/native ingredient and leaves FS/Combine/Save/Send usable.
Grey disabled checked selectors retain requested values; groups with no usable selected
side hide their controls. Later usable geometry restores the selection automatically.
Tooltips explain missing geometry. Genuine settings, safe extent, malformed data and
finite-mask errors still propagate; no broad catch or guessed geometry is used.
Native shared opacity depends only on usable groups, not unavailable preset strengths.

Each pair (`upper_arm`, `forearm`, `upper_leg`, `lower_leg`) and torso owns Distance,
Width, Taper, Strength, Feather, Start and End. Missing nested fields migrate old
global values into every group, preserving legacy settings/output. Deep preset/request
copies avoid accidental mutation. Pair controls hide when off/unavailable, not just busy;
selected usable groups remain visible but disabled during work.

Limb defaults: Distance 30, Width 100, Feather 3 px at S181; Strength 100%, Taper 0%,
Start 0%, End 100%. Bounds: Distance 0-300, Width 1-1000, Feather 0-50,
Strength 0-100, Taper 0-90, Start 0-99, End 1-100 with at least 1% separation.
Width is full thickness **perpendicular to the joint-to-joint line**, with rounded caps.
Taper narrows toward the adjusted distal end. Start/End move along the anatomical axis,
independently of motion distance. Legacy Length <=100 becomes Start 0/End Length;
extensions above 100 remain an explicit error, not silently clipped.

Torso uses the convex shoulder/hip quadrilateral and motion shoulder midpoint->hip
midpoint. Width **1-200%**, default 100%, covers the whole detected box at default;
smaller widths narrow around its centreline. Taper defaults 0 and narrows toward hips.
Start/End crop that box along its axis. It is not a narrow capsule and has no rounded caps.
Crossed/degenerate/nonfinite/outside geometry is unavailable.

Distance is centred, rounded to a symmetric odd kernel. Scaled safe limits remain
Distance 2000, limb Width 8000, Feather 500, region axis 16000 pixels.
Filtering uses bounded union ROIs, globally anchored rotation and chunked masks.
Sampling is motion(base * skin) / motion(skin), identical transforms/kernels for both;
zero-weight clothing contributes nothing, <=1e-6 support keeps the base.
Final region coverage intersects skin once.

All usable regions produce **one RGB16 raster and one editable mask**. Equal Strength
keeps full-strength pixels plus common native opacity. Mixed strengths bake each group's
relative delta against the same base into opacity-100 pixels; overlaps use a normalized
feather-weighted average, not sequential/additive blur. Zero-strength regions skip motion
but contribute unchanged base to that average. Equal Feather retains Gaussian(union)
legacy coverage; different Feather uses max(individually feathered regions).

## Combine and output contracts

Combine reuses current FS/D&B/shared source/settings/mask, with no duplicate engine.
FS mix and D&B mix are 0-100%, default 100 each. First blend Original->FS result,
then apply original-derived masked Soft Light bands to that base with D&B mix.
Right FS result and D&B result are configured **before** mix, including when mix is zero;
preview computes each ingredient once. Final Save/Send skip zero-mix work.
Mix/settings/source/pose changes invalidate the bounded mode preview.

PhotoCraft FS/D&B/Combine expose **Send Result** (flattened corrected RGB16 Normal layer)
and **Send Layers** (editable ingredients). Skin Mask/Crop retain only Send Result.
Every layered skin send creates one **SkinTools** folder, top-down:

1. Enabled D&B band 2, then band 1, Soft Light.
2. Detail, unmasked Linear Light.
3. Enabled Hue/Skintone adjustment.
4. Enabled Directional Blur, Normal.
5. Enabled ordinary Blur.
6. Color, unmasked Normal.

Global `mask_placement` in Settings & Info chooses `folder` (default, including
existing config migration) or `layers`. Folder mode attaches one shared skin mask
to SkinTools, never its ingredients; an empty mask hides the folder. Layers mode
restores the previous per-ingredient skin/Directional/D&B masks and optional Blur
mask, leaving Color/Detail unmasked. Names/order/blends/opacity are unchanged.
Folder masking intentionally affects the complete stack rather than individual
ingredient regions. Flattened results, standalone Skin Mask and Crop are unaffected.

FS-only omits D&B; D&B-only contains only enabled bands and is **Pass Through**, so
Soft Light acts on the destination below it. FS/Combine folders are Normal because
Color supplies their opaque foundation. Each folder is assembled off-document and
copied once, not separate FS/D&B folders. A zero-contribution editable send is refused.
Final insertion uses non-retried command admission; a lost reply reports uncertainty
and asks to inspect the destination before retrying. Scratch/docs/files are cleaned,
including TIFF band files; cleanup errors remain visible.

Combine editable FS mix interpolates Color/Blur/Directional rasters against Original,
Detail against neutral and Hue amount by mix, retaining masks and relative opacities.
This is an editable approximation: nonlinear Hue, clipping and quantization can differ
from the flattened photograph. Exact cross-output parity was explicitly deprioritized;
**Send Result** is the authoritative flattened calculation. No standalone layered format
is introduced.

Combine's separate collapsible BATCH PROCESSING panel accepts one input folder's direct
image children or selected files from that folder (existing JPEG/PNG/TIFF/WebP support).
One Choose source button opens a native Folder/Images mode choice followed by the
appropriate chooser; no manual path boxes remain. Source selection requires the desktop.
Selection lists direct images immediately and displays a count for both folder/files.
The shared workflow-actions row places Start Batch next to Choose source; Cancel reuses
Crop's red cancel treatment from global CSS. Top batch statuses are concise and use the
existing success checkmark; while running they show `Batch processing... (n/total)`
after each photo. Details go to the log and calculation timings page.
Completion/cancellation statuses include total backend runtime in seconds, one decimal.
Native prompts reuse the owned-origin chooser bridge. Batch does
not run Crop or contact PhotoCraft. It snapshots all ingredient/mix settings, independently
loads/analyzes each image for S/masks/pose, and scales calibrated FS radii per image.
Other settings, including Hue Center, stay fixed. Missing detected S or invalid images
are per-item failures; later items continue. Editor source, previews and document provenance
are not replaced. Scoped D&B colour mode leaves editor/background-mask colour unchanged.

`/api/batch/images` validates/list-selects direct sources; same-origin JSON `/api/batch`
runs under the existing processing lock/lifecycle work admission. The owned proxy permits
long batches without the ordinary 900-second request timeout. Progress snapshots include
per-item pending/running/success/failed states. A pinned, exclusively numbered
`shpcombine_batch_NNN` input subfolder holds RGB16 flattened PNG/TIFF results named
`<source-stem>_NNN.png` (or `.tiff`), with the same batch-folder ordinal for every image, and one
`preset.json`. Shared settings appear once at the top level; `batch.items` maps source,
status/errors, independent S/analysis/FS radii and output filename. The owned preset is
atomically updated after each item and refuses external changes. Exclusive image writes,
directory identity checks and failed-write cleanup prevent source/output overwrites.
Same-stem output collisions fail the later item explicitly; no per-item renumbering.
No symlink inputs or nested image folders are processed. Single-image Save/Send are unchanged.
Same-origin `/api/batch/cancel` bypasses the processing lock and cancels only its active
progress token. Cancellation checks safe boundaries between loading, analysis and
compositing/saving: saved outputs remain success; unsaved/current and pending items become
cancelled, persisted to the single manifest. Existing inference/filter work is not killed.

All native RGB16 scratch data carries captured ICC without altering numeric samples;
masks remain untagged PNG8. Repeat Get after destination size/profile/replacement changes.
PhotoCraft metadata does not prove document incarnation or exact ICC identity, an accepted
limitation. FS/Combine/flattened sender require captured ICC; legacy low-level D&B/mask
paths retain their safe profile-export fallback. Tools never changes the target profile.

Local Send Result follows load-time provenance, exclusively creates a numbered file
beside the source and never overwrites or silently saves a disconnected PC exchange file.
Suffixes: `_shpdnb_`, `_shpfs_`, `_shpcombine_` are RGB16 PNG/TIFF with global
compression/optional opaque-alpha settings and appropriate
processing/source ICC; `_shpskinmask_` grayscale8; `_shpcrop_` selected RGB8 final canvas
with inherited sRGB conversion and no new ICC guarantee. Standalone Save is separate:
D&B band/mask/settings bundle; FS ingredients/Hue cube/masks/result/settings; Combine
flattened `result.png`/`result.tiff` plus `settings.json`; Skin Mask mask/settings.
The globals also govern standalone Save's flattened results (D&B now RGB16 rather than
JPEG), not ingredient layers, masks or Crop. Batch captures globals once and records
them under `batch.output_settings`, separate from module preset fields. Parallel encoding
still applies to supported multi-layer transfers; batch remains sequential.

## PhotoCraft export inbox

Crop independently watches `/home/stef/shp-photocraft-tools/watchfolder_crop` while its
service runs. Validated inbox/capture-target helpers now live in shared/watch_folder.py
(no SkinTools/model dependency in Crop). Crop prepares RGB/preview, checks target/size
before publishing, then captures PhotoCraft provenance and cleans the unchanged input.
UI uses xLoaded and source/origin-validated shp-crop-watch-loaded to select Crop;
failed imports never switch. Crop watch work announces busy to the shell, blocks
competing imports, and waits for Skin Tools navigation locks. Desktop monitor polls both
running services, with independent wake-token deduplication. No stopped module is
automatically started; enable Crop in tray first.
Both inboxes must already exist: installer/service startup does not create them.
Missing-directory status is explicit. They remain fixed Linux paths; no portable
path configuration has been implemented. Crop's pending hint defers during its own
work; Skin Tools navigation locks defer cross-module imports in the shared UI.
Backend locks remain per service, not a global atomic processing lock.

The D&B service owns a `WatchFolder` for the explicit
`/home/stef/shp-photocraft-tools/watchfolder` path. Its connected UI polls every three
seconds when ready/idle; direct regular PNGs require two unchanged seconds plus complete
PNG chunk/CRC/IEND validation. Directory descriptors and file-version checks pin the
input, and decoding uses an exclusive app-owned `ROOT/inbox/watch-*/<filename>` snapshot.
No arbitrary source path is accepted by watch API requests.
The desktop controller's existing monitor also polls this backend status route while
D&B is running/idle, independently of any WebUI polling. Stable PNG validation occurs
in service status before ready is reported. A new ready token presents the existing
window once on the GTK main loop; stale epochs and shutdown/control operations cannot
reveal it. Showing the window resumes the normal no-dialog UI import. Tray-active
requires the controller; a supervisor-only process does not launch a new GUI.

Same-origin POST load automatically captures the active PhotoCraft document index/name plus
`document.inspect` id/revision/width/height at processing time; there is no confirmation.
Keep the exporting document active: same-size unrelated exports cannot be distinguished
without PNG provenance metadata. Older PhotoCraft APIs without an inspect `id` use session index/name/path
as the identity, with inspect name/path consistency and before/after revision checks.
Load rechecks the captured target before/after independent analysis and size
checks before publishing editor state/PhotoCraft provenance. It then uses applyLoaded,
Hue Center and normal preview apply. Only successful load/association permits identity-
checked inbox unlink. Successful watch loads switch the iframe mode and shell tab to Skin Mask
via a source/origin-checked internal message that bypasses user navigation locking;
failed/invalid loads never send it. Failure retains the original, version changes restart
stability waiting, and cleanup errors surface without reloading the same version.
Invalid unchanged files are suppressed until changed/re-exported (or service restart).
Association failures retry only on a changed target identity/revision/dimensions;
missing/temporarily uninspectable targets retry automatically without prompting.

There are no watcher threads/subprocesses. Actual imports run inside the normal owner/
lifetime admission and image-processing lock; `main` closes the watcher on exit.
No runtime/launcher changes are needed except the user's Tools restart to load new code.
The watch folder is Git-ignored; never add exported inbox PNGs to a commit.

## Mask cache, resource measurements and validation boundaries

Preview cache retains one latest entry per mode within **192 MiB**, keyed by source
generation, region/scale, shared mask and mode settings; requested Directional settings
and normalized pose coordinates remain in keys. New loads/landmarks invalidate entries.
Cache restoration is explicitly logged, not timed as fresh processing.

Full mask cache has one immutable final mask/optional structure entry within **256 MiB**.
Source/component hashes and effective mask/S/profile identity prevent stale reuse;
FS/Hue/D&B band/mix-only edits reuse it. No full-resolution result/disk cache exists.
Default-on precache (Settings & Info) uses one worker after **600 ms** settled
preview; stale/over-budget jobs are discarded. Checkbox is a local preference, not preset.
Send waits for matching work or computes its correct mask. Status cross/spinner/check
reflects the actual retained cache, not just job completion. Temporary working memory
can greatly exceed either retention cap.

Historical measurements below are host/fixture-specific, not guarantees for portraits,
fresh machines, live UI or the new combined stack:

| Measurement | Result / boundaries |
|---|---|
| Synthetic 32.7 MP FS transfer, CLI 0.18 | Encoding/import/assembly only: default compressed RGBA PNG parallel 9.65 s vs serial 14.16 s; uncompressed RGB TIFF parallel 5.47 s. Excludes separation/load/analysis. |
| Subsequent **live user** FS sends | 11-13 s across tested transfer choices, no meaningful TIFF speedup; two sends about 1 GB PSD. Live observation takes precedence over transfer microbenchmarks. |
| Synthetic 32.7 MP full warm-mask FS Send | Gaussian 22.04 s serial ->14.25 s warm optimized; Median 54.35->46.39 s. CLI, not desktop; excludes load/analysis/export verification. |
| Synthetic radius-15 full warm Send | Median 28.86 s vs Median Fast 8.74 s, two runs each; different numeric median output, not portrait visual approval. |
| Synthetic 6.3 MP Directional only | Two legs 0.133 s/307.5 MiB; eight limbs 1.484 s/614.6 MiB; nine-region equal 1.637 s/710.7 MiB vs mixed controls 1.773 s/709.3 MiB. No encoding/import/inference, not full pipeline. |
| Forced precache overlap, synthetic 1600 square | FS preview 1.07->1.28 s, D&B 0.73->0.90 s; Tools peak RSS 1.53->2.83 GiB. Production debounces and allows opt-out. |

Automated coverage uses synthetic CPU inputs, stub detections/services, temporary ports/
data/settings/exchange and isolated stdio `photocraft-cli`, never the live desktop documents.
Tests cover masks/profiles/RGB16, per-group overlaps/geometry, unavailable preset recovery,
native folder topology/flattened pixels/lost replies/TIFF cleanup, Combine before/after mix,
cache invalidation, shared presets and actual Firefox pointer/keyboard/responsive styles.
This publication's **prototype-free snapshot passed 270 isolated tests (one optional
desktop smoke test skipped)** via `tests/run.py`, including the actual Firefox fixtures
and isolated PhotoCraft stdio tests. Legacy layered-send fixtures now call Send Layers;
the existing stopped-module test asserts its documented 409 `module_stopped` response
rather than the obsolete 503 expectation. No supervisor behavior changed.
`uv build` produced wheel and source distributions. Package checks verify both UIs,
shared resources, shell, native helper and entrypoints; the seam node is source-release-only.
Tests/build use the clean snapshot, not dirty prototype imports. Optional
`SHP_DESKTOP_SMOKE=1` real GTK/WebKit tests require a graphical/tray host and explicit
authorization; fresh-machine setup, GPU inference and live-document activation were
not performed during publication.

## Crop, owned lifecycle and deployment invariants

Crop preserves signed ratio/free geometry, wheel/pan/result selection, incremental 1/2/3
variations and Cancel retaining finished results. Positive margins are capped at 999
**original** pixels per side (`SHPC_LIMIT` can lower), negative cropping unrestricted.
FLUX.2 remains default/legacy; FLUX.1 Fill has independent guidance/steps/megapixels/
feather/model/upscaler settings and always corrected colour/seam/paste-back pathway.
CPU/default text encoding is a saved choice, not a VRAM-fit promise.
Free Comfy memory refuses running/pending queue work; success requests asynchronous
unload, not measured reclaimed memory. No inference is needed for regression fixtures.

The top-level **Patch Fill** tab reuses the FLUX.1 Fill graph and Comfy client/lifecycle,
with separate processing settings/presets and without changing expansion's saved method.
`build_patch_graph` replaces outpaint padding with an uploaded full-resolution mask.
`patch_bounds` derives one all-stroke nonzero-mask bounding rectangle, with per-axis
padding of max(64 source pixels, ceil(25% of painted extent)) clipped to the source.
Patch-only `patch_context` (integer 0-100, default 100) expands those bounds linearly
toward the full source; integer rounding expands outward so support is never clipped.
Source/mask upload uses that exact region. Native Fill applies megapixels/16-pixel
alignment, colour matching, optional upscaling and seam correction to the region,
then returns its original pixel size. Full-frame endpoint keeps the old graph/input
behavior. `patch_variations` pastes the regional masked result/layer at original
coordinates in a full-size canvas; all context-only and unpainted source pixels
remain untouched. Feather alpha is calculated on the full-source mask before crop.
At fixed MP, tighter context improves local sampling density, not guaranteed speed.
The browser stores paint/erase alpha in a source-sized canvas and uses the existing
image-to-canvas transform for pointer coordinates (wheel zoom, Space+drag pan).
The pointer-transparent `#xBrushCursor` overlay uses source brush diameter times
the current view scale in CSS pixels, independent of canvas DPR; it is shared by
Paint/Erase and hidden outside the source, in other views and during busy work.
Mode switches retain source/mask/selected preview and per-mode source view transforms;
`xLoaded` clears the mask for normal and watch imports.
`/api/run` requires a matching source sequence and nonempty same-size PNG mask for
`mode:"patch"`; omitted mode retains expansion compatibility.

`patch_variations` publishes incrementally through the existing job/selection/cancel
routes. The authoritative local composite feathers inward only and rejects mismatched
Comfy dimensions; zero painted-mask pixels remain exactly the loaded RGB8 sRGB source,
not the original file's high-depth/ICC samples. Keep raw generated RGB plus the same
alpha in the transfer layer to avoid double feathering. `Bridge.send_patch` uses the
existing identity/size-checked layer transfer without `image.crop`; local Send Result
keeps exclusive `_shpcrop_NNN.png` output and existing provenance checks.
`tests/test_patch_fill.py` covers graph/masks/exact outside pixels, context bounds/
monotonicity/endpoints/edge and disconnected strokes, region coordinate roundtrips, API validation,
partial cancellation/failure, local saves, separate persistence and no-resize PhotoCraft insertion.
`test_status_layout` exercises real paint/erase/zoom/mode and busy controls in an
isolated Firefox page, plus actual shell/iframe mode acknowledgements, stop/start
visibility, retained source/mask/preview and Crop-watch routing. No user's image/inbox or live GPU/Comfy inference was used;
the installed app must be restarted by the user to load Python changes.

Crop retains `settings.json` and `presets.json`; Patch Fill uses `patch-settings.json`
and `patch-presets.json` in the same DATA directory. Mode-aware settings/preset routes
default to expand for compatibility; the browser sends `mode` explicitly.
Initialization copies existing Fill processing values and named presets once, before
either mode edits them, without rewriting the legacy files. Patch presets contain only
Fill keys, prompt, context area and fixed method. Old Patch settings/presets default context
to 100; Crop settings/presets do not store or accept the Patch-only control.
Subsequent edits/reset/load/delete are independent;
Factory settings reset to defaults, not the copied values. Prompts are persisted per
mode, variation count uses separate browser keys. Text-encoder CPU/default placement
remains shared in the original settings file and is excluded from new presets and all
preset loads/resets (legacy raw files stay readable/unchanged). Comfy URL, owned runtime,
queue and memory release remain shared; no duplicate model server was introduced.

Supervisor owns only identity-verified children/capabilities; no adopting/killing unrelated
servers. Exact loopback Host, same-origin JSON, allowlists and revision/instance guards
protect controls. Mounted frames preserve view state; stopping removes only that module.
All four skin tabs represent one service. Startup preferences are strictly persisted;
manual Start does not silently enable startup. Parent-loss/shutdown drains active work.
Owner-only capabilities are never exposed through the fixed module proxy.

Native window X hides to tray; relaunch shows the same window. No tray host keeps an
accessible window. Quit/Restart recheck busy/unsent work and other leases. Native acknowledged
Quit starts draining before lease release; normal restart waits for old identities.
Explicit Force Restart pins only owned Linux session members with PID descriptors;
graceful/TERM/KILL escalation never targets PhotoCraft or external Comfy.
Partial cleanup blocks duplicate replacement and reports actionable errors.
Browser leases use 20 s polls/90 s expiry/15 s last-close grace; desktop keeps its own
lease while hidden. No automatic unsaved recovery is implemented.
Wayland placement is compositor-controlled; normal window sizes persist atomically.
Default native size 1399x949, WebView minimum 363x626. Native notifications are a separate
non-expanding row, not an overlay blocking shell tabs; persistent failures retain controls.

Optional managed Comfy uses the chosen checkout's existing venv/models/nodes with isolated
Tools user/input/output/temp and dedicated non-8188 port. Listener inode/child ownership and
real queue are verified. Crop startup starts it; stopping Crop alone does not stop it.
Whole-Tools shutdown drains only the owned child; unreadable established queues fail closed.
Tools neither installs nor auto-starts PhotoCraft for reachability status.

Fresh setup requires Python 3.13/uv, root lockfile, external weights/nodes and optional
CUDA 13/cuDNN plus NVIDIA driver. Full CPU-only analysis is not promised: Wholebody requests
CUDA. Native helper uses system GI, not uv ML Python. Models/ExifTool/Comfy paths are explicit;
manual model hashes and offline pose-cache preparation are in MODELS.md.
Installer is distinct/idempotent and refuses differing desktop assets; no silent cutover.
Module data/env aliases and preset formats remain compatible. Never share writable
production data/ports/token exchange for side-by-side validation.
