# 阅读第一份评测报告

[English](../en/reports.md)

[快速开始](quickstart.md)的规则智能体在 `easy_train_00` 上完成了全部五个回合。种子 42 的任务要求八个事件，为什么用了十步？下面从汇总结果追溯到每一步的计分记录。

## 找到这次运行

打开[快速开始](quickstart.md)中规则智能体运行后打印的 `benchmark_report.md`。每次运行在 `runs/quickstart/rule/` 下创建独立目录。`frozen/manifest.yaml` 保存任务安排，`rule/` 保存结果。

| 要回答的问题 | 首先打开 | 看哪里 |
| --- | --- | --- |
| 共跑了多少回合，完成了多少？ | `benchmark_report.md` | `Aggregate` 与 `Episodes` |
| 哪个回合停在哪一阶段？ | `benchmark_report.json` | `process_diagnostics` 和 `episodes` |
| 哪一步产生了有效证据？ | `episodes.jsonl` | 每行一个回合，展开其中的 `events` |

## 先核对任务，再看平均值

对照 `frozen/manifest.yaml` 检查 `quickstart` 套件的五个种子（42–46）是否各有一个回合，每回合上限是否为 50 步。本次规则评测的平均事件完成率为 100%，平均每回合使用 10 步。要解释步数和事件数的差距，需要查看单个回合。

## 查看种子 42

将代码保存为 `read_run.py`，运行 `python read_run.py`。粘贴终端打印的 Markdown 路径或同目录的 JSON 路径，保留外层引号也可以。脚本读取 JSON 文件，按场景和种子查找记录。

```python
from pivotbench.report import load_report

report = load_report(input("benchmark_report.md > "))
episodes = report["episodes"]
print(report["suite_id"], report["execution_backend"], len(episodes))
print(sorted(e["seed"] for e in episodes))
episode = next(e for e in episodes
               if e["scenario_id"] == "easy_train_00" and e["seed"] == 42)
progress = episode["path_progress"][episode["selected_path_id"]]
print(episode["success"], episode["steps"], progress["completed"], progress["required"])
print(episode.get("first_incomplete_stage"))
print([event.get("step") for event in episode["events"] if event.get("credited")])
```

```text
quickstart symbolic 5
[42, 43, 44, 45, 46]
True 10 8 8
done
[1, 2, 4, 5, 6, 7, 8, 10]
```

第三行表示任务成功，共用了 10 步，8 项要求全部完成。`done` 表示没有未完成的阶段。最后一行列出计分步号，缺了第 3 步和第 9 步。

| 步号 | 操作成功 | 新增计分 | 读法 |
| --- | --- | --- | --- |
| 3 | 否 | 否 | 进度仍为 2/8 |
| 4 | 是 | 是 | 恢复进展，达到 3/8 |
| 9 | 是 | 否 | 进度仍为 7/8，原因见[评测协议与事件匹配](protocol.md) |
| 10 | 是 | 是 | 达到 8/8 |

同一回合的 `events` 有 11 条记录，其中有一条额外的告警。统计决策步数请读 `steps`，统计进度请读所选路径的 `completed`。告警与触发它的决策使用相同步号。检查时保留两条记录及其原有顺序。
