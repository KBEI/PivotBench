# Installation

[简体中文](../zh/install.md)

Use Python 3.10 or later. These steps install the dependencies for the rule-based agent in `easy_train_00`.

## Find the project root

Clone the [GitHub repository](https://github.com/KBEI/PivotBench), or go to Releases to download the latest version and extract it.

Each release corresponds to a version tag. After downloading it, check that `version` under `[project]` in `pyproject.toml` matches that release.

Locate the directory containing `pyproject.toml`, `examples/quickstart/` and `scenarios/enterprise-network-example/`. This is the **project root**. The wheel includes only the Python package. The examples read scripts and scenario files from the source tree.

## Create a virtual environment

Open a terminal at the project root and choose the commands for your shell.

**macOS or Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows PowerShell**

Run `python --version` and check for Python 3.10 or later. If `python` is unavailable, check the launcher with `py -3 --version` and replace the first line below with `py -3 -m venv .venv`. If neither command works, install Python or point PowerShell to your existing interpreter with `& "C:\path\to\python.exe" -m venv .venv`.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

## Install and verify

```bash
python -m pip install ".[gym]"
python -c "from importlib.metadata import version; print(version('pivotbench'))"
python -c "from examples.quickstart._lib.suite import quickstart_suite; print(len(quickstart_suite().iter_runs()))"
```

For this release, expect `1.0.0` followed by `5`. The second check verifies the collection, compares the example with the training suite and counts the scheduled episodes. If the version looks right but Python cannot import `examples`, check that you are still in the project root and that both directories are present.

Continue to the [quick start](quickstart.md) to run the rule-based agent.

## Other installation options

| Purpose | Run in the same virtual environment |
| --- | --- |
| Core package for reading suites or analyzing reports | `python -m pip install .` |
| Train and evaluate an RL model | `python -m pip install ".[rl]"` |
| Run the LLM examples | `python -m pip install ".[llm]"` |
| Try all four evaluation regimes | `python -m pip install ".[gym,rl,llm]"` |

LLM examples also require a model service. The quick start uses the symbolic backend. Before using containers, review the [safety guide](safety.md) and [scenario resources](collections/enterprise-network-example/resources.md).
