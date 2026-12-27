"""Compare a concrete preset with the interface it will use."""

import json
import re

from .inputs import RunrCoerced

NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
MAX_INPUTS = 25
MAX_PAYLOAD = 65_535


def valid(kind, value, options):
    if value is None or isinstance(value, (list, dict)):
        return False
    if kind == "choice":
        return isinstance(value, str) and value in options
    if kind == "boolean":
        return isinstance(value, bool) or value in ("true", "false")
    if kind == "number":
        return NUMBER.fullmatch(str(value)) is not None
    return isinstance(value, str)


def _location(mapping, key, attribute=None):
    if not mapping or key not in mapping:
        return None
    declaration = getattr(mapping, "lines", {}).get(key)
    return getattr(mapping[key], "lines", {}).get(attribute, declaration)


def check(current, saved, before=None):
    findings = []

    def note(level, code, key, message, *, attribute=None):
        item = {"level": level, "code": code, "field": key, "message": message}
        positions = {
            "preset": _location(saved, key),
            "workflow": _location(current, key, attribute),
            "baseline": _location(before, key, attribute),
        }
        if any(positions.values()):
            item["lines"] = {doc: n for doc, n in positions.items() if n is not None}
        findings.append(item)

    if max(len(current), len(saved)) > MAX_INPUTS:
        note(
            "error",
            "too_many_inputs",
            "(inputs)",
            f"GitHub allows at most {MAX_INPUTS} workflow_dispatch inputs. "
            f"The workflow declares {len(current)} and the preset supplies {len(saved)}.",
        )
    # Measure the inputs object, not file whitespace, the workflow, or other Runr metadata.
    if all(not isinstance(v, (dict, list)) for v in saved.values()):
        size = len(json.dumps(saved, ensure_ascii=False, separators=(",", ":")))
        if size > MAX_PAYLOAD:
            note(
                "error",
                "payload_too_large",
                "(inputs)",
                f"The compact inputs JSON is {size:,} characters. "
                f"GitHub allows {MAX_PAYLOAD:,}. Shorten values or pass a reference.",
            )
    if findings:
        return {"status": "incompatible", "findings": findings}

    for key in sorted(saved.keys() - current.keys()):
        if before is not None and key in before:
            note(
                "error",
                "removed",
                key,
                "Saved field was removed. Check its replacement before retrying.",
            )
        else:
            note(
                "error",
                "unknown",
                key,
                "Not declared by the target workflow. Verify the file and field name.",
            )

    if before is not None:
        for key in sorted(before.keys() - current.keys() - saved.keys()):
            note(
                "review",
                "removed_implicit",
                key,
                "Old field was omitted. Check whether its behavior still applies.",
            )

    for key, rule in current.items():
        old = before.get(key) if before is not None else None
        kind = rule["type"]
        if (
            kind == "choice"
            and rule["default"] is not None
            and rule["default"] not in rule["options"]
        ):
            note(
                "error",
                "invalid_choice_default",
                key,
                "The workflow default is missing from the choice list. Fix the declaration.",
                attribute="default",
            )
            continue
        if key in saved:
            value = saved[key]
            if rule["required"] and value == "":
                note("error", "empty", key, "Provide a non-empty value for this required field.")
            elif not valid(kind, value, rule["options"]):
                message = (
                    "Select a currently listed option."
                    if kind == "choice"
                    else f"Use a valid {kind} value."
                )
                if isinstance(value, RunrCoerced):
                    message += " Runr converts this YAML value. Quote it to retain its text."
                note(
                    "error",
                    "invalid_value",
                    key,
                    message,
                    attribute="options" if kind == "choice" else "type",
                )
            elif isinstance(value, RunrCoerced):
                note(
                    "review",
                    "runr_coercion",
                    key,
                    "Runr changes this YAML value before dispatch. Quote it to retain its text.",
                )
            elif old and old["type"] != kind:
                note(
                    "review",
                    "type_changed",
                    key,
                    "Type changed. Check the meaning of this saved value.",
                    attribute="type",
                )
            continue
        if rule["required"] and rule["default"] in (None, ""):
            note(
                "error",
                "missing",
                key,
                "Required input has no usable default. Supply a value.",
                attribute="required",
            )
        elif rule["default"] is not None and not valid(kind, rule["default"], rule["options"]):
            note(
                "review",
                "invalid_default",
                key,
                "The declared default does not match the input type. Verify the workflow.",
                attribute="default",
            )
        elif old:
            if old["default"] != rule["default"]:
                note(
                    "review",
                    "default_changed",
                    key,
                    "Omitted input now has a different default. Confirm or set explicitly.",
                    attribute="default",
                )
            elif (
                kind == old["type"] == "choice"
                and rule["default"] is None
                and rule["options"][0] != old["options"][0]
            ):
                note(
                    "review",
                    "first_choice_changed",
                    key,
                    "The first option changed and there is no declared default. Choose explicitly.",
                    attribute="options",
                )
            if rule["required"] and not old["required"]:
                note(
                    "review",
                    "became_required",
                    key,
                    "This omitted field is now required. Confirm the default or supply a value.",
                    attribute="required",
                )
            if old["type"] != kind:
                note(
                    "review",
                    "type_changed",
                    key,
                    "Type changed. Confirm the implicit behavior.",
                    attribute="type",
                )
        elif before is not None:
            if rule["required"]:
                note(
                    "review",
                    "added_required",
                    key,
                    "New required field. Check the default or set it explicitly.",
                    attribute="default",
                )
            else:
                note(
                    "info",
                    "added_optional",
                    key,
                    "New optional field. Check whether to set it explicitly.",
                )

    levels = {f["level"] for f in findings}
    status = (
        "incompatible" if "error" in levels else "review" if "review" in levels else "compatible"
    )
    return {"status": status, "findings": findings}
