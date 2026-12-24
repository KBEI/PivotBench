# 安装

[English](../en/install.md)

入门示例使用 Python 3.10 或更高版本。以下步骤会安装运行 `easy_train_00` 规则智能体所需的依赖。

## 确认源码根目录

从 [GitHub 仓库](https://github.com/KBEI/PivotBench) 克隆项目，或前往 Releases 下载最新版并解压。

每个发行版对应一个版本标签。下载后请核对 `pyproject.toml` 中 `[project]` 下的 `version` 与所下载的发行版一致。

在同一目录下确认有 `pyproject.toml`、`examples/quickstart/` 和 `scenarios/enterprise-network-example/`。下文称这个目录为**源码根目录**。框架的 wheel 只包含 Python 包，示例脚本和场景集需要从源码目录读取。

## 创建虚拟环境

在源码根目录打开终端，按当前使用的 Shell 选择一组命令。

**macOS 或 Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows PowerShell**

先运行 `python --version`，确认输出为 Python 3.10 或更高版本。如果 `python` 不可用，可用 `py -3 --version` 检查启动器选中的版本，再将下面的第一行换成 `py -3 -m venv .venv`。如果两条命令都不可用，请安装 Python，或在 PowerShell 中用 `& "C:\路径\python.exe" -m venv .venv` 指定已安装的解释器。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

## 安装并检查

```bash
python -m pip install ".[gym]"
python -c "from importlib.metadata import version; print(version('pivotbench'))"
python -c "from examples.quickstart._lib.suite import quickstart_suite; print(len(quickstart_suite().iter_runs()))"
```

本版应依次输出 `1.1.0` 和 `5`。第二项检查会校验场景集，核对示例与训练套件的配置，并统计计划运行的回合数。若版本正确但无法导入 `examples`，请确认终端仍位于源码根目录，且源码包含上述两个子目录。

现在可以按[快速开始](quickstart.md)运行规则智能体。

## 其他安装选项

| 用途 | 在同一个虚拟环境中执行 |
| --- | --- |
| 只安装核心包，读取套件或分析报告 | `python -m pip install .` |
| 训练并评测强化学习模型 | `python -m pip install ".[rl]"` |
| 运行大模型示例 | `python -m pip install ".[llm]"` |
| 运行全部四种评测模式 | `python -m pip install ".[gym,rl,llm]"` |

大模型示例还需要配置模型服务。快速开始使用模拟后端。使用容器前，请阅读[安全指南](safety.md)和[场景资源说明](collections/enterprise-network-example/resources.md)。
