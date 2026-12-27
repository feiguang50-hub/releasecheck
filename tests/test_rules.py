"""Examples of field changes with and without an affected preset."""

import json
import unittest

from releasecheck.check import check
from releasecheck.inputs import InputError, preset, replay, workflow


class Rules(unittest.TestCase):
    def test_workflow_and_preset_field_limits(self):
        small = {f"k{i}": {} for i in range(25)}
        large = dict(small, one_more={})
        for declared, supplied, status in (
            (small, small, "compatible"),
            (small, large, "incompatible"),
            (large, small, "incompatible"),
            (large, large, "incompatible"),
        ):
            spec = workflow("on:\n  workflow_dispatch:\n    inputs: " + json.dumps(declared))
            result = check(spec, dict.fromkeys(supplied, "ok"))
            self.assertEqual(result["status"], status)
            if status == "incompatible":
                self.assertEqual(result["findings"][0]["code"], "too_many_inputs")

    def test_compact_payload_counts_characters_across_fields(self):
        spec = workflow("on: {workflow_dispatch: {inputs: {a: {}, b: {}}}}")
        values = {"a": "测" * 30_000, "b": ""}
        size = len(json.dumps(values, ensure_ascii=False, separators=(",", ":")))
        values["b"] = "x" * (65_535 - size)
        # JSON whitespace, Unicode escapes and YAML metadata do not enlarge the payload.
        saved = preset(json.dumps(values, indent=4))
        self.assertEqual(check(spec, saved)["status"], "compatible")
        saved["a"] += "x"
        result = check(spec, saved)
        self.assertEqual(result["status"], "incompatible")
        self.assertEqual(result["findings"][0]["code"], "payload_too_large")
        self.assertNotIn("测", str(result))

    def test_empty_default_cannot_fill_required_field(self):
        spec = workflow("on: {workflow_dispatch: {inputs: {tag: {required: true, default: ''}}}}")
        for values in ({}, {"tag": ""}):
            self.assertEqual(check(spec, values)["status"], "incompatible")
        self.assertEqual(check(spec, {"tag": "v1"})["status"], "compatible")
        spec["tag"]["required"] = False
        self.assertEqual(check(spec, {})["status"], "compatible")

    def test_runr_resolves_plain_scalars_without_changing_quoted_text(self):
        for raw, expected in (
            ("001", "1"),
            ("010", "10"),
            ('"001"', "001"),
            ("!!str 001", "001"),
            ("!!int 001", "1"),
            ("!!float 001.00", "1"),
            (".inf", "Infinity"),
            (".NaN", "NaN"),
            ("yes", "yes"),
            ("false", "false"),
            ("True", "true"),
            ("~", "null"),
            ("0o10", "8"),
            ("0x10", "16"),
            ("1.00", "1"),
            ("-0", "0"),
            ("1e-6", "0.000001"),
            ("1e-7", "1e-7"),
            ("1e21", "1e+21"),
        ):
            with self.subTest(raw=raw):
                config = "replays:\n  - nickname: test\n    inputs:\n      stage: " + raw
                self.assertEqual(replay(config, "test"), {"stage": expected})
        spec = workflow("on: {workflow_dispatch: {inputs: {stage: {}}}}")
        saved = replay("replays: [{nickname: test, inputs: {stage: 001}}]", "test")
        self.assertEqual(check(spec, saved)["status"], "review")

    def test_event_syntax(self):
        for syntax in ["workflow_dispatch", "[push, workflow_dispatch]", "{workflow_dispatch: {}}"]:
            self.assertEqual(workflow("on: " + syntax), {})

    def test_malformed_documents(self):
        for document in [
            "on: push",
            "on: {workflow_dispatch: {inputs: []}}",
            "on: push\non: workflow_dispatch",
            "on: [",
            r'on: "\U00110000"',
        ]:
            with self.assertRaises(InputError):
                workflow(document)

    def test_bad_defaults_need_review(self):
        for field in ["{type: choice, options: [a,b], default: c}", "{type: boolean, default: no}"]:
            schema = workflow("on:\n  workflow_dispatch:\n    inputs:\n      mode: " + field)
            self.assertEqual(check(schema, {})["status"], "review")

    def test_json_rejects_duplicate_names_and_nonfinite_numbers(self):
        for raw in ['{"n": 1, "n": 2}', '{"n": NaN}', '{"n": Infinity}']:
            with self.assertRaises(InputError):
                preset(raw)

    def test_removed_field_depends_on_saved_inputs(self):
        old = workflow("on:\n  workflow_dispatch:\n    inputs:\n      tag: {default: dry-run}")
        self.assertEqual(check({}, {"tag": "dry-run"}, old)["status"], "incompatible")
        self.assertEqual(check({}, {}, old)["status"], "review")

    def test_ambiguous_replay(self):
        with self.assertRaises(InputError):
            replay("replays: [{nickname: test, inputs: {}}, {nickname: test, inputs: {}}]", "test")

    def test_boolean_names_are_preserved(self):
        schema = workflow(
            "on:\n  workflow_dispatch:\n    inputs:\n      off: {type: choice, options: [yes, no]}"
        )
        self.assertEqual(check(schema, {"off": "yes"})["status"], "compatible")
        self.assertEqual(check(schema, {"off": "invalid"})["status"], "incompatible")

    def test_optional_addition(self):
        new = workflow("on:\n  workflow_dispatch:\n    inputs:\n      tag: {type: string}")
        result = check(new, {}, {})
        self.assertEqual(result["status"], "compatible")
        self.assertEqual(result["findings"][0]["code"], "added_optional")
