---
mdx:
  format: mdx
---

# 快速开始

[English](../en/quickstart.md)

首次评测可选择「规则 · 预定义动作」，运行 `easy_train_00` 并核对报告中的任务成功率。

## 1. 确认评测任务

在已安装框架的虚拟环境中，从源码根目录运行下文命令。首次使用请前往 Releases 下载最新版，解压后按[安装指南](install.md)准备环境。

示例套件 [`examples/quickstart/suite.yaml`](../../../examples/quickstart/suite.yaml) 选用 `enterprise-network-example` 的一个训练场景。主机分布和初始可见性见[场景拓扑](collections/enterprise-network-example/example.mdx)。

## 2. 选择评测模式

四种模式默认使用模拟后端（`execution_backend="symbolic"`）。完整评测用种子 42–46 各运行一个回合，每回合最多 50 步。

两种 LLM 模式都需要设置 `OPENAI_MODEL` 和 `OPENAI_API_KEY`。自定义兼容服务还需设置 `OPENAI_BASE_URL`。模型调用可能产生费用，可先用种子 42 试跑最多 5 步。

<!-- settings -->
<!-- setting rule -->
### 规则 · 预定义动作

规则智能体通过 Agentic 接口读取观测，从公开动作目录中选择动作。策略代码见 [`examples/quickstart/_lib/rule_policy.py`](../../../examples/quickstart/_lib/rule_policy.py)。安装页已包含所需的 `gym` 依赖。

```bash
python examples/quickstart/rule.py
```

终端会打印 `rule baseline: 5 episodes, … task successes`，下一行给出报告路径。

<!-- end-setting -->
<!-- setting rl -->
### RL · 预定义动作

用 PPO 训练模型，再通过 RL 接口评测保存的模型。`--seed 0` 是训练种子，评测仍用种子 42–46。

```bash
python -m pip install ".[rl]"
python examples/quickstart/train_ppo.py --timesteps 200000 --seed 0
python examples/quickstart/eval_ppo.py --model runs/quickstart/ppo/model.zip
```

再次评测时，直接运行最后一条命令。训练目录中只要已有 `model.zip` 或 `training_manifest.json`，训练脚本就会停止。若要重新训练，在训练命令末尾加上 `--output-dir runs/quickstart/ppo-run2`，并将评测命令中的模型路径改为 `--model runs/quickstart/ppo-run2/model.zip`。

保留 `model.zip` 和同目录下的 `training_manifest.json`。只加载来源可信的模型。评测脚本会核对模型文件、场景集、训练任务、动作目录和观测维度。PPO 按整批采样，清单中的 `timesteps` 是实际步数，可能大于请求的 `requested_timesteps`。

训练和评测都在 `easy_train_00` 上进行，测量泛化能力需要另选[测试套件](collections/selection.md)。

<!-- end-setting -->
<!-- setting actions -->
### LLM · 预定义动作

模型通过 Agentic 接收公开观测和动作目录，返回 `action_id`。

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_closed_action.py --seeds 42 --max-steps 5
```

检查 `llm_summary.json` 中的调用次数、解析错误和用量。确认配置后，再运行完整评测。

```bash
python examples/quickstart/llm_closed_action.py
```

<!-- end-setting -->
<!-- setting tools -->
### LLM · 命令行

模型通过 OpenTool 提交工具调用，读取模拟反馈。

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_open_tool.py --seeds 42 --max-steps 5
```

检查 `llm_summary.json` 后，再运行完整评测。

```bash
python examples/quickstart/llm_open_tool.py
```

该脚本默认模拟工具反馈，支持 `env_action` 及有限的字面量输出。直接创建 `OpenToolBenchmark` 默认使用 Docker。考虑 `--backend docker` 前，先核对[场景资源](collections/enterprise-network-example/resources.md)与[安全指南](safety.md)。

<!-- end-setting -->
<!-- end-settings -->

## 3. 核对运行结果

打开终端打印的 `benchmark_report.md`。以下是规则智能体完成 5 个回合后的报告节选。LLM 试跑的报告只有 1 个回合。

```text
## Aggregate
- episodes: 5.000
- success_rate: 1.000
- event_completion_rate: 1.000

## Episodes
- easy_train_00 seed=42 success=True backend=symbolic path=default EC=1.000 steps=10
```

本次评测中，`success_rate=1.000` 表示 5 个回合全部成功。种子 42 的回合用了 10 步，`EC=1.000` 表示所有必需事件均已计分。

要查看这 10 步中哪些获得了计分，请[阅读第一份评测报告](reports.md)。
