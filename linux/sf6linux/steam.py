"""Finds Street Fighter 6 and its Proton prefix in Steam's folders."""
import glob
import os
import re

APPID = "1364780"                       # store.steampowered.com/app/1364780
EXE = "StreetFighter6.exe"
STEAM_FOLDERS = (
    "~/.local/share/Steam",
    "~/.steam/steam",
    "~/.var/app/com.valvesoftware.Steam/.local/share/Steam",
)


def _value(text, key):
    found = re.search(rf'"{key}"\s+"((?:[^"\\]|\\.)*)"', text)
    return re.sub(r"\\(.)", r"\1", found.group(1)) if found else None


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def libraries():
    """Every Steam library, the SD card's too."""
    found = []
    for steam in STEAM_FOLDERS:
        steam = os.path.realpath(os.path.expanduser(steam))
        listing = os.path.join(steam, "steamapps", "libraryfolders.vdf")
        if not os.path.isfile(listing):
            continue
        paths = [steam] + [_value(line, "path") for line in _read(listing).splitlines() if '"path"' in line]
        for path in paths:
            path = os.path.realpath(path)
            if path not in found and os.path.isdir(os.path.join(path, "steamapps")):
                found.append(path)
    return found


def game_folder():
    for library in libraries():
        manifest = os.path.join(library, "steamapps", f"appmanifest_{APPID}.acf")
        if os.path.isfile(manifest):
            folder = os.path.join(library, "steamapps", "common", _value(_read(manifest), "installdir") or "")
            if os.path.isfile(os.path.join(folder, EXE)):
                return folder
    return None


def prefix_folder():
    """The Windows folder tree that Proton makes for the game on its first start; the newest one when there are two."""
    prefixes = [os.path.join(library, "steamapps", "compatdata", APPID, "pfx") for library in libraries()]
    prefixes = [path for path in prefixes if os.path.isfile(os.path.join(path, "user.reg"))]
    return max(prefixes, key=lambda path: os.path.getmtime(os.path.join(path, "user.reg")), default=None)


def game_running(prefix):
    """True while the game or its Wine server runs. Wine rewrites the registry as it ends, so our edit would be lost."""
    prefix = os.path.realpath(prefix)
    for folder in glob.glob("/proc/[0-9]*"):
        try:
            with open(os.path.join(folder, "cmdline"), "rb") as f:
                program = f.read().split(b"\0")[0].decode("utf-8", "replace")
            if re.split(r"[\\/]", program)[-1] == EXE:
                return True
            if os.path.basename(program).startswith("wineserver"):
                with open(os.path.join(folder, "environ"), "rb") as f:
                    for item in f.read().split(b"\0"):
                        if item.startswith(b"WINEPREFIX=") and os.path.realpath(item[11:].decode()) == prefix:
                            return True
        except OSError:
            continue
    return False
