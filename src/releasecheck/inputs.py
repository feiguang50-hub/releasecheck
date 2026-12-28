"""Input readers. Never evaluate a workflow or expand tags into Python objects."""

import json
import math
import re
import sys
from decimal import Decimal
from pathlib import Path

import yaml


class InputError(ValueError):
    """Safe to display. Do not put user data in error messages."""


class _Located(dict):
    """Keep one-based key positions out of the user's data and payload size."""

    def __init__(self, values, lines):
        super().__init__(values)
        self.lines = lines


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if not isinstance(key, str) or not key or key in result:
            raise InputError("Expected unique, non-empty string keys.")
        result[key] = value
    return result


class _Loader(yaml.BaseLoader):
    # BaseLoader preserves the GitHub key 'on' and strings like 'yes'.
    def construct_mapping(self, node, deep=False):
        values = _unique(
            (self.construct_object(k, deep), self.construct_object(v, deep)) for k, v in node.value
        )
        lines = {key: k.start_mark.line + 1 for key, (k, _) in zip(values, node.value)}
        return _Located(values, lines)


class RunrCoerced(str):
    """The text passed to gh differs from the unquoted YAML scalar."""


def _runr_number(text):
    # Runr uses YAML 1.2 and passes JavaScript stringified numbers to gh -f.
    # In particular, 010 is decimal ten, not octal eight or the string "010".
    if text.lower() == ".nan":
        return "NaN"
    if text.lower() in (".inf", "+.inf", "-.inf"):
        return "-Infinity" if text.startswith("-") else "Infinity"
    if text.startswith(("0x", "0o")):
        try:
            number = float(int(text, 0))
        except OverflowError:
            number = math.inf
    else:
        number = float(text)
    if not math.isfinite(number):
        return "-Infinity" if number < 0 else "Infinity"
    if number == 0:
        return "0"
    if 1e-6 <= abs(number) < 1e21:
        return format(Decimal(repr(number)), "f").removesuffix(".0")
    return repr(number).replace("e-0", "e-")


class _RunrLoader(_Loader):
    def construct_scalar(self, node):
        raw = super().construct_scalar(node)
        if node.tag in ("tag:yaml.org,2002:int", "tag:yaml.org,2002:float"):
            text = _runr_number(raw)
        elif node.tag == "tag:yaml.org,2002:bool":
            text = raw.lower()
        elif node.tag == "tag:yaml.org,2002:null":
            text = "null"
        else:
            return raw
        return RunrCoerced(text) if text != raw else text


# Implicit resolvers apply to plain scalars only. Quoted IDs and !!str stay literal.
_RunrLoader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(
        r"^(?:0x[0-9a-fA-F]+|0o[0-7]+|[+-]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN)"
        r"|[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)$"
    ),
    list("0123456789+-."),
)
_RunrLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:[Tt]rue|TRUE|[Ff]alse|FALSE)$"), list("TtFf")
)
_RunrLoader.add_implicit_resolver(
    "tag:yaml.org,2002:null", re.compile(r"^(?:~|[Nn]ull|NULL)?$"), ["~", "N", "n", ""]
)


def read(path):
    try:
        if path == "-":
            data = sys.stdin.buffer.read(2_097_153)
        else:
            with Path(path).open("rb") as stream:
                data = stream.read(2_097_153)
        if len(data) > 2_097_152:
            raise InputError("Each input must be at most 2 MiB.")
        return data.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise InputError("Cannot read UTF-8 input. Check the path and encoding.") from None


def _object(value):
    if not isinstance(value, dict):
        raise InputError("Expected a mapping. Check the workflow or preset structure.")
    return value


def _mapping(value):
    obj = _object(value)
    if "<<" in obj:
        raise InputError("Expand YAML merge keys in the input definitions first.")
    return obj


def _load(text, loader=_Loader):
    try:
        return _mapping(yaml.load(text, Loader=loader))
    except InputError:
        raise
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" on line {mark.line + 1}" if mark else ""
        raise InputError(
            f"Malformed YAML{where}. Check indentation and document boundaries."
        ) from None
    except (RecursionError, ValueError):
        raise InputError("Malformed YAML. Check indentation and document boundaries.") from None


