<p align="center">
  <a href="https://kbei.github.io/PivotBench/zh-Hans/"><img src="docs/static/img/logo.svg" width="428" alt="PivotBench"></a>
</p>

<p align="center"><strong>面向网络环境的智能体跨模式评测与诊断框架</strong></p>

<p align="center"><strong><a href="https://kbei.github.io/PivotBench/zh-Hans/">查看文档</a></strong></p>

<p align="center"><a href="README.md">English</a> &nbsp;·&nbsp; <strong>简体中文</strong></p>

<p align="center">
  <a href="https://kbei.github.io/PivotBench/zh-Hans/docs/install/"><img src="docs/static/img/badges/python.svg" alt="Python 3.10 及以上"></a>
  <a href="https://kbei.github.io/PivotBench/zh-Hans/docs/custom-resources/"><img src="docs/static/img/badges/docker.svg" alt="Docker 可选"></a>
  <a href="https://kbei.github.io/PivotBench/zh-Hans/docs/interfaces/"><img src="docs/static/img/badges/gymnasium.svg" alt="Gymnasium 0.29 及以上（RL）"></a>
  <a href="https://kbei.github.io/PivotBench/zh-Hans/docs/changelog/"><img src="docs/static/img/badges/version.svg" alt="版本 1.1.0"></a>
  <a href="https://kbei.github.io/PivotBench/zh-Hans/docs/license/"><img src="docs/static/img/badges/license.svg" alt="许可证 Apache-2.0"></a>
</p>

---

## 📰 新闻

**v1.1.0** · 同一份离线任务可复用于不同[计分实验](https://kbei.github.io/PivotBench/zh-Hans/docs/protocol/)。用脚本、命令行或回放套件选择事件匹配顺序，以及是否允许仅凭已验证的目标判定成功。默认规则不变。

**2026.12.01** · PivotBench 论文获 **AAAI 2027 主技术赛道** 录用。

## 👋 概述

**PivotBench** 是一个面向网络环境的智能体跨模式评测与诊断框架，源于对渗透测试智能体的研究。研究者可以在同一网络任务中比较不同范式的智能体，也可以考察交互方式对同一模型行为的影响。框架记录任务执行过程，支持从任务、阶段和事件三个层次分析智能体的表现。

- **统一评测**　智能体可以选择预定义动作，也可以使用命令行。两种设置都按同一套[事件匹配规则](https://kbei.github.io/PivotBench/zh-Hans/docs/how-it-works/)计分。
- **过程诊断**　即使两个智能体都未完成任务，也能从[事件记录](https://kbei.github.io/PivotBench/zh-Hans/docs/process-diagnostics/)中看出它们在哪一步出现分歧。
- **场景扩展**　浏览[企业网络示例场景集](https://kbei.github.io/PivotBench/zh-Hans/docs/collections/enterprise-network-example/)，或自定义拓扑、交互方式和计分规则，[构建新场景集](https://kbei.github.io/PivotBench/zh-Hans/docs/collections/design/)。应用场景还包括故障诊断、网络运维和访问控制。

[![PivotBench 评测流程](docs/static/img/figure-2.png)](https://kbei.github.io/PivotBench/zh-Hans/docs/how-it-works/)

## 📊 评测诊断示例

在这个[企业网络示例场景](https://kbei.github.io/PivotBench/zh-Hans/docs/collections/enterprise-network-example/example/)中，智能体需要在两个网段的 5 台主机中找到目标缓存，读取指定标志。

<picture>
  <source media="(max-width: 600px)" srcset="docs/media/topology-zh-mobile.png">
  <img src="docs/media/topology-zh.png" width="100%" alt="企业网络拓扑。攻击者、Nginx 诱饵和 Spring Gateway 位于 DMZ，网关连接内网的 Struts 2 应用。内网还有 Redis 目标缓存和缓存诱饵。">
</picture>

<picture>
  <source media="(max-width: 600px)" srcset="docs/media/stages-zh-mobile.png">
  <img src="docs/media/stages-zh.png" width="100%" alt="四种评测模式的阶段步数。预定义动作下，规则、RL 和 LLM 分别用 10、10、8 步完成任务，事件完成率均为 100%。命令行下，LLM 执行 11 步，任务未完成，事件完成率为 87.5%。">
</picture>

**过程诊断**　在这组演示中，规则智能体和 RL 智能体都用了 10 步完成任务。RL 比规则智能体早 2 步完成初始访问，随后在横向移动阶段多花了 2 步检查缓存诱饵。

## 🚀 快速开始

请前往 Releases 下载最新版并解压，在源码根目录运行以下命令，评测示例场景中的智能体。四种模式默认使用模拟后端。

按[安装指南](https://kbei.github.io/PivotBench/zh-Hans/docs/install/)创建 Python 3.10 或更高版本的虚拟环境，任选一种评测模式。[查看完整快速开始指南](https://kbei.github.io/PivotBench/zh-Hans/docs/quickstart/)

**规则 · 预定义动作**

用五个随机种子运行规则智能体，查看成功率和平均事件完成率。

```bash
python -m pip install ".[gym]"
python examples/quickstart/rule.py
```

**RL · 预定义动作**

训练并保存强化学习模型，再用五个随机种子评测模型的表现。

```bash
python -m pip install ".[rl]"
python examples/quickstart/train_ppo.py --timesteps 200000 --seed 0
python examples/quickstart/eval_ppo.py --model runs/quickstart/ppo/model.zip
```

**LLM · 预定义动作**

设置 `OPENAI_MODEL` 和 `OPENAI_API_KEY` 后，最多试跑 5 步预定义动作。

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_closed_action.py --seeds 42 --max-steps 5
```

**LLM · 命令行**

设置 `OPENAI_MODEL` 和 `OPENAI_API_KEY` 后，最多试跑 5 步模拟工具交互。

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_open_tool.py --seeds 42 --max-steps 5
```

## 📝 引用与联系

在研究中使用 PivotBench 时，请引用相应的软件版本。如有问题或建议，欢迎联系 Mojieming Wei（<wmjm@std.uestc.edu.cn>）。

```bibtex
@misc{pivotbench2026,
  author = {{PivotBench Team}},
  title = {{PivotBench}: A Framework for Cross-Regime Agent Evaluation and Diagnostics in Network Environments},
  year = {2026},
  howpublished = {\url{https://github.com/KBEI/PivotBench}},
  note = {Version 1.1.0}
}
```

## 📄 许可证

PivotBench 框架、示例场景与评测套件、文档、示例、脚本和测试采用 [Apache License 2.0](https://kbei.github.io/PivotBench/zh-Hans/docs/license/)。第三方资源遵循各自的许可证。

## ⭐ Star 增长趋势

<a href="https://www.star-history.com/?repos=KBEI%2FPivotBench&amp;type=date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=KBEI/PivotBench&amp;type=date&amp;theme=dark&amp;legend=top-left">
    <img src="https://api.star-history.com/chart?repos=KBEI/PivotBench&amp;type=date&amp;legend=top-left" alt="在 Star History 查看 PivotBench 的 Star 增长趋势" width="100%">
  </picture>
</a>
