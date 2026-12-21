# LLM 智能体与命令行

[English](../en/open-tool.md)

本页用 `easy_train_00` 的模拟反馈，检查模型通过 OpenTool 提交工具调用后，下一次输入是否包含上一步的结果。计分规则见[工作原理](how-it-works.md)。

## 先确认执行后端

| 入口 | 默认后端 | 工具与目录 |
| --- | --- | --- |
| 本教程的 `agent_run.py`、快速开始示例 | `symbolic` | 模拟反馈，提供 `env_action` 和公开动作目录 |
| 直接创建 `OpenToolBenchmark`、PivotBench 命令行工具 选择 `open_tool` | `docker` | 容器执行，不提供上述目录和 `env_action` |

Python 中显式指定 `execution_backend="symbolic"`，PivotBench 命令行工具使用 `--dry-run`。模拟后端提供有限的模拟反馈，例如字面量输出。改变后端前先看[安全指南](safety.md)，比较报告时分开标记两种执行条件。

## 验证反馈往返

完成[交互流程](agent-loop.md)后，在源码根目录保存 `my_tools.py`。固定回复让模拟环境返回 `demo-ok`，不会调用模型服务。

```python
from examples.quickstart._lib.llm import Completion, LlmOpenToolPolicy

interface = "open_tool"


class SampleModel:
    model_name = "offline-example"

    def complete(self, *, system_prompt, user_prompt):
        assert "## Available tools" in user_prompt
        print("previous reply visible:", "demo-ok" in user_prompt)
        return Completion(text='{"type": "shell", "cmd": "echo demo-ok"}')


def make_policy():
    return LlmOpenToolPolicy(SampleModel())
```

```bash
python agent_run.py my_tools
```

```text
previous reply visible: False
previous reply visible: True
easy_train_00 42 2 False
0.0
```

第一次提示里没有这段文字，第二次已经包含它。环境成功返回了反馈，但这段文字没有满足场景的事件要求。

## 接入自己的模型

模型服务的参数与 [LLM · 预定义动作](llm-actions.md)相同。复用该页的模型客户端时，保留本页的 `interface = "open_tool"`，在工厂中返回 `LlmOpenToolPolicy(model)`。本地模型也可以实现 `complete`，返回包含一个 JSON 对象的 `Completion.text`。

重置时，策略从 `metadata` 读取 `open_tool_schema`、`visible_entrypoints` 和 `allow_env_action`。每个工具用 `type` 标明名称，用 `fields` 指明所需参数。依据本回合定义生成回复，不要沿用其他任务的参数。只有 `allow_env_action` 为真时才会附带 `benchmark_actions`。评测端可通过 `benchmark.tool_schema` 核对。

示例适配器会将无法解析的回复或未知工具类型记录为 `parse_error`，并返回一次空证据提交。参数是否有效还要看环境反馈。自定义策略可以采用不同的异常处理规则，比较实验时记录这些规则。

## 调用成功为什么没有得分

用[批量评测](agent-batch.md)运行未修改的 `my_tools`，查看第一个回合的 `events[0]`：

| 字段 | 本例的值 | 含义 |
| --- | --- | --- |
| `success` | `true` | 这次工具调用成功 |
| `verification_status` | `unverified_tool_output` | 输出没有通过任务证据验证 |
| `credited` | `false` | 没有匹配下一项必需事件 |

事件的 `success` 描述本次操作，回合的 `success` 描述整个任务。具体计分规则见[事件匹配](protocol.md)。
