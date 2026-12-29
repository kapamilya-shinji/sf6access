"""python3 -m unittest discover -s linux/tests   (needs no game, no Speech Dispatcher and no network)"""
import asyncio
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

LINUX = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LINUX)

import install                                              # noqa: E402
import sf6access_speech_bridge as bridge                    # noqa: E402
from sf6linux import files, prefix, service, steam          # noqa: E402


class StubSpeechDispatcher:
    """Answers SSIP like the real one and remembers what it was asked. A message ends when finish() is called."""

    def __init__(self, path):
        self.path, self.asked, self.next_id, self.writers, self.server = path, [], 1, [], None

    async def start(self):
        self.server = await asyncio.start_unix_server(self._serve, self.path)

    async def _serve(self, reader, writer):
        self.writers.append(writer)
        while raw := await reader.readline():
            command = raw.decode().strip()
            if command == "LIST OUTPUT_MODULES":
                writer.write(b"250-espeak-ng\r\n250-openjtalk\r\n250 OK\r\n")
            elif command == "GET OUTPUT_MODULE":
                writer.write(b"251-espeak-ng\r\n251 OK\r\n")
            elif command == "SPEAK":
                writer.write(b"230 OK RECEIVING DATA\r\n")
                text = []
                while (line := (await reader.readline()).decode().rstrip("\r\n")) != ".":
                    text.append(line)
                self.asked.append("SAY " + "\n".join(text))
                writer.write(f"225-{self.next_id}\r\n225 OK MESSAGE QUEUED\r\n701-{self.next_id}\r\n701-1\r\n"
                             "701 BEGIN\r\n".encode())
                self.next_id += 1
                continue
            else:
                writer.write(b"208 OK\r\n")
            self.asked.append(command)

    def finish(self):
        self.writers[-1].write(f"702-{self.next_id - 1}\r\n702-1\r\n702 END\r\n".encode())

    def said(self):
        return [command[4:] for command in self.asked if command.startswith("SAY ")]


class BridgeTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        path = os.path.join(self.folder, "speechd.sock")
        environment = mock.patch.dict(os.environ, {"SPEECHD_ADDRESS": "unix_socket:" + path, "LANG": "ja_JP.UTF-8"})
        environment.start()
        self.addCleanup(environment.stop)
        self.stub = StubSpeechDispatcher(path)
        await self.stub.start()
        self.bridge = bridge.Bridge(bridge.Settings(os.path.join(self.folder, "none.ini")))
        self.server = await asyncio.start_server(self.bridge.serve, "127.0.0.1", 0)
        self.addAsyncCleanup(self.close_all)
        self.port = self.server.sockets[0].getsockname()[1]

    async def close_all(self):
        self.bridge.speech.close()
        for server in (self.server, self.stub.server):
            server.close()
        for writer in [*self.stub.writers, *self.bridge.clients]:
            writer.close()
        await asyncio.sleep(0.05)

    async def mod(self, greeting=b"TOLK1\n"):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self.addCleanup(writer.close)
        writer.write(greeting)
        return reader, writer

    async def test_speaks_and_reports_the_end(self):
        reader, writer = await self.mod()
        self.assertEqual(await reader.readline(), b"OK\n")
        writer.write("QHello\n".encode())
        self.assertEqual(await reader.readline(), b"B1\n")
        self.stub.finish()
        while await asyncio.wait_for(reader.readline(), 2) != b"B0\n":
            pass
        self.assertEqual(self.stub.said(), ["Hello"])

    async def test_interrupt_cancels_and_queue_does_not(self):
        _, writer = await self.mod()
        writer.write(b"QOne\nQTwo\nIThree\nX\n")
        await asyncio.sleep(0.3)
        order = [c for c in self.stub.asked if c.startswith(("SAY", "CANCEL"))]
        self.assertEqual(order, ["SAY One", "SAY Two", "CANCEL SELF", "SAY Three", "CANCEL SELF"])

    async def test_a_line_that_is_only_a_dot_does_not_end_the_message_early(self):
        _, writer = await self.mod()
        writer.write(b"Q...\nQNext\n")
        await asyncio.sleep(0.3)
        self.assertEqual(self.stub.said(), ["....", "Next"])   # the first dot is SSIP's escape

    async def test_language_follows_the_script(self):
        _, writer = await self.mod()
        writer.write("Qリュウ\nQRyu\nQ체력\n".encode())
        await asyncio.sleep(0.5)
        self.assertEqual([c for c in self.stub.asked if "LANGUAGE" in c],
                         ["SET SELF LANGUAGE ja", "SET SELF LANGUAGE en", "SET SELF LANGUAGE ko"])

    async def test_strangers_are_turned_away(self):
        reader, _ = await self.mod(b"POST / HTTP/1.1\r\n")
        self.assertEqual(await reader.read(), b"")
        self.assertEqual(self.stub.asked, [])

    async def test_reconnects_to_a_restarted_speech_dispatcher(self):
        _, writer = await self.mod()
        writer.write(b"QOne\n")
        await asyncio.sleep(0.2)
        self.stub.writers[-1].close()
        await asyncio.sleep(0.1)
        writer.write(b"QTwo\n")
        await asyncio.sleep(0.3)
        self.assertEqual(self.stub.said(), ["One", "Two"])


