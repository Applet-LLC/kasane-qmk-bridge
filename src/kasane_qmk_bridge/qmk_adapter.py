# SPDX-License-Identifier: GPL-2.0-or-later
"""Everything that touches QMK lives here (the one place to change when QMK changes).

QMK is used through its public command line only (`qmk info`, `qmk list-keyboards`, `qmk c2json`, `qmk json2c`, `qmk compile`;
documented on docs.qmk.fm) and through plain files in the user's qmk_firmware checkout. The `qmk` package is not imported.

ASSUMPTIONS THAT COULD NOT BE CHECKED ON THE MACHINE THIS WAS WRITTEN ON (no qmk_firmware was available): the exact shape of
`qmk info -f json` (read here as {"layouts": {NAME: {"layout": [{"matrix": [r, c], "x":, "y":, "w":, "h":, "label":}]}}}) and
that `qmk c2json` prints a keymap.json to stdout. See README.md "Not verified".
"""

from __future__ import annotations

import configparser
import json
import os
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from .protocol import (
    KEYBOARD_RE, MAX_FILE_BYTES, NO_QMK, NO_TOOLCHAIN, NOT_FOUND, PARSE_FAILED, BridgeError, QmkInfo, check_keyboard, check_keymap,
)

TEST_QMK_ENV = "KASANE_QMK_BRIDGE_QMK"  # a path to a `qmk` replacement (used by the tests; also lets a user point at a specific qmk)


# ---------------------------------------------------------------------------
# Finding QMK
# ---------------------------------------------------------------------------

def _looks_like_qmk_home(path: Path) -> bool:
    return (path / "keyboards").is_dir()


