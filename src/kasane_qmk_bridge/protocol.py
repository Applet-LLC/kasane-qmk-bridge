# SPDX-License-Identifier: GPL-2.0-or-later
"""The envelope and the exit codes (docs/QMK-BRIDGE-PROTOCOL.md). One UTF-8 JSON object on stdout, nothing else."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from typing import Any

from . import PROTOCOL

# Exit codes.
OK = 0
OTHER = 1
BAD_ARGS = 2
NO_QMK = 3
NOT_FOUND = 4
PARSE_FAILED = 5
VALIDATE_FAILED = 6
NO_TOOLCHAIN = 7

KEYBOARD_RE = re.compile(r"^[A-Za-z0-9_/\-]{1,200}$")
LAYOUT_RE = re.compile(r"^[A-Za-z0-9_]{1,100}$")
KEYMAP_RE = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")
MAX_FILE_BYTES = 4 * 1024 * 1024


class BridgeError(Exception):
    """A failure that is reported to kasane as {"ok": false, "error": {code, message}} with this exit code."""

    def __init__(self, code: str, message: str, exit_code: int = OTHER) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


@dataclass
class QmkInfo:
    home: str | None = None
    version: str = "unknown"
    commit: str = "unknown"

    def to_json(self) -> dict[str, Any]:
        return {"home": self.home, "version": self.version, "commit": self.commit}


@dataclass
class Result:
    command: str
    data: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    qmk: QmkInfo = field(default_factory=QmkInfo)


def check_keyboard(value: str) -> str:
    if not KEYBOARD_RE.match(value) or ".." in value.split("/"):
        raise BridgeError("bad-argument", f"keyboard name has characters that cannot be used: {value!r}", BAD_ARGS)
    return value


def check_layout(value: str) -> str:
    if not LAYOUT_RE.match(value):
        raise BridgeError("bad-argument", f"layout name has characters that cannot be used: {value!r}", BAD_ARGS)
    return value


def check_keymap(value: str) -> str:
    if not KEYMAP_RE.match(value):
        raise BridgeError("bad-argument", f"keymap name has characters that cannot be used: {value!r}", BAD_ARGS)
    return value


def envelope(command: str, ok: bool, data: dict[str, Any] | None, warnings: list[str], error: dict[str, str] | None, qmk: QmkInfo) -> dict[str, Any]:
    return {
        "format": "kasane-qmk-bridge",
        "protocol": PROTOCOL,
        "command": command,
        "ok": ok,
        "data": data if ok else None,
        "warnings": [w[:2000] for w in warnings[:200]],
        "error": None if ok else error,
        "qmk": qmk.to_json(),
    }


def emit(doc: dict[str, Any]) -> None:
    """Writes the single JSON document to stdout as UTF-8 (independent of the console code page)."""
    text = json.dumps(doc, ensure_ascii=False)
    # qmk's messages can contain bytes that were decoded to lone surrogates; they must not reach the consumer (or crash the encoder)
    sys.stdout.buffer.write(text.encode("utf-8", errors="replace"))
    sys.stdout.buffer.write(b"\n")
    sys.stdout.buffer.flush()
