# ReleaseCheck

Check a JSON preset or Runr replay against the `workflow_dispatch` inputs in a local GitHub Actions workflow. No workflow runs are started.

[简体中文](README.zh-CN.md) · [Download](https://github.com/feiguang50-hub/releasecheck/releases/tag/v0.3.0) · [Tests](https://github.com/feiguang50-hub/releasecheck/actions/workflows/tests.yml) · [Contributing](CONTRIBUTING.md)

```sh
releasecheck check .github/workflows/release.yml --inputs preview.json
```

## Example

The [old workflow](examples/previous.yml#L5) accepted `{"tag":"dry-run"}`. The [new workflow](examples/demo.yml#L9) replaced `tag` with a boolean input named `dry-run`.

```text
INCOMPATIBLE    1 supplied, 1 declared
saved.json:1: error[removed] "tag"
  The workflow no longer accepts this input.
  See previous.yml:5
demo.yml:9: review[added_required] "dry-run"
  New required input. The preset relies on its default.
```

The new input defaults to `false`. Use [`{"dry-run":true}`](examples/reviewed.json) to request a preview.

## Install

Use Python 3.10+ and [uv](https://docs.astral.sh/uv/). The demo uses bundled files.

```sh
uv tool install https://github.com/feiguang50-hub/releasecheck/releases/download/v0.3.0/releasecheck-0.3.0-py3-none-any.whl
releasecheck demo
```

From a checkout, install with `python -m pip install .` in a virtual environment. The commands below check the original preset (exit 1) and its replacement (exit 0).

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --baseline examples/previous.yml
releasecheck check examples/demo.yml --inputs examples/reviewed.json --strict
```

## Check several presets together

Repeat `--inputs` for each file. In this checkout the first preset fails, the second passes and the command exits with 1.

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --inputs examples/reviewed.json
releasecheck check examples/demo.yml --runr examples/runr.yml --replay old-preview --replay preview
```

Each preset gets a result in argument order. A malformed preset does not stop the others. The exit code covers the whole batch. Invalid input takes priority over incompatible presets, followed by review with `--strict`. A broken shared workflow, baseline or Runr file stops the check.

For multiple presets, `--json` includes `status`, `counts` and `reports`. Each report has a one-based index and a file basename or Runr nickname. A single preset keeps the original JSON format.

## Compare workflow revisions

Use the workflow file from the branch or tag you intend to run. Even a blank value for a removed field can cause a [rejected dispatch](https://github.com/ROCm/TheRock/issues/10608).

Pass the committed workflow on stdin to compare it with the working copy.

```sh
git show HEAD:.github/workflows/release.yml | releasecheck check .github/workflows/release.yml --baseline - --inputs preview.json --strict
```

One file at a time can come from standard input. For a preset produced by another tool, use `--inputs -`. Add `--json` for scripts. Each field finding can include one-based `lines` for `preset`, `workflow` and `baseline`. Text diagnostics show file basenames and field names. Both formats leave out the input values. For an unknown or removed field, a unique close match can appear as a `suggestion` with the declared field name and line. A suggestion never changes a preset or turns an error into a pass.

| What changed | Preset omits the field | Preset sets it explicitly |
| --- | --- | --- |
| A valid default changed | Review | Accepted if the saved value is still valid |
| First choice changed and neither version sets a default | Review the selector | Accepted if the option still exists |
| Optional became required with a usable default | Review | Checked against the new declaration |
| A field disappeared | Review its former behavior | Incompatible |

The table assumes a baseline. Reordering choices triggers a reminder to select explicitly. It makes no prediction about which value a particular client sends.

## Saved Runr commands

```sh
releasecheck check examples/demo.yml --runr examples/runr.yml --replay old-preview
releasecheck check examples/demo.yml --runr examples/runr.yml --replay preview
```

Only the requested replays are checked. Confirm their repository, branch and workflow separately. Quote identifiers such as `stage: "001"`. Runr converts unquoted `001` to `1`. ReleaseCheck tests the converted text and flags a conversion for review even if it passes.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | No blocking mismatch. A review also returns 0 unless you use `--strict`. |
| `1` | Incompatible input or invalid choice default. |
| `2` | Unreadable file, invalid syntax or command usage, or unsupported declaration. |
| `3` | Review needed with `--strict`, and no blocking mismatch. |

## Limits

- UTF-8, up to 2 MiB per source. Use a flat JSON object, lowercase booleans and explicit YAML mappings. Expand merge keys first.
- [GitHub's input rules](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatchinputs) allow 25 inputs and 65,535 characters. ReleaseCheck estimates the payload using compact JSON, including keys and punctuation. Client serialization can differ near the limit. Only `choice` fields accept `options`. A required field with an empty default needs a value.
- This is a local check of declared inputs. It cannot verify that an environment exists, evaluate expressions, or predict what a job does. Check the actual release steps before relying on a preview switch.
