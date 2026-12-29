#!/usr/bin/env python3
"""Installs SF6 Access on Linux and SteamOS (Steam Deck), speaking through Speech Dispatcher.

  python3 install.py                    install, or repair what is missing
  python3 install.py --update           also fetch the newest SF6 Access release
  python3 install.py --mod-zip FILE     use an SF6Access.zip that is already downloaded
  python3 install.py --check            say what works and what is missing, and save a report; changes nothing
  python3 install.py --uninstall        remove everything this installer added; uninstalling the game in Steam does it too

Everything goes in the home folder, the game folder and the game's Proton prefix. No sudo, no change to SteamOS and
no change to Steam's launch options.
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

from sf6linux import files, messages, prefix, service, steam

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "sf6access-speech")
BRIDGE = "sf6access_speech_bridge.py"
OWN_FILES = (BRIDGE, "install.py", "Tolk.dll")
REPORT = os.path.expanduser("~/sf6access-report.txt")

MOD_ZIP = "https://github.com/Ali-Bueno/sf6Access/releases/latest/download/SF6Access.zip"   # docs/sf6-architecture.md
MOD_DLL = os.path.join("reframework", "plugins", "managed", "SF6Access.dll")
MOD_PARTS = ("dinput8.dll", "Tolk.dll", os.path.join("reframework", "plugins", "REFramework.NET.dll"), MOD_DLL)
GENERATED = os.path.join("reframework", "plugins", "managed", "generated")
# What REFramework and the mod write while they run. Removed only when REFramework came with this installer.
LEFTOVERS = ("re2_framework_log*.txt", "ref_ui.ini", "reframework/data/sf6access_*",
             "reframework/plugins/managed/SF6Access.*")
KEPT = "sf6access_saved_places.txt"   # the World Tour places that the player saved
GAME_LOG = "re2_framework_log.txt"
LOG_TAIL_LINES = 400

# The mod reads the banners shown during a fight that this file switches on, and writes its own default when it is missing.
NOTICES = os.path.join("reframework", "plugins", "managed", "SF6Access.notices.txt")
NOTICE_KEYS = ("first_attack", "reversal", "throw_escape", "counter", "punish_counter", "stun", "hard_knockdown", "crush",
               "lock", "cross_up", "forced_down", "armor_break")               # SF6Access/Hooks/BattleNoticeHooks.cs
NOTICES_ON_IN_THE_MOD = ("hard_knockdown", "lock", "forced_down")
NOTICES_OFF = "\n".join((
    "# SF6 Access on Linux: banners shown during a fight. The installer starts with all of them off.",
    "# on = read, off = silent. Changes apply without restarting the game.",
    *(key + "=off" for key in NOTICE_KEYS), ""))

JANOME_URL = ("https://files.pythonhosted.org/packages/96/76/"
              "d14c81f69a26cdab61d6401a664d254fac52edee3df2ef9986c2cbd91c9d/janome-0.6.0-py3-none-any.whl")
JANOME_SHA256 = "e07d16cc193f21ee8c622e2d2b04e839bd411055461e710212de31e9a983c8c6"

WINE_EXIT_SECONDS = 20
CONFIRM_SECONDS = 60            # Steam rewrites its records at times, so an uninstall is looked at twice
CONFIRM_TRIES = 10              # while Steam still deletes the game's files


class Stop(Exception):
    """A reason, in the player's words, why the installer can't go on."""

    def __init__(self, reason, aloud=True):
        super().__init__(reason)
        self.aloud = aloud


def bridge_says(text, folder=HERE):
    """Speaks without the port, so it works before anything is installed."""
    return subprocess.run([sys.executable, os.path.join(folder, BRIDGE), "--test", text],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def tell(text, aloud=True):
    print(text, flush=True)
    if aloud:
        bridge_says(text)


def find_game():
    game = steam.game_folder()
    if game is None:
        raise Stop(messages.text("no_game"))
    windows = steam.prefix_folder()
    if windows is None:
        raise Stop(messages.text("no_prefix"))
    return game, windows


def wait_until_closed(windows):
    for _ in range(WINE_EXIT_SECONDS):
        if not steam.game_running(windows):
            return
        time.sleep(1)
    raise Stop(messages.text("running"))


def install_mod(game, record, update, mod_zip):
    if all(os.path.isfile(os.path.join(game, part)) for part in MOD_PARTS) and not update and not mod_zip:
        tell(messages.text("mod_kept"))
        return
    with tempfile.TemporaryDirectory(prefix="sf6access-") as scratch:
        if not mod_zip:
            tell(messages.text("mod_download"))
            mod_zip = os.path.join(scratch, "SF6Access.zip")
            try:
                files.download(MOD_ZIP, mod_zip)
            except files.DownloadError as error:
                print(error)
                raise Stop(messages.text("mod_failed")) from error
        try:
            archive = zipfile.ZipFile(mod_zip)
        except (OSError, zipfile.BadZipFile) as error:
            print(error)
            raise Stop(messages.text("mod_failed")) from error
        with archive:
            # Windows PowerShell's Compress-Archive writes "\" between folders.
            members = {name.replace("\\", "/"): name for name in archive.namelist() if not name.endswith(("/", "\\"))}
            for part in MOD_PARTS:
                if part not in members:
                    raise Stop(messages.text("mod_bad", part))
            if not os.path.exists(os.path.join(game, "dinput8.dll")):   # REFramework is new here, and so is what it makes
                record.folder(os.path.join(game, GENERATED))
            for relative, name in members.items():
                record.placing(os.path.join(game, relative))
                files.extract(archive, name, game, relative)


def quiet_fights(game, record):
    """Starts with no battle notice read. A file that the player edited, or that is already ours, stays as it is."""
    path = os.path.join(game, NOTICES)
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            lines = f.read().splitlines()
        untouched = [f"{key}={'on' if key in NOTICES_ON_IN_THE_MOD else 'off'}" for key in NOTICE_KEYS]
        if NOTICES_OFF.splitlines()[0] in lines or [line for line in lines if not line.startswith("#")] != untouched:
            return
    record.placing(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write(NOTICES_OFF)


def install_japanese(game):
    """Janome (Apache 2.0) gives the reading of kanji. eSpeak, SteamOS's voice, has none."""
    target = os.path.join(HOME, "janome")
    if (messages.LANGUAGE != "ja" and not steam.in_japanese(game)) or os.path.isdir(target):
        return
    with tempfile.TemporaryDirectory(prefix="sf6access-") as scratch:
        wheel = os.path.join(scratch, "janome.whl")
        try:
            files.download(JANOME_URL, wheel, JANOME_SHA256)
        except files.DownloadError as error:
            print(error)
            tell(messages.text("japanese_failed"))
            return
        unpacked = target + ".new"
        shutil.rmtree(unpacked, ignore_errors=True)
        with zipfile.ZipFile(wheel) as archive:
            for name in archive.namelist():
                if name.startswith("janome/"):
                    files.extract(archive, name, unpacked, name[len("janome/"):])
                elif name.endswith((".dist-info/licenses/LICENSE.txt", ".dist-info/licenses/NOTICE.txt")):
                    files.extract(archive, name, unpacked, os.path.basename(name))
        os.replace(unpacked, target)
    # Compiling the dictionary takes seconds and much memory, so it isn't left to the first line in the game.
    subprocess.run([sys.executable, "-m", "compileall", "-q", target], check=False)


