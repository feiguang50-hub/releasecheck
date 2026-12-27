"""Input readers. Never evaluate a workflow or expand tags into Python objects."""

import json
import math
import re
from decimal import Decimal
from pathlib import Path

import yaml


class InputError(ValueError):
    """Safe to display. Do not put user data in error messages."""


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
        return _unique(
            (self.construct_object(k, deep), self.construct_object(v, deep)) for k, v in node.value
        )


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
        with Path(path).open("rb") as stream:
            data = stream.read(2_097_153)
        if len(data) > 2_097_152:
            raise InputError("Each input file must be at most 2 MiB.")
        return data.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise InputError(
            "Cannot read a local file as UTF-8. Check its path and encoding."
        ) from None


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
    except (yaml.YAMLError, RecursionError, ValueError):
        raise InputError("Malformed YAML. Check indentation and document boundaries.") from None


def _invalid_constant(_):
    raise InputError("Invalid JSON number.")


def preset(text):
    try:
        return _object(
            json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid_constant)
        )
    except InputError:
        raise
    except (ValueError, RecursionError):
        raise InputError("Invalid JSON. Expected an object with input names and values.") from None


def replay(text, nickname):
    records = _load(text, _RunrLoader).get("replays")
    if not isinstance(records, list):
        raise InputError("Expected a Runr configuration with a replays list.")
    matches = [r for r in records if _mapping(r).get("nickname") == nickname]
    if len(matches) != 1:
        raise InputError("Expected exactly one saved replay with that nickname.")
    return _mapping(matches[0].get("inputs"))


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
    result = {}
    for name, spec in _mapping(raw).items():
        rule = _mapping(spec)
        kind = rule.get("type", "string")
        options = rule.get("options", [])
        required = rule.get("required", "false")
        if kind not in ("string", "number", "boolean", "choice", "environment"):
            raise InputError("Unknown workflow input type.")
        if not isinstance(required, str) or required.lower() not in ("true", "false"):
            raise InputError("Expected a boolean required flag.")
        if "default" in rule and not isinstance(rule["default"], str):
            raise InputError("Expected a scalar default.")
        if not isinstance(options, list) or not all(isinstance(v, str) for v in options):
            raise InputError("Expected a list of scalar options.")
        if kind == "choice" and not options:
            raise InputError("A choice field requires at least one option.")
        result[name] = {
            "type": kind,
            "required": required.lower() == "true",
            "default": rule.get("default"),
            "options": options,
        }
    return result
