# 比较评测结果

[四种评测模式](agents.md)默认将模拟后端的报告分别写入 `runs/gateway/` 下的 `rule/`、`ppo/`、`llm/` 和 `open-tool/`。`model/` 保存训练产物，不参与比较。若使用容器后端，将脚本中的目录名替换为同一后端的实际输出目录，包括规则基线的 `docker-rule/`。

## 核对评测条件

先按[跨范式与跨设置比较](../compare-agents.md)核对运行条件。网关示例还需检查各目录中 `frozen/manifest.yaml` 的资源摘要，使用 Docker 时核对镜像 ID。比较配置摘要时只对照相同种子的回合。

将下面的代码保存为源码根目录的 `compare_gateway.py`。它适用于这个网关套件，允许只比较已运行的评测模式。若更改了输出位置，请相应修改 `path`。脚本遇到套件标识、实例、种子、计分选项、预算、后端或配置摘要不一致时会停止。

即使更改了输出目录，方法标识也保留原命令名。脚本会拒绝重复的文件、错误的 `baseline_id` 和不匹配的接口。

```python
from pathlib import Path
from statistics import mean
from pivotbench.report import align_agent_reports, load_agent_reports

interfaces = {"rule": "closed_action", "ppo": "rl", "llm": "closed_action", "open-tool": "open_tool"}
paths = {}
for agent in interfaces:
    path = Path("runs/gateway") / agent / "benchmark_report.json"
    if not path.exists():
        print(agent, "missing", path)
        continue
    paths[agent] = path

reports = load_agent_reports(paths)
for agent, report in reports.items():
    if report.get("baseline_id") != agent or report.get("interface") != interfaces[agent]:
        raise ValueError(f"{agent}: check baseline_id and interface")

for agent, rows in align_agent_reports(reports).items():
    runs = sorted((r["scenario_id"], r["seed"], r["max_steps"]) for r in rows)
    if runs != [("gateway_access", 42, 3), ("gateway_access", 43, 3)]:
        raise ValueError(f"{agent}: expected two full gateway episodes")
    print(agent, mean(float(r["success"]) for r in rows),
          mean(r["metrics"]["event_completion_rate"] for r in rows),
          mean(float(r["steps"]) for r in rows))
```

```bash
python compare_gateway.py
```

每行依次是评测模式对应的目录名、成功率、平均事件完成率和平均步数。原始网关的规则智能体应输出以下结果。

```text
rule 1.0 1.0 3.0
```

两个种子各运行一次，一次失败就会让成功率降到 0.5。要评估泛化能力，需加入训练时未见的任务。

## 定位第一个差异

先比较 `first_incomplete_stage`，再看 `stage_completion`。在原始三步任务中，若 `policy_check` 为 0.5，第二项验证还没有完成。若它为 1 且 `confirmation` 为 0，则两条响应均已通过，应检查提交步骤。

打开 `benchmark_report.json`，按 `scenario_id` 和 `seed` 找到同一实例，在 `episodes` 中逐步比较 `events`。也可以在 `episodes.jsonl` 中逐行读取回合。

| 现象 | 先检查什么 |
| --- | --- |
| 规则智能体也失败 | 对照[正反例](gateway.md)检查两条响应和计分事件 |
| 完成率为 1/3 | 查看第二步是否选择 `/restricted`，并核对 403 和正文 |
| 完成率为 2/3 | 查看最后一步的提交目标、证据和剩余预算 |
| PPO 表现异常 | 先核对 `training_manifest.json` 中的模型摘要，再比较训练种子、实际步数、动作目录和依赖版本 |
| LLM 回复未执行 | 按回合与步号检查 `llm_calls.jsonl` 的 `raw_output`、解析错误和拦截计数 |

更完整的字段说明见[如何读报告](../reports.md)。
