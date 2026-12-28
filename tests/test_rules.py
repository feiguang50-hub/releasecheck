"""Examples of field changes with and without an affected preset."""

import json
import unittest

from releasecheck.check import check
from releasecheck.inputs import InputError, preset, replay, workflow


class Rules(unittest.TestCase):
    def test_type_change_names_both_types_without_the_saved_value(self):
        prefix = "on:\n  workflow_dispatch:\n    inputs:\n      channel:\n"
        old = workflow(prefix + "        type: string\n")
        new = workflow(prefix + "        type: choice\n        options: [private-label]\n")
        for values in ({}, {"channel": "private-label"}):
            report = check(new, values, old)
            finding = next(f for f in report["findings"] if f["code"] == "type_changed")
            self.assertIn("from string to choice", finding["message"])
            self.assertNotIn("private-label", json.dumps(report))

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

    def test_bad_boolean_default_needs_review(self):
        schema = workflow(
            "on:\n  workflow_dispatch:\n    inputs:\n      mode: {type: boolean, default: no}"
        )
        self.assertEqual(check(schema, {})["status"], "review")

    def test_choice_declaration_must_be_valid_even_with_a_saved_value(self):
        prefix = "on:\n  workflow_dispatch:\n    inputs:\n      mode:\n"
        schema = workflow(
            prefix + "        type: choice\n        options: [a,b]\n        default: c"
        )
        for saved in ({}, {"mode": "a"}):
            report = check(schema, saved)
            self.assertEqual(report["status"], "incompatible")
            finding = report["findings"][0]
            self.assertEqual(finding["code"], "invalid_choice_default")
            self.assertEqual(finding["lines"], {"workflow": 7})
        with self.assertRaisesRegex(InputError, "Line 6"):
            workflow(prefix + "        type: environment\n        options: [a,b]")

    def test_review_first_choice_only_when_implicit(self):
        prefix = "on:\n  workflow_dispatch:\n    inputs:\n      mode:\n        type: choice\n        options: "
        old, new = workflow(prefix + "[a,b,c]"), workflow(prefix + "[b,a,c]")
        report = check(new, {}, old)
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["findings"][0]["code"], "first_choice_changed")
        self.assertEqual(report["findings"][0]["lines"], {"workflow": 6, "baseline": 6})
        self.assertEqual(check(new, {"mode": "a"}, old)["status"], "compatible")
        self.assertEqual(check(workflow(prefix + "[a,c,b]"), {}, old)["status"], "compatible")
        for spec in (old, new):
            spec["mode"]["default"] = "c"
        self.assertEqual(check(new, {}, old)["status"], "compatible")

    def test_newly_required_existing_input(self):
        prefix = "on:\n  workflow_dispatch:\n    inputs:\n      tag:\n        default: latest\n"
        old = workflow(prefix)
        new = workflow(prefix + "        required: true")
        report = check(new, {}, old)
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["findings"][0]["code"], "became_required")
        self.assertEqual(report["findings"][0]["lines"], {"workflow": 6, "baseline": 4})
        self.assertEqual(check(new, {"tag": "stable"}, old)["status"], "compatible")

    def test_json_positions_follow_keys_not_text_inside_nested_values(self):
        source = '{\n  "a": {"b":\n    "\\"b\\": string"\n  },\n  "\\u0062": 2,\n  "c": false\n}'
        for newline in ("\n", "\r\n", "\r"):
            data = preset(source.replace("\n", newline))
            self.assertEqual(data.lines, {"a": 2, "b": 5, "c": 6})
            self.assertEqual(set(data), {"a", "b", "c"})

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

    def test_one_close_unused_field_is_only_a_hint(self):
        prefix = "on:\n  workflow_dispatch:\n    inputs:\n"
        current = workflow(
            prefix + "      dry-run: {type: boolean}\n      environment: {type: string}\n"
        )
        old = workflow(prefix + "      dry_run: {type: boolean}\n")
        values = {"dry_run": True, "enviroment": "private"}
        result = check(current, values, old)
        self.assertEqual(result["status"], "incompatible")
        self.assertNotIn("private", json.dumps(result))
        hints = {
            f["field"]: f.get("suggestion") for f in result["findings"] if f["level"] == "error"
        }
        self.assertEqual(hints["dry_run"], {"field": "dry-run", "line": 4})
        self.assertEqual(hints["enviroment"], {"field": "environment", "line": 5})
        self.assertEqual(values, {"dry_run": True, "enviroment": "private"})
        for saved in ({"dry_run": True, "dry-run": False}, {"xyz": "private"}):
            self.assertNotIn("suggestion", check(current, saved)["findings"][0])
        ambiguous = workflow(prefix + "      dry-run: {}\n      Dry_Run: {}\n")
        self.assertNotIn("suggestion", check(ambiguous, {"dry_run": True})["findings"][0])

    def test_attribute_error_points_to_setting_without_its_value(self):
        prefix = "on:\n  workflow_dispatch:\n    inputs:\n      task:\n"
        for field in ("options", "type", "required"):
            with self.assertRaisesRegex(InputError, "Line 5") as err:
                workflow(prefix + f"        {field}: private\n")
            self.assertNotIn("private", str(err.exception))
        with self.assertRaisesRegex(InputError, "Line 4"):
            workflow(prefix + "        type: choice\n")
