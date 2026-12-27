"""Examples of field changes with and without an affected preset."""

import unittest

from releasecheck.check import check
from releasecheck.inputs import InputError, preset, replay, workflow


class Rules(unittest.TestCase):
    def test_event_syntax(self):
        for syntax in ["workflow_dispatch", "[push, workflow_dispatch]", "{workflow_dispatch: {}}"]:
            self.assertEqual(workflow("on: " + syntax), {})

    def test_malformed_documents(self):
        for document in [
            "on: push",
            "on: {workflow_dispatch: {inputs: []}}",
            "on: push\non: workflow_dispatch",
            "on: [",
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
