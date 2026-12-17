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
| `normalize`, `keycodes` | **not implemented yet** (answer `not-implemented`) |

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

## Not verified

This was written on a machine without qmk_firmware and without the QMK source, so **it has not been run against real QMK**. The tests use a stand-in
for `qmk` (`tests/fake_qmk.py`) and a hand-made folder, which only show that the plumbing (arguments, JSON, exit codes, cleanup) works. Assumed, and to be
checked on a real QMK before relying on it:

- `qmk info -kb KB -f json` prints (possibly after log lines) a JSON object with `layouts.<NAME>.layout[]` entries carrying `matrix`, `x`, `y`, `w`, `h`, `label`.
- `qmk c2json -kb KB -km KM FILE` prints a keymap.json to standard output.
- `qmk json2c FILE` exits non-zero on a bad keymap.json; `qmk compile -kb KB -km NAME` finds a keymap folder placed under the keyboard's own folder.
- The default keymap lives in `keymaps/<name>/keymap.json` or `keymap.c` of the keyboard's folder or of a parent folder (rev folders).

## License

GPL-2.0-or-later. When you hand out the exe, hand out the matching source (`-src.zip`) with it.
