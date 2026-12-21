# 常见接入问题

[English](../en/agent-faq.md)

先在 `easy_train_00` 上用种子 42 做[两步试跑](agent-loop.md)。记录出错的步骤、接口和后端，再按出现问题的位置排查。

## 启动和重置

**找不到模块或冻结清单。** 在包含 `pyproject.toml` 和 `examples/` 的源码根目录执行命令。确认使用[安装](install.md)时的 Python 环境。`agent_run.py` 和策略文件应在同一目录。缺少清单时先执行 `python agent_run.py prepare`。已有目录时报错是为了保留上次的冻结记录。

**换种子或增加步数后报错。** 从 `manifest.yaml` 选择对应实例，沿用该条记录的种子。试跑可以缩短预算。更改任务或提高上限需要重新定义套件并在新目录冻结。

**没有收到动作目录。** 检查是否在策略的 `reset(metadata)` 中读取 `benchmark_actions`。RL 不接收该重置消息。OpenTool 仅在允许 `env_action` 时提供目录。详见[公开信息边界](protocol.md)。

## 决策与执行

| 现象 | 先检查 |
| --- | --- |
| 动作编号无效 | 使用当前动作目录的原始下标。筛选和排序后要映射回原下标 |
| RL 模型能加载却没有有效动作 | 区分 `Discrete` 索引和 `MultiDiscrete` 坐标，检查目录顺序、向量长度和 `mapping_status`，参见 [RL](rl.md) |
| 模型多次输出相同动作 | 对比前两步的公开观测、提示摘要和回复，确认历史在回合开始时清空 |
| 模型输出无法解析 | 检查是否只返回一个对象，再检查 `action_id` 或工具 `type`。区分 [解析失败和服务异常](llm-actions.md) |
| 外部程序卡住 | 检查标准输出是否有额外日志，是否给每条决策加换行并刷新，是否错误回复了 `reset`，参见 [JSONL 协议](external-policy.md) |
| 工具被受理却没有进展 | 依次检查工具反馈、`verification_status` 和 `credited`，对照 [OpenTool 示例](open-tool.md) |

## 报告和比较

**只看到终端里的两行结果。** 单回合执行器返回 `EpisodeTrace`。需要报告文件时，用[批量脚本](agent-batch.md)写出三种格式。

**四种接入示例的成功率都为零。** 示例策略用于检查数据往返。换成实际策略后先确认运行的是[完整批次](agent-batch.md)，检查 `steps` 和 `max_steps`。若有操作记录但进度仍为零，按[失败模式](failure-analysis.md)检查第一项未满足的要求。

**同一个模型在两种交互设置下结果不同。** 先记录接口、后端、公开动作目录、工具定义和提示差异。即使输入任务相同，能看到的信息和能做的操作也可能不同。按[跨范式与跨设置比较](compare-agents.md)解释结果。
