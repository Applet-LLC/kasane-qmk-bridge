# SPDX-License-Identifier: GPL-2.0-or-later
"""Command line: one JSON document on stdout, exit codes as in docs/QMK-BRIDGE-PROTOCOL.md. Nothing is read from stdin."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from . import PROTOCOL, __version__, qmk_adapter as qa
from .protocol import (
    BAD_ARGS, KEYBOARD_RE, NOT_FOUND, OK, OTHER, VALIDATE_FAILED, BridgeError, QmkInfo, Result, check_keyboard, check_keymap, check_layout,
    emit, envelope,
)


class _Parser(argparse.ArgumentParser):
    """argparse prints usage and exits with 2 on its own; report it as the protocol's error instead."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise BridgeError("bad-argument", message, BAD_ARGS)

    def exit(self, status: int = 0, message: str | None = None) -> None:  # type: ignore[override]
        if status != 0:
            raise BridgeError("bad-argument", (message or "").strip(), BAD_ARGS)
        raise SystemExit(0)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="kasane-qmk-bridge", description="Reads QMK for kasane. Prints one JSON document.")
    sub = p.add_subparsers(dest="command", required=True, parser_class=_Parser)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--qmk-home", default=None)
        sp.add_argument("--timeout", type=float, default=None)
        sp.add_argument("--no-cache", action="store_true")

    sub.add_parser("version")
    common(sub.add_parser("env"))
    sp = sub.add_parser("list-keyboards"); common(sp)
    sp.add_argument("--contains", default=None); sp.add_argument("--limit", type=int, default=200)
    sp = sub.add_parser("describe"); common(sp)
    sp.add_argument("--keyboard", required=True); sp.add_argument("--layout", default=None)
    sp.add_argument("--keymap", default="default"); sp.add_argument("--normalize", action="store_true")
    sp = sub.add_parser("c2json"); common(sp)
    sp.add_argument("--keyboard", required=True); sp.add_argument("--file", required=True); sp.add_argument("--normalize", action="store_true")
    sp = sub.add_parser("normalize"); common(sp)
    sp.add_argument("--keycodes", nargs="+", required=True)
    sp = sub.add_parser("keycodes"); common(sp)
    sp.add_argument("--prefix", default=None)
    sp = sub.add_parser("validate"); common(sp)
    sp.add_argument("--keymap-json", default=None); sp.add_argument("--keymap-dir", default=None)
    sp.add_argument("--keyboard", default=None); sp.add_argument("--compile", action="store_true")
    return p


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_version(_: argparse.Namespace) -> Result:
    found = True
    try:
        qa.find_qmk_home(None)
    except BridgeError:
        found = False
    return Result("version", {"bridgeVersion": __version__, "protocols": [PROTOCOL], "python": sys.version.split()[0], "qmkFound": found})


def cmd_env(a: argparse.Namespace) -> Result:
    home = qa.find_qmk_home(a.qmk_home)
    info = qa.qmk_info(home)
    return Result("env", {"qmkHome": info.home, "version": info.version, "commit": info.commit, "toolchain": qa.toolchain()}, qmk=info)


def cmd_list_keyboards(a: argparse.Namespace) -> Result:
    home = qa.find_qmk_home(a.qmk_home)
    names = [n for n in qa.list_keyboards(home, a.contains, max(1, min(a.limit, 1000))) if KEYBOARD_RE.match(n)]
    return Result("list-keyboards", {"keyboards": names, "aliases": {}}, qmk=qa.qmk_info(home))


def _normalize_layers(home: Path, layers: list[Any], warnings: list[str]) -> list[Any]:
    """Replaces language aliases (JP_YEN -> KC_INT3) in every layer. Names QMK does not know (keymap.c's own enum names such as _LOWER) stay as written."""
    try:
        data = qa.keycode_data(home)
    except BridgeError as ex:
        warnings.append(f"--normalize was skipped: {ex.message}")
        return layers
    unique = sorted({str(k) for layer in layers if isinstance(layer, list) for k in layer})
    results = qa.normalize_keycodes(data, unique)
    mapped = {r["in"]: (r["out"] if r["known"] else r["in"]) for r in results}
    unknown = sum(1 for r in results if not r["known"])
    if unknown:
        warnings.append(f"{unknown} keycode name(s) are not in this QMK's keycode list (for example names defined by the keymap.c itself); they are returned as written")
    return [[mapped.get(str(k), str(k)) for k in layer] if isinstance(layer, list) else layer for layer in layers]


