# PivotBench

PivotBench 是一个面向网络环境的智能体跨模式评测与诊断框架，源于对渗透测试智能体的研究。研究者可以在同一网络任务中比较不同范式的智能体，也可以考察交互方式对同一模型行为的影响。框架记录任务执行过程，支持从任务、阶段和事件三个层次分析智能体的表现。

评测报告汇总任务成功率、平均事件完成率和阶段完成率。逐步事件记录显示任务进展停在哪一步。

离线回放默认要求按顺序完成任意一条参考路径。调用 `replay()` 时，传入 `event_order="unordered"` 可允许无序匹配，传入 `allow_goal_only_success=True` 可在路径未完成时凭独立核验的目标判定成功。两项配置均可在同一份任务上对照试验。示例见[离线回放](https://kbei.github.io/PivotBench/zh-Hans/docs/replay/)。

## 安装与验证

使用 Python 3.10 或更高版本。解压 Python 源码分发包后，在包含 `pyproject.toml` 的目录中启用虚拟环境，执行以下命令。

```bash
python -m pip install .
python -c "from importlib.metadata import version; print(version('pivotbench'))"
pivotbench-replay --help
```

安装后可以使用三个命令。`pivotbench-benchmark` 用于评测套件，`pivotbench-replay` 用于回放已记录的回合并计分，`pivotbench-stream` 用于处理事件流。各命令均可通过 `--help` 查看参数。

## 示例与场景集

Python 包可直接读取自定义场景。运行[快速开始](https://kbei.github.io/PivotBench/zh-Hans/docs/quickstart/)示例需要完整项目。解压项目 ZIP 或从[项目仓库](https://github.com/KBEI/PivotBench)获取源码后，核对 `pyproject.toml` 中的项目版本与已安装的包版本是否一致。

## 引用与联系

在研究中使用 PivotBench 时，请引用相应的软件版本。如有问题或建议，欢迎联系 Mojieming Wei（<wmjm@std.uestc.edu.cn>）。

```bibtex
@misc{pivotbench2026,
  author = {{PivotBench Team}},
  title = {{PivotBench}: A Framework for Cross-Regime Agent Evaluation and Diagnostics in Network Environments},
  year = {2026},
  howpublished = {\url{https://github.com/KBEI/PivotBench}},
  note = {Version 1.1.0.dev0}
}
```

[English](https://kbei.github.io/PivotBench/) · [更新日志](https://kbei.github.io/PivotBench/zh-Hans/docs/changelog/) · [安全指南](https://kbei.github.io/PivotBench/zh-Hans/docs/safety/) · [Apache-2.0](https://kbei.github.io/PivotBench/zh-Hans/docs/license/)
