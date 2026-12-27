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
