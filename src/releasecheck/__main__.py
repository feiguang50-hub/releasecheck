import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .check import check
from .inputs import InputError, preset, read, replay, workflow


def _label(path):
    """Use a basename, never a private directory or unescaped terminal control."""
    if path == "-":
        return "stdin"
    return _visible(Path(path).name)


def _visible(text):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in text)


def _print_report(result, saved, current, names):
    status = result["status"]
    print(f"{status.upper()}    {len(saved)} supplied, {len(current)} declared")
    for item in result["findings"]:
        field = _visible(json.dumps(item["field"], ensure_ascii=False))
        refs = [f"{names[source]}:{line}" for source, line in item.get("lines", {}).items()]
        primary = f"{refs[0]}: " if refs else ""
        print(f"{primary}{item['level']}[{item['code']}] {field}")
        print(f"  {item['message']}")
        if len(refs) > 1:
            print("  See " + ", ".join(refs[1:]))
    if status == "compatible":
        print("Inputs fit the declaration. Jobs were not evaluated.")


def _demo():
    """Use the same lines as examples/ so the references work in a checkout."""
    prefix = "name: Release demo\non:\n  workflow_dispatch:\n    inputs:\n"
    previous = workflow(
        prefix
        + """      tag:
        type: string
        description: A release tag, or dry-run to only preview
        required: true
        default: dry-run"""
    )
    current = workflow(
        prefix
        + """      dry-run:
        type: boolean
        description: Preview the release
        required: true
        default: false"""
    )
    names = {"workflow": "demo.yml", "baseline": "previous.yml", "preset": "saved.json"}
    print('Saved preset    {"tag":"dry-run"}')
    saved = preset('{"tag":"dry-run"}')
    _print_report(check(current, saved, previous), saved, current, names)
    print("\nThe new switch defaults to false. To request a preview, set it explicitly.")
    print('Revised preset  {"dry-run":true} (current workflow only)')
    revised = preset('{"dry-run":true}')
    _print_report(check(current, revised), revised, current, names)
    print("\nTry your files with releasecheck check workflow.yml --inputs inputs.json")
    return 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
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
            "git show HEAD:workflow.yml | releasecheck check workflow.yml --inputs saved.json --baseline -\n"
            "releasecheck check workflow.yml --runr config.yml --replay preview\n\n"
            "Use - for one file to read it from stdin. Checks never dispatch workflows.\n"
            "Exit codes   0 no blocker   1 incompatible   2 invalid   3 review (--strict)"
        ),
    )
    cmd.add_argument("workflow", help="Local YAML file from the target branch or tag")
    source = cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("--inputs", help="Saved JSON object, or - for UTF-8 JSON from stdin")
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
    if (args.workflow, args.baseline, args.inputs, args.runr).count("-") > 1:
        cmd.error("Only one file can use stdin (-) at a time.")
    names = {
        "workflow": _label(args.workflow),
        "baseline": _label(args.baseline) if args.baseline else "baseline",
        "preset": _label(args.runr or args.inputs),
    }
    names = {k: f"{k}/{v}" if list(names.values()).count(v) > 1 else v for k, v in names.items()}
    source = "workflow"
    try:
        current = workflow(read(args.workflow))
        source = "baseline"
        before = workflow(read(args.baseline)) if args.baseline else None
        source = "preset"
        saved = replay(read(args.runr), args.replay) if args.runr else preset(read(args.inputs))
        result = check(current, saved, before)
    except InputError as exc:
        if args.json:
            print(
                json.dumps(
                    {"status": "invalid", "source": source, "message": str(exc), "findings": []}
                )
            )
        else:
            print(f"{names[source]}: {exc}", file=sys.stderr)
        return 2
    status = result["status"]
    if args.json:
        print(json.dumps(result))
    else:
        _print_report(result, saved, current, names)
    if status == "incompatible":
        return 1
    return 3 if status == "review" and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
