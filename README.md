# kasane-qmk-bridge

The program that reads QMK for [kasane](../kasane). kasane (Apache-2.0) never contains QMK's code or data; whatever needs QMK is done here, in a
separate program under the GPL (GPL-2.0-or-later, like QMK), and kasane talks to it only by starting it and reading one JSON document from its
standard output. There is no DLL and no library linking. The protocol is in kasane's `docs/QMK-BRIDGE-PROTOCOL.md`.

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
```

## Verified, and not yet

Run against a real QMK (qmk_firmware commit 8c04f471f6dd, QMK MSYS 1.2.0 CLI, 2026-12-19), with `planck/rev6`:

- `env`, `list-keyboards`, `describe` (key positions, layouts and `layout_aliases`, the default `keymap.c` through `c2json`), `c2json`, `normalize`, `keycodes`.
- `validate --keymap-json` (`qmk json2c`) and `validate --keymap-dir ... --compile` (a keymap.c / config.h / rules.mk with tap dance, combos, key overrides and
  macros written by kasane built into a firmware of about 66 KB). The temporary keymap folder and the build files are removed afterwards.

Not verified: other keyboards (split keyboards, keyboards with `keyboard.json` only, renamed keyboards through `keyboard_aliases`), `QMK_USERSPACE`,
a `qmk` that is on PATH (not through QMK MSYS), and other versions of QMK. The unit tests use a stand-in for `qmk` (`tests/fake_qmk.py`) and only show that the
plumbing works.

## License

GPL-2.0-or-later. When you hand out the exe, hand out the matching source (`-src.zip`) with it.
