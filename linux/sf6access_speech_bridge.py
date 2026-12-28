#!/usr/bin/env python3
"""Speaks the lines of the Speech Dispatcher Tolk.dll (tolk-speechd/) through Speech Dispatcher.

The game runs inside Proton and can't reach Speech Dispatcher's Unix socket, but it can reach 127.0.0.1. systemd owns
that port (sf6access-speech.socket) and starts this program when the mod connects; it ends by itself when idle.
Only Python's standard library is needed. Janome is optional, see README.md, "Japanese".

  sf6access_speech_bridge.py                the bridge, as systemd starts it
  sf6access_speech_bridge.py --port 13647   the bridge without systemd
  sf6access_speech_bridge.py --test TEXT    say TEXT once and end; exit code 1 when Speech Dispatcher can't be used
"""
import argparse
import asyncio
import configparser
import locale
import os
import re
import shutil
import socket
import subprocess
import sys

DEFAULT_PORT = 13647            # also in tolk-speechd/tolk_speechd.c and install.py
IDLE_EXIT_SECONDS = 60
SPAWN_TRIES, SPAWN_WAIT = 30, 0.1
REPLY_TIMEOUT = 5
TEST_SECONDS = 30               # longer than any line of the installer; without working sound a line never ends
LINE_LIMIT = 64 * 1024
FIRST_SYSTEMD_FD = 3            # sd_listen_fds(3): SD_LISTEN_FDS_START
CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "sf6access-speech.ini")

