# PivotBench

PivotBench is a framework for cross-regime agent evaluation and diagnostics in network environments. It grew out of research on penetration testing agents. Researchers can compare agents from different paradigms on the same network task or study how the interaction setting affects a single model. PivotBench records each run for analysis at the task, stage and event levels.

Reports summarize success rate, mean event completion and stage completion. Step-by-step event records show where an agent stopped making progress.

By default, replay requires a complete path in order. Pass `event_order="unordered"` to `replay()` to accept other orders or `allow_goal_only_success=True` to count an independently verified goal on an incomplete path. You can test both options on the same task. See [offline replay](https://kbei.github.io/PivotBench/docs/replay/) for a working example.

## Install and verify

Use Python 3.10 or later. From the extracted Python source distribution, run the following commands in a virtual environment.

```bash
python -m pip install .
python -c "from importlib.metadata import version; print(version('pivotbench'))"
pivotbench-replay --help
```

The installation provides three commands. Use `pivotbench-benchmark` to evaluate a suite, `pivotbench-replay` to score recorded episodes and `pivotbench-stream` to process an event stream. Each accepts `--help`.

## Examples and scenario collections

The Python package can read your own scenario files. The [quick start](https://kbei.github.io/PivotBench/docs/quickstart/) examples require the full project. Extract the project ZIP or clone the [repository](https://github.com/KBEI/PivotBench), then check that the project version in `pyproject.toml` matches the installed package version.

## Citation and Contact

If you use PivotBench in your research, please cite the version you used. For questions or feedback, contact Mojieming Wei (<wmjm@std.uestc.edu.cn>).

```bibtex
@misc{pivotbench2026,
  author = {{PivotBench Team}},
  title = {{PivotBench}: A Framework for Cross-Regime Agent Evaluation and Diagnostics in Network Environments},
  year = {2026},
  howpublished = {\url{https://github.com/KBEI/PivotBench}},
  note = {Version 1.1.0.dev0}
}
```

[简体中文](https://kbei.github.io/PivotBench/zh-Hans/) · [Changelog](https://kbei.github.io/PivotBench/docs/changelog/) · [Safety guide](https://kbei.github.io/PivotBench/docs/safety/) · [Apache-2.0](https://kbei.github.io/PivotBench/docs/license/)
