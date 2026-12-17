# Changelog

## 0.1.0 — 2026-12-17

First version (protocol 1). There is no git on the machine this was written on; versions are tracked here and in `src/kasane_qmk_bridge/__init__.py`.

- Commands: `version`, `env`, `list-keyboards`, `describe`, `c2json`, `validate` (json2c, syntax check, compile).
- **Not implemented yet** (they answer `not-implemented`, exit code 1): `normalize` and `keycodes`. kasane works without them
  (it converts the keycodes it knows and reports the others; it only loses the "is this name valid in your QMK" check).
- No result cache yet.
- Uses the QMK command line only (`qmk info`, `list-keyboards`, `c2json`, `json2c`, `compile`) plus plain files of the qmk_firmware checkout.
- Not verified against a real qmk_firmware (none was available). See README.md, "Not verified".
