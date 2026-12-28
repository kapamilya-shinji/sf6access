"""The systemd user units: the speech bridge's port, the bridge, and two watches. One repairs Tolk.dll after a mod
update, the other removes everything when the game is uninstalled in Steam."""
import os
import socket
import subprocess
import sys

PORT = 13647                    # also in tolk-speechd/tolk_speechd.c and sf6access_speech_bridge.py
CONNECT_TIMEOUT = 15            # the first connection starts the bridge, and that may start Speech Dispatcher
SOCKET, BRIDGE = "sf6access-speech.socket", "sf6access-speech.service"
WATCH, REPAIR = "sf6access-tolk.path", "sf6access-tolk.service"
GAME_WATCH, REMOVAL = "sf6access-game.path", "sf6access-game.service"

UNITS = {
    SOCKET: """[Unit]
Description=Port that SF6 Access speaks to

[Socket]
ListenStream=127.0.0.1:{port}

[Install]
WantedBy=sockets.target
""",
    BRIDGE: """[Unit]
Description=SF6 Access speech through Speech Dispatcher

[Service]
ExecStart={python} {home}/sf6access_speech_bridge.py
""",
    WATCH: """[Unit]
Description=Notices when an update of SF6 Access replaces Tolk.dll

[Path]
PathChanged={tolk_path}

[Install]
WantedBy=paths.target
""",
    REPAIR: """[Unit]
Description=Puts the Speech Dispatcher Tolk.dll back

[Service]
Type=oneshot
ExecStart={python} {home}/install.py --repair --lang {language}
""",
    GAME_WATCH: """[Unit]
Description=Notices when Street Fighter 6 is uninstalled in Steam

[Path]
PathChanged={manifest_path}

[Install]
WantedBy=paths.target
""",
    REMOVAL: """[Unit]
Description=Removes SF6 Access when Street Fighter 6 is gone

[Service]
Type=oneshot
ExecStart={python} {home}/install.py --if-game-gone --lang {language}
""",
}


def folder():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "systemd", "user")


def systemctl(*arguments):
    return subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True)


def available():
    try:
        return systemctl("show-environment").returncode == 0
    except FileNotFoundError:
        return False


def pause_watch():
    """The installer replaces Tolk.dll itself; the watch must not do it at the same time. install() starts it again."""
    systemctl("stop", WATCH)


def _quoted(path):
    """A path as one word of an ExecStart line."""
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def install(home, tolk, manifest, language):
    os.makedirs(folder(), exist_ok=True)
    values = {"port": PORT, "python": sys.executable, "language": language, "tolk_path": tolk.replace("%", "%%"),
              "manifest_path": manifest.replace("%", "%%")}
    for name, unit in UNITS.items():
        unit = unit.replace("{home}/sf6access_speech_bridge.py", _quoted(home + "/sf6access_speech_bridge.py"))
        unit = unit.replace("{home}/install.py", _quoted(home + "/install.py"))
        with open(os.path.join(folder(), name), "w", encoding="utf-8") as f:
            f.write(unit.format(**values))
    systemctl("daemon-reload")
    systemctl("stop", BRIDGE)   # an update: the next connection starts the new version
    for unit in (SOCKET, WATCH, GAME_WATCH):
        systemctl("enable", unit)
        systemctl("restart", unit)


def remove():
    systemctl("disable", "--now", SOCKET, WATCH, GAME_WATCH)
    systemctl("stop", BRIDGE)
    for name in UNITS:
        path = os.path.join(folder(), name)
        if os.path.exists(path):
            os.remove(path)
    systemctl("daemon-reload")


def speak(text):
    """Says text the way the game does, through the port. True when the bridge accepted it and is talking."""
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=CONNECT_TIMEOUT) as s, s.makefile("rwb") as stream:
            stream.write(b"TOLK1\nQ" + text.replace("\n", " ").encode("utf-8") + b"\n")
            stream.flush()
            return stream.readline() == b"OK\n" and stream.readline() == b"B1\n"
    except OSError:
        return False
