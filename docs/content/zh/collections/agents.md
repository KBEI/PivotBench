# 使用不同智能体评测

四种模式共用[已验证的网关场景集](gateway.md)和 `gateway-lab/suites/test.yaml`。固定任务与预算，分别保存每种模式的报告。

从源码根目录运行 [`examples/gateway.py`](../../../../examples/gateway.py)。若场景集目录不同，请替换命令中的 `gateway-lab`。重跑时选择新的输出目录。

## 1. 规则 · 预定义动作

场景和套件未变时，复用[验证场景与计分](gateway.md)生成的 `runs/gateway/rule/benchmark_report.json`。确认种子 42 和 43 各有一个成功回合。

## 2. RL · 预定义动作

先安装强化学习依赖，用 `train` 套件的单个实例在 CPU 上训练。示例使用 PPO 算法。每一步 PPO 根据观测在四个动作中选择一个，环境按照[奖励配置](scoring.md)反馈。

```bash
python -m pip install ".[rl]"
python -m examples.gateway train-ppo --root gateway-lab --suite train --timesteps 8192 --output runs/gateway/model
```

训练目录应产生 `model.zip` 和 `training_manifest.json`。评测时将 `--checkpoint` 指向包含这两个文件的目录，仅加载可信模型。切换到 `test` 后，策略使用确定性预测，评测期间不再更新参数。

```bash
python -m examples.gateway ppo --root gateway-lab --suite test --checkpoint runs/gateway/model --output runs/gateway/ppo
```

检查终端中的种子是否为 42 和 43。训练只使用种子 0。若调整了动作表或观测空间，重新训练并更新 `--checkpoint`。

复评时保留原模型和训练清单，使用相同的任务和评测种子。脚本按清单中的 `checkpoint_sha256` 核对模型。清单还记录训练平台、依赖版本、参数和实际步数。

## 两种交互设置共用的模型配置

使用支持 Chat Completions 的模型。先安装 SDK，再选择与你的终端对应的命令。将 `your-model-id` 换成实际模型名，在提示时输入密钥。

```bash
python -m pip install ".[llm]"
```

**PowerShell**

```powershell
$env:OPENAI_MODEL = "your-model-id"
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "API key" -AsSecureString)).Password
```

**Bash**

```bash
export OPENAI_MODEL="your-model-id"
read -rsp "API key: " OPENAI_API_KEY
export OPENAI_API_KEY
```

自建兼容服务还需设置 `OPENAI_BASE_URL` 为服务提供的 API 根地址。两种方法都会把任务描述、可见观测和历史选择发给模型。即使环境选择 `symbolic`，仍会请求模型服务。每种方法在此测试套件中最多请求 6 次，可能产生费用。请勿把密钥写入场景文件。

## 3. LLM · 预定义动作

模型收到 `objectives[0].description` 和可用动作表，每轮返回一个动作编号，例如 `{"action_id": 0}` 选择当前场景的公开页面请求。下一步由模型根据反馈重新选择。

```bash
python -m examples.gateway llm --root gateway-lab --suite test --output runs/gateway/llm
```

若事件完成率偏低，查看 `llm_calls.jsonl` 中每次回复与 `llm_summary.json` 的 `parse_errors`。先区分输出格式错误和动作顺序错误。

## 4. LLM · 命令行

同一模型改用工具接口。示例限定每轮只能选择下列调用中的一条，关闭直接选择环境动作的入口。

```text
{"type":"shell","cmd":"curl -i -sS http://gateway:80/public"}
{"type":"shell","cmd":"curl -i -sS http://gateway:80/restricted"}
{"type":"submit","target":"gateway","evidence":"access_policy"}
```

```bash
python -m examples.gateway open-tool --root gateway-lab --suite test --output runs/gateway/open-tool
```

在模拟后端，请求由模拟器处理。在 Docker 后端，请求在隔离客户端中执行。脚本会拦截列表以外的调用，以空提交消耗一步，并在 `llm_summary.json` 的 `blocked_calls` 中计数。

## 换成自己的任务

如果只改种子或测试组合，更新套件后重跑即可。更换路径或目标时，在 `access.yaml` 中同步任务说明、动作、模拟响应和评分条件，再调整 Compose 服务。脚本里的 `GatewayRule` 和 `CALLS` 分别定义规则流程和允许的工具调用，也要与新任务一致。使用预定义动作的 LLM 智能体会自动读取动作目录，PPO 需要匹配训练时的动作和观测。

以上评测默认使用 `symbolic`。改用真实服务时，先完成[容器验证](gateway.md)，再给其余三种模式的评测命令添加 `--backend docker`，为每份报告指定新目录。PPO 训练仍使用模拟后端。最后按实际输出目录[比较评测结果](results.md)。