KANA = re.compile("[\u3040-\u30ff\uff66-\uff9f]")
HANGUL = re.compile("[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]")
HAN = re.compile("[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
CJK = ("ja", "zh", "ko")
# Speech Dispatcher modules that read kanji by themselves; any other module gets kana from us. They are used only when
# the player picks one: distributions list "openjtalk" even when its voice isn't installed, and then it is silent.
KANJI_MODULES = re.compile("jtalk|kokoro|voicevox|aivis|style.?bert", re.IGNORECASE)


def log(*words):
    print(*words, file=sys.stderr, flush=True)


class Settings:
    """~/.config/sf6access-speech.ini, every key optional."""

    def __init__(self, path=CONFIG):
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(path, encoding="utf-8")
        except (configparser.Error, UnicodeDecodeError) as error:
            log(f"{path} can't be read, so the defaults are used: {error}")
            parser = configparser.ConfigParser(interpolation=None)
        self.general = dict(parser["speech"]) if parser.has_section("speech") else {}
        self.languages = {name: dict(parser[name]) for name in parser.sections() if name != "speech"}

    def get(self, language, key):
        return self.languages.get(language, {}).get(key) or self.general.get(key)

    def number(self, language, key):
        text = self.get(language, key)
        try:
            return None if text is None else max(-100, min(100, int(text)))
        except ValueError:
            log(f"{key} = {text} is not a number, so it is ignored")
            return None


# Game words that a general dictionary reads wrongly. More can go in the settings file, [readings].
READINGS = {
    "春麗": "チュンリー", "豪鬼": "ゴウキ", "昇龍拳": "ショウリュウケン", "昇竜拳": "ショウリュウケン",
    "竜巻旋風脚": "タツマキセンプウキャク", "中攻撃": "チュウコウゲキ", "強攻撃": "キョウコウゲキ",
    "中パンチ": "チュウパンチ", "強パンチ": "キョウパンチ", "中キック": "チュウキック", "強キック": "キョウキック",
    "中P": "チュウP", "強P": "キョウP", "中K": "チュウK", "強K": "キョウK",
}


class Languages:
    """Guesses each line's language from its script, so one game can mix Japanese menus and Latin names."""

    def __init__(self, default=None):
        self.default = default or (os.environ.get("LANG") or locale.getlocale()[0] or "en")[:2].lower()
        if not re.fullmatch("[a-z]{2}", self.default):
            self.default = "en"
        self.han = self.default if self.default in ("ja", "zh") else None

    def of(self, text):
        if KANA.search(text):
            self.han = "ja"
            return "ja"
        if HANGUL.search(text):
            return "ko"
        if HAN.search(text):
            return self.han or "zh"
        return "en" if self.default in CJK else self.default


class Kana:
    """Turns kanji into katakana, because eSpeak says "Chinese letter" for each one."""

    def __init__(self, readings):
        self.readings = {**READINGS, **readings}
        self.tokenizer = None
        try:
            from janome.tokenizer import Tokenizer
            self.tokenizer = Tokenizer()
        except Exception as error:   # a broken dictionary must not cost the speech
            log(f"Kanji are sent as they are: {error}")

    def read(self, text):
        for word, reading in self.readings.items():
            text = text.replace(word, reading)
        if self.tokenizer is None or not HAN.search(text):
            return text
        try:
            return "".join(self._reading(token) for token in self.tokenizer.tokenize(text))
        except Exception as error:
            log(f"Kanji are sent as they are: {error}")
            return text

    @staticmethod
    def _reading(token):
        reading = getattr(token, "reading", "*")
        return reading if HAN.search(token.surface) and reading not in ("*", "") else token.surface


class SpeechError(Exception):
    pass


class SpeechDispatcher:
    """A small SSIP client (htmldoc.freebsoft.org/doc/speechd/ssip.html): speak, cancel, and know when it is talking."""

    def __init__(self, settings, on_speaking=lambda speaking: None):
        self.settings = settings
        self.on_speaking = on_speaking
        self.languages = Languages(settings.general.get("language"))
        self.reader = self.writer = self.reading = self.kana = None
        self.modules = []
        self.default_module = None
        self.replies = asyncio.Queue()
        self.sent = {}
        self.active = set()

    @staticmethod
    def socket_path():
        address = os.environ.get("SPEECHD_ADDRESS", "")
        if address.startswith("unix_socket:"):
            return address.split(":", 1)[1]
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        return os.path.join(runtime, "speech-dispatcher", "speechd.sock")

    async def _open(self):
        path = self.socket_path()
        spawned = False
        for _ in range(SPAWN_TRIES):
            try:
                return await asyncio.open_unix_connection(path, limit=LINE_LIMIT)
            except OSError:
                if not spawned:
                    program = shutil.which("speech-dispatcher")
                    if program is None:
                        raise SpeechError("Speech Dispatcher is not installed") from None
                    subprocess.Popen([program, "--spawn"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                    spawned = True
                await asyncio.sleep(SPAWN_WAIT)
        raise SpeechError(f"Speech Dispatcher doesn't answer at {path}")

    async def connect(self):
        self.reader, self.writer = await self._open()
        self.replies = asyncio.Queue()
        self.sent = {}
        self.reading = asyncio.create_task(self._read())
        await self.command("SET SELF CLIENT_NAME sf6access:bridge:main")
        await self.command("SET SELF PRIORITY MESSAGE")
        await self.command("SET SELF NOTIFICATION ALL ON")
        self.modules = [line.split()[0] for line in await self.command("LIST OUTPUT_MODULES")]
        self.default_module = (await self.command("GET OUTPUT_MODULE"))[0]
        log(f"Speech Dispatcher modules: {', '.join(self.modules)}; default {self.default_module}")

    def close(self):
        if self.writer is not None:
            self.writer.close()
        if self.reading is not None:
            self.reading.cancel()
        self.reader = self.writer = self.reading = None
        self._set_active(set())

    def _set_active(self, active):
        was, self.active = bool(self.active), active
        if was != bool(active):
            self.on_speaking(bool(active))

    async def _read(self):
        """Splits what arrives into replies (first digit 1 to 6) and events (7: a message began, ended, was cancelled)."""
        lines = []
        try:
            while raw := await self.reader.readline():
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if len(line) < 4:
                    continue
                lines.append(line[4:])
                if line[3] == "-":
                    continue
                if line[0] == "7":
                    if line[:3] in ("702", "703"):      # END, CANCELED
                        self._set_active(self.active - {lines[0]})
                else:
                    if line[:3] == "225" and len(lines) > 1:    # queued: remember it before its events can arrive
                        self._set_active(self.active | {lines[0]})
                    self.replies.put_nowait((line[:3], lines[:-1]))
                lines = []
        except (OSError, ValueError) as error:
            log(f"Speech Dispatcher's connection broke: {error}")
        self.replies.put_nowait(("", []))
        self._set_active(set())

    async def command(self, text):
        self.writer.write(text.encode("utf-8") + b"\r\n")
        code, lines = await asyncio.wait_for(self.replies.get(), REPLY_TIMEOUT)
        if not code:
            raise SpeechError("Speech Dispatcher closed the connection")
        if code[0] not in "12":
            raise SpeechError(f"{text.splitlines()[0]}: {code}")
        return lines

    async def _set(self, key, value):
        """Sends a setting only when it changes. A refused one (say, a voice that isn't there) must not stop the line."""
        if value is None or self.sent.get(key) == value:
            return
        self.sent[key] = value
        try:
            await self.command(f"SET SELF {key} {value}")
        except SpeechError as error:
            log(error)

    def module_for(self, language):
        wanted = self.settings.get(language, "module")
        return wanted if wanted in self.modules else self.default_module

    async def _speak(self, text, interrupt):
        if self.reading is None or self.reading.done():
            self.close()
            await self.connect()
        if interrupt:
            await self.command("CANCEL SELF")
        language = self.languages.of(text)
        module = self.module_for(language)
        await self._set("OUTPUT_MODULE", module)
        await self._set("LANGUAGE", language)
        await self._set("SYNTHESIS_VOICE", self.settings.get(language, "voice"))
        for key in ("rate", "pitch", "volume"):
            await self._set(key.upper(), self.settings.number(language, key))
        if language == "ja" and not KANJI_MODULES.search(module):
            self.kana = self.kana or Kana(self.settings.languages.get("readings", {}))
            text = self.kana.read(text)
        await self.command("SPEAK")
        await self.command((text[1:] and "." + text if text.startswith(".") else text) + "\r\n.")

    async def speak(self, text, interrupt):
        """True when the line was queued. Tries twice, so a Speech Dispatcher that was restarted costs nothing."""
        for attempt in (1, 2):
            try:
                await self._speak(text, interrupt)
                return True
            except (SpeechError, OSError, asyncio.TimeoutError) as error:
                log(f"Not spoken (try {attempt}): {error or type(error).__name__}")
                self.close()
        return False

    async def cancel(self):
        if self.reading is None or self.reading.done():
            return
        try:
            await self.command("CANCEL SELF")
        except (SpeechError, OSError, asyncio.TimeoutError) as error:
            log(error)
            self.close()


class Bridge:
    def __init__(self, settings):
        self.clients = set()
        self.last_seen = asyncio.get_running_loop().time()
        self.speech = SpeechDispatcher(settings, self._tell_speaking)
        self.turn = asyncio.Lock()

    def _tell_speaking(self, speaking):
        for writer in self.clients:
            writer.write(b"B1\n" if speaking else b"B0\n")

    async def serve(self, reader, writer):
        # The greeting also keeps out anything else that finds the port, such as a web page's request.
        if (await reader.readline()).strip() != b"TOLK1":
            writer.close()
            return
        log("The mod connected")
        self.clients.add(writer)
        writer.write(b"OK\n")
        try:
            while raw := await reader.readline():
                kind, text = raw[:1], raw[1:].decode("utf-8", "replace").strip()
                async with self.turn:
                    if kind == b"X":
                        await self.speech.cancel()
                    elif kind in (b"I", b"Q") and text:
                        await self.speech.speak(text, kind == b"I")
                        # The mod counts a sent line as talking until it hears otherwise.
                        writer.write(b"B1\n" if self.speech.active else b"B0\n")
        except (OSError, ValueError) as error:
            log(f"The mod's connection broke: {error}")
        finally:
            self.clients.discard(writer)
            self.last_seen = asyncio.get_running_loop().time()
            writer.close()
            log("The mod disconnected")

    async def until_idle(self):
        while self.clients or self.speech.active or asyncio.get_running_loop().time() - self.last_seen < IDLE_EXIT_SECONDS:
            await asyncio.sleep(1)


def systemd_socket():
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and os.environ.get("LISTEN_FDS") == "1":
        return socket.socket(fileno=FIRST_SYSTEMD_FD)
    return None


async def run_bridge(port):
    bridge = Bridge(Settings())
    inherited = systemd_socket()
    if inherited is not None:
        inherited.setblocking(False)
        server = await asyncio.start_server(bridge.serve, sock=inherited, limit=LINE_LIMIT)
    else:
        server = await asyncio.start_server(bridge.serve, "127.0.0.1", port, limit=LINE_LIMIT)
    async with server:
        if inherited is None:
            await server.serve_forever()
        await bridge.until_idle()


async def say_once(text):
    speech = SpeechDispatcher(Settings())
    if not await speech.speak(text, False):
        return 1
    log(f"Speaking through {speech.module_for(speech.languages.of(text))}")
    for _ in range(int(TEST_SECONDS / 0.05)):
        if not speech.active:
            speech.close()
            return 0
        await asyncio.sleep(0.05)
    log("The line never ended: the sound output doesn't work")
    speech.close()
    return 1


def main():
    parser = argparse.ArgumentParser(description="Speaks SF6Access through Speech Dispatcher.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--test", metavar="TEXT")
    options = parser.parse_args()
    if options.test:
        return asyncio.run(say_once(options.test))
    try:
        asyncio.run(run_bridge(options.port))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
