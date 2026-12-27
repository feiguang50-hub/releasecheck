# ReleaseCheck

Your saved release preset says `{"tag":"dry-run"}`. The new workflow dropped `tag`. Delete that key and the request looks clean, but [the new preview switch defaults to false](examples/demo.yml#L9).

```text
INCOMPATIBLE    1 supplied, 1 declared
saved.json:1: error[removed] "tag"
  Saved field was removed. Check its replacement before retrying.
  See previous.yml:5
demo.yml:9: review[added_required] "dry-run"
  New required field. Check the default or set it explicitly.
```

ReleaseCheck compares a JSON preset or a Runr replay with the `workflow_dispatch` inputs in a local GitHub Actions file. It never starts a job. In [this example](examples/), the intended replacement is [`{"dry-run":true}`](examples/reviewed.json).

[简体中文](README.zh-CN.md) · [Download](https://github.com/feiguang50-hub/releasecheck/releases/tag/v0.2.0) · [Tests](https://github.com/feiguang50-hub/releasecheck/actions/workflows/tests.yml) · [Contributing](CONTRIBUTING.md)

## Try the example

Install with [uv](https://docs.astral.sh/uv/) and Python 3.10+. The demo is bundled and runs offline from any directory.

```sh
uv tool install https://github.com/feiguang50-hub/releasecheck/releases/download/v0.2.0/releasecheck-0.2.0-py3-none-any.whl
releasecheck demo
```

From a source checkout you can use `python -m pip install .` in a virtual environment. Reproduce the report above with the first command, which returns 1. The second checks the reviewed preset against the current workflow and returns 0.

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --baseline examples/previous.yml
releasecheck check examples/demo.yml --inputs examples/reviewed.json --strict
```

## Before you dispatch

Use the workflow from the branch or tag you intend to run. The JSON file should contain just the input names and values. Even an empty value can cause a rejected request when the field no longer exists, as in [this ROCm incident](https://github.com/ROCm/TheRock/issues/10608).

```sh
releasecheck check .github/workflows/release.yml --inputs preview.json
```

While editing a workflow, pipe its committed version directly from Git. This compares `HEAD` with your working copy, without a temporary file.

```sh
git show HEAD:.github/workflows/release.yml | releasecheck check .github/workflows/release.yml --baseline - --inputs preview.json --strict
```

One file at a time can come from standard input. For a preset produced by another tool, use `--inputs -`. Add `--json` for scripts. Each field finding can include one-based `lines` for `preset`, `workflow` and `baseline`. Text diagnostics show file basenames and field names. Both formats leave out the input values.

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

Only the named replay's inputs are checked. Confirm its repository, branch and workflow yourself. Quote identifiers such as `stage: "001"`. Runr converts unquoted `001` to `1`. ReleaseCheck tests the converted text and flags a conversion for review even if it passes.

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