def _invalid_constant(_):
    raise InputError("Invalid JSON number.")


def _json_lines(text, keys):
    # Walk only validated top-level pairs. Skip values with the JSON decoder so
    # quoted keys, nested objects and escaped delimiters cannot move the cursor.
    if not keys:
        return {}
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in text:
        return dict.fromkeys(keys, 1)
    decoder = json.JSONDecoder()
    positions = {}
    cursor = 0
    line = 1
    for key in keys:
        start = text.index('"', cursor)
        line += text.count("\n", cursor, start)
        positions[key] = line
        _, end = decoder.raw_decode(text, start)
        offset = text.index(":", end) + 1
        while text[offset] in " \t\r\n":
            offset += 1
        _, cursor = decoder.raw_decode(text, offset)
        line += text.count("\n", start, cursor)
    return positions


def preset(text):
    try:
        values = _object(
            json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid_constant)
        )
        return _Located(values, _json_lines(text, values))
    except InputError:
        raise
    except json.JSONDecodeError as exc:
        raise InputError(f"Invalid JSON on line {exc.lineno}, column {exc.colno}.") from None
    except (ValueError, RecursionError):
        raise InputError("Invalid JSON. Expected an object with input names and values.") from None


def read_replays(text):
    records = _load(text, _RunrLoader).get("replays")
    if not isinstance(records, list):
        raise InputError("Expected a Runr configuration with a replays list.")
    grouped = {}
    for record in records:
        name = _mapping(record).get("nickname")
        if isinstance(name, str):
            grouped.setdefault(name, []).append(record)
    return grouped


def select_replay(records, nickname):
    matches = records.get(nickname, ())
    if len(matches) != 1:
        raise InputError("Expected exactly one saved replay with that nickname.")
    return _mapping(matches[0].get("inputs"))


def replay(text, nickname):
    return select_replay(read_replays(text), nickname)


def _input_rule(spec, declaration_line):
    if not isinstance(spec, dict):
        raise InputError(f"Line {declaration_line}: expected a mapping of input settings.")
    rule = _mapping(spec)

    def problem(attribute, message):
        line = rule.lines.get(attribute, declaration_line)
        return InputError(f"Line {line}: {message}")

    kind = rule.get("type", "string")
    options = rule.get("options", [])
    required = rule.get("required", "false")
    if kind not in ("string", "number", "boolean", "choice", "environment"):
        raise problem("type", "Unknown workflow input type.")
    if not isinstance(required, str) or required.lower() not in ("true", "false"):
        raise problem("required", "Expected a boolean required flag.")
    if "default" in rule and not isinstance(rule["default"], str):
        raise problem("default", "Expected a scalar default.")
    if not isinstance(options, list) or not all(isinstance(v, str) for v in options):
        raise problem("options", "Expected a list of scalar options.")
    if "options" in rule and kind != "choice":
        raise problem("options", "only choice inputs accept options.")
    if kind == "choice" and not options:
        raise problem("options", "A choice field requires at least one option.")
    return _Located(
        {
            "type": kind,
            "required": required.lower() == "true",
            "default": rule.get("default"),
            "options": options,
        },
        rule.lines,
    )


def workflow(text):
    doc = _load(text)
    event = doc.get("on")
    if event == "workflow_dispatch" or (isinstance(event, list) and "workflow_dispatch" in event):
        return {}
    if not isinstance(event, dict) or "workflow_dispatch" not in event:
        raise InputError("No workflow_dispatch trigger found in this workflow.")
    dispatch = event["workflow_dispatch"]
    if dispatch == "":
        return {}
    raw = _mapping(dispatch).get("inputs", {})
    result = _Located({}, getattr(raw, "lines", {}))
    for name, spec in _mapping(raw).items():
        result[name] = _input_rule(spec, raw.lines[name])
    return result
