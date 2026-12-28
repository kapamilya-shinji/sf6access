"""What the mod needs inside the game's Proton prefix: the .NET 10 runtime, and leave to load REFramework's dinput8.dll."""
import glob
import os
import re
import shutil
import tempfile
import zipfile

from . import files, steam

DOTNET = os.path.join("drive_c", "Program Files", "dotnet")   # where Microsoft's own installer puts it, and .NET looks
DOTNET_MAJOR = "10"
DOTNET_VERSION = "10.0.16"
NUGET = "https://api.nuget.org/v3-flatcontainer/{name}/{version}/{name}.{version}.nupkg"
# Microsoft's runtime packs: framework, package, SHA-256.
DOTNET_PACKS = (
    ("Microsoft.NETCore.App", "microsoft.netcore.app.runtime.win-x64",
     "e5ecd16b22cc7e7268a7974845e343f893749e17d60a0c5af3913401c534bcfc"),
    ("Microsoft.WindowsDesktop.App", "microsoft.windowsdesktop.app.runtime.win-x64",
     "78f2004aa778cd044cdcb0250b4d389ff12c5263eb3be856dd2db9991bd4ecb2"),
)
PACK_FOLDERS = ("runtimes/win-x64/lib/net10.0/", "runtimes/win-x64/native/")
HOSTFXR = "hostfxr.dll"

OVERRIDE_SECTION = rf"[Software\\Wine\\AppDefaults\\{steam.EXE}\\DllOverrides]"
OVERRIDE_LINE = '"dinput8"="native,builtin"'


def has_dotnet(prefix):
    root = os.path.join(prefix, DOTNET)
    return bool(glob.glob(os.path.join(glob.escape(root), "host", "fxr", DOTNET_MAJOR + ".*", HOSTFXR))) and all(
        glob.glob(os.path.join(glob.escape(root), "shared", framework, DOTNET_MAJOR + ".*", framework + ".deps.json"))
        for framework, _, _ in DOTNET_PACKS)


def install_dotnet(prefix):
    """Unpacks Microsoft's runtime packs into the layout of its installer. Returns the folders made, for uninstalling."""
    root = os.path.join(prefix, DOTNET)
    made = []
    with tempfile.TemporaryDirectory(prefix="sf6access-") as scratch:
        for framework, package, digest in DOTNET_PACKS:
            pack = os.path.join(scratch, package)
            files.download(NUGET.format(name=package, version=DOTNET_VERSION), pack, digest)
            target = os.path.join(root, "shared", framework, DOTNET_VERSION)
            shutil.rmtree(target, ignore_errors=True)
            made.append(target)
            with zipfile.ZipFile(pack) as archive:
                for name in archive.namelist():
                    folder = next((f for f in PACK_FOLDERS if name.startswith(f)), None)
                    if folder and not name.endswith("/"):
                        files.extract(archive, name, target, name[len(folder):])
        host = os.path.join(root, "host", "fxr", DOTNET_VERSION)
        os.makedirs(host, exist_ok=True)
        made.append(host)
        os.replace(os.path.join(root, "shared", DOTNET_PACKS[0][0], DOTNET_VERSION, HOSTFXR),
                   os.path.join(host, HOSTFXR))
    return made


def _split_override(text):
    """The registry text before, inside and after our section; None when the section isn't there."""
    start = text.lower().find(OVERRIDE_SECTION.lower())
    if start < 0:
        return None
    end = text.find("\n[", start)
    end = len(text) if end < 0 else end + 1
    return text[:start], text[start:end], text[end:]


def _registry(prefix):
    path = os.path.join(prefix, "user.reg")
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return path, f.read()


def _write_registry(path, text):
    temporary = path + ".sf6access"
    with open(temporary, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)
    os.replace(temporary, path)


def has_override(prefix):
    parts = _split_override(_registry(prefix)[1])
    return bool(parts and re.search(r'^"\*?dinput8"="n', parts[1], re.MULTILINE | re.IGNORECASE))


def add_override(prefix):
    """The registry form of WINEDLLOVERRIDES="dinput8=n,b", so Steam's launch options stay as they are."""
    path, text = _registry(prefix)
    parts = _split_override(text)
    if parts is None:
        text = text.rstrip("\n") + f"\n\n{OVERRIDE_SECTION}\n{OVERRIDE_LINE}\n"
    else:
        before, section, after = parts
        kept = [line for line in section.rstrip("\n").split("\n") if not line.lower().startswith('"dinput8"=')]
        text = before + "\n".join(kept + [OVERRIDE_LINE]) + "\n\n" + after
    _write_registry(path, text)


def remove_override(prefix):
    path, text = _registry(prefix)
    parts = _split_override(text)
    if parts and OVERRIDE_LINE in parts[1]:
        _write_registry(path, parts[0] + parts[1].replace(OVERRIDE_LINE + "\n", "") + parts[2])
