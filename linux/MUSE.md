# Muse へ: Steam Deck に SF6 Access を入れる手順

Shinji の Steam Deck で、Muse がそのまま実行するための手順書です。Shinji はデスクトップモードを使わないので、入れるところから確かめるところまで Muse がやってください。
結果は、画面を見なくても分かるように言葉で伝えてください。

- インストーラーは画面を使わない。`deck` ユーザーのシェルがあれば動く。SSH からは試していない。`systemd-ok` が出ないときは、先に `export XDG_RUNTIME_DIR=/run/user/$(id -u)` を実行する。
- デスクトップモードに切り替えたときは、終わったらゲームモードに戻す。
- 案内の言葉はデッキの言語に合わせて出る。Shinji のデッキは英語なので英語になる。ゲームを日本語にして遊ぶときだけ、漢字の読みの辞書が要るので `--lang ja` を付けてもう一度入れる。

## 守ること

- `sudo`、`steamos-readonly disable`、`pacman` は使わない。このインストーラーには要らない。
- Steam の起動オプションは変えない。
- このブランチには push しない。プルリクも出さない。出すかどうかは Shinji が決める。
- 作者の DLL（`SF6Access.dll` など）を GitHub に載せない。
- エラーが出たら、自分で直さずに、出た文と `~/sf6access-report.txt` を Shinji に渡す。

## 1. 取ってくる

フォーク `kapamilya-shinji/sf6Access` のブランチ `linux-steam-deck` から取る。2回目からは更新になる。

```bash
D=~/sf6access-linux
[ -d "$D/.git" ] && git -C "$D" pull -q || git clone -q --depth 1 -b linux-steam-deck https://github.com/kapamilya-shinji/sf6Access.git "$D"
git -C "$D" log --oneline -1
```

圧縮ファイル `sf6access-steamdeck.tar.gz` をもらっているときは、取ってこなくてよい。
その場合は、下の `~/sf6access-linux/linux` を `~/sf6access-steamdeck` に読み替える。

## 2. 前もって確かめる

```bash
python3 --version                       # 3.11 以上
spd-say -w "hello"; echo $?             # 声が出て 0
systemctl --user show-environment >/dev/null && echo systemd-ok
pgrep -fa StreetFighter6.exe || echo "ゲームは動いていない"
```

## 3. 入れる

```bash
python3 ~/sf6access-linux/linux/install.py; echo "rc=$?"
```

`rc=0` で成功。`rc=1` のときは、止まった理由が最後の行に出る。理由を片付けてから同じ行をもう一度動かせば、続きから進む。

GitHub からのダウンロードだけが失敗するとき: ブラウザーで作者の公式リリースの `SF6Access.zip` をダウンロードして、`--mod-zip ~/Downloads/SF6Access.zip` を付けて動かす。

## 4. 確かめる

```bash
python3 ~/sf6access-linux/linux/install.py --check; echo "rc=$?"
```

全部 `OK:` なら（`Missing:` が足りないもの）、Shinji にゲームを起動してもらう。最初の1回は、REFramework の準備で数分黙ることがある。
起動したあとにもう一度 `--check` を動かすと、ゲームの記録から、どこまで動いたかも出る。

- `.NET didn't` → `~/sf6access-report.txt` を渡す。
- `hasn't written REFramework's log yet`（起動したのに出る） → REFramework が読み込まれていない。Steam でゲームに使っている Proton の版も伝える。
- `didn't reach the speech bridge` → `systemctl --user status sf6access-speech.socket sf6access-speech.service --no-pager` の結果も渡す。

## 5. 入る場所

- モッド: ゲームのフォルダー（`dinput8.dll`、`Tolk.dll`、`reframework/`）
- .NET 10 と `dinput8` の設定: `steamapps/compatdata/1364780/pfx`
- 橋渡し役と記録: `~/.local/share/sf6access-speech`
- systemd: `~/.config/systemd/user/sf6access-*`

## 6. 試合中の読み上げ

Shinji の希望で、試合中の表示（ハードノックダウン、ロック、強制ダウンなど）の読み上げは、最初から全部切って入れる。
Shinji に頼まれたときだけ、ゲームのフォルダーの `reframework/plugins/managed/SF6Access.notices.txt` で、その行の `off` を `on` に変える。すぐ効く。
ラウンドの勝ち数は読まれる。モッドに切る設定がない。

## 7. 消す

Steam でストリートファイター6をアンインストールすると、約1分後に、入れたものも全部自分で消えて、声で知らせる。ゲームの更新、別のライブラリへの移動、SDカードを抜いたときには消えない。
ゲームは残して、これだけ消すときは次の行を動かす。

```bash
python3 ~/sf6access-linux/linux/install.py --uninstall
```
