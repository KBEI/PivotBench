# LLM 智能体与预定义动作

[English](../en/llm-actions.md)

在预定义动作设置下，模型阅读公开观测和动作目录，选择一个编号。这里沿用[规则智能体](agentic.md)的 Agentic 接口，把决策交给模型适配器。先按[交互流程](agent-loop.md)准备 `easy_train_00`，在源码根目录操作。

## 用已知回复检查解析

保存为 `my_actions.py`。下面的 `SampleModel` 返回一条预先写好的回复，便于在没有模型服务时检查提示构造和 JSON 解析。

```python
from examples.quickstart._lib.llm import Completion, LlmClosedActionPolicy

interface = "closed_action"


class SampleModel:
    model_name = "offline-example"

    def complete(self, *, system_prompt, user_prompt):
        assert "## Available actions" in user_prompt
        return Completion(text='{"action_id": 30}')


def make_policy():
    return LlmClosedActionPolicy(SampleModel())
```

```bash
python agent_run.py my_actions
```

在本例冻结的动作目录中，编号 `30` 对应等待。预期输出为 `easy_train_00 42 2 False` 和 `0.0`。可以用[规则示例](agentic.md)打印的编号核对。固定回复只适用于这项检查。动作目录变更后，需根据新目录重新选择动作编号。

## 接入实际模型

`LlmClosedActionPolicy` 保存重置时的公开目录，每步调用 `render_text_observation` 将当前观测、回合信息和带编号的动作组成文本。模型的 `complete` 接收 `system_prompt` 和 `user_prompt` 两个关键字参数。响应为 `Completion`，其中 `text` 是一段 JSON 文本，例如 `{"action_id": 30}`。适配器检查编号范围后返回动作字典。

按[模型配置示例](collections/agents.md)安装依赖并配置兼容 Chat Completions 的服务。调用前确认可向服务提供方发送公开观测与动作目录，并核对费用。

保留 `my_actions.py` 开头的导入和 `interface`，用下面的代码替换 `SampleModel` 和 `make_policy`。再次执行两步试跑，这时结果取决于模型。

```python
import os
from examples.quickstart._lib.llm import OpenAIChatModel


def make_policy():
    model = OpenAIChatModel(os.environ["OPENAI_MODEL"], timeout=60, max_retries=1)
    return LlmClosedActionPolicy(model)
```

对于使用自有推理函数的本地模型，保留 `SampleModel` 的方法签名，把固定回复换成 `Completion(text=生成的文本)`。在 `model_name` 中填写实际标识。模型能看到的目录可能含提示性标签，比较不同评测模式时记录额外提示和遮蔽规则。

## 核对模型调用

使用原有示例适配器并需要调用日志时，可单独运行：

```bash
python examples/quickstart/llm_closed_action.py --seeds 42 --max-steps 2
```

这条命令使用快速开始自带的模型配置。查看报告目录下的 `llm_summary.json` 和 `llm_calls.jsonl`。`parse_error` 表示回复无法转换为合法编号，示例策略会等待一步。`provider_error` 表示服务调用失败，异常会继续抛出，运行可能没有最终汇总。部分服务不返回 Token 用量，缺失值不能按零处理。调用日志包含原始回复，分享前检查内容。

两种 LLM 设置都在摘要中用 `usage_calls / calls` 表示同时返回输入与输出用量的调用占比。输入和输出分别统计。某一项未覆盖所有调用时，对应的 `prompt_tokens` 或 `completion_tokens` 为 `null`。用 `known_prompt_tokens` 和 `known_completion_tokens` 查看已知小计。报告中的 `token_cost` 是框架的成本代理，不能当作服务账单。

要评测刚写的 `my_actions.py`，使用[批量脚本](agent-batch.md)。如果模型需要自行组织工具调用，转到 [LLM · 命令行](open-tool.md)。
