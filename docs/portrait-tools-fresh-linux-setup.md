# Install and update SHP Portrait Tools on Linux (Fedora)

**Setup guide - checked against the code on 25 December 2026**

The commands are for **Fedora Workstation** (GNOME); notes for Debian/Ubuntu are included. Fedora with GNOME
(Wayland) and an NVIDIA GPU is the only Linux setup Tools has been used on.

What has and has not been tried on Linux:

- The app itself (window, tray, file pickers, Get Image from PhotoCraft) was checked live on Fedora on
  21 November 2026, installed from a checkout.
- The installer was run on 25 December 2026 as a fresh install on Fedora 45 (Tools with PhotoCraft 0.24.6), and in
  Ubuntu under Windows (WSL) as an install and an update. Updating on Fedora has not been recorded yet.

**AI Fill** (Crop & Expand, Patch Fill) is a separate app with its own setup:
[SHP AI Fill](https://github.com/stefhartog/shp-ai-fill).

## 1. What you need

| Part | Notes |
| --- | --- |
| 64-bit x86 Linux with a desktop session | |
| NVIDIA GPU with at least 8 GB of memory | RTX 20 series or newer: CUDA 13 no longer supports the GTX 900/10 series, even with 8 GB or more. AMD, Intel and CPU-only are not supported. |
| NVIDIA driver 580 or newer | Step 2. Tools brings its own CUDA 13/cuDNN libraries, not the driver. |
| Internet access and several GB of disk space | Python packages and models are downloaded. |
| PhotoCraft | Optional, for Get Image and Send Layers. |
| ExifTool and Perl | Optional, for Sony autofocus-point subject selection. |

## 2. Install the NVIDIA driver (Fedora)

Skip this if `nvidia-smi` already lists your GPU with driver 580 or newer.

These steps follow RPM Fusion's own [NVIDIA](https://rpmfusion.org/Howto/NVIDIA) and
[Configuration](https://rpmfusion.org/Configuration) pages; look there if something differs.

> **Secure Boot:** if it is on, do RPM Fusion's [Secure Boot steps](https://rpmfusion.org/Howto/Secure%20Boot)
> **before** installing the driver, or turn it off. Otherwise the driver cannot load and the screen can stay blank.

1. Update Fedora, then restart if a new kernel was installed:

   ```sh
   sudo dnf update
   ```

2. Enable RPM Fusion:

   ```sh
   sudo dnf install https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-$(rpm -E %fedora).noarch.rpm
   ```

3. Install the driver and its CUDA part (which `nvidia-smi` needs):

   ```sh
   sudo dnf install akmod-nvidia xorg-x11-drv-nvidia-cuda
   ```

4. **Wait for the driver module to build** (up to about 5 minutes) before restarting. It is ready when this prints
   a version number instead of "Module nvidia not found":

   ```sh
   modinfo -F version nvidia
   ```

5. Restart, then check:

   ```sh
   nvidia-smi
   ```

   It should list your GPU and a driver version of 580 or newer.

On Debian/Ubuntu, install the current NVIDIA driver with your distribution's own tool, restart and run the same check.

## 3. Install the small system tools

Fedora:

```sh
sudo dnf install curl tar xdg-user-dirs desktop-file-utils gnome-shell-extension-appindicator
```

Debian/Ubuntu:

```sh
sudo apt install curl tar xdg-user-dirs desktop-file-utils gnome-shell-extension-appindicator
```

The last package gives GNOME a tray, which it does not have by default. **Log out and in**, then enable
AppIndicator in the Extensions app. KDE and most other desktops have a tray already; leave that package out there.
Without a tray Tools still works, but closing the window asks to quit instead of hiding.

No other desktop packages are needed: the window (Qt WebEngine) is installed with Tools' own Python environment.

## 4. Install Tools

```sh
curl -LsSf https://github.com/stefhartog/shp-portrait-tools/releases/latest/download/install.sh | sh
```

Run it as yourself, without `sudo`. It checks the GPU and driver, installs [uv](https://docs.astral.sh/uv/) if
needed, downloads the **latest release**, installs Python 3.13 and the dependencies, downloads and verifies the
models, adds the app-menu and Desktop launchers and starts Tools. The first run downloads a few GB.

To pass options, add them after `sh -s --`:

```sh
curl -LsSf https://github.com/stefhartog/shp-portrait-tools/releases/latest/download/install.sh | sh -s -- --no-launch
```

| Option | Effect |
| --- | --- |
| `--version v0.3.0` | Install a specific release |
| `--install-dir DIR` | Install the app in another folder |
| `--exiftool PATH` | Use this ExifTool |
| `--no-launch` | Do not start Tools at the end |
| `--sam3-mask`, `--no-sam3-mask` | Add or skip the [SAM 3 skin mask](#sam-3-skin-mask-recommended) without asking (newer than v0.3.0) |
| `--no-photocraft` | Do not change PhotoCraft's settings (see [step 8](#8-optional-connect-photocraft); newer than v0.3.0) |

### SAM 3 skin mask (recommended)

Installers newer than v0.3.0 ask whether to add it. It finds skin much better than the Classic mask: lace, swimsuits,
turned heads and tattoos. It needs about 12 GB more disk space and a GPU with 12 GB of memory or more (advised). Before
you start:

1. Make a free account at [huggingface.co](https://huggingface.co) and accept the licence on the
   [SAM 3 page](https://huggingface.co/facebook/sam3).
2. Create a **read** token under **Settings > Access Tokens**. The installer asks for it after installing the packages.

If something fails, Tools still installs and uses the Classic mask; run the installer again to retry. If you said no,
add it later with `--sam3-mask`. Details and licences: [MODELS.md](../MODELS.md#sam-3-skin-mask-birefnet--sapiens2--sam-3).

Now try [one picture](#7-try-one-picture).

## 5. Alternative: install from a checkout

Use this for development, for changes that are not in a release yet, or if the installer fails. It also needs Git
(`sudo dnf install git`) and [uv](https://docs.astral.sh/uv/getting-started/installation/):

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal so `uv` is found, then:

```sh
git clone https://github.com/stefhartog/shp-portrait-tools.git "$HOME/shp-portrait-tools"
cd "$HOME/shp-portrait-tools"
uv python install 3.13
uv sync --locked --extra gpu
uv run --no-sync python -m shp_portrait_tools.fetch_models
uv run --no-sync python scripts/install_desktop.py --models "$HOME/.local/share/shp-portrait-tools/skin/models"
```

Add `--exiftool /path/to/exiftool` to the last command if you use ExifTool. Keep the folder: the launcher runs Tools
from it. The last command should end without a "Desktop window runtime unavailable" warning. Start Tools from the
app menu, or with:

```sh
"$HOME/.local/bin/shp-photocraft-tools"
```

The launcher files keep the app's older `shp-photocraft-tools` name; that is expected.

Use either the installer or a checkout, not both: they write the same launcher files, and the second one is refused
until you move the first one's files away.

## 6. Update

First save or send your work and choose **Quit Tools** in the tray menu. Closing the window is not enough.

**Installed with the one command:** run the same command again.

```sh
curl -LsSf https://github.com/stefhartog/shp-portrait-tools/releases/latest/download/install.sh | sh
```

If you used `--install-dir`, give it again.

**Installed from a checkout:**

```sh
cd "$HOME/shp-portrait-tools"
git pull --ff-only
uv sync --locked --extra gpu
uv run --no-sync python -m shp_portrait_tools.fetch_models
```

Then start Tools again. The launcher already points to this folder, so it needs no reinstall.

Settings, presets and models are kept either way. Which release the installer last installed is written in
`~/.local/share/shp-portrait-tools-app/.shp-portrait-tools-install`.

Your `launcher.json` (PhotoCraft connection, ExifTool, **Load on startup**) is kept too. Only the **v0.2.0** installer
stops on a changed one, with "Refusing to overwrite an existing different file". The app itself has been updated by then
and your file is left alone, so just start Tools from the app menu. Do not delete `launcher.json`; it holds your
settings.

## 7. Try one picture

1. Start **SHP Portrait Tools** from the app menu. A Desktop shortcut may need right-click **Allow Launching** first.
   The window shows a short status page, then Skin Tools with its tabs: Skin Mask, FS & Tone, Dodge & Burn, Combine
   and Settings & Info.
2. In **Settings & Info**, set the connection to **Standalone**.
3. Click **Get Image** and choose a portrait. Wait for the analysis.
4. Look at the mask, then try **FS & Tone**, **Dodge & Burn** and **Combine**; they share the one picture.
5. Click **Send Result**. It saves a numbered result beside the original and never overwrites. (The **Save** beside
   the preset menu saves settings, not the picture.)

Closing the window hides it to the tray. Use the tray's **Show Tools** to bring it back and **Quit Tools** to stop
everything. Unsent previews are not kept.

## 8. Optional: connect PhotoCraft

Install a native PhotoCraft (the `.rpm` from the PhotoCraft releases page on Fedora, the `.deb` on Debian/Ubuntu),
not the Flatpak: Tools looks for PhotoCraft's settings in `~/.config/photocraft`, and the Flatpak's sandbox keeps
them elsewhere.

**PhotoCraft 0.24.1 or newer, with Tools v0.3.0 or newer:** no special launch and no `launcher.json` changes.

1. **Let PhotoCraft accept agents.** A fresh PhotoCraft does not, and its Preferences cannot turn it on. The Tools
   installer does this if PhotoCraft has been started once and is closed (installers newer than v0.3.0). Otherwise
   quit PhotoCraft and run:

   ```sh
   ~/.local/share/shp-portrait-tools-app/.venv/bin/python -m shp_portrait_tools.enable_photocraft_agents
   ```

   With v0.3.0, quit PhotoCraft and set `connectAgents = true` under `[integrations]` in
   `~/.config/photocraft/config.toml` yourself. In **Preferences > AI Integrations**, leave the automation read and
   write folders empty, or set both to the same folder.
2. Open a portrait in PhotoCraft.
3. In Tools, set **Settings & Info > connection** to **PhotoCraft** and click **Get Image**, then **Send Layers**.

Tools finds the open window through the `agent-connection.json` file PhotoCraft writes in its settings folder, and
exchanges files in the `SHP Skin Tools` subfolder of PhotoCraft's agent folder (by default
`Documents/ArtCraft/Agents/PhotoCraft`). SHP AI Fill can use the same window at the same time once it has its own
support for this. This route has worked live on Windows and on Fedora.

**Older PhotoCraft, or Tools v0.2.0:** start PhotoCraft with its control server on and give Tools the same settings.
See README, [Older PhotoCraft versions](../README.md#older-photocraft-versions-control-server).

The **LightCraft hand-off** (`scripts/install_editor_handoff.py`) edits PhotoCraft's and LightCraft's launchers and
has not been re-checked with the current desktop window. Leave it out of a fresh setup.

## 9. If something goes wrong

| Problem | What to do |
| --- | --- |
| "No NVIDIA driver found" | Do step 2. On Fedora, `nvidia-smi` needs `xorg-x11-drv-nvidia-cuda`. |
| `nvidia-smi` cannot reach the driver | Check `modinfo -F version nvidia`, Secure Boot, and that you restarted after the module was built. |
| The driver is too old, or the GPU has under 8 GB | Update the driver. A smaller card is not supported. |
| `uv: command not found` | Open a new terminal; uv is in `~/.local/bin`. |
| "SHP Portrait Tools is running from …" | Choose **Quit Tools** in the tray menu, then run the installer again. |
| "Refusing to overwrite …/launcher.json" (v0.2.0 only) | See [Update](#6-update). |
| "…/launcher.json is not valid JSON" | Correct the file, often a missing or extra comma, and run it again. |
| "Refusing to overwrite" another file | Usually an older or second install's launcher. Rename the named file, for example by adding `.bak`, and run it again. |
| `xdg-user-dir` or Desktop folder error | Install `xdg-user-dirs`. If Desktop resolves to your home folder, run `scripts/install_desktop.py` yourself with `--desktop-dir` and another absolute folder. |
| "Desktop window runtime unavailable" | Run the installer again (checkout: `uv sync --locked --extra gpu`). Meanwhile start `"$HOME/.local/bin/shp-photocraft-tools" --no-browser` and open `http://127.0.0.1:18760/`; a plain browser cannot open local files. |
| "Missing Linux desktop dependency: libnspr4.so" | Install it: `sudo dnf install nss nspr` (Debian/Ubuntu: `sudo apt install libnss3 libnspr4`). Desktop installs normally have it. |
| SAM 3 is not available in Settings & Info | The line under **skin mask** says what is missing. Run the installer again with `--sam3-mask`. |
| No tray icon | Enable the AppIndicator extension (step 3), then log out and in. |
| Port already in use | Another Tools may still be running; quit it from its tray. |
| PhotoCraft is not found, or "no control token" | PhotoCraft does not accept agents yet; do step 8.1. Also check that a document is open. |
| PhotoCraft exits at start with "cannot resolve automation read root" | An older tool left `PHOTOCRAFT_*` variables behind, often in `~/.config/environment.d/`. Remove that file, then log out and in. |
| Generic icon in the app menu (v0.3.0 or older) | Run `gtk-update-icon-cache -f -t ~/.local/share/icons/hicolor`, then log out and in if needed. |
| Light-coloured file dialogs | Tools uses the desktop's own file chooser; check that `xdg-desktop-portal` and your desktop's portal package are installed. |

Logs are in `~/.local/state/shp-portrait-tools/`: `skin.log` for processing, `desktop.log` for the window and
`shell.log` for the supervisor. Analysis details are in **Skin Mask > Image analysis > Log**. When asking for help,
share exact errors and versions, but remove tokens and private photo information.

## 10. Where everything is

There is no uninstall script. Quit Tools first; these are the files it uses:

| What | Where |
| --- | --- |
| App (installer) | `~/.local/share/shp-portrait-tools-app` |
| App (checkout) | the folder you cloned |
| Launcher | `~/.local/bin/shp-photocraft-tools` |
| App-menu entry | `~/.local/share/applications/shp-photocraft-tools.desktop` |
| Desktop shortcut | `shp-photocraft-tools.desktop` in your Desktop folder |
| Icons | `~/.local/share/icons/hicolor/scalable/apps/shp-photocraft-tools*.svg` |
| Settings and `launcher.json` | `~/.config/shp-portrait-tools` |
| Presets, saved data and models | `~/.local/share/shp-portrait-tools` |
| Logs | `~/.local/state/shp-portrait-tools` |
| Pose models (rtmlib cache) | `~/.cache/rtmlib` |

Removing the first six rows removes the app. Keep the settings and presets rows if you may install it again.
Folders named `shp-photocraft-tools` can also hold SHP AI Fill data and PhotoCraft control files; leave those alone
if you use either.
