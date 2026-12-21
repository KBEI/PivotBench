# 验证场景与计分

[套件检查](manifest.md)列出了三个实例。现在运行 `test` 套件的两个测试实例，`train` 的那个实例留给 PPO 训练。

## 用规则智能体验证自己写的场景集

在源码根目录运行评测脚本 [`examples/gateway.py`](../../../../examples/gateway.py)。`rule` 选择按既定顺序执行两次请求并提交的规则智能体，`--root` 指向你写的 `manifest.yaml` 所在目录，`--suite test` 选择 `suites/test.yaml`。默认使用 `access.yaml` 中的模拟响应，无需 Docker 或模型密钥。

```bash
python -m examples.gateway rule --root gateway-lab --suite test --output runs/gateway/rule
```

终端依次显示场景标识、种子、是否成功和事件完成率。

```text
gateway_access 42 True 1.0
gateway_access 43 True 1.0
```

打开 `runs/gateway/rule/benchmark_report.md`，核对 `success_rate` 为 `1.000`，`average_steps` 为 `3.000`，`average_reward` 为 `11.000`。再看同目录的 `episodes.jsonl`，每行记录一个回合。`events` 中的 `credited_event_id` 应依次为 `public_allowed`、`restricted_denied`、`policy_confirmed`。

重跑时使用新的 `--output` 路径，或省略这个参数让脚本自动创建目录。若结果与预期不符，先对照[评分规则](scoring.md)找到缺失的第一项证据。

## 检查规则能否识别错误

保留 403 状态码，只把模拟响应的正文换成 `other-error`。[评分规则](scoring.md)仍要求 `policy-denied`。把下面的脚本保存为 `negative.py`，它会新建独立副本，原场景集保持不变。

```python
from pathlib import Path
from shutil import copytree

copytree("gateway-lab", "gateway-negative")
path = Path("gateway-negative/scenarios/access.yaml")
config = path.read_text(encoding="utf-8")
path.write_text(config.replace("body: policy-denied", "body: other-error"), encoding="utf-8")
```

```bash
python negative.py
python -m examples.gateway rule --root gateway-negative --suite test
```

两行结果都应为 `False 0.3333333333333333`。公开页面通过，第二项证据缺失，最后的提交也无法补齐。若结果仍为成功，检查是否同时改动了 `validation.rules`，以及 `--root` 是否确实指向了反例副本。

## 对照两个回合的诊断

分别打开 `runs/gateway/rule/` 和反例命令打印的输出目录下的 `benchmark_report.json`，在 `episodes` 中选取种子 42。两个目录使用不同的模拟响应，适合检验评分规则。比较智能体时要使用相同的任务配置。

| 字段 | 原始场景 | 错误正文 |
| --- | --- | --- |
| `success` | `true` | `false` |
| `metrics.event_completion_rate` | 1 | 1/3 |
| `stage_completion.policy_check` | 1 | 0.5 |
| `stage_completion.confirmation` | 1 | 0 |
| `first_incomplete_stage` | `done` | `policy_check` |

反例中两个请求都返回了预期状态码，第二条响应的正文却不符合要求。第一个未完成阶段指向访问策略验证。再看 `events`，只有 `public_allowed` 获得了计分。后续的提交也无法推进进度。

已经可以继续[使用不同智能体评测](agents.md)。需要核对容器服务时，再完成下面的步骤。

## 在 Docker 中核对真实响应

回到 `gateway-lab`。要验证[服务配置](../custom-resources.md)，先按[安全指南](../safety.md)准备隔离的 Docker 环境，确认 Compose 可用且镜像已缓存。

```bash
docker compose version
docker image inspect nginx:1.27-alpine
```

如果没有镜像，在允许联网的准备阶段运行 `docker pull nginx:1.27-alpine`。然后执行以下命令，框架负责创建和清理容器。

```bash
python -m examples.gateway rule --root gateway-lab --suite test --backend docker --output runs/gateway/docker-rule
```

打开 `runs/gateway/docker-rule/benchmark_report.json`，确认两个回合的 `metadata.execution_backend` 均为 `docker`。对照前两条事件的 `result.status_code` 和 `result.body`，应分别看到 200 和公告、403 和拒绝标记。若只有模拟评测通过，检查 Compose 路由、服务健康状态及场景中的网络归属。

保留这份报告作为容器后端的规则基线。继续[评测其他智能体](agents.md)时，每组对照使用相同的执行后端。
