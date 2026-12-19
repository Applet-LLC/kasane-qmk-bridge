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
import re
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
        # qmk.exe in QMK MSYS refuses to run unless MSYSTEM=MINGW64 (a login shell then puts mingw64\\bin on PATH); CHERE_INVOKING keeps cwd.
        env["MSYSTEM"] = "MINGW64"
        env["CHERE_INVOKING"] = "1"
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
    """qmk may print other text first (log lines; with QMK MSYS the login shell's welcome message, which contains '[' in colour codes).
    Try each line that starts with '{' or '[' and return the first that parses as JSON."""
    decoder = json.JSONDecoder()
    pos = 0
    last_error: json.JSONDecodeError | None = None
    for line in text.splitlines(keepends=True):
        if line[:1] in ("{", "["):
            try:
                value, _ = decoder.raw_decode(text, pos)
                return value
            except json.JSONDecodeError as ex:
                last_error = ex
        pos += len(line)
    if last_error is not None:
        raise BridgeError("parse-failed", f"could not read the JSON from qmk: {last_error}", PARSE_FAILED) from last_error
    raise BridgeError("parse-failed", "qmk printed no JSON", PARSE_FAILED)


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


_RESOLVE_HELPER = r"""
import sys
from qmk.keyboard import keyboard_folder
print('RESOLVED:' + keyboard_folder(sys.argv[1]))
"""


def resolve_keyboard(home: Path, keyboard: str) -> str:
    """The keyboard's folder name after QMK resolved renamed keyboards (keyboard_aliases) and default folders. Returns the name as given when this cannot be done."""
    check_keyboard(keyboard)
    if os.environ.get(TEST_QMK_ENV):
        return keyboard
    try:
        cp = _run_qmk_python(home, _RESOLVE_HELPER.replace("sys.argv[1]", repr(keyboard)), 60)
    except BridgeError:
        return keyboard
    for line in cp.stdout.splitlines():
        if line.startswith("RESOLVED:"):
            name = line[len("RESOLVED:"):].strip()
            return name if KEYBOARD_RE.match(name) else keyboard
    return keyboard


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

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def clean_log(text: str) -> str:
    """Drops colour codes and the QMK MSYS login shell's welcome message from qmk's output."""
    text = _ANSI_RE.sub("", text)
    lines = text.splitlines()
    if lines and lines[0].startswith("Welcome to QMK MSYS"):
        i = 0
        while i < len(lines) and not (lines[i].startswith("  run qmk config user.hide_welcome") or lines[i].startswith("  run qmk compile")):
            i += 1
        # skip to the end of the welcome block (the last "  run ..." line)
        while i < len(lines) and lines[i].startswith("  run "):
            i += 1
        lines = lines[i:]
    return "\n".join(lines)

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
    log = clean_log(cp.stdout + "\n" + cp.stderr).strip()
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
        _remove_build_leftovers(home, name)
    log = clean_log(cp.stdout + "\n" + cp.stderr).strip()
    msgs += _messages(log)
    data: dict[str, Any] = {"ok": cp.returncode == 0, "stage": "compile", "messages": msgs[:100], "logTail": "\n".join(log.splitlines()[-200:])}
    size = _firmware_size(log)
    if size is not None:
        data["firmwareSize"] = size
    return data


def _remove_build_leftovers(home: Path, name: str) -> None:
    """`qmk compile` leaves <kb>_<name>.bin/.hex/.uf2 in qmk_firmware and files under .build; remove only those that carry our temporary keymap name."""
    if not name.startswith("_kasane_validate_"):
        return
    for pattern, base in ((f"*{name}.*", home), (f"*{name}*", home / ".build")):
        if not base.is_dir():
            continue
        for f in base.glob(pattern):
            try:
                if f.is_dir():
                    shutil.rmtree(f, ignore_errors=True)
                elif f.is_file():
                    f.unlink()
            except OSError:
                pass


def _firmware_size(log: str) -> int | None:
    """The 'dec' column of the 'Size after:' table printed by qmk compile."""
    lines = log.splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith("Size after") and i + 2 < len(lines):
            parts = lines[i + 2].split()
            if len(parts) >= 4 and parts[3].isdigit():
                return int(parts[3])
    return None


# ---------------------------------------------------------------------------
# Keycode names (keycodes / normalize)
# ---------------------------------------------------------------------------

# Runs inside QMK's own Python (the one that has `qmk` and `hjson` installed), so the keycode spec is read by QMK's own code.
_KEYCODE_HELPER = r"""
import json
from qmk.keycodes import list_languages, load_spec
spec = load_spec('latest')
kcs = [{'name': e['key'], 'aliases': list(e.get('aliases', [])), 'value': v, 'group': e.get('group')} for v, e in spec['keycodes'].items()]
lang = {}
for l in sorted(list_languages()):
    try:
        s = load_spec('latest', l)
    except Exception:
        continue
    for kc, a in (s.get('aliases') or {}).items():
        k = a.get('key') if isinstance(a, dict) else None
        if k:
            lang.setdefault(k, kc)
print(json.dumps({'specVersion': spec.get('version'), 'keycodes': kcs, 'languageAliases': lang}))
"""


