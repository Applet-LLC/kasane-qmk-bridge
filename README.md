# kasane-qmk-bridge

A helper program for the QMK export and import of [kasane](https://github.com/Applet-LLC/kasane). It has one purpose: to read a keyboard's definition
and default keymap from QMK, and give kasane the key positions.

[日本語の説明](#日本語)

## What it does, and what it does not

What it does:

- Finds the key positions and the layouts (`LAYOUT_xxx`) from a keyboard name.
- Reads the keyboard's default keymap. kasane uses it to match each position to a physical key.
- From the command line only (the kasane window does not use these): lists the keyboard names that QMK has, converts keymap.c to keymap.json, checks
  keycode names, and checks whether a keymap compiles.

What it does not do:

- Write firmware to a keyboard. Do that with QMK (`qmk flash`, QMK Toolbox and so on).
- Give you a firmware file. The compile check removes what it built; build the firmware with `qmk compile`.
- Read or change the settings inside a connected keyboard. It never talks to the keyboard, so you do not need to have one connected.
- Convert or write out kasane's settings. kasane does that itself.
- Look up keyboards that are not in your `qmk_firmware`, such as those whose maker distributes the definition separately.

## Getting started

You need the bridge only to look up key positions by keyboard name. kasane can also use a template keymap.json, without the bridge.

1. Get QMK ready.
   - Download `QMK_MSYS.exe` from the [QMK MSYS](https://msys.qmk.fm/) site (**Latest Version**) and install it. The default location is `C:\QMK_MSYS`.
   - Start QMK MSYS, type `qmk setup` and press Enter. When it asks whether to download (clone) QMK, answer `y`.
   - The QMK source is downloaded into `C:\Users\<your user name>\qmk_firmware` (the default). An empty folder with that name is not enough.
2. Download `kasane-qmk-bridge-<version>-win-x64.zip` from [Releases](https://github.com/Applet-LLC/kasane-qmk-bridge/releases) and extract it to a folder
   on your PC's own drive, for example `C:\Users\<your user name>\kasane-qmk-bridge`. The exe is then
   `C:\Users\<your user name>\kasane-qmk-bridge\kasane-qmk-bridge.exe`. A network folder (`\\server\...`) does not work. kasane remembers where the exe is,
   so choose a folder you will not move or delete.
3. In kasane 1.04 or later, choose a QMK format in export or import. Under **Key positions**, choose
   **Look it up by keyboard name with the bridge**, then pick `kasane-qmk-bridge.exe` with **Choose exe...**.
4. Enter the keyboard name (e.g. `crkbd/rev1`) and press **Load**. Leave `QMK_HOME` empty unless `qmk_firmware` is not found.
   To find the name, run `kasane-qmk-bridge.exe list-keyboards --contains crkbd` (part of the name).

To check the bridge by itself, run `kasane-qmk-bridge.exe env`.

## Commands

| Command | |
|---|---|
| `version` | protocol versions, whether qmk_firmware was found |
| `env [--qmk-home P]` | qmk_firmware location, commit (read from `.git` files, no git command), toolchain |
| `list-keyboards [--contains S] [--limit N]` | keyboard names (`qmk list-keyboards`) |
| `describe --keyboard KB [--layout L] [--keymap default]` | key positions and the default keymap (`qmk info -kb KB -f json`, plus the keymap files) |
| `c2json --keyboard KB --file keymap.c` | keymap.c to keymap.json (`qmk c2json`) |
| `validate (--keymap-json F \| --keymap-dir D --keyboard KB) [--compile]` | `qmk json2c`, a syntax check, or `qmk compile` in a temporary keymap folder (removed afterwards) |
| `normalize --keycodes K1 K2 ...` | language aliases to plain names (`JP_YEN` → `KC_INT3`), and whether QMK knows each name (QMK's `qmk.keycodes`; cached per commit, `--no-cache` skips) |
| `keycodes [--prefix KC_]` | the keycode names, aliases and values of this QMK |

Output is always one UTF-8 JSON document. Exit codes: 0 ok, 1 other, 2 bad arguments, 3 no qmk_firmware, 4 keyboard/layout/keymap not found,
5 parse failed, 6 validation failed, 7 no toolchain.

## How it works with kasane

kasane (Apache-2.0) never contains QMK's code or data. Whatever needs QMK is done here, in a separate program under the GPL (GPL-2.0-or-later, like QMK),
and kasane talks to it only by starting it and reading one JSON document from its standard output. There is no DLL and no library linking. The protocol is in
kasane's [docs/QMK-BRIDGE-PROTOCOL.md](https://github.com/Applet-LLC/kasane/blob/main/docs/QMK-BRIDGE-PROTOCOL.md).

## Finding qmk_firmware

`--qmk-home`, then `QMK_HOME`, then `user.qmk_home` in `~/.config/qmk/qmk.ini`, then `~/qmk_firmware`, then `C:\QMK_MSYS\home\*\qmk_firmware`.
The `qmk` command is taken from PATH, or run through QMK MSYS's bash.

## Build and test

```powershell
python -I -m unittest discover -s tests -v     # no extra packages needed
pwsh build.ps1                                 # dist\kasane-qmk-bridge-<ver>-win-x64.zip and -src.zip (needs PyInstaller)
pwsh build.ps1 -Sign                           # the same, with the exe signed (for a release)
```

## Verified, and not yet

Run against a real QMK (qmk_firmware commit 8c04f471f6dd, QMK MSYS 1.2.0 CLI, 2026-12-19):

- `planck/rev6`: `env`, `list-keyboards`, `describe` (key positions, layouts and `layout_aliases`, the default `keymap.c` through `c2json`), `c2json`,
  `normalize`, `keycodes`, `validate --keymap-json` (`qmk json2c`), and `validate --keymap-dir ... --compile` (a keymap.c / config.h / rules.mk with
  tap dance, combos, key overrides and macros written by kasane built into a firmware of about 66 KB). The temporary keymap folder and the build files are
  removed afterwards.
- `crkbd/rev1` (split): `describe`, and kasane's exports through `qmk json2c` and `qmk compile`.
- `0xc7/61key` (`keyboard.json` only) and renamed keyboards (`2_milk` → `spaceman/2_milk`, `crkbd` → `crkbd/rev1`): `describe`.

Not verified: how the firmware behaves on a real keyboard, `QMK_USERSPACE`, a `qmk` that is on PATH (not through QMK MSYS), and other versions of QMK.
Some default keymaps cannot be read by `qmk c2json`; `describe` then gives a warning and no default keymap. The unit tests use a stand-in for `qmk`
(`tests/fake_qmk.py`) and only show that the plumbing works.

## 日本語

[kasane](https://github.com/Applet-LLC/kasane) の QMK のエクスポートとインポートを補助するプログラムです。目的は、QMK からキーボードの定義と
既定のキーマップを読み取り、キーの位置を kasane に渡すことです。

### 実現する機能

- キーボード名から、キーの位置とレイアウト（`LAYOUT_xxx`）を調べる。
- そのキーボードの既定のキーマップを読み取る。kasane は、これを使って位置と物理キーを対応させる。
- コマンドラインだけの機能（kasane の画面では使わない）: QMK にあるキーボード名の一覧、keymap.c から keymap.json への変換、キーコード名の確認、キーマップがコンパイルできるかの確認。

### 対象外の機能

- ファームウェアの書き込み。QMK 側（`qmk flash`、QMK Toolbox など）で行ってください。
- ファームウェアのファイルの作成。コンパイルの確認で作ったファイルは消します。ファームウェアは `qmk compile` で作ってください。
- 接続したキーボードの中の設定の読み取りと変更。キーボードとは通信しないので、本体をつなぐ必要はありません。
- kasane の設定の変換と書き出し。kasane 本体が行います。
- `qmk_firmware` に定義が無いキーボードを調べること（メーカーが定義を独自に配布している機種など）。

### 使い方

キーボード名から位置を調べるときだけ必要です。テンプレートの keymap.json を使う場合は要りません。

1. QMK を用意します。
   - [QMK MSYS](https://msys.qmk.fm/) のサイトの「Latest Version」から `QMK_MSYS.exe` をダウンロードして、インストールします。既定のインストール先は
     `C:\QMK_MSYS` です。
   - QMK MSYS を起動し、`qmk setup` と入力して Enter を押します。QMK をダウンロード（clone）するか聞かれたら、`y` と答えます。
   - QMK のソース一式が、既定では `C:\Users\<ユーザー名>\qmk_firmware` にダウンロードされます。同じ名前の空のフォルダを作るだけでは動きません。
2. [Releases](https://github.com/Applet-LLC/kasane-qmk-bridge/releases) から `kasane-qmk-bridge-<版>-win-x64.zip` をダウンロードし、
   PC 内のフォルダに展開します。例えば `C:\Users\<ユーザー名>\kasane-qmk-bridge` に展開すると、exe の場所は
   `C:\Users\<ユーザー名>\kasane-qmk-bridge\kasane-qmk-bridge.exe` になります。ネットワーク上のフォルダ（`\\server\...`）では使えません。
   kasane が exe の場所を覚えるので、あとで移動や削除をしないフォルダを選んでください。
3. kasane 1.04 以降のエクスポートかインポートで QMK の形式を選びます。「位置の対応」で「ブリッジで、キーボード名から引く」を選び、
   「exe を選ぶ...」で `kasane-qmk-bridge.exe` を指定します。
4. キーボード名（例: `crkbd/rev1`）を入れて「読み込む」を押します。`QMK_HOME` は、`qmk_firmware` が見つからないときだけ入れてください。
   名前は `kasane-qmk-bridge.exe list-keyboards --contains crkbd`（名前の一部）で探せます。

ブリッジだけで動作を確かめるには、`kasane-qmk-bridge.exe env` を実行します。

ライセンスは GPL-2.0-or-later です。QMK のコードやデータは含みません。

## License

GPL-2.0-or-later. When you hand out the exe, hand out the matching source (`-src.zip`) with it.
