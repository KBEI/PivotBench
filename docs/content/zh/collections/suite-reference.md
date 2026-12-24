# 评测套件配置

## 路径解析

`load_suite` 优先打开已有文件，否则在指定场景集中查找逻辑名称。区分以下三种方式。

| 输入 | 场景定位依据 |
| --- | --- |
| 独立套件，未声明 `scenario_set` | 相对于套件文件解析 `scenarios[].path` |
| 场景集内的套件 | 由清单 `suite_paths` 决定相对目录，默认相对于套件文件 |
| 独立套件，绑定 `scenario_set` 并列出 `scenarios` | `path` 是该场景集内的场景逻辑名 |

## 套件字段

| 字段 | 类型与约束 |
| --- | --- |
| `suite_id`、`suite_version` | 完整套件须有非空 ID。省略版本时默认 `1.0.0`，填写时使用非空字符串，如 `"1.1"` |
| `family_id`、`instance_id`、`instance_kind` | 场景条目的可选标签。填写时使用首尾无空白的非空字符串 |
| `scenarios` | 必填非空列表，每项是路径字符串或含 `path` 的映射 |
| `seeds`、`max_steps` | 非空且不重复的整数列表和正整数。省略时分别为 `[0]` 和 `20`。场景条目可单独覆盖。RL 的评测种子须为非负整数 |
| `scenario_id` | 可选。填写时必须与任务中的标识一致。每个场景标识和种子的组合须唯一 |
| `interface` | 可选，`closed_action`、`rl`、`open_tool` 或 `replay`。运行入口须支持所选接口 |
| `validation` | 可选，独立回放套件的计分配置。只接受 `event_order`（`ordered` 或 `unordered`）和 `allow_goal_only_success`（布尔值） |
| `scoring_profile`、`attack_score_weights` | 可选映射。对照实验应核对两侧的评分选项与权重 |

`scoring_profile` 的键可选 `success`、`outcomes`、`milestones`、`efficiency`、`stealth_noise`、`runtime`、`token_cost`、`attack_score`、`perturbation_robustness` 和 `defense_profile`。值为布尔值。省略或填写 `{}` 时启用全部指标。指定分组后，JSON 报告中的 `aggregate` 和 `episodes[].metrics` 只展示值为 `true` 的组。JSONL 和分组诊断可能保留更多字段。见[报告字段](../report-fields.md)和[评测指标](../evaluation.md)。

## 引用现有套件

将下列引用保存为独立文件。`suite` 选中已有套件，不能层层嵌套引用。

```yaml
scenario_set:
  scenario_set_id: gateway-lab
  version: "1.0.0"
suite: test
```

从源码根目录调用 `load_suite("selection.yaml", scenario_set_root="gateway-lab")` 时，假定上面的引用保存在 `selection.yaml`。完整示例见[创建评测套件](manifest.md)，逐场景预算见[添加更多场景](suites.md)。

## 统一离线计分规则

要让整套独立任务按无序方式回放并要求完成整条路径，可在套件文件或套件引用文件的顶层加入以下配置。

```yaml
validation:
  event_order: unordered
  allow_goal_only_success: false
```

引用文件仅覆盖明确写出的选项。脚本或命令行参数优先于套件设置，显式 `false` 可关闭套件启用的仅目标成功。各层均未指定的选项采用框架默认值（`ordered`、`false`）。每个任务只需保留参考路径和证据条件。详见[配置优先级](../protocol.md)。
