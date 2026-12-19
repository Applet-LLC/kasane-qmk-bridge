# SPDX-License-Identifier: GPL-2.0-or-later
"""A stand-in for the `qmk` command used by the tests. It is NOT QMK and says nothing about what real QMK prints:
the shapes below are the ones kasane_qmk_bridge ASSUMES (see README.md, "Not verified")."""

import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
home = Path(os.environ["QMK_HOME"])

INFO = {
    "keyboard_name": "mini", "manufacturer": "kasane test", "features": {"combo": False, "tap_dance": True},
    "layouts": {"LAYOUT_mini": {"layout": [
        {"matrix": [0, 0], "x": 0, "y": 0, "label": "A"}, {"matrix": [0, 1], "x": 1, "y": 0, "label": "B"}, {"matrix": [0, 2], "x": 2, "y": 0}]},
        "LAYOUT_big": {"layout": [{"matrix": [0, i], "x": i, "y": 0} for i in range(5)]}},
}

if args[:1] == ["list-keyboards"]:
    print("kasane_test/mini\nkasane_test/other\nplanck/rev6")
elif args[:1] == ["info"]:
    kb = args[args.index("-kb") + 1]
    if kb != "kasane_test/mini":
        print(f"Error: no such keyboard {kb}", file=sys.stderr)
        sys.exit(1)
    print("Ψ log line before the JSON")
    print(json.dumps(INFO))
elif args[:1] == ["__keycode-data__"]:
    print(json.dumps({"specVersion": "0.0.9", "keycodes": [
        {"name": "KC_A", "aliases": [], "value": "0x0004", "group": "basic"},
        {"name": "KC_INTERNATIONAL_3", "aliases": ["KC_INT3"], "value": "0x0089", "group": "basic"},
        {"name": "KC_LANGUAGE_1", "aliases": ["KC_LNG1"], "value": "0x0090", "group": "basic"}],
        "languageAliases": {"JP_YEN": "KC_INT3", "JP_ZKHK": "KC_GRV"}}))
elif args[:1] == ["c2json"]:
    path = Path(args[-1])
    if "BROKEN" in path.read_text(encoding="utf-8"):
        print("Error: cannot parse", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"keyboard": "kasane_test/mini", "layout": "LAYOUT_mini", "layers": [["KC_A", "KC_B", "KC_C"]]}))
elif args[:1] == ["json2c"]:
    text = Path(args[-1]).read_text(encoding="utf-8")
    if "BAD" in text:
        print("keymap.json:1: error: bad keycode BAD", file=sys.stderr)
        sys.exit(1)
    print("// generated")
elif args[:1] == ["compile"]:
    kb = args[args.index("-kb") + 1]
    km = args[args.index("-km") + 1]
    keymap_c = home / "keyboards" / Path(*kb.split("/")) / "keymaps" / km / "keymap.c"
    if not keymap_c.is_file():
        print("Error: keymap.c is missing", file=sys.stderr)
        sys.exit(1)
    if "COMPILE_ERROR" in keymap_c.read_text(encoding="utf-8"):
        print("keymap.c:3: error: expected ';'", file=sys.stderr)
        sys.exit(1)
    print("Compiling: keymap.c   [OK]\nCopying firmware ...")
else:
    print("unknown", args, file=sys.stderr)
    sys.exit(2)
