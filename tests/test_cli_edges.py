"""End-to-end tests of the public CLI. No GitHub access or Runr install needed."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def workflow(fields):
    """Use a normal unquoted YAML 'on' key and a JSON-compatible input mapping."""
    return (
        "name: Publish\non:\n  workflow_dispatch:\n    inputs: "
        + json.dumps(fields, ensure_ascii=False)
        + "\njobs:\n  preview:\n    runs-on: ubuntu-latest\n"
        + "    steps:\n      - run: echo preview\n"
    )


PRIVATE = "PRIVATE_SENTINEL_7492"
TYPED = {
    "title": {"type": "string", "required": True},
    "publish": {"type": "boolean", "required": True},
    "count": {"type": "number", "required": True},
    "channel": {"type": "choice", "options": ["stable", "nightly"], "required": True},
}
VALID = {"title": "版本 " + PRIVATE, "publish": False, "count": 0, "channel": "stable"}


class ReleaseCheckCliEdges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="release check ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.current = self.write("publish.yml", workflow(TYPED))
        self.baseline = self.write("old.yml", workflow(TYPED))

    def write(self, name, text):
        file = self.folder / name
        file.write_text(text, encoding="utf-8")
        return str(file)

    def inputs(self, values):
        return ["--inputs", self.write("values.json", json.dumps(values))]

    def invoke(self, args, exit_code, status=None, field=None, *, as_json=True):
        cmd = [sys.executable, "-m", "releasecheck", "check", self.current, *args]
        if as_json:
            cmd.append("--json")
        result = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=False
        )
        for stream in (result.stdout, result.stderr):
            self.assertNotIn(PRIVATE.encode(), stream)
            self.assertNotIn(b"Traceback (most recent call last)", stream)
        self.assertEqual(result.returncode, exit_code, (result.stdout, result.stderr))
        if status is not None:
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], status, report)
            findings = report["findings"]
            self.assertIsInstance(findings, list)
            for item in findings:
                self.assertTrue({"code", "field", "level", "message"} <= item.keys(), item)
            if field is not None:
                self.assertIn(field, [item["field"] for item in findings], report)

    def batch(self, args, rc, *, data=b"", text=False):
        cmd = [sys.executable, "-m", "releasecheck", "check", self.current, *args]
        p = subprocess.run(
            cmd if text else cmd + ["--json"],
            input=data,
            capture_output=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(p.returncode, rc, (p.stdout, p.stderr))
        self.assertEqual(p.stderr, b"")
        self.assertNotIn(PRIVATE.encode(), p.stdout)
        self.assertNotIn(self.folder.name.encode(), p.stdout)
        return p.stdout.decode() if text else json.loads(p.stdout)

    def test_repeated_presets_do_not_hide_a_failure(self):
        bad = self.write("old.json", json.dumps(dict(VALID, chanel="stable")))
        good = self.write("ready.json", json.dumps(VALID))
        for paths in ((bad, good), (good, bad)):
            args = ["--inputs", paths[0], "--inputs", paths[1]]
            result = self.batch(args, 1)
            self.assertEqual(result["status"], "incompatible")
            self.assertEqual(result["counts"], {"compatible": 1, "incompatible": 1})
            self.assertEqual([r["name"] for r in result["reports"]], [Path(p).name for p in paths])
            self.assertEqual([r["index"] for r in result["reports"]], [1, 2])
        args = ["--inputs", bad, "--inputs", good]
        out = self.batch(args, 1, text=True)
        self.assertIn("[1/2] old.json", out)
        self.assertIn("[2/2] ready.json", out)
        self.assertIn("old.json:1: error[unknown]", out)
        single = self.batch(["--inputs", good], 0)
        self.assertEqual(single, {"status": "compatible", "findings": []})

    def test_bad_file_does_not_stop_later_checks_or_mask_input_errors(self):
        bad = self.write("syntax.json", '{"ignore":"' + PRIVATE + '",}')
        wrong = self.write("invalid.json", json.dumps({"title": PRIVATE}))
        args = ["--inputs", bad, "--inputs", wrong, "--inputs", "-"]
        result = self.batch(args, 2, data=json.dumps(VALID).encode())
        self.assertEqual(result["status"], "invalid")
        self.assertEqual(
            [r["status"] for r in result["reports"]], ["invalid", "incompatible", "compatible"]
        )
        self.invoke(args + ["--inputs", "-"], 2)

    def test_batch_baseline_and_strict(self):
        self.write("publish.yml", workflow({"preview": {"type": "boolean", "default": False}}))
        old = workflow({"preview": {"type": "boolean", "default": True}}).encode()
        a = self.write("a.json", "{}")
        b = self.write("b.json", '{"preview":true}')
        args = ["--inputs", a, "--inputs", b, "--baseline", "-"]
        for flags, rc in (([], 0), (["--strict"], 3)):
            result = self.batch(args + flags, rc, data=old)
            self.assertEqual(result["counts"], {"review": 1, "compatible": 1})
            self.assertEqual(result["status"], "review")
        self.invoke(args + ["--baseline", self.baseline], 2)

    def test_batch_runr_reads_once_from_stdin_and_retains_line_numbers(self):
        self.write("publish.yml", workflow({"test-run": {"type": "boolean"}}))
        raw = b"replays:\n  - nickname: old\n    inputs: {test_run: true}\n  - nickname: new\n    inputs: {test-run: true}\n"
        args = ["--runr", "-", "--replay", "old", "--replay", "new"]
        result = self.batch(args, 1, data=raw)
        old, new = result["reports"]
        self.assertEqual(old["findings"][0]["lines"]["preset"], 3)
        self.assertEqual(new["status"], "compatible")
        out = self.batch(args, 1, data=raw, text=True)
        self.assertIn('Did you mean "test-run" at publish.yml:4?', out)
        result = self.batch(args + ["--replay", "missing"], 2, data=raw)
        self.assertEqual(result["counts"]["invalid"], 1)
        self.invoke(args + ["--runr", self.baseline], 2)

    def test_required_false_zero_and_unicode_are_present(self):
        self.invoke(self.inputs(VALID) + ["--strict"], 0, "compatible")

    def test_demo_does_not_need_repository_files(self):
        result = subprocess.run(
            [sys.executable, "-m", "releasecheck", "demo"],
            cwd=self.folder,
            capture_output=True,
            timeout=20,
            check=True,
        )
        self.assertIn(b"\nINCOMPATIBLE", result.stdout)
        self.assertIn(b"\nCOMPATIBLE", result.stdout)
        self.assertIn(b"--inputs", result.stdout)

    def test_stdin_and_locations_do_not_expose_values_or_directories(self):
        raw = json.dumps({**VALID, "channel": PRIVATE}, indent=2).encode()
        cmd = [sys.executable, "-m", "releasecheck", "check", self.current, "--inputs", "-"]
        for as_json in (True, False):
            result = subprocess.run(
                cmd + (["--json"] if as_json else []),
                input=raw,
                capture_output=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            for stream in (result.stdout, result.stderr):
                self.assertNotIn(PRIVATE.encode(), stream)
                self.assertNotIn(self.folder.name.encode(), stream)
            if as_json:
                finding = json.loads(result.stdout)["findings"][0]
                self.assertEqual(finding["lines"], {"preset": 5, "workflow": 4})
            else:
                self.assertIn(b"stdin:5: error[invalid_value]", result.stdout)
                self.assertIn(b"publish.yml:4", result.stdout)

    def test_stdin_limits_and_parse_errors_are_safe(self):
        cmd = [
            sys.executable,
            "-m",
            "releasecheck",
            "check",
            self.current,
            "--inputs",
            "-",
            "--json",
        ]
        for raw in (b'{"x": "' + PRIVATE.encode() + b'",\n}', b"\xff", b" " * (2_097_152 + 1)):
            result = subprocess.run(cmd, input=raw, capture_output=True, timeout=20, check=False)
            self.assertEqual(result.returncode, 2)
            report = json.loads(result.stdout)
            self.assertEqual((report["status"], report["source"]), ("invalid", "preset"))
            self.assertNotIn(PRIVATE.encode(), result.stdout + result.stderr)

    def test_git_baseline_on_stdin_and_ambiguous_sources(self):
        self.write("publish.yml", workflow({"stage": {"type": "choice", "options": ["b", "a"]}}))
        old = workflow({"stage": {"type": "choice", "options": ["a", "b"]}}).encode()
        cmd = [
            sys.executable,
            "-m",
            "releasecheck",
            "check",
            self.current,
            "--baseline",
            "-",
            "--strict",
        ]
        result = subprocess.run(
            cmd + self.inputs({}), input=old, capture_output=True, timeout=20, check=False
        )
        self.assertEqual(result.returncode, 3)
        self.assertIn(b"publish.yml:4: review[first_choice_changed]", result.stdout)
        self.assertIn(b"stdin:4", result.stdout)
        conflict = subprocess.run(
            cmd + ["--inputs", "-"], input=old, capture_output=True, timeout=20, check=False
        )
        self.assertEqual(conflict.returncode, 2)
        self.assertIn(b"Only one file", conflict.stderr)

    def test_runr_selected_replay_line_numbers(self):
        self.write("publish.yml", workflow({"stage": {"type": "choice", "options": ["001"]}}))
        cfg = self.write(
            "config.yml",
            "replays:\n  - nickname: other\n    inputs: {stage: '001'}\n"
            "  - nickname: test\n    inputs:\n      stage: 001\n",
        )
        cmd = [
            sys.executable,
            "-m",
            "releasecheck",
            "check",
            self.current,
            "--runr",
            cfg,
            "--replay",
            "test",
            "--json",
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=20, check=False)
        self.assertEqual(result.returncode, 1)
        finding = json.loads(result.stdout)["findings"][0]
        self.assertEqual(finding["lines"], {"preset": 6, "workflow": 4})

    def test_documented_example_matches_real_cli(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "releasecheck",
                "check",
                "examples/demo.yml",
                "--inputs",
                "examples/saved.json",
                "--baseline",
                "examples/previous.yml",
            ],
            cwd=root,
            capture_output=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        output = result.stdout.decode("utf-8").replace("\r\n", "\n").strip()
        for file in ("README.md", "README.zh-CN.md"):
            self.assertIn("```text\n" + output + "\n```", (root / file).read_text(encoding="utf-8"))

    def test_runr_leading_zeros_change_choice(self):
        self.write("publish.yml", workflow({"stage": {"type": "choice", "options": ["001"]}}))
        for raw, rc, status in (("001", 1, "incompatible"), ("'001'", 0, "compatible")):
            config = self.write(
                "config.yml", "replays:\n  - nickname: test\n    inputs:\n      stage: " + raw
            )
            self.invoke(["--runr", config, "--replay", "test", "--strict"], rc, status)

    def test_oversize_inputs_block_dispatch_without_revealing_values(self):
        values = {**VALID, "title": PRIVATE + "x" * 65_536}
        self.invoke(self.inputs(values) + ["--strict"], 1, "incompatible", "(inputs)")

    def test_invalid_values_are_rejected_without_echoing_them(self):
        for key, value in (
            ("publish", PRIVATE),
            ("count", PRIVATE),
            ("count", True),  # Python bool is an int subclass, but not a number here.
            ("channel", "Stable"),  # Choice matching is case sensitive.
        ):
            with self.subTest(key=key, value=value):
                self.invoke(self.inputs({**VALID, key: value}), 1, "incompatible", key)

    def test_missing_required_string(self):
        self.invoke(
            self.inputs({k: v for k, v in VALID.items() if k != "title"}),
            1,
            "incompatible",
            "title",
        )

    def test_removed_choice_is_only_fatal_when_selected(self):
        self.write(
            "old.yml",
            workflow(
                {
                    **TYPED,
                    "channel": {"type": "choice", "options": ["stable", PRIVATE]},
                }
            ),
        )
        old = ["--baseline", self.baseline]
        self.invoke(
            self.inputs({**VALID, "channel": PRIVATE}) + old,
            1,
            "incompatible",
            "channel",
        )
        self.invoke(self.inputs(VALID) + old, 0)

    def test_default_change_only_affects_omitted_value(self):
        def fields(default):
            return {"preview": {"type": "boolean", "default": default}}

        self.write("publish.yml", workflow(fields(False)))
        self.write("old.yml", workflow(fields(True)))
        old = ["--baseline", self.baseline]
        self.invoke(self.inputs({}) + old, 0, "review", "preview")
        self.invoke(self.inputs({}) + old + ["--strict"], 3, "review", "preview")
        self.invoke(self.inputs({"preview": True}) + old, 0, "compatible")

    def test_removed_argument_wins_over_default_change_even_with_strict(self):
        self.write(
            "old.yml",
            workflow(
                {
                    "old_tag": {"type": "string"},
                    "preview": {"type": "boolean", "default": True},
                }
            ),
        )
        self.write("publish.yml", workflow({"preview": {"type": "boolean", "default": False}}))
        args = self.inputs({"old_tag": PRIVATE}) + [
            "--baseline",
            self.baseline,
            "--strict",
        ]
        self.invoke(args, 1, "incompatible", "old_tag")

    def test_raw_values_are_private_in_human_output_too(self):
        self.invoke(self.inputs({**VALID, "channel": PRIVATE}), 1, as_json=False)

    def test_malformed_inputs_never_leak_the_source_line(self):
        path = self.write("bad.json", '{"title": "' + PRIVATE + '", }')
        self.invoke(["--inputs", path], 2)

    def test_inputs_must_be_an_object(self):
        self.invoke(self.inputs([PRIVATE]), 2)

    def test_only_named_runr_replay_is_checked(self):
        def replay(name, values):
            return {
                "nickname": name,
                "repo": "example/project",
                "branch": "main",
                "workflow": "publish.yml",
                "inputs": values,
            }

        records = [
            replay("invalid", {**VALID, "channel": PRIVATE}),
            replay("ready", VALID),
        ]
        cfg = self.write("config.yml", "replays: " + json.dumps(records) + "\n")
        args = ["--runr", cfg, "--replay"]
        self.invoke(args + ["ready", "--baseline", self.baseline], 0, "compatible")
        self.invoke(args + ["invalid"], 1, "incompatible", "channel")
        self.invoke(args + ["unknown"], 2)
        self.invoke(args + ["ready"] + self.inputs(VALID), 2)


if __name__ == "__main__":
    unittest.main()
