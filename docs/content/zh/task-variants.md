# 任务变体与鲁棒性分析

[English](../en/task-variants.md)

[跨范式与跨设置比较](compare-agents.md)在 `easy_train_00` 上改变智能体范式或交互设置。这里固定同一策略，改变任务要求。以[网关复查](collections/suites.md)为例，新增一次确认后，原来的三项要求还完成了多少？

## 准备配对报告

沿用[网关对照评测](collections/comparisons.md)生成的 `runs/gateway/compare/benchmark_report.json`，分析同一规则策略在模拟后端的结果。

同一条规则按公开目标中的 `restricted_checks` 执行检查，原任务查一次，复查任务查两次。两侧的步数预算分别为 3 和 4。因此，差值反映这两套配置下的表现，不能单独归因于多了一次复查。

## 计算共同事件完成率差值（Δ<sub>common</sub>）

提前指定比较路径。取两侧比较路径上必需事件 ID 的交集。每侧的共同事件完成比例等于该侧指定路径上已计分的共同事件数除以交集中的事件总数。每对的差值等于变体完成比例减基准完成比例，然后对所有配对等权平均。结果乘以 100 后用百分点表示。

在源码根目录将下列代码保存为 `compare_tasks.py`，运行 `python compare_tasks.py`。脚本在回合记录的分析副本中为对应任务添加相同的 `pair_id`，原始报告保持不变。

```python
import json
from pathlib import Path
from pivotbench.diagnostics.comparison import compare_suites

path = Path("runs/gateway/compare/benchmark_report.json")
episodes = json.loads(path.read_text(encoding="utf-8"))["episodes"]

def group(name):
    return [dict(e, pair_id="gateway_policy") for e in episodes
            if e["scenario_id"] == name]

result = compare_suites(group("gateway_access"), group("gateway_recheck"))
print(result["n_pairs"], result["delta_common_completion"])
for pair in result["pairs"]:
    print(pair["seed"], pair["n_common_events"],
          pair["canonical_common_completion"], pair["variant_common_completion"])
```

```text
2 0.0
42 3 1.0 1.0
43 3 1.0 1.0
```

两个种子各有三个共同事件，规则策略在两边都完成了全部要求。差值为零只说明共同事件完成比例相同。新增复查不直接进入分母，但它可能阻止后续共同事件获得计分。

例如，基准路径为 A → B，变体为 A → C → B。两边都只完成前两项。基准完成 2/2 个共同事件，变体完成 1/2。运行下面的独立示例可得 `-0.5`，表示降低 50 个百分点。

```python
from pivotbench.diagnostics.comparison import compare_suites

def episode(ids):
    return {
        "pair_id": "example", "seed": 42, "comparison_path_id": "main",
        "path_progress": {"main": {"required_event_ids": ids, "completed": 2}},
    }

result = compare_suites([episode(["A", "B"])], [episode(["A", "C", "B"])])
print(result["delta_common_completion"])
```

## 配对失败时检查什么

- `compare_suites` 接受解码后的完整报告或回合列表。每批限一个方法和难度，两侧的 `method`、`baseline_id` 和 `difficulty` 必须一致。缺失信息由研究者核对。评测种子和可选的 `model_seed` 也必须匹配。
- 任务改名或跨场景集、跨版本比较时，两侧显式指定同一 `pair_id`。支持回合顶层、`metadata.pair_id` 和别名 `canonical_pair_id`。只有一侧记录了场景集身份也需要显式配对。若两侧都缺少场景集身份，请对照[实验记录](reporting.md)核对各自的场景集标识和版本。
- 未指定配对标识时，`scenario_id`、`instance_id` 至少有一个，两侧字段和完整取值须一致。仅有名称末尾的数字相同不能配对。
- 多路径任务预先声明 `validation.comparison_path_id`，每条比较路径内的 `event_id` 要稳定且唯一。不同 ID 不会因描述相似自动匹配。对单对回合可用 `pivotbench.report.progress.common_event_delta`。
- 默认要求两侧键集相等。`strict=False` 仅比较交集，查看 `unmatched_canonical` 和 `unmatched_variant` 列表。重复键、零对匹配、匹配对缺少比较路径或共同事件仍会报错。报告 `n_pairs` 和各对的 `n_common_events`。

## 一份报告内的退化统计

`degradation.degradation_gap` 在同一任务族内按身份、种子和计分规则配对 `instance_kind` 为 `canonical` 与 `perturbed` 的回合，使用整条选中路径的 EC。

任务族分组、扰动曲线和退化配对统一读取回合顶层或 `metadata` 中的 `family_id`。缺少该字段时使用 `scenario_id`，两者都缺失时使用 `unknown`。若要配对不同场景，请给两侧指定相同的 `family_id` 和 `pair_id`。仅有相同的 `pair_id` 无法跨任务族配对。

候选回合沿用上面的来源检查规则。若场景集或版本不同，或仅一侧记录了场景集身份，请给两侧指定相同的 `pair_id`。网关原始报告中的两个场景有不同的 `scenario_id`。上例的 `pair_id` 只用于分析副本中的共同事件比较，不会改变原始报告的退化统计。

| 字段 | 计算方向 |
| --- | --- |
| `success_rate_gap` | 基准成功率减扰动成功率 |
| `event_completion_gap` | 基准平均 EC 减扰动平均 EC |
| `step_increase` | 扰动平均步数减基准平均步数 |

先用完整配对计算平均变化，再把负值截为零。改善方向会被隐藏。`unmatched_canonical` 和 `unmatched_perturbed` 在这里是数量。缺少种子的回合不配对，重复键报错。没有完整配对时三项均为 `null`。`degradation.perturbation_curve` 仍保留所有回合。
