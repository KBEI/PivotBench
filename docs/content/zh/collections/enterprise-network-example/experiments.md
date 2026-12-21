# 开展对照实验

本例检查 `easy/test` 和 `easy/perturb` 的配对关系。先复用[运行评测套件](../run.md)中的等待策略报告 `runs/suites/easy-test/benchmark_report.json`，再用相同条件生成另一份报告。

## 1. 生成变体报告

```bash
pivotbench-benchmark --scenario-set-root enterprise-network-example --suite easy/perturb --interface closed_action --dry-run --baseline-id wait --output-dir runs/suites/easy-perturb
```

`--dry-run` 使用模拟后端。两组各有 50 个回合。

## 2. 检查配对

在源码根目录运行下列 Python 代码。默认严格配对，缺失、重复或没有共同事件时，应回到原始报告检查。

```python
import json
from pathlib import Path
from pivotbench.diagnostics.comparison import compare_suites

def read(name):
    path = Path("runs/suites") / name / "benchmark_report.json"
    return json.loads(path.read_text(encoding="utf-8"))

a, b = read("easy-test"), read("easy-perturb")
assert a["suite_id"] == "easy_test" and b["suite_id"] == "easy_perturb_test"
for field in ("scenario_set", "interface", "execution_backend", "baseline_id"):
    assert a[field] == b[field], field
result = compare_suites(a, b)
print(result["n_pairs"], result["delta_common_completion"])
first = result["pairs"][0]
print(first["pair_id"], first["seed"], first["n_common_events"])
```

```text
50 0.0
easy_test_00 42 8
```

第一行应显示 50 对有效回合，平均差值为 0，因为等待策略在两组中均未计分。第二行显示首对回合的配对标识、种子和共同事件数。

## 3. 分析待测策略

替换两侧的策略和输出目录，再用同一段分析代码读取新报告。保持策略版本、模型参数和额外提示一致。差值按变体减常规测试计算，负值表示共同事件完成率降低。

用 `pair_id` 和 `seed` 找到变化较大的回合，对照阶段与事件记录。若研究结构变化，在同一难度各选一个常规套件和一个[结构变体](suites.md)，同步修改目录名与套件 ID 检查。最终按[结果记录与复现](../../reporting.md)保留实验条件和有效配对数。
