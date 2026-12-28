import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from . import __version__
from .check import check
from .inputs import InputError, preset, read, read_replays, select_replay, workflow


def _label(path):
    """Use a basename, never a private directory or unescaped terminal control."""
    if path == "-":
        return "stdin"
    return _visible(Path(path).name)


def _visible(text):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in text)


def _print_report(result, supplied, declared, names, *, batch=False):
    status = result["status"]
    print(f"{status.upper()}    {supplied} supplied, {declared} declared")
    for item in result["findings"]:
        field = _visible(json.dumps(item["field"], ensure_ascii=False))
        refs = [f"{names[source]}:{line}" for source, line in item.get("lines", {}).items()]
        primary = f"{refs[0]}: " if refs else ""
        print(f"{primary}{item['level']}[{item['code']}] {field}")
        print(f"  {item['message']}")
        if hint := item.get("suggestion"):
            candidate = _visible(json.dumps(hint["field"], ensure_ascii=False))
            where = f" at {names['workflow']}:{hint['line']}" if "line" in hint else ""
            print(f"  Did you mean {candidate}{where}?")
        if len(refs) > 1:
            print("  See " + ", ".join(refs[1:]))
    if status == "compatible" and not batch:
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
    _print_report(check(current, saved, previous), len(saved), len(current), names)
    print("\ndemo.yml:9 sets dry-run to false by default.")
    print('Revised preset  {"dry-run":true} (current workflow only)')
    revised = preset('{"dry-run":true}')
    _print_report(check(current, revised), len(revised), len(current), names)
    print("\n$ releasecheck check workflow.yml --inputs inputs.json")
    return 0


class _Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"Provide {option_string} only once per check.")
        setattr(namespace, self.dest, values)


def _invalid(source, exc):
    return {"status": "invalid", "source": source, "message": str(exc), "findings": []}


def _check_presets(args, current, before, records):
    reports = []
    for i, value in enumerate(args.replay if args.runr else args.inputs, 1):
        label = _visible(value) if args.runr else _label(value)
        try:
            saved = select_replay(records, value) if args.runr else preset(read(value))
            result = check(current, saved, before)
            count = len(saved)
        except InputError as exc:
            result = _invalid("preset", exc)
            count = None
        reports.append({"index": i, "name": label, "supplied": count, **result})
    return reports


def _output(args, reports, declared):
    # Aggregate by severity, not by exit-code number. A review never hides a failure.
    severity = ["invalid", "incompatible", "review", "compatible"]
    counts = Counter(report["status"] for report in reports)
    status = next(s for s in severity if counts[s])
    batch = len(reports) > 1
    if args.json:
        if batch:
            print(json.dumps({"status": status, "counts": counts, "reports": reports}))
        else:
            # Preserve the original single-preset JSON interface.
            print(
                json.dumps(
                    {k: v for k, v in reports[0].items() if k not in {"index", "name", "supplied"}}
                )
            )
    else:
        if batch:
            summary = ", ".join(f"{counts[s]} {s}" for s in severity if counts[s])
            print(f"{len(reports)} presets    {summary}")
        for report in reports:
            if batch:
                print(f"\n[{report['index']}/{len(reports)}] {report['name']}")
            names = {
                "workflow": _label(args.workflow),
                "baseline": _label(args.baseline) if args.baseline else "baseline",
                "preset": _label(args.runr) if args.runr else report["name"],
            }
            names = {
                k: f"{k}/{v}" if list(names.values()).count(v) > 1 else v for k, v in names.items()
            }
            if report["status"] == "invalid":
                print(
                    f"{names['preset']}: {report['message']}",
                    file=sys.stdout if batch else sys.stderr,
                )
            else:
                _print_report(report, report["supplied"], declared, names, batch=batch)
    return {"invalid": 2, "incompatible": 1, "review": 3 if args.strict else 0, "compatible": 0}[
        status
    ]


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(
        prog="releasecheck",
        description="Check saved inputs against a local GitHub Actions workflow.",
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="Compare the bundled presets.")
    cmd = sub.add_parser(
        "check",
        help="Check one or more presets against workflow_dispatch inputs.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "releasecheck check workflow.yml --inputs inputs.json --baseline old.yml\n"
            "releasecheck check workflow.yml --inputs preview.json --inputs publish.json --strict\n"
            "git show HEAD:workflow.yml | releasecheck check workflow.yml --inputs saved.json --baseline -\n"
            "releasecheck check workflow.yml --runr config.yml --replay preview\n\n"
            "Use - to read one file from stdin. No workflows are started.\n"
            "Exit codes   0 no blocker   1 incompatible   2 invalid   3 review (--strict)"
        ),
    )
    cmd.add_argument("workflow", help="Local YAML file from the target branch or tag")
    source = cmd.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--inputs",
        metavar="FILE",
        action="append",
        help="JSON file or - for stdin. Repeat for each preset.",
    )
    source.add_argument("--runr", action=_Once, help="Runr YAML configuration")
    cmd.add_argument("--replay", action="append", help="Runr nickname. Repeat for each replay.")
    cmd.add_argument(
        "--baseline", action=_Once, help="Earlier workflow YAML used when saving the inputs"
    )
    cmd.add_argument(
        "--strict", action="store_true", help="Also exit nonzero when review is needed"
    )
    cmd.add_argument("--json", action="store_true", help="Emit a JSON report instead of text")
    args = parser.parse_args(argv)
    if args.command == "demo":
        return _demo()
    if (args.runr is None) != (args.replay is None):
        cmd.error("Provide both --runr and --replay together.")
    if [args.workflow, args.baseline, args.runr, *(args.inputs or [])].count("-") > 1:
        cmd.error("Only one file can use stdin (-) at a time.")
    source, path = "workflow", args.workflow
    try:
        current = workflow(read(path))
        source, path = "baseline", args.baseline
        before = workflow(read(path)) if path is not None else None
        source, path = "preset", args.runr
        records = read_replays(read(path)) if path is not None else None
    except InputError as exc:
        if args.json:
            print(json.dumps(_invalid(source, exc)))
        else:
            print(f"{_label(path)}: {exc}", file=sys.stderr)
        return 2
    reports = _check_presets(args, current, before, records)
    return _output(args, reports, len(current))


if __name__ == "__main__":
    sys.exit(main())
