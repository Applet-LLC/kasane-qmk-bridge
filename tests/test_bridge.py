# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests of the bridge's plumbing with a fake `qmk` (tests/fake_qmk.py) and a fake qmk_firmware folder.
They do NOT show that the bridge works with real QMK (none was available when this was written)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from kasane_qmk_bridge import cli  # noqa: E402

FAKE_QMK = str(Path(__file__).resolve().parent / "fake_qmk.py")
ENVELOPE_KEYS = {"format", "protocol", "command", "ok", "data", "warnings", "error", "qmk"}


class BridgeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="kasane-bridge-test-"))
        self.home = self.tmp / "qmk_firmware"
        kb = self.home / "keyboards" / "kasane_test"
        (kb / "mini" / "keymaps").mkdir(parents=True)
        (kb / "keymaps" / "default").mkdir(parents=True)
        (self.home / "lib" / "python" / "qmk").mkdir(parents=True)
        (self.home / ".git").mkdir()
        (self.home / ".git" / "HEAD").write_text("ref: refs/heads/master\n")
        (self.home / ".git" / "refs" / "heads").mkdir(parents=True)
        (self.home / ".git" / "refs" / "heads" / "master").write_text("0123456789abcdef0123456789abcdef01234567\n")
        self.keymap_json = kb / "keymaps" / "default" / "keymap.json"
        self.write_keymap({"keyboard": "kasane_test/mini", "keymap": "default", "layout": "LAYOUT_mini",
                           "layers": [["KC_A", "KC_B", "MO(1)"], ["KC_TRNS", "KC_1", "KC_TRNS"]]})
        os.environ["KASANE_QMK_BRIDGE_QMK"] = FAKE_QMK
        os.environ.pop("QMK_HOME", None)

    def tearDown(self) -> None:
        os.environ.pop("KASANE_QMK_BRIDGE_QMK", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_keymap(self, data: dict) -> None:
        self.keymap_json.write_text(json.dumps(data), encoding="utf-8")

    def run_cli(self, *argv: str) -> tuple[int, dict]:
        buf = io.BytesIO()

        class Out:  # emit() writes bytes to sys.stdout.buffer
            buffer = buf

        with contextlib.redirect_stdout(Out()):  # type: ignore[arg-type]
            code = cli.main(list(argv))
        lines = buf.getvalue().decode("utf-8").splitlines()
        self.assertEqual(len(lines), 1, "stdout must hold exactly one JSON document")
        doc = json.loads(lines[0])
        self.assertTrue(ENVELOPE_KEYS <= set(doc), doc)
        self.assertEqual(doc["format"], "kasane-qmk-bridge")
        self.assertEqual(doc["protocol"], 1)
        self.assertEqual(doc["command"], argv[0])
        if doc["ok"]:
            self.assertIsInstance(doc["data"], dict)
            self.assertIsNone(doc["error"])
        else:
            self.assertIsNone(doc["data"])
            self.assertIn("code", doc["error"])
        return code, doc


class CommandTests(BridgeTestCase):
    def test_version(self) -> None:
        code, doc = self.run_cli("version")
        self.assertEqual(code, 0)
        self.assertEqual(doc["data"]["protocols"], [1])

    def test_env_reads_the_commit_without_git(self) -> None:
        code, doc = self.run_cli("env", "--qmk-home", str(self.home))
        self.assertEqual(code, 0)
        self.assertEqual(doc["qmk"]["commit"], "0123456789ab")
        self.assertIn("toolchain", doc["data"])

    def test_env_without_qmk_is_exit_3(self) -> None:
        code, doc = self.run_cli("env", "--qmk-home", str(self.tmp / "nothing"))
        self.assertEqual(code, 3)
        self.assertEqual(doc["error"]["code"], "qmk-not-found")

    def test_list_keyboards_filters_and_limits(self) -> None:
        code, doc = self.run_cli("list-keyboards", "--qmk-home", str(self.home), "--contains", "kasane")
        self.assertEqual(code, 0)
        self.assertEqual(doc["data"]["keyboards"], ["kasane_test/mini", "kasane_test/other"])
        _, doc = self.run_cli("list-keyboards", "--qmk-home", str(self.home), "--limit", "1")
        self.assertEqual(len(doc["data"]["keyboards"]), 1)

    def test_describe_returns_positions_layouts_and_the_default_keymap(self) -> None:
        code, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini")
        self.assertEqual(code, 0, doc)
        d = doc["data"]
        self.assertEqual(d["layout"], "LAYOUT_mini")                     # 既定のキーマップが使うレイアウト
        self.assertEqual([k["index"] for k in d["keys"]], [0, 1, 2])
        self.assertEqual(d["keys"][0]["label"], "A")
        self.assertEqual({l["name"]: l["keyCount"] for l in d["layouts"]}, {"LAYOUT_mini": 3, "LAYOUT_big": 5})
        self.assertEqual(d["defaultKeymap"]["layers"][0], ["KC_A", "KC_B", "MO(1)"])
        self.assertTrue(d["features"]["tapDance"])
        self.assertEqual(doc["qmk"]["commit"], "0123456789ab")

    def test_describe_with_another_layout_does_not_use_the_default_keymap(self) -> None:
        code, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini", "--layout", "LAYOUT_big")
        self.assertEqual(code, 0)
        self.assertEqual(doc["data"]["layout"], "LAYOUT_big")
        self.assertIsNone(doc["data"]["defaultKeymap"])
        self.assertTrue(any("LAYOUT_mini" in w for w in doc["warnings"]), doc["warnings"])

    def test_describe_with_a_keymap_of_the_wrong_size_is_dropped(self) -> None:
        self.write_keymap({"layout": "LAYOUT_mini", "layers": [["KC_A", "KC_B"]]})
        _, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini")
        self.assertIsNone(doc["data"]["defaultKeymap"])
        self.assertTrue(doc["warnings"])

    def test_describe_reads_a_keymap_c_through_c2json(self) -> None:
        self.keymap_json.unlink()
        (self.keymap_json.parent / "keymap.c").write_text("// keymap", encoding="utf-8")
        code, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini")
        self.assertEqual(code, 0)
        self.assertEqual(doc["data"]["defaultKeymap"]["source"], "keymap.c")
        self.assertEqual(doc["data"]["defaultKeymap"]["layers"], [["KC_A", "KC_B", "KC_C"]])

    def test_describe_unknown_keyboard_is_exit_4(self) -> None:
        code, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "no/such")
        self.assertEqual(code, 4)
        self.assertEqual(doc["error"]["code"], "keyboard-not-found")

    def test_describe_unknown_layout_is_exit_4(self) -> None:
        code, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini", "--layout", "LAYOUT_nope")
        self.assertEqual(code, 4)
        self.assertEqual(doc["error"]["code"], "layout-not-found")

    def test_c2json(self) -> None:
        f = self.tmp / "keymap.c"
        f.write_text("// ok", encoding="utf-8")
        code, doc = self.run_cli("c2json", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini", "--file", str(f))
        self.assertEqual(code, 0)
        self.assertEqual(doc["data"]["keymapJson"]["layout"], "LAYOUT_mini")
        f.write_text("BROKEN", encoding="utf-8")
        code, doc = self.run_cli("c2json", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini", "--file", str(f))
        self.assertEqual(code, 5)

    def test_normalize_replaces_language_aliases_and_flags_unknown_names(self) -> None:
        code, doc = self.run_cli("normalize", "--qmk-home", str(self.home), "--keycodes", "JP_YEN", "KC_A", "LT(1,JP_ZKHK)", "FOO_BAR", "MO(1)")
        self.assertEqual(code, 0)
        got = {r["in"]: (r["out"], r["known"]) for r in doc["data"]["results"]}
        self.assertEqual(got["JP_YEN"], ("KC_INT3", True))
        self.assertEqual(got["KC_A"], ("KC_A", True))
        self.assertEqual(got["LT(1,JP_ZKHK)"], ("LT(1,KC_GRV)", True))   # KC_GRV is not in the stand-in's list, but the replacement is taken as written
        self.assertEqual(got["FOO_BAR"], (None, False))
        self.assertEqual(got["MO(1)"], ("MO(1)", True))

    def test_describe_normalize_keeps_unknown_names_as_written_and_says_so(self) -> None:
        code, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini", "--normalize")
        self.assertEqual(code, 0)
        self.assertEqual(doc["data"]["defaultKeymap"]["layers"][0], ["KC_A", "KC_B", "MO(1)"])
        self.assertFalse(any("not implemented" in w for w in doc["warnings"]))

    def test_keycodes_lists_names_and_filters_by_prefix(self) -> None:
        code, doc = self.run_cli("keycodes", "--qmk-home", str(self.home))
        self.assertEqual(code, 0)
        self.assertEqual(doc["data"]["specVersion"], "0.0.9")
        self.assertEqual([k["name"] for k in doc["data"]["keycodes"]], ["KC_A", "KC_INTERNATIONAL_3", "KC_LANGUAGE_1"])
        code, doc = self.run_cli("keycodes", "--qmk-home", str(self.home), "--prefix", "KC_LNG")
        self.assertEqual([k["name"] for k in doc["data"]["keycodes"]], ["KC_LANGUAGE_1"])   # matched through the alias


class ValidateTests(BridgeTestCase):
    def test_json2c_ok_and_failure(self) -> None:
        good = self.tmp / "good.json"
        good.write_text("{}", encoding="utf-8")
        code, doc = self.run_cli("validate", "--qmk-home", str(self.home), "--keymap-json", str(good))
        self.assertEqual(code, 0)
        self.assertTrue(doc["data"]["ok"])
        bad = self.tmp / "bad.json"
        bad.write_text("BAD", encoding="utf-8")
        code, doc = self.run_cli("validate", "--qmk-home", str(self.home), "--keymap-json", str(bad))
        self.assertEqual(code, 6)
        self.assertFalse(doc["data"]["ok"])
        self.assertEqual(doc["data"]["messages"][0]["level"], "error")

    def make_keymap_dir(self, text: str) -> Path:
        d = self.tmp / "out" / "keymaps" / "kasane"
        d.mkdir(parents=True, exist_ok=True)
        (d / "keymap.c").write_text(text, encoding="utf-8")
        return d

    def test_syntax_only(self) -> None:
        d = self.make_keymap_dir('#include QMK_KEYBOARD_H\nconst int x[] = { 1, (2) };\n')
        code, doc = self.run_cli("validate", "--qmk-home", str(self.home), "--keymap-dir", str(d), "--keyboard", "kasane_test/mini")
        self.assertEqual((code, doc["data"]["ok"], doc["data"]["stage"]), (0, True, "syntax"))
        d = self.make_keymap_dir('#include QMK_KEYBOARD_H\nconst int x[] = { 1, (2 };\n')
        code, doc = self.run_cli("validate", "--qmk-home", str(self.home), "--keymap-dir", str(d), "--keyboard", "kasane_test/mini")
        self.assertEqual((code, doc["data"]["ok"]), (6, False))

    def test_compile_uses_a_temporary_keymap_and_removes_it(self) -> None:
        d = self.make_keymap_dir('#include QMK_KEYBOARD_H\nint x;\n')
        keymaps = self.home / "keyboards" / "kasane_test" / "mini" / "keymaps"
        before = sorted(p.name for p in keymaps.iterdir())
        code, doc = self.run_cli("validate", "--qmk-home", str(self.home), "--keymap-dir", str(d), "--keyboard", "kasane_test/mini", "--compile")
        self.assertEqual(code, 0, doc)
        self.assertEqual(doc["data"]["stage"], "compile")
        self.assertEqual(sorted(p.name for p in keymaps.iterdir()), before)           # 一時フォルダは残らない
        self.assertTrue((d / "keymap.c").is_file())                                  # 元のフォルダには触らない

    def test_compile_failure_reports_the_message_and_still_cleans_up(self) -> None:
        d = self.make_keymap_dir("#include QMK_KEYBOARD_H\nCOMPILE_ERROR\n")
        keymaps = self.home / "keyboards" / "kasane_test" / "mini" / "keymaps"
        code, doc = self.run_cli("validate", "--qmk-home", str(self.home), "--keymap-dir", str(d), "--keyboard", "kasane_test/mini", "--compile")
        self.assertEqual(code, 6)
        self.assertTrue(any(m.get("line") == 3 and m["level"] == "error" for m in doc["data"]["messages"]), doc["data"]["messages"])
        self.assertFalse([p for p in keymaps.iterdir() if p.name.startswith("_kasane_validate_")])


class LogTests(unittest.TestCase):
    WELCOME = ("Welcome to QMK MSYS!\n  * Documentation:    https://docs.qmk.fm\n\nIf you have not already done so,\n"
               "  run \x1b[1;33mqmk setup\x1b[0m to get started.\n  run \x1b[0;32mqmk compile -kb <keyboard> -km default\x1b[0m to start building.\n"
               "  run \x1b[0;31mqmk config user.hide_welcome=True\x1b[0m to hide this message.\n")

    def test_extract_json_skips_the_welcome_message_whose_colour_codes_contain_a_bracket(self) -> None:
        from kasane_qmk_bridge import qmk_adapter as qa
        self.assertEqual(qa.extract_json(self.WELCOME + '{\n  "a": [1, 2]\n}\n'), {"a": [1, 2]})

    def test_clean_log_drops_the_welcome_message_and_colour_codes(self) -> None:
        from kasane_qmk_bridge import qmk_adapter as qa
        self.assertEqual(qa.clean_log(self.WELCOME + "Compiling: a.c  \x1b[32;01m[OK]\x1b[0m"), "Compiling: a.c  [OK]")


class EmitTests(unittest.TestCase):
    def test_lone_surrogates_in_a_message_do_not_break_the_output(self) -> None:
        import io
        from kasane_qmk_bridge import protocol
        buf = io.BytesIO()

        class Out:
            buffer = buf

            def flush(self) -> None: pass
        old = sys.stdout
        sys.stdout = Out()  # type: ignore[assignment]
        try:
            protocol.emit({"error": {"message": "bad \udc92 byte"}})
        finally:
            sys.stdout = old
        self.assertEqual(json.loads(buf.getvalue().decode("utf-8"))["error"]["message"], "bad ? byte")


class SafetyTests(BridgeTestCase):
    def test_dangerous_arguments_are_refused_before_anything_runs(self) -> None:
        for kb in ("kb; calc", "kb && x", "../evil", "a/../b", "kb name", 'kb"x', "kb|x", ""):
            code, doc = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", kb)
            self.assertEqual(code, 2, kb)
            self.assertEqual(doc["error"]["code"], "bad-argument")
        code, _ = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini", "--layout", "L; x")
        self.assertEqual(code, 2)
        code, _ = self.run_cli("describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini", "--keymap", "../x")
        self.assertEqual(code, 2)

    def test_a_missing_required_argument_is_exit_2(self) -> None:
        code, doc = self.run_cli("describe")
        self.assertEqual(code, 2)
        self.assertFalse(doc["ok"])

    def test_oversized_keymap_file_is_refused(self) -> None:
        big = self.tmp / "big.json"
        big.write_bytes(b" " * (4 * 1024 * 1024 + 1))
        code, doc = self.run_cli("validate", "--qmk-home", str(self.home), "--keymap-json", str(big))
        self.assertEqual(code, 2)
        self.assertEqual(doc["error"]["code"], "file-too-large")

    def test_runs_as_a_separate_process_and_prints_one_utf8_document(self) -> None:
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), KASANE_QMK_BRIDGE_QMK=FAKE_QMK)
        cp = subprocess.run([sys.executable, "-m", "kasane_qmk_bridge", "describe", "--qmk-home", str(self.home), "--keyboard", "kasane_test/mini"],
                            capture_output=True, env=env, timeout=60)
        self.assertEqual(cp.returncode, 0, cp.stderr.decode("utf-8", "replace"))
        doc = json.loads(cp.stdout.decode("utf-8"))
        self.assertTrue(doc["ok"])
        self.assertEqual(cp.stdout.count(b"\n"), 1)


if __name__ == "__main__":
    unittest.main()