def tolk_copies(game):
    """The game root is where the release keeps Tolk.dll; other places are searched too, since .NET looks there first."""
    managed = os.path.join(glob.escape(game), "reframework", "plugins", "**", "Tolk.dll")
    return [os.path.join(game, "Tolk.dll"), *glob.glob(managed, recursive=True)]


def swap_tolk(game, record):
    """Returns True when a copy had to be replaced."""
    ours = os.path.join(HOME, "Tolk.dll")
    digest, changed = files.sha256(ours), False
    for path in tolk_copies(game):
        if os.path.isfile(path) and files.sha256(path) == digest:
            continue
        record.placing(path)
        shutil.copyfile(ours, path)
        changed = True
    return changed


def copy_own_files():
    os.makedirs(HOME, exist_ok=True)
    if os.path.realpath(HERE) == os.path.realpath(HOME):
        return
    for name in OWN_FILES:
        shutil.copy2(os.path.join(HERE, name), os.path.join(HOME, name))
    shutil.copytree(os.path.join(HERE, "sf6linux"), os.path.join(HOME, "sf6linux"), dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))


def install(options):
    if os.geteuid() == 0:
        raise Stop(messages.text("root"))
    if not service.available():
        raise Stop(messages.text("no_systemd"))
    print(messages.text("speech_test"), flush=True)
    if not bridge_says(messages.text("speech_test")):
        raise Stop(messages.text("no_speechd"), aloud=False)
    game, windows = find_game()
    wait_until_closed(windows)
    print(game, windows, sep="\n")

    copy_own_files()
    install_japanese(game)
    service.pause_watch()
    record = files.Record(HOME)
    record.data.update(game=game, prefix=windows)
    record.save()
    install_mod(game, record, options.update, options.mod_zip)
    if not prefix.has_dotnet(windows):
        tell(messages.text("dotnet_download"))
        try:
            for folder in prefix.install_dotnet(windows):
                record.folder(folder)
        except files.DownloadError as error:
            print(error)
            raise Stop(messages.text("dotnet_failed")) from error
    if not prefix.has_override(windows):
        prefix.add_override(windows)
    swap_tolk(game, record)
    quiet_fights(game, record)
    service.install(HOME, os.path.join(game, "Tolk.dll"), steam.manifest_in(steam.library_of(game)), messages.LANGUAGE)

    print(messages.text("done"), flush=True)
    if not service.speak(messages.text("done")):
        raise Stop(messages.text("chain_failed"))


