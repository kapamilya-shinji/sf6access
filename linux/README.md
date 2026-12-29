# SF6 Access on Linux and Steam Deck

Makes SF6 Access speak through **Speech Dispatcher**, the speech service of Linux desktops and SteamOS.
The mod itself is unchanged, and nothing in this folder is used on Windows.

## Install

You need Street Fighter 6 in Steam, started once and quit again. No password is asked and Steam's launch options stay
as they are. Run this in a terminal from this folder, as your normal user (on a Steam Deck: Konsole in Desktop Mode):

```bash
python3 install.py
```

The installer speaks as it goes. It finds the game (also on an SD card), then adds only what is missing:

1. The newest `SF6Access.zip` from the official releases.
2. Microsoft's .NET 10 runtime, inside the game's Proton prefix (about 80 MB, from nuget.org, checked by SHA-256).
3. The setting that lets the game load REFramework's `dinput8.dll`, in the same prefix.
4. The Linux `Tolk.dll` and the speech bridge.
5. With a Japanese system language, or when Steam has the Japanese game, [Janome](https://github.com/mocobeta/janome), which gives kanji their reading.

Then start the game from Steam as usual, in Game Mode too. The first start can stay silent for several minutes, while
REFramework prepares its files.

| Command | What it does |
|---|---|
| `python3 install.py --check` | Says what works and what is missing, reads the game's log, and saves `~/sf6access-report.txt` |
| `python3 install.py --update` | Also fetches the newest SF6 Access |
| `python3 install.py --mod-zip FILE` | Uses an `SF6Access.zip` that is already downloaded |
| `python3 install.py --uninstall` | Removes everything it added and puts back what it replaced |

The messages follow the system language. `--lang ja` or `--lang en` picks one.

When you uninstall Street Fighter 6 in Steam, SF6 Access removes itself about a minute later and says so. Updates of the
game, a move to another Steam library and an SD card that is taken out don't count as uninstalling. World Tour places
that you saved stay. After a move to another library, run the installer once more.

## Voice settings

Without a settings file, Speech Dispatcher's own defaults are used. To change them, write
`~/.config/sf6access-speech.ini`. Every line is optional. Numbers go from -100 to 100.

```ini
[speech]
rate = 30

[ja]
module = openjtalk
rate = 10

[readings]
舞 = マイ
```

`spd-say -O` lists the modules and `spd-say -o espeak-ng -L` the voices (`voice = ...`). `[readings]` corrects how a
word is read when kanji are turned into kana. Changes count from the next start of the game.

## During a fight

The installer switches off the mod's battle notices (Hard Knockdown, Lock, Forced Down and the like). To hear one, change
its `off` to `on` in `reframework/plugins/managed/SF6Access.notices.txt` in the game folder. It counts at once, and the
installer leaves a file that you edited alone. The rounds won are still read: the mod has no switch for them.

## How it works

```
SF6Access.dll -> TolkDotNet.dll -> Tolk.dll (this one)   inside Proton
                                      | 127.0.0.1:13647
                          sf6access_speech_bridge.py     on Linux, started by systemd when the game connects
                                      | SSIP, Unix socket
                               Speech Dispatcher
```

- `tolk-speechd/` is a new DLL with Tolk's public functions. It never waits on the game's thread, and it answers
  `IsSpeaking`, which the World Tour cues rely on.
- systemd holds the port, so nothing runs while the game is closed.
- A second systemd unit puts this `Tolk.dll` back when an update of the mod overwrites it.
- A third unit runs when Steam's `appmanifest_1364780.acf` changes. It removes everything only when that file is gone from
  every library, is still gone a minute later, and `StreetFighter6.exe` is gone too.
- `build_tolk.sh` rebuilds `Tolk.dll` with MinGW-w64.
- Tests: `python3 -m unittest discover -s linux/tests`, from the repository root.

If SF6 Access moves to PRISM, only `Tolk.dll` has to change. The bridge, the installer and the prefix setup stay.
