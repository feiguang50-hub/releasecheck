# ReleaseCheck

检查保存的 JSON 参数或 Runr 预设是否符合 GitHub Actions 工作流的 `workflow_dispatch` 声明。只读本地文件，不触发工作流。

[English](README.md) · [下载](https://github.com/feiguang50-hub/releasecheck/releases/tag/v0.3.0) · [测试](https://github.com/feiguang50-hub/releasecheck/actions/workflows/tests.yml) · [参与开发](CONTRIBUTING.md)

```sh
releasecheck check .github/workflows/release.yml --inputs preview.json
```

## 示例

[旧工作流](examples/previous.yml#L5) 接受 `{"tag":"dry-run"}`。[新工作流](examples/demo.yml#L9) 删除了 `tag`，改用布尔参数 `dry-run`。

```text
INCOMPATIBLE    1 supplied, 1 declared
saved.json:1: error[removed] "tag"
  The workflow no longer accepts this input.
  See previous.yml:5
demo.yml:9: review[added_required] "dry-run"
  New required input. The preset relies on its default.
```

新参数默认值为 `false`。要继续试运行，把预设改成 [`{"dry-run":true}`](examples/reviewed.json)。

## 安装

使用 Python 3.10 或更高版本和 [uv](https://docs.astral.sh/uv/)。`demo` 用的是包内示例。

```sh
uv tool install https://github.com/feiguang50-hub/releasecheck/releases/download/v0.3.0/releasecheck-0.3.0-py3-none-any.whl
releasecheck demo
```

从源码安装可在虚拟环境里运行 `python -m pip install .`。以下两条命令分别检查旧预设（退出码 1）和修改后的预设（退出码 0）。

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --baseline examples/previous.yml
releasecheck check examples/demo.yml --inputs examples/reviewed.json --strict
```

## 一次检查多份预设

每份 JSON 写一个 `--inputs`，同一个 Runr 配置里的每个预设写一个 `--replay`。用仓库自带的示例运行下面两条命令，每次都是第一份不兼容、第二份通过，退出码为 1。

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --inputs examples/reviewed.json
releasecheck check examples/demo.yml --runr examples/runr.yml --replay old-preview --replay preview
```

程序按命令中的顺序列出结果。某一份预设格式不对，后面的仍会检查。整批退出码先看有没有输入错误，再看有没有不兼容项，最后看 `--strict` 下是否需要复核。共用的工作流、对照文件或 Runr 配置有误时，整批无法继续。

多份预设的 `--json` 输出包括整批状态 `status`、各状态数量 `counts` 和逐份结果 `reports`。每份结果带有从 1 开始的序号和文件名或 Runr 昵称。只检查一份时沿用原来的 JSON 格式。

## 比较两个版本的工作流

请使用目标分支或标签上的工作流文件。已删除的参数即使传入空值，也可能[导致请求被拒绝](https://github.com/ROCm/TheRock/issues/10608)。

下面的命令把 Git 里的已提交版本传给 `--baseline`，与工作区的文件比较。

```sh
git show HEAD:.github/workflows/release.yml | releasecheck check .github/workflows/release.yml --baseline - --inputs preview.json --strict
```

每次可以用 `-` 从标准输入读取一个文件。如果参数由其他工具生成，用 `--inputs -` 即可。加 `--json` 后，字段诊断中的 `lines` 会标出能定位到的行号，分别对应 `preset`（预设）、`workflow`（当前工作流）和 `baseline`（旧版），从 1 开始计数。文本诊断会显示文件名和字段名。两种输出都省略参数值。遇到未声明或已删除的字段，如果有唯一相近的字段名，程序会给出候选名称和声明行号（JSON 中的 `suggestion`），不会替你修改文件或放行。

| 提供旧版作对照时 | 预设里没有这个字段 | 预设明确设置了值 |
| --- | --- | --- |
| 有效的默认值变了 | 提醒复核 | 原值仍有效就通过 |
| 两版都没写默认值，下拉列表的第一项变了 | 提醒明确选择 | 选项还在就通过 |
| 从可选变成必填，默认值仍有效 | 提醒复核 | 按新版声明检查 |
| 字段被删除 | 确认原来的行为是否还需要 | 不兼容 |

对下拉列表的提示只说明首项变化，具体客户端会发送什么值仍需自行确认。

## 检查 Runr 的预设

```sh
releasecheck check examples/demo.yml --runr examples/runr.yml --replay old-preview
releasecheck check examples/demo.yml --runr examples/runr.yml --replay preview
```

只检查指定预设中的参数，仓库、分支和工作流需另行确认。编号建议加引号，例如 `stage: "001"`。Runr 会把不带引号的 `001` 转成 `1`。ReleaseCheck 按转换后的文本检查，即使仍符合声明也会提示复核。

## 退出码

| 退出码 | 含义 |
| --- | --- |
| `0` | 没有阻断性问题。未启用 `--strict` 时，仍可能有待复核项。 |
| `1` | 参数不兼容，或选项的默认值无效。 |
| `2` | 无法读取文件、语法或用法错误，或输入声明无效。 |
| `3` | 没有阻断性问题，但需要人工复核。仅在启用 `--strict` 时返回。 |

## 输入限制

- 输入采用 UTF-8 编码，每份不超过 2 MiB。JSON 使用单层对象，布尔值小写。请先展开 YAML 合并键。
- [GitHub 的输入规则](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatchinputs)允许 25 个字段和 65,535 个字符。长度按紧凑 JSON 估算，包含字段名和标点，接近上限时可能受客户端序列化方式影响。只有 `choice` 可以声明 `options`。必填项的默认值为空时仍需提供值。
- 工具只检查本地参数声明，无法确认 GitHub 环境是否存在、求值表达式，或预测发布脚本的行为。试运行开关是否生效要看实际工作流步骤。
