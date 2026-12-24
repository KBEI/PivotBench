# 场景配置

以下字段适用于[网关示例](sources.md)使用的交互式场景。共享配置可以提供默认值，表中的具体数量与名称取自示例。其他任务编译器和离线回放可使用不同的输入格式。

## 环境与智能体

| 字段 | 类型 | 使用条件 |
| --- | --- | --- |
| `scenario_id` | 字符串 | 在场景中显式给出稳定标识，如 `gateway_access` |
| `profile` | 可选字符串 | 引用清单中的[共享配置](profiles.md) |
| `seed`、`max_steps` | 整数 | 示例为 42 和 3。批量评测核对套件展开后的实际值 |
| `token_budget` | 正整数或 `null` | 限制单个回合的估算 token 用量。未设置或为 `null` 时不限制 |
| `networks`、`nodes` | 映射 | 定义网络和节点。节点的 `networks` 列表引用已声明的网络 |
| `links`、`exposure` | 列表、映射 | 示例分别写为 `[]` 和 `{}`，服务已有共享网络 |
| `attacker` | 映射 | 动作客户端的位置与运行配置。网关客户端只连接 `office` |
| `objectives` | 映射组成的列表 | 每项描述一个目标。示例脚本读取第一个目标的 `description`，提交时核对 `id` 和 `target` |
| `benchmark.observation.mode` | 字符串 | 示例显式选择 `event_driven`，按执行事件更新观测 |
| `benchmark_actions` | 列表 | 预定义动作的有序目录。修改顺序后重新核对编号与模型 |

## 证据与计分

| 字段 | 类型 | 使用条件 |
| --- | --- | --- |
| `validation.required_events` | 列表 | 单路径任务中每项必须有实际匹配条件 |
| `event_id` | 事件中的可选字符串 | 同一路径全填或全省略，填写时必须唯一。跨任务比较保留同义事件的 ID |
| `semantic_stage` | 事件中的可选字符串 | 同一路径全填或全省略，多个事件可共用。保留值 `done` 不可作为阶段名 |
| `validation.rules` | 映射 | 示例用 `status_and_contains` 同时验证状态码和正文 |
| `rewards` | 映射 | 本例指定每步成本、里程碑和成功奖励。任务完成由事件匹配判定 |

若报告没有阶段完成率，先检查选中路径的所有阶段标签。若只有某一步未计分，核对响应证据和下一项要求。完整示例见[定义事件、阶段与奖励](scoring.md)。

## 独立回放任务

用 `validation.required_events` 或 `validation.reference_paths` 声明参考路径及匹配条件。每条路径的末项描述目标证据。[实验计分规则](../protocol.md)由脚本、命令行或[回放套件](suite-reference.md)指定。
