"""Everything the installer says, in English and Japanese. Kept short, because it is also spoken."""
import os

LANGUAGE = "ja" if (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").startswith("ja") else "en"

TEXTS = {
    "speech_test": ("Speech works. Installing SF6 Access.", "声は出ています。SF6 Accessを入れます。"),
    "no_speechd": (
        "Speech Dispatcher can't speak here, so nothing was changed. Try: spd-say hello",
        "Speech Dispatcherが喋れないので、何も変えずに止めました。spd-say hello というコマンドで声が出るか確かめてください。"),
    "no_systemd": (
        "The user services of systemd don't answer, so nothing was changed. Run this in a normal terminal, not with sudo.",
        "systemdのユーザーサービスが動いていないので、何も変えずに止めました。sudoを付けずに、普通のターミナルで動かしてください。"),
    "root": ("Run this without sudo.", "sudoを付けずに動かしてください。"),
    "no_game": (
        "Street Fighter 6 wasn't found in Steam's folders. If it is on an SD card, insert the card and try again.",
        "Steamのフォルダーにストリートファイター6が見つかりません。SDカードに入れているなら、カードを挿してからもう一度動かしてください。"),
    "no_prefix": (
        "Start Street Fighter 6 once from Steam, quit it at the title screen, then run this again.",
        "先にSteamからストリートファイター6を1回起動して、タイトル画面まで行ったら終了してください。そのあと、これをもう一度動かしてください。"),
    "running": (
        "Street Fighter 6 is still running. Quit it, wait ten seconds, then run this again.",
        "ストリートファイター6がまだ動いています。終了して10秒待ってから、もう一度動かしてください。"),
    "mod_download": ("Downloading SF6 Access from its author's release page.", "SF6 Accessを、作者の公式リリースからダウンロードします。"),
    "mod_kept": ("SF6 Access is already there, so it is left as it is.", "SF6 Accessはもう入っているので、そのまま使います。"),
    "mod_failed": (
        "SF6 Access couldn't be downloaded. Check the network and run this again, or download SF6Access.zip in the "
        "browser and run this with --mod-zip and the file's path.",
        "SF6 Accessをダウンロードできませんでした。ネットワークを確かめて、もう一度動かしてください。それでもだめなら、"
        "ブラウザーでSF6Access.zipをダウンロードして、--mod-zip のあとにそのファイルの場所を付けて動かしてください。"),
    "mod_bad": (
        "The archive isn't a complete SF6 Access release: {0} is missing.",
        "このファイルはSF6 Accessの完全な配布物ではありません。{0} が入っていません。"),
    "dotnet_download": (
        "Downloading Microsoft's .NET 10 for the game, about 80 megabytes. This can take a few minutes.",
        "ゲームが使うマイクロソフトの.NET 10をダウンロードします。約80メガバイトで、数分かかることがあります。"),
    "dotnet_failed": (
        ".NET 10 couldn't be downloaded. Check the network and run this again; it goes on from here.",
        ".NET 10をダウンロードできませんでした。ネットワークを確かめて、もう一度動かしてください。続きから始まります。"),
    "japanese_failed": (
        "The Japanese reading dictionary couldn't be downloaded, so kanji won't be read yet. Run this again later.",
        "漢字の読みの辞書をダウンロードできませんでした。声は出ますが、漢字はまだ読めません。あとでもう一度動かしてください。"),
    "chain_failed": (
        "Everything is in place, but the speech bridge didn't answer. Run this with --check and send the report.",
        "全部入りましたが、声の橋渡し役が返事をしません。--check を付けて動かして、できた報告ファイルを送ってください。"),
    "done": (
        "SF6 Access is ready. Start Street Fighter 6 from Steam. The first start can stay silent for several minutes.",
        "SF6 Accessの準備ができました。Steamからストリートファイター6を起動してください。最初の1回は、数分間黙っていることがあります。"),
    "removed": (
        "SF6 Access and its speech bridge are removed. Street Fighter 6 itself and your saves were not touched.",
        "SF6 Accessと声の橋渡しを消しました。ストリートファイター6本体とセーブには触っていません。"),
    "game_gone": (
        "Street Fighter 6 was uninstalled, so SF6 Access removed itself too.",
        "ストリートファイター6がアンインストールされたので、SF6 Accessも一緒に消しました。"),
    "nothing": ("Nothing is installed.", "何も入っていません。"),
    "repaired": ("Tolk.dll was replaced by an update, so the Linux version was put back.",
                 "モッドの更新でTolk.dllが入れ替わったので、Linux用に戻しました。"),
    "unexpected": ("The installer stopped at an error: {0}. Send the report from --check.",
                   "思わぬエラーで止まりました。{0}。--check を付けて動かして、できた報告ファイルを送ってください。"),
    # --check
    "check_ok": ("OK: {0}", "よし: {0}"),
    "check_bad": ("Missing: {0}", "だめ: {0}"),
    "item_speech": ("Speech Dispatcher speaks", "Speech Dispatcherが喋る"),
    "item_game": ("Street Fighter 6 is installed", "ストリートファイター6が入っている"),
    "item_prefix": ("the game was started once", "ゲームを1回起動してある"),
    "item_mod": ("SF6 Access is in the game folder", "SF6 Accessがゲームのフォルダーに入っている"),
    "item_dotnet": (".NET 10 is there for the game", "ゲーム用の.NET 10が入っている"),
    "item_override": ("the game may load REFramework", "ゲームがREFrameworkを読み込む設定になっている"),
    "item_tolk": ("the Linux Tolk.dll is in place", "Linux用のTolk.dllに入れ替わっている"),
    "item_bridge": ("the speech bridge answers", "声の橋渡し役が返事をする"),
    "report": ("The report is saved as {0}", "報告ファイルを {0} に保存しました"),
    "log_none": ("The game hasn't written REFramework's log yet: start it once.",
                 "REFrameworkの記録がまだありません。ゲームを1回起動してください。"),
    "log_no_dotnet": ("In the last start, REFramework loaded but .NET didn't.",
                      "前回の起動では、REFrameworkは動きましたが、.NETが動きませんでした。"),
    "log_no_mod": ("In the last start, .NET worked but SF6 Access didn't start.",
                   "前回の起動では、.NETは動きましたが、SF6 Accessが始まりませんでした。"),
    "log_no_bridge": ("In the last start, SF6 Access ran but didn't reach the speech bridge.",
                      "前回の起動では、SF6 Accessは動きましたが、声の橋渡し役につながりませんでした。"),
    "log_ok": ("In the last start, SF6 Access ran and sent {0} lines to speech.",
               "前回の起動では、SF6 Accessが動いて、{0}件の文を声に送りました。"),
}


def text(key, *values):
    english, japanese = TEXTS[key]
    return (japanese if LANGUAGE == "ja" else english).format(*values)
