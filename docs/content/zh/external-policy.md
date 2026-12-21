# 外部进程接入

[English](../en/external-policy.md)

已有独立程序时，可以让 PivotBench 每回合启动一个受信任的子进程，用标准输入和标准输出交换 UTF-8 JSONL。外部程序可以使用其他语言或独立环境。PivotBench 命令行工具 只接受 `closed_action` 和 `open_tool`，数值策略请用 [RL 执行器](rl.md)。

## 一次消息往返

每行包含一个完整 JSON 对象。下面省略了部分元数据、观测字段和中间步骤，箭头只表示方向。

```text
→ {"type":"reset","metadata":{"scenario_id":"easy_train_00","seed":42,"interface":"closed_action"}}
→ {"type":"observation","observation":{"step":0,"done":false}}
← {"action_id":30}
→ {"type":"observation","observation":{"step":1,"done":false}}
← {"action_id":30}
→ {"type":"close"}
```

- `reset` 只保存元数据。不要回复确认消息，否则执行器会把它当成第一个动作。
- `observation` 中包含 `raw_text`、`step`、`done`、`info` 和渲染后的 `text`。每次只返回一个动作对象，换行并立即刷新。不要再套一层 `action`。
- `close` 表示释放资源并退出，无需回复。标准输出仅用于协议，诊断信息写到标准错误流。

## 接入已有程序

按[安装](install.md)准备框架，在源码根目录新建 `my_policy.py`。本页直接使用[快速开始套件](quickstart.md)，可独立运行。

```python
import json
import sys

for line in sys.stdin:
    message = json.loads(line)
    kind = message["type"]
    if kind == "reset":
        meta = message["metadata"]
        actions = meta["benchmark_actions"]
        index = next(i for i, a in enumerate(actions) if a["type"] == "wait")
    elif kind == "observation":
        obs = message["observation"]
        print("step", obs["step"], file=sys.stderr)
        print(json.dumps({"action_id": index}), flush=True)
    elif kind == "close":
        break
```

```bash
pivotbench-benchmark --scenario-set-root enterprise-network-example --suite examples/quickstart/suite.yaml --interface closed_action --dry-run --policy-command "python my_policy.py" --baseline-id wait-jsonl --output-dir runs/integration/external
```

命令中的 `--policy-command` 负责启动程序，`--baseline-id` 给报告标记方法名，`--dry-run` 选择模拟反馈。预期终端摘要包含 `episodes: 5`、`closed_action` 和 `symbolic`。查看 `runs/integration/external/benchmark_report.md`，等待策略的成功率应为 0。重跑时使用新目录。

接入自己的程序时，替换启动命令和决策逻辑，保留消息顺序。使用 OpenTool 时，还要把 `--interface` 改为 `open_tool`，按[工具定义](open-tool.md)返回调用对象。上面的程序只返回动作编号。

## 处理异常

默认情况下，每次写入重置消息的时限为 60 秒。每次观测交互也有 60 秒的时限，写入观测和接收本次回复共用这段时间。用 `--policy-timeout` 指定有限正秒数。超时会停止子进程并抛出 `TimeoutError`。Python 中对应 `CommandPolicy(timeout_seconds=...)`，本地 `stderr_tail` 只保留最后 8192 字节。

子进程可能继承工作目录与环境变量。只直接运行可信程序，处理第三方策略前阅读[安全指南](safety.md)。检查通信问题见[常见接入问题](agent-faq.md)。