def _cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")
    return Path(base) / "kasane-qmk-bridge" / "cache"


def _run_qmk_python(home: Path, source: str, timeout: float) -> subprocess.CompletedProcess[str]:
    """Runs a Python snippet with QMK's lib/python on the path, using the Python that belongs to the qmk install."""
    env = dict(os.environ)
    env["QMK_HOME"] = str(home)
    env["PYTHONIOENCODING"] = "utf-8"
    env["ORIG_CWD"] = str(home)  # qmk.path reads it when it is imported
    override = os.environ.get(TEST_QMK_ENV)
    if override:  # tests: the stand-in prints the same JSON for "__keycode-data__"
        cmd = ([sys.executable, override] if override.lower().endswith(".py") else [override]) + ["__keycode-data__"]
    elif shutil.which("qmk"):
        py = Path(shutil.which("qmk") or "").parent / ("python.exe" if os.name == "nt" else "python")
        env["PYTHONPATH"] = str(home / "lib" / "python")
        cmd = [str(py) if py.is_file() else "python", "-c", source]
    elif _msys_bash():
        env["MSYSTEM"] = "MINGW64"
        env["CHERE_INVOKING"] = "1"
        env["PYTHONPATH"] = str(home / "lib" / "python")
        cmd = [_msys_bash() or "bash", "-lc", "python -c " + shlex.quote(source)]
    else:
        raise BridgeError("qmk-cli-not-found", "The `qmk` command was not found. Install the QMK CLI (QMK MSYS) or put it on PATH.", NO_TOOLCHAIN)
    try:
        return subprocess.run(cmd, cwd=str(home), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as ex:
        raise BridgeError("timeout", f"python did not finish in {int(timeout)} seconds", 1) from ex
    except OSError as ex:
        raise BridgeError("qmk-cli-failed", f"could not run python: {ex}", NO_TOOLCHAIN) from ex


def keycode_data(home: Path, use_cache: bool = True) -> dict[str, Any]:
    """{'specVersion', 'keycodes': [{name, aliases, value, group}], 'languageAliases': {JP_YEN: KC_INT3}} from this QMK's keycode spec.
    Cached per qmk_firmware commit (not cached when the commit is unknown)."""
    commit = read_git_commit(home)
    cache_file = _cache_dir() / f"keycodes-{commit}.json"
    if use_cache and commit != "unknown" and not os.environ.get(TEST_QMK_ENV) and cache_file.is_file():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("keycodes"), list):
                return data
        except (OSError, ValueError):
            pass
    cp = _run_qmk_python(home, _KEYCODE_HELPER, 120)
    if cp.returncode != 0:
        raise BridgeError("qmk-failed", ("could not read the keycode spec: " + clean_log(cp.stderr or cp.stdout)).strip()[:500], 1)
    data = extract_json(cp.stdout)
    if not isinstance(data, dict) or not isinstance(data.get("keycodes"), list):
        raise BridgeError("parse-failed", "the keycode spec has an unexpected shape", PARSE_FAILED)
    if use_cache and commit != "unknown" and not os.environ.get(TEST_QMK_ENV):
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass
    return data


_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def normalize_keycodes(data: dict[str, Any], names: list[str]) -> list[dict[str, Any]]:
    """For each keycode expression: replace language aliases (JP_YEN -> KC_INT3) token by token, and report whether every name in it is known.
    Names directly followed by '(' are functions (MO, LT, ...) and are not checked here."""
    lang: dict[str, str] = {k: v for k, v in (data.get("languageAliases") or {}).items() if isinstance(k, str) and isinstance(v, str)}
    known: set[str] = set(lang)
    for e in data["keycodes"]:
        if isinstance(e, dict):
            known.add(str(e.get("name")))
            known.update(str(a) for a in e.get("aliases", []))
    results = []
    for text in names:
        all_known = True
        out: list[str] = []
        pos = 0
        for m in _IDENT_RE.finditer(text):
            out.append(text[pos:m.start()])
            tok = m.group(0)
            is_func = text[m.end():m.end() + 1] == "("
            if not is_func:
                if tok in lang:
                    tok = lang[tok]
                elif tok not in known:
                    all_known = False
            out.append(tok)
            pos = m.end()
        out.append(text[pos:])
        result = "".join(out)
        results.append({"in": text, "out": result if all_known else None, "known": all_known})
    return results
