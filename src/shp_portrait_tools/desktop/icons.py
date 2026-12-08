"""The app icon: the aperture-and-portrait logo (portrait-icon.svg), in white ink for dark backgrounds or black ink
for light ones. The same artwork is in desktop/shp-photocraft-tools{,-tray}.svg for the Linux installer."""

import re
import sys
from functools import lru_cache
from pathlib import Path

ARTWORK = Path(__file__).with_name("portrait-icon.svg")
INKS = {"white": (255, 255, 255), "black": (0, 0, 0)}
SUPERSAMPLE = 4


def artwork_path():
    """The logo's even-odd path data (1024 x 1024 box)."""
    return re.search(r'\sd="([^"]+)"', ARTWORK.read_text(encoding="utf-8")).group(1)


@lru_cache(maxsize=None)
def _subpaths():
    return [[float(v) for v in part.split()] for part in re.findall(r"M([^MZ]+)Z", artwork_path())]


@lru_cache(maxsize=16)
def _coverage(size):
    """Anti-aliased coverage (mode L) of the even-odd artwork at size x size."""
    from PIL import Image, ImageChops, ImageDraw
    big = size * SUPERSAMPLE
    k = big / 1024
    acc = Image.new("1", (big, big), 0)
    for values in _subpaths():
        layer = Image.new("1", (big, big), 0)
        ImageDraw.Draw(layer).polygon([(x * k, y * k) for x, y in zip(values[::2], values[1::2])], fill=1)
        acc = ImageChops.logical_xor(acc, layer)
    return acc.convert("L").resize((size, size), Image.Resampling.LANCZOS)


def icon_image(*, ink="white", size=256):
    """The logo in `ink` ("white" for dark backgrounds, "black" for light ones) on a transparent square."""
    from PIL import Image
    image = Image.new("RGBA", (size, size), (*INKS[ink], 0))
    image.putalpha(_coverage(size))
    return image


def system_ink():
    """The ink that shows on the taskbar and tray: black when Windows uses its light system theme, else white."""
    if sys.platform != "win32":
        return "white"
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            light = winreg.QueryValueEx(key, "SystemUsesLightTheme")[0]
    except OSError:
        return "white"
    return "black" if light else "white"


PANEL_ICONS = {"light": "white", "dark": "black"}  # file -> ink; light.png is shown on Photoshop's dark themes


def panel_icon_images():
    """The Skin Tools Connector panel icons (plugins/photoshop/icons): the logo at 23 and 46 px, white ink for
    Photoshop's dark themes and black ink for its light themes."""
    return {f"{name}{suffix}.png": icon_image(ink=ink, size=size)
            for name, ink in PANEL_ICONS.items() for suffix, size in (("", 23), ("@2x", 46))}


def write_panel_icons(folder):
    folder = Path(folder)
    for name, image in panel_icon_images().items():
        image.save(folder / name, optimize=True)


ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def write_icon(path, ink=None):
    """A multi-size .ico in `ink` (default: the system theme's, see system_ink). Each size is drawn from the
    artwork, not scaled from 256 px."""
    from PIL import Image
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ink = ink or system_ink()
    frames = [icon_image(ink=ink, size=s) for s in ICO_SIZES]
    # WinForms/System.Drawing can misread PNG-compressed ICO frames; use native DIB frames.
    frames[-1].save(path, format="ICO", bitmap_format="bmp", sizes=[(s, s) for s in ICO_SIZES],
                    append_images=frames[:-1])
    return ink
