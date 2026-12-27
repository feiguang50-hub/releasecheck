# ReleaseCheck

[简体中文](README.zh-CN.md) · [Download v0.1.1](https://github.com/feiguang50-hub/releasecheck/releases/tag/v0.1.1) · [CI](https://github.com/feiguang50-hub/releasecheck/actions/workflows/tests.yml) · [Contributing](CONTRIBUTING.md)

Check saved GitHub Actions inputs against the workflow you plan to run. ReleaseCheck reads local files, makes no network requests, and never starts a workflow.

Suppose your old release preset contains `{"tag": "dry-run"}`. A new workflow removes `tag` and declares a required boolean named `dry-run` with a default of `false`. The old preset no longer fits. Simply deleting `tag` also loses the instruction to do a dry run.

ReleaseCheck checks the **values you saved** against the current `workflow_dispatch` inputs. Supply an earlier workflow to review what changed.

**Why check the preset?** If a default changed but your preset supplies an explicit value, that change does not affect this input. Omit the value and the same change needs review.

| Example | Check |
| --- | --- |
| A saved field no longer exists, or the chosen option disappeared | Incompatible |
| The workflow removed a field that your preset omitted | Review with a baseline |
| An optional field was added | Informational |

A [real failure in ROCm](https://github.com/ROCm/TheRock/issues/10608) shows why an extra field matters. GitHub rejected a request even though the extra value was empty. This tool checks local input definitions, including that case.

## Try it without a checkout

With [uv](https://docs.astral.sh/uv/), install v0.1.1 and run a built-in example from any directory. Installation needs a connection. The demo itself is offline and writes no files.

```sh
uv tool install git+https://github.com/feiguang50-hub/releasecheck.git@v0.1.1
releasecheck demo
```

You will see `INCOMPATIBLE` for the old preset, then `COMPATIBLE` after the dry-run switch is explicitly enabled. The demo exits with 0. To check your own files, use [check](#check-your-own-preset).

## Try the source examples

Use Python 3.10 or later. From the repository root, install with [pipx](https://pipx.pypa.io/).

```sh
pipx install .
```

Alternatively, run `python -m pip install .` in a virtual environment. Then try the included example.

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --baseline examples/previous.yml
```

The example deliberately uses an obsolete preset. **Exit code 1 is expected.** Compare the old and new workflow files before editing the preset. If the new workflow uses `true` to request a dry run, use the included `examples/reviewed.json`.

```json
{"dry-run": true}
```

Check the revised inputs against the new workflow.

```sh
releasecheck check examples/demo.yml --inputs examples/reviewed.json
```

## Check your own preset

Use the workflow file from the branch or tag you intend to run. For `--inputs`, provide a JSON object keyed by input name. Keep the workflow reference and repository name outside this object.

```sh
releasecheck check workflow.yml --inputs inputs.json
releasecheck check workflow.yml --inputs inputs.json --baseline old.yml --json
```

For a saved Runr replay, replace `--inputs` with `--runr` and `--replay`. Choose the replay by name.

```sh
releasecheck check workflow.yml --runr config.yml --replay NAME
```

Quote identifiers in Runr YAML. For example, `stage: 001` becomes `1` when Runr builds the command, whereas `stage: "001"` keeps the leading zeros. ReleaseCheck checks the converted text against the workflow and flags conversions for review even when the value is accepted.

Use `--json` for machine-readable output. Add `--strict` to stop a script when a check calls for human review.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | No blocking incompatibility. Without `--strict`, review items can still be present. |
| `1` | The preset is incompatible with the workflow. |
| `2` | Invalid input or command usage. |
| `3` | Review needed, with no blocking incompatibility. Only returned with `--strict`. |

## What a passing check means

The check applies [GitHub's workflow_dispatch limits](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatchinputs) of 25 inputs and 65,535 characters. It estimates payload length using compact JSON for the saved inputs, including field names and punctuation. A client's serialization can differ near the limit. A required input with an empty default still needs a non-empty value.

ReleaseCheck checks the declared inputs in the local files you provide. It cannot verify that a GitHub environment exists, evaluate Actions expressions, or determine what a job or release script will actually do. A passing check does not guarantee a dry run or a successful deployment.

Keep real presets private. When reporting an issue, share a minimal workflow and sample inputs with sensitive values replaced.

## Try the two saved replays

From the source tree, both commands read the same file. The first flags an old option and the second accepts the updated one.

```sh
releasecheck check examples/demo.yml --runr examples/runr.yml --replay old-preview
releasecheck check examples/demo.yml --runr examples/runr.yml --replay preview
```

The Runr adapter reads only the selected replay's inputs. Match the workflow, repository and branch yourself. Diagnostics show field names and omit values. Files must be UTF-8 and no larger than 2 MiB each. Use flat JSON scalars, lowercase booleans and explicit YAML input mappings. Expand YAML merge keys before use.
