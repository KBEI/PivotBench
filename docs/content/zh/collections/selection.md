# 选择评测套件

套件决定评测哪些场景、每个场景用哪些种子，以及每个回合最多运行多少步。沿用[上一页](../scenarios.md)加载的 `enterprise-network-example`，可以按实验目的选择。

| 目的 | 套件 | 回合数 |
| --- | --- | ---: |
| 跑通单个训练场景 | `quickstart`（独立套件） | 1 × 5 = 5 |
| 在开发集检查策略 | `easy/dev` | 5 × 5 = 25 |
| 评测未参与训练的任务 | `easy/test` | 10 × 5 = 50 |

划分方式由场景集定义。使用其他场景集时，先查看 `collection.names("suites")`，确认测试任务没有参与训练或调参。若要评估表面信息或网络结构变化的影响，参见[企业网络配对场景](enterprise-network-example/pairs.md)。

## 展开评测安排

在刚才的 Python 会话中运行以下代码。

```python
from pivotbench.suite import load_suite

suite = load_suite("easy/test", scenario_set_root=collection)
runs = suite.iter_runs()
print(suite.suite_id, len(runs))
for scenario, seed, budget in runs[:2]:
    print(scenario.scenario_id, seed, budget)
```

```text
easy_test 50
easy_test_00 42 50
easy_test_00 43 50
```

`easy/test` 是加载时的逻辑名称，`easy_test` 是报告中的套件 ID，`easy_test_00` 是第一个测试场景。第三列 50 是每回合的步数上限。完整套件的步数上限合计为 2,500 步。`iter_runs()` 只列出安排。

接下来[运行评测套件](run.md)。需要固定实验输入时，先[核对版本与完整性](integrity.md)。独立文件和逻辑名称的解析方式见[套件配置](suite-reference.md)。
