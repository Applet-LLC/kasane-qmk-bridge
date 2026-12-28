# Changelog

## 0.2.1 — 2026-12-29 (protocol 1, unchanged)

First public release. No command or output changes from the final 0.2.0 source.

- The exe no longer contains OpenSSL (`libcrypto`), which the bridge never used and whose 1.1 license does not go together with the GPL.
- The exe zip now has the license texts of what is inside the exe (`licenses\`), and the source zip no longer has tool caches (`.mypy_cache`).
- `build.ps1 -Sign` signs the exe; `SHA256SUMS` is written next to the zips.
- README: how to get and set up the bridge (English and Japanese), and an up-to-date list of what was verified.

## 0.2.0 — 2026-12-19 (protocol 1, unchanged)

First version run against a real QMK (qmk_firmware commit 8c04f471f6dd, QMK MSYS, `planck/rev6`).

- New: `normalize` (language aliases such as `JP_YEN` → `KC_INT3`; reports names QMK does not know) and `keycodes` (names, aliases, values, spec version),
  read through QMK's own `qmk.keycodes` module (run with QMK's Python). The keycode data is cached per qmk_firmware commit in `%LOCALAPPDATA%\kasane-qmk-bridge\cache\`; `--no-cache` skips it.
- `describe --normalize` and `c2json --normalize` now replace language aliases in the layers (names QMK does not know, such as the enum names of a keymap.c, stay as written, with a warning).
- `describe` returns the keyboard's resolved folder name (`2_milk` → `spaceman/2_milk`, `crkbd` → `crkbd/rev1`, chains of aliases too) through QMK's `qmk.keyboard.keyboard_folder`; `requested` keeps the name as given.
- Fixed: bytes in qmk's messages that decode to lone surrogates no longer break the JSON output.
- Fixed: with QMK MSYS, `qmk` now runs (needs `MSYSTEM=MINGW64`); the login shell's welcome message on stdout no longer breaks the JSON reading;
  the welcome message and colour codes are dropped from `validate` logs.
- Fixed: `describe` resolves `layout_aliases` (the default keymap of `planck/rev6` uses `LAYOUT_planck_grid`, an alias), and lists the aliases in `layouts` with `aliasOf`.
- Fixed: `validate --compile` removed its temporary keymap folder but left `<kb>_<name>.bin` in qmk_firmware and files under `.build`; both are removed now. `firmwareSize` is reported.

## 0.1.0 — 2026-12-17

First version (protocol 1). There is no git on the machine this was written on; versions are tracked here and in `src/kasane_qmk_bridge/__init__.py`.

- Commands: `version`, `env`, `list-keyboards`, `describe`, `c2json`, `validate` (json2c, syntax check, compile).
- **Not implemented yet** (they answer `not-implemented`, exit code 1): `normalize` and `keycodes`. kasane works without them
  (it converts the keycodes it knows and reports the others; it only loses the "is this name valid in your QMK" check).
- No result cache yet.
- Uses the QMK command line only (`qmk info`, `list-keyboards`, `c2json`, `json2c`, `compile`) plus plain files of the qmk_firmware checkout.
- Not verified against a real qmk_firmware (none was available). See README.md, "Not verified".
