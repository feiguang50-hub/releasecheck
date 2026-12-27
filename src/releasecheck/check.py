"""Compare a concrete preset with the interface it will use."""

import re

NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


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


def check(current, saved, before=None):
    findings = []

    def note(level, code, key, message):
        findings.append({"level": level, "code": code, "field": key, "message": message})

    for key in sorted(saved.keys() - current.keys()):
        if before is not None and key in before:
            note(
                "error",
                "removed",
                key,
                "Saved field was removed. Confirm its replacement before retrying.",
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
                note("error", "invalid_value", key, message)
            elif old and old["type"] != kind:
                note(
                    "review",
                    "type_changed",
                    key,
                    "Type changed. Check the meaning of this saved value.",
                )
            continue
        if rule["default"] is not None and not valid(kind, rule["default"], rule["options"]):
            note(
                "review",
                "invalid_default",
                key,
                "The declared default does not match its input type or options. Verify the workflow.",
            )
        elif rule["required"] and rule["default"] is None:
            note("error", "missing", key, "Required input has no default. Supply a value.")
        elif old:
            if old["default"] != rule["default"]:
                note(
                    "review",
                    "default_changed",
                    key,
                    "Omitted input now has a different default. Confirm or set explicitly.",
                )
            if old["type"] != kind:
                note("review", "type_changed", key, "Type changed. Confirm the implicit behavior.")
        elif before is not None:
            if rule["required"]:
                note(
                    "review",
                    "added_required",
                    key,
                    "New required field has a default. Confirm the intended setting.",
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