def cmd_describe(a: argparse.Namespace) -> Result:
    check_keyboard(a.keyboard)
    check_keymap(a.keymap)
    if a.layout:
        check_layout(a.layout)
    home = qa.find_qmk_home(a.qmk_home)
    warnings: list[str] = []
    info = qa.keyboard_info(home, a.keyboard)
    layouts: dict[str, Any] = info["layouts"]

    # the default keymap (if it exists) decides which layout to use unless one was asked for
    keymap_data: dict[str, Any] | None = None
    keymap_file = qa.find_keymap_file(home, a.keyboard, a.keymap)
    if keymap_file is not None:
        try:
            keymap_data = qa.keymap_json_from_file(home, a.keyboard, keymap_file, a.keymap)
        except BridgeError as ex:
            warnings.append(f"the default keymap could not be read: {ex.message}")
        except (ValueError, OSError) as ex:
            warnings.append(f"the default keymap could not be read: {ex}")
    else:
        warnings.append(f"no keymap named {a.keymap!r} was found for this keyboard")

    # layout_aliases (e.g. LAYOUT -> LAYOUT_ortho_4x12): a keymap may name a layout by an alias
    aliases: dict[str, str] = {k: v for k, v in (info.get("layout_aliases") or {}).items() if isinstance(k, str) and isinstance(v, str)}
    if keymap_data is not None and isinstance(keymap_data.get("layout"), str) and keymap_data["layout"] not in layouts:
        resolved = aliases.get(keymap_data["layout"])
        if resolved in layouts:
            keymap_data = {**keymap_data, "layout": resolved}
    wanted = aliases.get(a.layout, a.layout) if a.layout else None
    chosen = wanted or (keymap_data or {}).get("layout")
    if chosen not in layouts:
        if a.layout:
            raise BridgeError("layout-not-found", f"layout {a.layout!r} is not a layout of {a.keyboard}", NOT_FOUND)
        chosen = next(iter(layouts))
    check_layout(chosen)

    raw_keys = layouts[chosen].get("layout", []) if isinstance(layouts[chosen], dict) else []
    keys = []
    for i, k in enumerate(raw_keys):
        item: dict[str, Any] = {"index": i}
        if isinstance(k, dict):
            if isinstance(k.get("matrix"), list) and len(k["matrix"]) == 2:
                item["matrix"] = k["matrix"]
            for f in ("x", "y", "w", "h"):
                if isinstance(k.get(f), (int, float)):
                    item[f] = k[f]
            if isinstance(k.get("label"), str):
                item["label"] = k["label"][:100]
        keys.append(item)
    if not 1 <= len(keys) <= 512:
        raise BridgeError("parse-failed", f"the layout {chosen} has {len(keys)} keys", 5)

    default_keymap: dict[str, Any] | None = None
    if keymap_data is not None:
        layers = keymap_data.get("layers")
        if keymap_data.get("layout") != chosen:
            warnings.append(f"the default keymap uses layout {keymap_data.get('layout')!r}, not {chosen!r}; it is not used for the key positions")
        elif isinstance(layers, list) and layers and all(isinstance(l, list) and len(l) == len(keys) for l in layers):
            default_keymap = {"name": a.keymap, "source": keymap_file.name if keymap_file else "", "layout": chosen,
                              "layers": [[str(k) for k in layer] for layer in layers]}
        else:
            warnings.append("the default keymap does not have the same number of keys as the layout")
    if a.normalize and default_keymap is not None:
        default_keymap["layers"] = _normalize_layers(home, default_keymap["layers"], warnings)

    data = {
        "keyboard": qa.resolve_keyboard(home, a.keyboard), "requested": a.keyboard,
        "keyboardName": info.get("keyboard_name"), "manufacturer": info.get("manufacturer"),
        "layouts": [{"name": n, "keyCount": len(v.get("layout", [])) if isinstance(v, dict) else 0, "aliasOf": None} for n, v in layouts.items()]
                   + [{"name": al, "keyCount": len(layouts[t].get("layout", [])) if isinstance(layouts[t], dict) else 0, "aliasOf": t}
                      for al, t in aliases.items() if t in layouts and al not in layouts],
        "layout": chosen, "keys": keys, "defaultKeymap": default_keymap,
        "features": {"combo": bool((info.get("features") or {}).get("combo")), "tapDance": bool((info.get("features") or {}).get("tap_dance")),
                     "keyOverride": bool((info.get("features") or {}).get("key_override"))},
    }
    return Result("describe", data, warnings, qa.qmk_info(home))