class KanaTest(unittest.TestCase):
    def test_game_words_without_a_dictionary(self):
        with mock.patch.dict(sys.modules, {"janome": None, "janome.tokenizer": None}):
            kana = bridge.Kana({"舞": "マイ"})
        self.assertEqual(kana.read("春麗 対 舞"), "チュンリー 対 マイ")


class StandInGame(unittest.TestCase):
    """A Steam library on an SD card, with a Proton prefix, in a scratch home folder."""

    REGISTRY = ('WINE REGISTRY Version 2\n#arch=win64\n\n[Software\\\\Wine\\\\Drivers] 1700000000\n"Audio"="pulse"\n\n'
                '[Volatile Environment] 1700000000\n"APPDATA"="C:\\\\users"\n')

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        main, card = os.path.join(self.home, "Steam"), os.path.join(self.home, "sd card")
        self.game = os.path.join(card, "steamapps", "common", "Street Fighter 6")
        self.prefix = os.path.join(card, "steamapps", "compatdata", steam.APPID, "pfx")
        for folder in (os.path.join(main, "steamapps"), self.game, self.prefix):
            os.makedirs(folder)
        self.write(os.path.join(main, "steamapps", "libraryfolders.vdf"),
                   f'"libraryfolders"\n{{\n"0"\n{{\n"path"\t\t"{main}"\n}}\n"1"\n{{\n"path"\t\t"{card}"\n}}\n}}\n')
        self.write(os.path.join(card, "steamapps", f"appmanifest_{steam.APPID}.acf"), '"installdir"\t\t"Street Fighter 6"')
        self.write(os.path.join(self.game, steam.EXE), "game")
        self.write(os.path.join(self.prefix, "user.reg"), self.REGISTRY)
        self.patch(steam, "STEAM_FOLDERS", (main,))
        self.patch(install, "HOME", os.path.join(self.home, "sf6access-speech"))
        self.patch(install, "tell", lambda text, aloud=True: None)
        os.makedirs(install.HOME)
        self.write(os.path.join(install.HOME, "Tolk.dll"), "linux tolk")

    def patch(self, *arguments):
        patch = mock.patch.object(*arguments)
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def write(path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    @staticmethod
    def read(path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def snapshot(self):
        return {os.path.join(folder, name): self.read(os.path.join(folder, name))
                for folder, _, names in os.walk(self.game) for name in names}

    def release(self, missing=None):
        path = os.path.join(self.home, "SF6Access.zip")
        with zipfile.ZipFile(path, "w") as archive:
            for part in (*install.MOD_PARTS, "README.txt"):
                if part != missing:
                    member = zipfile.ZipInfo("x")
                    member.filename = part.replace("/", "\\")   # as Compress-Archive writes it
                    archive.writestr(member, "release " + part)
        return path

    def test_finds_the_game_and_its_prefix(self):
        self.assertEqual(steam.game_folder(), os.path.realpath(self.game))
        self.assertEqual(steam.prefix_folder(), os.path.realpath(self.prefix))

    def test_install_and_undo_leave_the_game_folder_as_it_was(self):
        self.write(os.path.join(self.game, "dinput8.dll"), "another mod's loader")
        before = self.snapshot()
        record = files.Record(install.HOME)
        install.install_mod(self.game, record, False, self.release())
        self.assertTrue(install.swap_tolk(self.game, record))
        self.assertFalse(install.swap_tolk(self.game, record))
        self.assertEqual(self.read(os.path.join(self.game, "Tolk.dll")), "linux tolk")
        self.assertEqual(self.read(os.path.join(self.game, "dinput8.dll")), "release dinput8.dll")
        files.Record(install.HOME).undo(stop_at=self.game)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(os.path.exists(os.path.join(self.game, "reframework")))

    def test_an_incomplete_release_changes_nothing(self):
        before = self.snapshot()
        with self.assertRaises(install.Stop):
            install.install_mod(self.game, files.Record(install.HOME), False, self.release(missing=install.MOD_DLL))
        self.assertEqual(self.snapshot(), before)

    def test_registry_override_comes_and_goes(self):
        prefix.add_override(self.prefix)
        self.assertTrue(prefix.has_override(self.prefix))
        prefix.add_override(self.prefix)
        text = self.read(os.path.join(self.prefix, "user.reg"))
        self.assertEqual(text.count(prefix.OVERRIDE_LINE), 1)
        self.assertTrue(text.startswith(self.REGISTRY.rstrip("\n")))
        prefix.remove_override(self.prefix)
        self.assertFalse(prefix.has_override(self.prefix))

    def installed(self):
        """An install as the installer leaves it, after one start of the game."""
        record = files.Record(install.HOME)
        record.data.update(game=os.path.realpath(self.game), prefix=os.path.realpath(self.prefix))
        install.install_mod(record.data["game"], record, False, self.release())
        install.swap_tolk(record.data["game"], record)
        prefix.add_override(self.prefix)
        os.makedirs(os.path.join(self.game, "reframework", "autorun"))
        for name in ("re2_framework_log.txt", os.path.join("reframework", "plugins", "managed", "SF6Access.notices.txt")):
            self.write(os.path.join(self.game, name), "written while playing")

    def look_for_the_game(self, during_the_wait=lambda: None):
        with mock.patch.object(install.time, "sleep", lambda seconds: during_the_wait()), \
                mock.patch.object(service, "remove") as remove:
            install.remove_if_game_gone()
        return remove.called

    def manifest(self):
        return steam.manifest_in(steam.library_of(self.game))

    def test_goes_with_the_game(self):
        self.installed()
        os.remove(self.manifest())
        exe = os.path.join(self.game, steam.EXE)
        self.assertTrue(self.look_for_the_game(lambda: os.path.exists(exe) and os.remove(exe)))
        self.assertFalse(os.path.exists(self.game))
        self.assertFalse(os.path.exists(install.HOME))
        self.assertFalse(prefix.has_override(self.prefix))

    def test_goes_with_the_game_when_steam_took_the_prefix_too(self):
        self.installed()
        os.remove(self.manifest())
        os.remove(os.path.join(self.game, steam.EXE))
        shutil.rmtree(os.path.dirname(self.prefix))
        self.assertTrue(self.look_for_the_game())
        self.assertFalse(os.path.exists(self.game))

    def test_stays_after_an_update_a_move_or_a_missing_card(self):
        self.installed()
        before = self.snapshot()
        self.assertFalse(self.look_for_the_game())                        # only the record was rewritten
        text = self.read(self.manifest())
        os.remove(self.manifest())
        self.assertFalse(self.look_for_the_game(lambda: self.write(self.manifest(), text)))   # gone for a moment
        other = os.path.join(self.home, "Steam", "steamapps", os.path.basename(self.manifest()))
        os.rename(self.manifest(), other)
        self.assertFalse(self.look_for_the_game())                        # moved to another library
        os.rename(other, self.manifest())
        self.assertEqual(self.snapshot(), before)
        card = steam.library_of(self.game)
        os.rename(card, card + " taken out")
        self.assertFalse(self.look_for_the_game())
        os.rename(card + " taken out", card)
        self.assertEqual(self.snapshot(), before)

    def test_undoing_keeps_other_files_in_the_game_folder(self):
        self.installed()
        mine = os.path.join(self.game, "reframework", "autorun", "mine.lua")
        self.write(mine, "a script of the player's own")
        places = os.path.join(self.game, "reframework", "data", install.KEPT)
        os.makedirs(os.path.dirname(places))
        self.write(places, "saved in World Tour")
        os.remove(self.manifest())
        os.remove(os.path.join(self.game, steam.EXE))
        self.assertTrue(self.look_for_the_game())
        self.assertEqual(set(self.snapshot()), {mine, places})

    def test_fights_start_quiet_but_the_players_choice_stays(self):
        record = files.Record(install.HOME)
        install.install_mod(self.game, record, False, self.release())
        path = os.path.join(self.game, install.NOTICES)
        with open(os.path.join(os.path.dirname(LINUX), "SF6Access", "Hooks", "BattleNoticeHooks.cs"), encoding="utf-8") as f:
            source = f.read()
        for key in install.NOTICE_KEYS:
            self.assertIn(f'"{key}"', source)
        install.quiet_fights(self.game, record)
        self.assertEqual(self.read(path), install.NOTICES_OFF)
        self.assertNotIn("=on", self.read(path))

        chosen = install.NOTICES_OFF
        for key in install.NOTICES_ON_IN_THE_MOD:
            chosen = chosen.replace(key + "=off", key + "=on")
        self.write(path, chosen)                                  # turned on again by hand
        install.quiet_fights(self.game, record)
        self.assertEqual(self.read(path), chosen)

        default = "\r\n".join(["# SF6Access - battle notices read aloud.", *chosen.splitlines()[2:], ""])
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(default)                                      # as the mod writes it on its first start
        install.quiet_fights(self.game, record)
        self.assertEqual(self.read(path), install.NOTICES_OFF)

        self.write(path, default.replace("stun=off", "stun=on"))  # the mod's file, edited
        install.quiet_fights(self.game, record)
        self.assertIn("stun=on", self.read(path))

    def test_the_log_tells_what_went_wrong(self):
        log = os.path.join(self.game, install.GAME_LOG)
        self.assertEqual(install.last_start(self.game)[0], install.messages.text("log_none"))
        for lines, key in (("REFramework.NET has an exception in reframework_plugin_required_version", "log_no_dotnet"),
                           ("REFramework.NET requires version 1.0.0", "log_no_mod"),
                           ("[SF6Access] Initializing\nNo screen reader detected", "log_no_bridge")):
            self.write(log, lines)
            self.assertEqual(install.last_start(self.game)[0], install.messages.text(key))


class ConstantsTest(unittest.TestCase):
    def test_the_port_is_the_same_everywhere(self):
        with open(os.path.join(LINUX, "tolk-speechd", "tolk_speechd.c"), encoding="utf-8") as f:
            self.assertIn(f"#define DEFAULT_PORT {service.PORT} ", f.read())
        self.assertEqual(bridge.DEFAULT_PORT, service.PORT)


if __name__ == "__main__":
    unittest.main()