def repair():
    game = steam.game_folder()
    if game and swap_tolk(game, files.Record(HOME)):
        tell(messages.text("repaired"))


def remove_leftovers(game):
    for pattern in LEFTOVERS:
        for path in glob.glob(os.path.join(glob.escape(game), pattern)):
            if os.path.basename(path) == KEPT:
                continue
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
    for folder, _, _ in os.walk(os.path.join(game, "reframework"), topdown=False):
        if not os.listdir(folder):
            os.rmdir(folder)


def uninstall(goodbye="removed"):
    if not os.path.isdir(HOME):
        tell(messages.text("nothing"))
        return
    record = files.Record(HOME)
    game, windows = record.data["game"] or steam.game_folder(), record.data["prefix"] or steam.prefix_folder()
    if windows:
        wait_until_closed(windows)
    service.remove()
    ours = game and os.path.join(game, GENERATED) in record.data["folders"]
    record.undo(stop_at=game)
    if ours and os.path.isdir(game):
        remove_leftovers(game)
    if game and os.path.isdir(game) and not os.listdir(game):
        os.rmdir(game)
    if windows and os.path.isfile(os.path.join(windows, "user.reg")):
        prefix.remove_override(windows)
    tell(messages.text(goodbye))   # first, because the voice goes too when this runs from HOME
    shutil.rmtree(HOME)


def remove_if_game_gone():
    """systemd runs this whenever Steam's record of the game changes, which is also at every update of the game."""
    game = files.Record(HOME).data["game"]
    if not game or not steam.was_uninstalled(game):
        return
    for _ in range(CONFIRM_TRIES):
        time.sleep(CONFIRM_SECONDS)
        if not steam.was_uninstalled(game):
            return
        if not os.path.exists(os.path.join(game, steam.EXE)):
            uninstall("game_gone")
            return


def last_start(game):
    """What REFramework's log says about the last start of the game."""
    path = os.path.join(game, GAME_LOG)
    if not os.path.isfile(path):
        return messages.text("log_none"), []
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    whole = "\n".join(lines)
    if "[SF6Access] Initializing" not in whole:
        dotnet_ran = "REFramework.NET requires version" in whole
        return messages.text("log_no_mod" if dotnet_ran else "log_no_dotnet"), lines
    if "Screen reader detected: Speech Dispatcher" not in whole:
        return messages.text("log_no_bridge"), lines
    return messages.text("log_ok", whole.count("[SF6Access] Speak(")), lines


def check():
    game, windows = steam.game_folder(), steam.prefix_folder()
    ours = os.path.join(HOME, "Tolk.dll")
    results = {
        "item_speech": bridge_says(messages.text("item_speech")),
        "item_game": game is not None,
        "item_prefix": windows is not None,
        "item_mod": bool(game) and all(os.path.isfile(os.path.join(game, part)) for part in MOD_PARTS),
        "item_dotnet": bool(windows) and prefix.has_dotnet(windows),
        "item_override": bool(windows) and prefix.has_override(windows),
        "item_tolk": bool(game) and os.path.isfile(ours) and all(
            os.path.isfile(path) and files.sha256(path) == files.sha256(ours) for path in tolk_copies(game)),
        "item_bridge": service.speak(messages.text("item_bridge")),
    }
    summary = [messages.text("check_ok" if fine else "check_bad", messages.text(item)) for item, fine in results.items()]
    log = []
    if game:
        verdict, log = last_start(game)
        summary.append(verdict)
    journal = subprocess.run(["journalctl", "--user", "-u", service.BRIDGE, "-n", "50", "--no-pager"],
                             capture_output=True, text=True).stdout if shutil.which("journalctl") else ""
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write("\n".join([*summary, "", f"game: {game}", f"prefix: {windows}", "", "bridge:", journal, "", "game log:",
                           *log[-LOG_TAIL_LINES:]]) + "\n")
    for line in summary:
        print(line)
    problems = [line for line in summary[:len(results)] if line not in
                [messages.text("check_ok", messages.text(item)) for item in results]]
    bridge_says(" ".join(problems + summary[len(results):]) or summary[0])
    print(messages.text("report", REPORT))
    return 0 if all(results.values()) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group()
    for name in ("check", "uninstall", "repair", "update", "if-game-gone"):
        action.add_argument("--" + name, action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--mod-zip", metavar="FILE", help=argparse.SUPPRESS)
    parser.add_argument("--lang", choices=("en", "ja"), default=messages.LANGUAGE, help="language of the messages")
    options = parser.parse_args()
    messages.LANGUAGE = options.lang
    try:
        if options.check:
            return check()
        if options.uninstall:
            uninstall()
        elif options.repair:
            repair()
        elif options.if_game_gone:
            remove_if_game_gone()
        else:
            install(options)
        return 0
    except Stop as reason:
        tell(str(reason), reason.aloud)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        tell(messages.text("unexpected", error))
    return 1


if __name__ == "__main__":
    sys.exit(main())