def cmd_c2json(a: argparse.Namespace) -> Result:
    check_keyboard(a.keyboard)
    home = qa.find_qmk_home(a.qmk_home)
    data = qa.c2json(home, a.keyboard, Path(a.file))
    warnings: list[str] = []
    if a.normalize and isinstance(data.get("layers"), list):
        data["layers"] = _normalize_layers(home, data["layers"], warnings)
    return Result("c2json", {"keymapJson": data}, warnings, qa.qmk_info(home))


def cmd_normalize(a: argparse.Namespace) -> Result:
    names = list(a.keycodes)
    if len(names) > 5000 or any(len(n) > 200 for n in names):
        raise BridgeError("bad-argument", "too many keycodes, or one is longer than 200 characters", BAD_ARGS)
    home = qa.find_qmk_home(a.qmk_home)
    data = qa.keycode_data(home, not a.no_cache)
    return Result("normalize", {"results": qa.normalize_keycodes(data, names)}, qmk=qa.qmk_info(home))


def cmd_keycodes(a: argparse.Namespace) -> Result:
    home = qa.find_qmk_home(a.qmk_home)
    data = qa.keycode_data(home, not a.no_cache)
    items = [{"name": e["name"], "aliases": e.get("aliases", []), "value": e.get("value")} for e in data["keycodes"] if isinstance(e, dict) and isinstance(e.get("name"), str)]
    if a.prefix:
        items = [e for e in items if e["name"].startswith(a.prefix) or any(x.startswith(a.prefix) for x in e["aliases"])]
    return Result("keycodes", {"specVersion": data.get("specVersion"), "keycodes": items}, qmk=qa.qmk_info(home))


def cmd_validate(a: argparse.Namespace) -> Result:
    home = qa.find_qmk_home(a.qmk_home)
    timeout = a.timeout or 600.0
    if a.keymap_json:
        data = qa.validate_keymap_json(home, Path(a.keymap_json))
    elif a.keymap_dir and a.keyboard:
        data = qa.validate_keymap_dir(home, Path(a.keymap_dir), a.keyboard, a.compile, timeout)
    else:
        raise BridgeError("bad-argument", "give --keymap-json, or --keymap-dir with --keyboard", BAD_ARGS)
    result = Result("validate", data, qmk=qa.qmk_info(home))
    if not data["ok"]:
        # still report the details: ok=false is for failures of the bridge itself, so the details go in data and the exit code says "validation failed"
        result.warnings.append("validation failed")
    return result


COMMANDS = {
    "version": cmd_version, "env": cmd_env, "list-keyboards": cmd_list_keyboards, "describe": cmd_describe, "c2json": cmd_c2json,
    "normalize": cmd_normalize, "keycodes": cmd_keycodes, "validate": cmd_validate,
}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv and not argv[0].startswith("-") else "version"
    try:
        args = build_parser().parse_args(argv)
        command = args.command
        result = COMMANDS[command](args)
        emit(envelope(command, True, result.data, result.warnings, None, result.qmk))
        if command == "validate" and result.data and not result.data.get("ok", True):
            return VALIDATE_FAILED
        return OK
    except BridgeError as ex:
        emit(envelope(command, False, None, [], {"code": ex.code, "message": ex.message}, QmkInfo()))
        return ex.exit_code
    except SystemExit as ex:
        return int(ex.code or 0)
    except Exception as ex:  # a bug in the bridge must still produce the protocol's error document
        emit(envelope(command, False, None, [], {"code": "internal-error", "message": f"{type(ex).__name__}: {ex}"[:500]}, QmkInfo()))
        return OTHER
