import argparse
import json
import sys

from . import __version__
from .check import check
from .inputs import InputError, preset, read, replay, workflow


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="releasecheck",
        description="Check local release presets without running GitHub Actions.",
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = parser.add_subparsers(required=True)
    cmd = sub.add_parser("check", help="Compare a saved input set with workflow_dispatch fields.")
    cmd.add_argument("workflow", help="Local YAML file from the target branch or tag")
    source = cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("--inputs", help="Saved JSON object of input values")
    source.add_argument("--runr", help="Runr YAML configuration")
    cmd.add_argument("--replay", help="Nickname in the Runr configuration")
    cmd.add_argument("--baseline", help="Earlier workflow YAML used when saving the inputs")
    cmd.add_argument(
        "--strict", action="store_true", help="Also exit nonzero when review is needed"
    )
    cmd.add_argument("--json", action="store_true", help="Emit a JSON report instead of text")
    args = parser.parse_args(argv)
    if bool(args.runr) != bool(args.replay):
        cmd.error("Provide both --runr and --replay together.")
    try:
        current = workflow(read(args.workflow))
        before = workflow(read(args.baseline)) if args.baseline else None
        saved = replay(read(args.runr), args.replay) if args.runr else preset(read(args.inputs))
        result = check(current, saved, before)
    except InputError as exc:
        if args.json:
            print(json.dumps({"status": "invalid", "message": str(exc), "findings": []}))
        else:
            print(f"Invalid input: {exc}", file=sys.stderr)
        return 2
    status = result["status"]
    if args.json:
        print(json.dumps(result))
    else:
        print(f"{status.upper()}  |  {len(saved)} saved inputs, {len(current)} declared fields")
        for item in result["findings"]:
            name = json.dumps(item["field"])
            print(f"  {item['level'].upper():6}  {name}: {item['message']}")
        if status == "compatible":
            print("No blocking input mismatch found. Job behavior was not evaluated.")
    if status == "incompatible":
        return 1
    return 3 if status == "review" and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
