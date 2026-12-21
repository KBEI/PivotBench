# 运行评测套件

[选好套件](selection.md)后，先用一个结果可预期的对照策略检查回合安排和报告，再换成待评测的策略。下面使用 `enterprise-network-example` 的 `easy/test`，全程在模拟后端运行。

## 1. 运行完整的测试划分

在[已安装框架](../install.md)的虚拟环境中，回到源码根目录的终端。为每次评测指定新的输出目录，避免同名报告被覆盖。

```bash
pivotbench-benchmark --scenario-set-root enterprise-network-example --suite easy/test --interface closed_action --dry-run --baseline-id wait --output-dir runs/suites/easy-test
```

`--dry-run` 在这里表示使用 `symbolic` 执行全部回合。未传入策略时，框架每步选择 `wait`。`--baseline-id wait` 给报告标记方法名称。终端摘要应包含 `easy_test`、`closed_action`、`symbolic` 和 50 个回合。

## 2. 对照套件检查报告

打开 `runs/suites/easy-test/benchmark_report.md` 查看汇总。下面的代码逐项核对 JSON 报告中的场景、种子和预算，能发现回合重复或缺失。可保存为 `check_run.py` 后运行 `python check_run.py`。

```python
import json
from pathlib import Path
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

root = Path("runs/suites/easy-test")
report = json.loads((root / "benchmark_report.json").read_text(encoding="utf-8"))
collection = load_scenario_set("enterprise-network-example")
suite = load_suite("easy/test", scenario_set_root=collection)
expected = sorted((s.scenario_id, seed, limit) for s, seed, limit in suite.iter_runs())
actual = sorted((e["scenario_id"], e["seed"], e["max_steps"]) for e in report["episodes"])
assert report["scenario_set"] == collection.identity
assert report["suite_id"] == suite.suite_id and actual == expected
print(len(actual), report["execution_backend"], report["aggregate"]["success_rate"])
episode = report["episodes"][0]
print(episode["scenario_id"], episode["seed"], episode["first_incomplete_stage"])
```

```text
50 symbolic 0.0
easy_test_00 42 discovery
```

等待策略没有产生任务证据，因此成功率为 0，第一个回合停在环境发现。这个结果验证了回合覆盖与报告生成。`episodes.jsonl` 每行保存一个回合，可按种子查看详细事件。

## 3. 换成待评测的策略

保持场景集、套件和预算不变，另选输出目录。先根据策略的输入输出[选择接入方式](../interfaces.md)。

- 已有独立程序时，按[外部进程接入](../external-policy.md)配置 `--policy-command` 和对应接口。保留 `--dry-run` 可继续使用模拟后端。
- 使用 Python 策略时，按[批量评测](../agent-batch.md)中的“更换套件”加载所选任务并生成报告。

例如，若已有受信任的 JSONL 策略 `my_policy.py`，将第一条命令的 `--baseline-id wait` 换为 `--policy-command "python my_policy.py" --baseline-id my-policy`，并将输出目录改为 `runs/suites/my-policy`。换用新的目录后同步修改核对代码中的 `root`。上面的预期输出仅适用于等待策略。

快速开始脚本固定选择 `easy_train_00`。网关教程的 `examples.gateway` 也有专用策略。使用其他套件时需确认策略支持所选任务。模型服务可能产生费用，先核对[输入边界](../safety.md)与回合总量。

## 4. 分析结果

从[报告](../reports.md)核对任务完成情况，再根据实验目的选择[比较不同智能体](../compare-agents.md)或[比较同一策略在任务变体上的表现](enterprise-network-example/experiments.md)。前者的示例脚本针对快速开始的五个回合，用于本套件前需调整实例和预算检查。
