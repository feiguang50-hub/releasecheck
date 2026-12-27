# ReleaseCheck

[English](README.md) · [下载 v0.1.1](https://github.com/feiguang50-hub/releasecheck/releases/tag/v0.1.1) · [自动测试](https://github.com/feiguang50-hub/releasecheck/actions/workflows/tests.yml) · [参与开发](CONTRIBUTING.md)

准备运行 GitHub Actions 时，先检查以前保存的参数还能不能用。ReleaseCheck 只读本地文件，检查时不联网、不上传数据，也不会触发工作流。

例如，旧版发布流程用 `{"tag": "dry-run"}` 表示试运行。新版删掉了 `tag`，改用必填的布尔开关 `dry-run`，默认值是 `false`。这时旧配置已经失效。如果直接删掉 `tag`，原来要求试运行的设置也就丢了。

ReleaseCheck 会把**你实际保存的参数**与当前工作流声明的 `workflow_dispatch` 输入逐项核对。提供旧版工作流后，还能查看参数定义发生了哪些变化。

**为什么要看保存的参数？** 假如新版把“试运行”从默认开启改为默认关闭，你原来明确勾选过，这一项就不受影响。如果你一直沿用默认值，工具会提醒你重新确认。

| 变化 | 判断 |
| --- | --- |
| 已保存的字段或所选选项被删除 | 不兼容 |
| 旧版字段被删除，但保存的配置未填写该字段 | 提供旧版时提示复核 |
| 只新增了可选字段 | 仅提示 |

[ROCm 的真实故障](https://github.com/ROCm/TheRock/issues/10608)展示了多传一个字段的影响。即使该字段的值为空，GitHub 也拒绝了那次请求。

## 安装后直接试用

用 [uv](https://docs.astral.sh/uv/) 安装 v0.1.1，在任意目录都能运行内置示例。安装需要联网，演示全程离线，不会写入文件。

```sh
uv tool install git+https://github.com/feiguang50-hub/releasecheck.git@v0.1.1
releasecheck demo
```

先看到旧配置的 `INCOMPATIBLE`，再看到明确启用试运行后的 `COMPATIBLE`，整段演示退出码为 0。也可以直接[检查自己的配置](#检查自己的配置)。

## 试用源码中的示例

需要 Python 3.10 或更高版本。在仓库根目录使用 [pipx](https://pipx.pypa.io/) 安装。

```sh
pipx install .
```

也可以在虚拟环境里运行 `python -m pip install .`。安装后，试试仓库自带的示例。

```sh
releasecheck check examples/demo.yml --inputs examples/saved.json --baseline examples/previous.yml
```

示例特意使用了一份过期配置，**预期退出码为 1**。先查看新旧工作流，确认新版确实用 `true` 表示试运行后，可以使用自带的 `examples/reviewed.json`。

```json
{"dry-run": true}
```

用新版工作流重新检查修改后的参数。

```sh
releasecheck check examples/demo.yml --inputs examples/reviewed.json
```

## 检查自己的配置

请使用准备运行的分支或标签所对应的工作流文件。`--inputs` 接收一个 JSON 对象，键为输入参数名。仓库名和工作流运行分支等外层信息无需放入这个对象。

```sh
releasecheck check workflow.yml --inputs inputs.json
releasecheck check workflow.yml --inputs inputs.json --baseline old.yml --json
```

如果你用 Runr 保存了运行配置，可以用 `--runr` 和 `--replay` 替代 `--inputs`，把 `NAME` 换成配置名称。

```sh
releasecheck check workflow.yml --runr config.yml --replay NAME
```

Runr YAML 中的编号建议加引号。例如，写成 `stage: 001` 时，Runr 实际传给命令的值是 `1`。写成 `stage: "001"` 才能保留前导零。ReleaseCheck 按转换后的文本检查。如果转换后的值仍符合参数要求，工具也会提醒你复核。

加上 `--json` 可输出方便脚本读取的结果。如果希望脚本在出现待复核项时也停下来，请加上 `--strict` 并检查退出码。

## 退出码

| 退出码 | 含义 |
| --- | --- |
| `0` | 没有阻断性问题。未启用 `--strict` 时，仍可能有待复核项。 |
| `1` | 保存的参数与工作流不兼容。 |
| `2` | 输入无效或命令用法有误。 |
| `3` | 没有阻断性问题，但需要人工复核。仅在启用 `--strict` 时返回。 |

## 检查通过意味着什么

工具会检查 [GitHub 的 workflow_dispatch 限制](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatchinputs)，最多 25 个输入参数，参数内容合计最多 65,535 个字符。长度按已保存参数的紧凑 JSON 估算，包含字段名和标点。不同客户端的序列化方式可能影响临界值。必填字段的默认值为空时，仍需提供非空值。

ReleaseCheck 只能检查本地文件声明的参数。它无法核实 GitHub 上的环境是否存在、求值 Actions 表达式，也无法判断任务或发布脚本最终会执行哪些操作。检查通过并不保证一定是试运行，也不保证部署成功。

请妥善保管真实配置。反馈问题时，建议只提供能复现问题的最小工作流和示例参数，并替换敏感值。

## 试一下两套保存的设置

以下命令读取同一个 Runr 文件。第一套设置包含已删除的参数，第二套已更新。

```sh
releasecheck check examples/demo.yml --runr examples/runr.yml --replay old-preview
releasecheck check examples/demo.yml --runr examples/runr.yml --replay preview
```

工具只检查指定预设里的输入参数，不校对仓库、分支或文件身份。诊断会显示字段名，省略输入值。文件需为 UTF-8，每份不超过 2 MiB。JSON 使用一层键值对，布尔值使用小写，YAML 输入定义中的合并键应先展开。
