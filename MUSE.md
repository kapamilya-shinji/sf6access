# Muse へ: SF6 Access を Steam Deck に入れる手順

Steam Deck（SteamOS）のストリートファイター6で、メニューとランクを Speech Dispatcher で読み上げるようにする手順です。
Shinji はデスクトップモードを使わないので、入れて確かめるところまで Muse が Steam Deck で実行してください。

中身は、このリポジトリの `linux-steam-deck` ブランチにあります。この `main` には、この手順書しか足していません。

## 1. 前もって確かめる

- ストリートファイター6が入っていて、1回は起動したことがある。今は終了している。
- `deck` ユーザーのシェルで実行する。`sudo` は付けない。

```bash
spd-say -w "hello"; echo $?             # 声が出て 0
systemctl --user show-environment >/dev/null && echo systemd-ok
```

`systemd-ok` が出ないときは、先に `export XDG_RUNTIME_DIR=/run/user/$(id -u)` を実行する。

## 2. 入れる（更新も同じ1行）

```bash
{ [ -d ~/sf6access-linux ] || git clone -q --depth 1 -b linux-steam-deck https://github.com/kapamilya-shinji/sf6Access.git ~/sf6access-linux; } && git -C ~/sf6access-linux pull -q && python3 ~/sf6access-linux/linux/install.py --lang en; echo "rc=$?"
```

- `rc=0` で「SF6 Access is ready.」と声が出れば成功。約100MBをダウンロードするので、数分かかることがある。
- `rc=1` のときは、止まった理由が最後の行に出る。片付けてから同じ1行をもう一度実行すれば、続きから進む。
- 作者の公式リリースの SF6 Access と、マイクロソフトの .NET 10 が入る。パスワードも、Steam の起動オプションの変更も要らない。
- 試合中の表示（ハードノックダウン、ロック、強制ダウンなど）の読み上げは、最初から切ってある。

## 3. 確かめる

```bash
python3 ~/sf6access-linux/linux/install.py --check --lang en
```

全部 `OK:` なら、ゲームモードに戻して（デスクトップモードに切り替えたときだけ）、Shinji に「入った。ゲームを起動して、メニューが読まれるか聞いて。最初の1回は数分黙ることがある」と伝える。

`Missing:` が出たとき、またはゲームを起動しても喋らないときは、自分で直さずに、`--check` をもう一度実行して、できた `~/sf6access-report.txt` を Shinji に渡す。報告には対戦相手の名前が入ることがあるので、公開の場所には貼らない。

## 4. 消す

```bash
python3 ~/sf6access-linux/linux/install.py --uninstall --lang en
```

Steam でゲームをアンインストールしたときは、約1分後に自分で消える。

## 守ること

- `sudo`、`steamos-readonly disable`、`pacman` は使わない。
- このリポジトリに push しない。プルリクも出さない。出すかどうかは Shinji が決める。

くわしい説明: [linux-steam-deck ブランチの linux/MUSE.md](https://github.com/kapamilya-shinji/sf6Access/blob/linux-steam-deck/linux/MUSE.md)
