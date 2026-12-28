"""Compare a concrete preset with the interface it will use."""

import json
import re
from difflib import get_close_matches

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


def _similar_field(key, current, saved):
    """Suggest a single unused declaration. Never infer a value or apply a rename."""
    if not 3 <= len(key) <= 128:
        return None
    candidates = [k for k in current if k not in saved and 3 <= len(k) <= 128]
    folded = key.casefold().replace("-", "_")
    exact = [k for k in candidates if k.casefold().replace("-", "_") == folded]
    if exact:
        return exact[0] if len(exact) == 1 else None
    near = get_close_matches(key, candidates, n=2, cutoff=0.84)
    return near[0] if len(near) == 1 else None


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
        return item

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
        removed = before is not None and key in before
        item = note(
            "error",
            "removed" if removed else "unknown",
            key,
            "The workflow no longer accepts this input."
            if removed
            else "The workflow does not declare this input.",
        )
        candidate = _similar_field(key, current, saved)
        if candidate:
            item["suggestion"] = {"field": candidate}
            line = _location(current, candidate)
            if line:
                item["suggestion"]["line"] = line

    if before is not None:
        for key in sorted(before.keys() - current.keys() - saved.keys()):
            note(
                "review",
                "removed_implicit",
                key,
                "The workflow removed an input the preset left unset.",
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
                "The default must be one of the listed options.",
                attribute="default",
            )
            continue
        if key in saved:
            value = saved[key]
            if rule["required"] and value == "":
                note("error", "empty", key, "A required input cannot be empty.")
            elif not valid(kind, value, rule["options"]):
                message = (
                    "Use a listed option with the same capitalization."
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
                    f"Input type changed from {old['type']} to {kind}. The saved value still parses.",
                    attribute="type",
                )
            continue
        if rule["required"] and rule["default"] in (None, ""):
            note(
                "error",
                "missing",
                key,
                "Supply this required input. It has no usable default.",
                attribute="required",
            )
        elif rule["default"] is not None and not valid(kind, rule["default"], rule["options"]):
            note(
                "review",
                "invalid_default",
                key,
                "The default is invalid for this input type.",
                attribute="default",
            )
        elif old:
            if old["default"] != rule["default"]:
                note(
                    "review",
                    "default_changed",
                    key,
                    "The default changed. Set this input to keep the previous behavior.",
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
                    "The first option changed. Set a value because there is no default.",
                    attribute="options",
                )
            if rule["required"] and not old["required"]:
                note(
                    "review",
                    "became_required",
                    key,
                    "This input is now required. The preset relies on its default.",
                    attribute="required",
                )
            if old["type"] != kind:
                note(
                    "review",
                    "type_changed",
                    key,
                    f"Input type changed from {old['type']} to {kind}. The preset leaves it unset.",
                    attribute="type",
                )
        elif before is not None:
            if rule["required"]:
                note(
                    "review",
                    "added_required",
                    key,
                    "New required input. The preset relies on its default.",
                    attribute="default",
                )
            else:
                note(
                    "info",
                    "added_optional",
                    key,
                    "New optional input.",
                )

    levels = {f["level"] for f in findings}
    status = (
        "incompatible" if "error" in levels else "review" if "review" in levels else "compatible"
    )
    return {"status": status, "findings": findings}
