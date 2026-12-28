"""Downloads, zip archives, and a record of what was put where so that uninstalling restores it."""
import hashlib
import json
import os
import shutil
import urllib.request

TIMEOUT = 60
CHUNK = 1 << 20


class DownloadError(Exception):
    pass


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def download(url, target, digest=None):
    request = urllib.request.Request(url, headers={"User-Agent": "sf6access-linux-installer"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response, open(target, "wb") as f:
            shutil.copyfileobj(response, f, CHUNK)
    except OSError as error:
        raise DownloadError(f"{url}: {error}") from error
    if digest and sha256(target) != digest:
        raise DownloadError(f"{url}: the file is damaged or was changed")


def extract(archive, name, root, relative):
    """Writes one zip member under root, never outside it."""
    target = os.path.normpath(os.path.join(root, relative))
    if not target.startswith(os.path.normpath(root) + os.sep):
        raise ValueError(f"unsafe path in the archive: {name}")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with archive.open(name) as source, open(target, "wb") as f:
        shutil.copyfileobj(source, f, CHUNK)
    return target


class Record:
    """record.json: files placed in the game folder (with a backup of what they replaced) and other things made."""

    def __init__(self, home):
        self.path = os.path.join(home, "record.json")
        self.backups = os.path.join(home, "backup")
        self.data = {"files": {}, "folders": [], "game": None, "prefix": None}
        if os.path.isfile(self.path):
            with open(self.path, encoding="utf-8") as f:
                self.data.update(json.load(f))

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1, ensure_ascii=False)

    def placing(self, path):
        """Call before writing path: keeps the first version that was there."""
        if path in self.data["files"]:
            return
        backup = None
        if os.path.exists(path):
            backup = os.path.join(self.backups, f"{len(self.data['files'])}-{os.path.basename(path)}")
            os.makedirs(self.backups, exist_ok=True)
            shutil.copy2(path, backup)
        self.data["files"][path] = backup
        self.save()

    def folder(self, path):
        if path not in self.data["folders"]:
            self.data["folders"].append(path)
            self.save()

    def undo(self, stop_at):
        """Puts everything back and removes the folders left empty, below stop_at (the game folder)."""
        for path, backup in self.data["files"].items():
            if backup and os.path.exists(backup) and os.path.isdir(os.path.dirname(path)):
                shutil.copy2(backup, path)
            elif not backup and os.path.isfile(path):
                os.remove(path)
        for path in self.data["folders"]:
            shutil.rmtree(path, ignore_errors=True)
        parents = {os.path.dirname(path) for path in [*self.data["files"], *self.data["folders"]]}
        for folder in sorted(parents, key=len, reverse=True):
            while folder and folder != stop_at and os.path.isdir(folder) and not os.listdir(folder):
                os.rmdir(folder)
                folder = os.path.dirname(folder)
        self.data.update({"files": {}, "folders": []})
