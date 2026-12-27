import argparse
import json
import sys

from . import __version__
from .check import check
from .inputs import InputError, preset, read, replay, workflow


def _print_report(result, saved, current):
    status = result["status"]
    print(f"{status.upper()}  |  {len(saved)} saved inputs, {len(current)} declared fields")
    for item in result["findings"]:
        name = json.dumps(item["field"])
        print(f"  {item['level'].upper():6}  {name}: {item['message']}")
    if status == "compatible":
        print("No blocking input mismatch found. Job behavior was not evaluated.")


def _demo():
    """Use the real parsers and checker, without depending on a source checkout."""
    previous = workflow("on: {workflow_dispatch: {inputs: {tag: {type: string}}}}")
    current = workflow(
        "on: {workflow_dispatch: {inputs: {dry-run: {type: boolean, required: true, default: false}}}}"
    )
    print("Offline demo | The release workflow replaced tag with a dry-run switch.")
    print('1. Saved preset   {"tag":"dry-run"}')
    saved = preset('{"tag":"dry-run"}')
    _print_report(check(current, saved, previous), saved, current)
    print("\nOmitting the new switch would use false. This example needs a preview.")
    print('2. Revised preset {"dry-run":true}')
    revised = preset('{"dry-run":true}')
    _print_report(check(current, revised), revised, current)
    print("\nTry your files with releasecheck check workflow.yml --inputs inputs.json")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="releasecheck",
        description="Check local release presets without running GitHub Actions.",
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="Try a before-and-after check without preparing any files.")
    cmd = sub.add_parser(
        "check",
        help="Compare a saved input set with workflow_dispatch fields.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "releasecheck check workflow.yml --inputs inputs.json --baseline old.yml\n"
            "releasecheck check workflow.yml --runr config.yml --replay preview\n\n"
            "Exit codes   0 no blocker   1 incompatible   2 invalid   3 review (--strict)"
        ),
    )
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
    if args.command == "demo":
        return _demo()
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
        _print_report(result, saved, current)
    if status == "incompatible":
        return 1
    return 3 if status == "review" and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
