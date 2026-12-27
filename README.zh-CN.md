# ReleaseCheck

以前发布前试跑一次，用的是 `{"tag":"dry-run"}`。新版工作流删掉了 `tag`。直接把旧参数删了，格式能通过检查，但[新的试运行开关默认关闭](examples/demo.yml#L9)。

```text
INCOMPATIBLE    1 supplied, 1 declared
saved.json:1: error[removed] "tag"
  Saved field was removed. Check its replacement before retrying.
  See previous.yml:5
demo.yml:9: review[added_required] "dry-run"
  New required field. Check the default or set it explicitly.
```

ReleaseCheck 会对照本地 GitHub Actions 工作流的 `workflow_dispatch` 声明，检查保存的 JSON 参数或 Runr 预设。它不会触发工作流。在[这个例子](examples/)里，要保留试运行的意图，需要明确写成 [`{"dry-run":true}`](examples/reviewed.json)。

[English](README.md) · [下载](https://github.com/feiguang50-hub/releasecheck/releases/tag/v0.2.0) · [测试记录](https://github.com/feiguang50-hub/releasecheck/actions/workflows/tests.yml) · [参与开发](CONTRIBUTING.md)

## 先试一次

使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更高版本安装。内置示例在任意目录下都能离线运行。

```sh
uv tool install https://github.com/feiguang50-hub/releasecheck/releases/download/v0.2.0/releasecheck-0.2.0-py3-none-any.whl
releasecheck demo
```

如果已经下载源码，也可以在虚拟环境里运行 `python -m pip install .`。下面第一条命令复现上面的提示，退出码为 1。第二条只对照新版工作流检查修改后的参数，退出码为 0。

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --baseline examples/previous.yml
releasecheck check examples/demo.yml --inputs examples/reviewed.json --strict
```

## 在发布前检查

使用准备运行的分支或标签对应的工作流文件。JSON 对象里只放输入字段和参数值。[ROCm 的一次发布故障](https://github.com/ROCm/TheRock/issues/10608)就出在多传了字段，即使值为空也会被拒绝。

```sh
releasecheck check .github/workflows/release.yml --inputs preview.json
```

正在改工作流时，可以把 Git 里上次提交的版本直接传进来，对照当前工作区里的文件，无需另存旧版本。

```sh
git show HEAD:.github/workflows/release.yml | releasecheck check .github/workflows/release.yml --baseline - --inputs preview.json --strict
```

每次可以用 `-` 从标准输入读取一个文件。如果参数由其他工具生成，用 `--inputs -` 即可。加 `--json` 后，字段诊断中的 `lines` 会标出能定位到的行号，分别对应 `preset`（预设）、`workflow`（当前工作流）和 `baseline`（旧版），从 1 开始计数。文本诊断会显示文件名和字段名。两种输出都省略参数值。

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

只检查指定预设中的参数，请确认仓库、分支和工作流是否选对。编号建议加引号，例如 `stage: "001"`。Runr 会把不带引号的 `001` 转成 `1`。ReleaseCheck 按转换后的文本检查，即使仍符合声明也会提示复核。

## 退出码

| 退出码 | 含义 |
| --- | --- |
| `0` | 没有阻断性问题。未启用 `--strict` 时，仍可能有待复核项。 |
| `1` | 参数不兼容，或选项的默认值无效。 |
| `2` | 无法读取文件、语法或用法错误，或输入声明无效。 |
| `3` | 没有阻断性问题，但需要人工复核。仅在启用 `--strict` 时返回。 |

## 边界

- 输入采用 UTF-8 编码，每份不超过 2 MiB。JSON 使用单层对象，布尔值小写。请先展开 YAML 合并键。
- [GitHub 的输入规则](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatchinputs)允许 25 个字段和 65,535 个字符。长度按紧凑 JSON 估算，包含字段名和标点，接近上限时可能受客户端序列化方式影响。只有 `choice` 可以声明 `options`。必填项的默认值为空时仍需提供值。
- 工具只检查本地参数声明，无法确认 GitHub 环境是否存在、求值表达式，或预测发布脚本的行为。试运行开关是否生效要看实际工作流步骤。