def _qmk_ini_candidates() -> list[Path]:
    home = Path.home()
    cands = [home / ".config" / "qmk" / "qmk.ini"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        cands.append(Path(appdata) / "qmk" / "qmk.ini")
    return cands


def find_qmk_home(explicit: str | None) -> Path:
    """--qmk-home, then $QMK_HOME, then qmk.ini (user.qmk_home), then ~/qmk_firmware, then QMK MSYS."""
    tried: list[str] = []
    candidates: list[str | Path] = []
    if explicit:
        candidates.append(explicit)
    elif os.environ.get("QMK_HOME"):
        candidates.append(os.environ["QMK_HOME"])
    if not explicit:
        for ini in _qmk_ini_candidates():
            if ini.is_file():
                cp = configparser.ConfigParser()
                try:
                    cp.read(ini, encoding="utf-8")
                    value = cp.get("user", "qmk_home", fallback=None)
                except (configparser.Error, OSError):
                    value = None
                if value:
                    candidates.append(value)
        candidates.append(Path.home() / "qmk_firmware")
        msys = Path("C:/QMK_MSYS/home")
        if msys.is_dir():
            candidates.extend(sorted(msys.glob("*/qmk_firmware")))
    for c in candidates:
        p = Path(c).expanduser()
        tried.append(str(p))
        if _looks_like_qmk_home(p):
            return p.resolve()
    raise BridgeError("qmk-not-found", "qmk_firmware was not found (looked at: " + ", ".join(tried or ["(nothing)"]) + "). Pass --qmk-home or set QMK_HOME.", NO_QMK)


def read_git_commit(home: Path) -> str:
    """The commit of the checkout, read from .git files directly (no git command). 'unknown' if it is not a git checkout."""
    git = home / ".git"
    try:
        if git.is_file():  # a worktree/submodule: "gitdir: path"
            text = git.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir:"):
                git = (home / text.split(":", 1)[1].strip()).resolve()
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref:"):
            ref = head.split(":", 1)[1].strip()
            ref_file = git / ref
            if ref_file.is_file():
                return ref_file.read_text(encoding="utf-8").strip()[:12]
            packed = git / "packed-refs"
            if packed.is_file():
                for line in packed.read_text(encoding="utf-8").splitlines():
                    if line.endswith(" " + ref) and not line.startswith("#"):
                        return line.split(" ", 1)[0][:12]
            return "unknown"
        return head[:12]
    except OSError:
        return "unknown"


def qmk_info(home: Path | None) -> QmkInfo:
    if home is None:
        return QmkInfo()
    return QmkInfo(home=str(home).replace("\\", "/"), version="unknown", commit=read_git_commit(home))


# ---------------------------------------------------------------------------
# Running qmk
# ---------------------------------------------------------------------------

def _msys_bash() -> str | None:
    for p in ("C:/QMK_MSYS/usr/bin/bash.exe", "C:/QMK_MSYS/msys2_shell.cmd"):
        if p.endswith("bash.exe") and Path(p).is_file():
            return p
    return None


def toolchain() -> dict[str, Any]:
    for exe in ("avr-gcc", "arm-none-eabi-gcc"):
        found = shutil.which(exe)
        if found:
            return {"found": True, "path": found}
    bash = _msys_bash()
    return {"found": bash is not None, "path": bash}


def run_qmk(args: list[str], home: Path, timeout: float, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Runs `qmk <args>` without a shell. Arguments are a list; with QMK MSYS they are quoted with shlex for bash."""
    env = dict(os.environ)
    env["QMK_HOME"] = str(home)
    env["PYTHONIOENCODING"] = "utf-8"
    override = os.environ.get(TEST_QMK_ENV)
    if override:
        cmd = [sys.executable, override] if override.lower().endswith(".py") else [override]
        cmd += args
    elif shutil.which("qmk"):
        cmd = [shutil.which("qmk") or "qmk"] + args
    elif _msys_bash():
        cmd = [_msys_bash() or "bash", "-lc", "qmk " + " ".join(shlex.quote(a) for a in args)]
    else:
        raise BridgeError("qmk-cli-not-found", "The `qmk` command was not found. Install the QMK CLI (QMK MSYS) or put it on PATH.", NO_TOOLCHAIN)
    try:
        return subprocess.run(cmd, cwd=str(cwd or home), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as ex:
        raise BridgeError("timeout", f"qmk did not finish in {int(timeout)} seconds", 1) from ex
    except OSError as ex:
        raise BridgeError("qmk-cli-failed", f"could not run qmk: {ex}", NO_TOOLCHAIN) from ex


def extract_json(text: str) -> Any:
    """qmk may print log lines before the JSON; parse from the first '{' or '['."""
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise BridgeError("parse-failed", "qmk printed no JSON", PARSE_FAILED)
    try:
        return json.loads(text[min(starts):])
    except json.JSONDecodeError as ex:
        raise BridgeError("parse-failed", f"could not read the JSON from qmk: {ex}", PARSE_FAILED) from ex


# ---------------------------------------------------------------------------
# Keyboards
# ---------------------------------------------------------------------------

def list_keyboards(home: Path, contains: str | None, limit: int) -> list[str]:
    cp = run_qmk(["list-keyboards"], home, 60)
    if cp.returncode != 0:
        raise BridgeError("qmk-failed", (cp.stderr or cp.stdout or "qmk list-keyboards failed").strip()[:500], 1)
    names = [line.strip() for line in cp.stdout.splitlines() if KEYBOARD_RE.match(line.strip())]
    if contains:
        names = [n for n in names if contains.lower() in n.lower()]
    return names[:limit]


def keyboard_info(home: Path, keyboard: str) -> dict[str, Any]:
    check_keyboard(keyboard)
    cp = run_qmk(["info", "-kb", keyboard, "-f", "json"], home, 60)
    if cp.returncode != 0:
        text = (cp.stderr or cp.stdout or "").strip()
        raise BridgeError("keyboard-not-found", f"qmk could not describe {keyboard!r}: {text[:300]}", NOT_FOUND)
    info = extract_json(cp.stdout)
    if not isinstance(info, dict) or not isinstance(info.get("layouts"), dict) or not info["layouts"]:
        raise BridgeError("parse-failed", f"{keyboard!r} has no layouts in the qmk info output", PARSE_FAILED)
    return info


def find_keymap_file(home: Path, keyboard: str, keymap: str) -> Path | None:
    """keyboards/<kb>/keymaps/<km>/keymap.json (or keymap.c), looking in the keyboard's folder and then its parents (rev folders)."""
    check_keymap(keymap)
    base = home / "keyboards"
    parts = keyboard.split("/")
    for depth in range(len(parts), 0, -1):
        folder = base.joinpath(*parts[:depth]) / "keymaps" / keymap
        for name in ("keymap.json", "keymap.c"):
            f = folder / name
            if f.is_file():
                return f
    return None


def read_limited(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise BridgeError("file-too-large", f"{path.name} is larger than {MAX_FILE_BYTES} bytes", 2)
    return path.read_text(encoding="utf-8", errors="replace")


def keymap_json_from_file(home: Path, keyboard: str, path: Path, keymap: str) -> dict[str, Any]:
    if path.suffix.lower() == ".json":
        data = json.loads(read_limited(path))
        if not isinstance(data, dict):
            raise BridgeError("parse-failed", f"{path.name} is not a keymap.json object", PARSE_FAILED)
        return data
    return c2json(home, keyboard, path, keymap)


def c2json(home: Path, keyboard: str, path: Path, keymap: str = "default") -> dict[str, Any]:
    check_keyboard(keyboard)
    if not path.is_file():
        raise BridgeError("file-not-found", f"file not found: {path}", NOT_FOUND)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise BridgeError("file-too-large", f"{path.name} is larger than {MAX_FILE_BYTES} bytes", 2)
    cp = run_qmk(["c2json", "-kb", keyboard, "-km", keymap, str(path)], home, 60)
    if cp.returncode != 0:
        raise BridgeError("parse-failed", f"qmk c2json failed: {(cp.stderr or cp.stdout).strip()[:300]}", PARSE_FAILED)
    data = extract_json(cp.stdout)
    if not isinstance(data, dict):
        raise BridgeError("parse-failed", "qmk c2json did not print a keymap.json object", PARSE_FAILED)
    return data


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _messages(text: str) -> list[dict[str, Any]]:
    out = []
    for line in text.splitlines():
        low = line.lower()
        if " error" in low or low.startswith("error"):
            level = "error"
        elif " warning" in low:
            level = "warning"
        else:
            continue
        item: dict[str, Any] = {"level": level, "text": line.strip()[:500]}
        parts = line.split(":", 3)
        if len(parts) >= 3 and parts[1].strip().isdigit():
            item["file"], item["line"] = parts[0].strip(), int(parts[1])
        out.append(item)
        if len(out) >= 100:
            break
    return out


def validate_keymap_json(home: Path, path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise BridgeError("file-not-found", f"file not found: {path}", NOT_FOUND)
    read_limited(path)
    cp = run_qmk(["json2c", str(path)], home, 60)
    log = (cp.stdout + "\n" + cp.stderr).strip()
    return {"ok": cp.returncode == 0, "stage": "json2c", "messages": _messages(log) or ([] if cp.returncode == 0 else [{"level": "error", "text": log[:500]}]), "logTail": "\n".join(log.splitlines()[-200:])}


def _balanced(text: str) -> bool:
    depth = {"(": 0, "{": 0, "[": 0}
    pairs = {")": "(", "}": "{", "]": "["}
    for ch in text:
        if ch in depth:
            depth[ch] += 1
        elif ch in pairs:
            depth[pairs[ch]] -= 1
            if depth[pairs[ch]] < 0:
                return False
    return all(v == 0 for v in depth.values())


def validate_keymap_dir(home: Path, folder: Path, keyboard: str, compile_it: bool, timeout: float) -> dict[str, Any]:
    check_keyboard(keyboard)
    if not (folder / "keymap.c").is_file():
        raise BridgeError("file-not-found", f"keymap.c was not found in {folder}", NOT_FOUND)
    keymap_c = read_limited(folder / "keymap.c")
    msgs: list[dict[str, Any]] = []
    if not _balanced(keymap_c):
        msgs.append({"level": "error", "file": "keymap.c", "text": "the brackets in keymap.c are not balanced"})
    if "QMK_KEYBOARD_H" not in keymap_c:
        msgs.append({"level": "warning", "file": "keymap.c", "text": "keymap.c does not include QMK_KEYBOARD_H"})
    if msgs and any(m["level"] == "error" for m in msgs):
        return {"ok": False, "stage": "syntax", "messages": msgs, "logTail": ""}
    if not compile_it:
        return {"ok": True, "stage": "syntax", "messages": msgs, "logTail": ""}

    # compile: copy to a temporary keymap folder under the keyboard, build, and always remove it again.
    kb_root = home / "keyboards" / Path(*keyboard.split("/"))
    if not kb_root.is_dir():
        raise BridgeError("keyboard-not-found", f"keyboard folder not found: {keyboard}", NOT_FOUND)
    name = "_kasane_validate_" + uuid.uuid4().hex[:8]
    target = kb_root / "keymaps" / name
    if target.exists():
        raise BridgeError("temp-exists", "the temporary keymap folder already exists", 1)
    resolved = target.resolve()
    if home.resolve() not in resolved.parents or not resolved.name.startswith("_kasane_validate_"):
        raise BridgeError("unsafe-path", "refusing to write outside qmk_firmware", 1)
    try:
        shutil.copytree(folder, target, ignore=shutil.ignore_patterns("*.exe", ".git"))
        cp = run_qmk(["compile", "-kb", keyboard, "-km", name], home, timeout)
    finally:
        if target.exists() and target.name.startswith("_kasane_validate_"):
            shutil.rmtree(target, ignore_errors=True)
    log = (cp.stdout + "\n" + cp.stderr).strip()
    msgs += _messages(log)
    return {"ok": cp.returncode == 0, "stage": "compile", "messages": msgs[:100], "logTail": "\n".join(log.splitlines()[-200:])}
