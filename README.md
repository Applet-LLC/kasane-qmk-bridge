# kasane-qmk-bridge

The program that reads QMK for [kasane](https://github.com/Applet-LLC/kasane). kasane (Apache-2.0) never contains QMK's code or data; whatever needs QMK is done here, in a
separate program under the GPL (GPL-2.0-or-later, like QMK), and kasane talks to it only by starting it and reading one JSON document from its
standard output. There is no DLL and no library linking. The protocol is in kasane's
[docs/QMK-BRIDGE-PROTOCOL.md](https://github.com/Applet-LLC/kasane/blob/main/docs/QMK-BRIDGE-PROTOCOL.md).

[日本語の説明](#日本語)

## Getting started

You only need the bridge to look up key positions by keyboard name. kasane can also use a template keymap.json, without the bridge.

1. Install [QMK MSYS](https://msys.qmk.fm/) and run `qmk setup` in it, so that you have a `qmk_firmware` folder.
2. Download `kasane-qmk-bridge-<version>-win-x64.zip` from [Releases](https://github.com/Applet-LLC/kasane-qmk-bridge/releases) and extract it to a folder
   on a local drive.
3. In kasane 1.04 or later, choose a QMK format in export or import. Under **Key positions**, choose
   **Look it up by keyboard name with the bridge**, then pick `kasane-qmk-bridge.exe` with **Choose exe...**.
4. Enter the keyboard name (e.g. `crkbd/rev1`) and press **Load**. Leave `QMK_HOME` empty unless `qmk_firmware` is not found.

To check the bridge by itself, run `kasane-qmk-bridge.exe env`.

## What it does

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

[kasane](https://github.com/Applet-LLC/kasane) の QMK のエクスポートとインポートで、キーボード名からキーの位置を調べるためのプログラムです。
テンプレートの keymap.json を使う場合は、このプログラムは要りません。

1. [QMK MSYS](https://msys.qmk.fm/) をインストールし、その中で `qmk setup` を実行して、`qmk_firmware` フォルダを用意します。
2. [Releases](https://github.com/Applet-LLC/kasane-qmk-bridge/releases) から `kasane-qmk-bridge-<版>-win-x64.zip` をダウンロードし、
   ローカルドライブのフォルダに展開します。
3. kasane 1.04 以降のエクスポートかインポートで QMK の形式を選びます。「位置の対応」で「ブリッジで、キーボード名から引く」を選び、
   「exe を選ぶ...」で `kasane-qmk-bridge.exe` を指定します。
4. キーボード名（例: `crkbd/rev1`）を入れて「読み込む」を押します。`QMK_HOME` は、`qmk_firmware` が見つからないときだけ入れてください。

ブリッジだけで動作を確かめるには、`kasane-qmk-bridge.exe env` を実行します。

ライセンスは GPL-2.0-or-later です。QMK のコードやデータは含みません。

## License

GPL-2.0-or-later. When you hand out the exe, hand out the matching source (`-src.zip`) with it.
