# External processes

[简体中文](../zh/external-policy.md)

PivotBench can start a trusted process per episode and exchange UTF-8 JSON lines over standard input and output. The agent can use another language or environment. The general CLI supports `closed_action` and `open_tool`. For numeric policies use the [RL runner](rl.md).

## Message sequence

Each line contains a complete JSON object. This excerpt omits some metadata, observation fields and intermediate steps. Arrows indicate direction only.

```text
→ {"type":"reset","metadata":{"scenario_id":"easy_train_00","seed":42,"interface":"closed_action"}}
→ {"type":"observation","observation":{"step":0,"done":false}}
← {"action_id":30}
→ {"type":"observation","observation":{"step":1,"done":false}}
← {"action_id":30}
→ {"type":"close"}
```

- Store the `reset` metadata. An acknowledgement would be read as the first action.
- `observation` carries `raw_text`, `step`, `done`, `info` and rendered `text`. Reply with a single action object, a newline and an immediate flush. Omit any outer `action` wrapper.
- On `close`, release resources and exit without a reply. Reserve stdout for the protocol and send diagnostics to stderr.

## Connect an existing program

Follow [Installation](install.md) and save `my_policy.py` at the source root. This standalone example uses the [quick start suite](quickstart.md).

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

`--policy-command` starts the program, `--baseline-id` labels the method and `--dry-run` selects simulation. Look for five episodes, `closed_action` and `symbolic` in the terminal summary. The wait policy should have zero success in `runs/integration/external/benchmark_report.md`. Use a fresh directory for another run.

Replace the command and decision logic while preserving message order. For OpenTool, also set `--interface` to `open_tool` and return an object from the [tool schema](open-tool.md). The script above only returns action IDs.

## Handle failures

By default, each reset write has a 60-second deadline. Each observation exchange has its own 60-second deadline, shared by writing the observation and receiving the reply. Set a finite positive `--policy-timeout` in seconds. A timeout stops the child and raises `TimeoutError`. In Python use `CommandPolicy(timeout_seconds=...)`. Its local `stderr_tail` retains only the last 8192 bytes.

Child processes may inherit the working directory and environment variables. Run only trusted programs directly. Review the [safety guide](safety.md) for third-party policies and [troubleshooting](agent-faq.md) for protocol errors.
