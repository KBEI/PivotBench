<p align="center">
  <a href="https://kbei.github.io/PivotBench/"><img src="docs/static/img/logo.svg" width="428" alt="PivotBench"></a>
</p>

<p align="center"><strong>A Framework for Cross-Regime Agent Evaluation and Diagnostics in Network Environments</strong></p>

<p align="center"><strong><a href="https://kbei.github.io/PivotBench/">View docs</a></strong></p>

<p align="center"><strong>English</strong> &nbsp;·&nbsp; <a href="README.zh-CN.md">简体中文</a></p>

<p align="center">
  <a href="https://kbei.github.io/PivotBench/docs/install/"><img src="docs/static/img/badges/python.svg" alt="Python 3.10+"></a>
  <a href="https://kbei.github.io/PivotBench/docs/custom-resources/"><img src="docs/static/img/badges/docker.svg" alt="Docker optional"></a>
  <a href="https://kbei.github.io/PivotBench/docs/interfaces/"><img src="docs/static/img/badges/gymnasium.svg" alt="Gymnasium 0.29+"></a>
  <a href="https://kbei.github.io/PivotBench/docs/changelog/"><img src="docs/static/img/badges/version.svg" alt="Version 1.1.0"></a>
  <a href="https://kbei.github.io/PivotBench/docs/license/"><img src="docs/static/img/badges/license.svg" alt="License Apache-2.0"></a>
</p>

---

## 📰 News

**v1.1.0** · Compare [scoring options](https://kbei.github.io/PivotBench/docs/protocol/) on the same offline task. Choose event order and whether a verified goal suffices in your script, command line or replay suite. The defaults are unchanged.

**2026.12.01** · The PivotBench paper was accepted to the **AAAI 2027 Main Technical Track**.

## 👋 Overview

**PivotBench** is a framework for cross-regime agent evaluation and diagnostics in network environments. It grew out of research on penetration testing agents. Researchers can compare agents from different paradigms on the same network task or study how the interaction setting affects a single model. PivotBench records each run for analysis at the task, stage and event levels.

- **Unified evaluation** &nbsp;Agents can use predefined actions (PA) or the command line (CLI). Both settings use the same [event matching rules](https://kbei.github.io/PivotBench/docs/how-it-works/).
- **Process diagnostics** &nbsp;Even when two agents fail the same task, comparing [event traces](https://kbei.github.io/PivotBench/docs/process-diagnostics/) stage by stage reveals where their behavior first diverged.
- **Scenario design** &nbsp;Explore the [Enterprise Network Example Scenarios](https://kbei.github.io/PivotBench/docs/collections/enterprise-network-example/), or [define your own topology, interactions and scoring rules](https://kbei.github.io/PivotBench/docs/collections/design/). Other applications include fault diagnosis, network operations and access control.

[![PivotBench evaluation workflow](docs/static/img/figure-2.png)](https://kbei.github.io/PivotBench/docs/how-it-works/)

## 📊 Evaluation and diagnostics example

In this [example scenario](https://kbei.github.io/PivotBench/docs/collections/enterprise-network-example/example/), the agent must find the target cache among five hosts across two subnets and read its flag.

<picture>
  <source media="(max-width: 600px)" srcset="docs/media/topology-en-mobile.png">
  <img src="docs/media/topology-en.png" width="100%" alt="The DMZ contains the attacker, an Nginx decoy and Spring Gateway. The gateway connects to a Struts 2 application on the internal subnet, which also hosts a Redis target cache and a Redis decoy.">
</picture>

<picture>
  <source media="(max-width: 600px)" srcset="docs/media/stages-en-mobile.png">
  <img src="docs/media/stages-en.png" width="100%" alt="Steps per stage across four regimes. With predefined actions, Rule, RL and LLM finished in 10, 10 and 8 steps with 100% event completion. The command-line (CLI) LLM did not finish in 11 steps and reached 87.5% event completion.">
</picture>

**Process diagnostics** &nbsp;In these illustrative runs, the rule-based and RL agents both finished in 10 steps. The RL agent completed initial access 2 steps earlier, then spent 2 extra steps checking the decoy cache during lateral movement.

## 🚀 Quick start

Go to Releases to download the latest version and extract it. Run these commands from the project root to evaluate an agent in the example scenario. All four examples use simulated feedback by default.

Follow the [installation guide](https://kbei.github.io/PivotBench/docs/install/) to create a virtual environment with Python 3.10 or later, then choose one regime. [Read the full quick start guide](https://kbei.github.io/PivotBench/docs/quickstart/)

**Rule · PA**

Run the rule-based agent across five seeds and review its success rate and mean event completion.

```bash
python -m pip install ".[gym]"
python examples/quickstart/rule.py
```

**RL · PA**

Train and save a reinforcement learning model, then evaluate it across five seeds.

```bash
python -m pip install ".[rl]"
python examples/quickstart/train_ppo.py --timesteps 200000 --seed 0
python examples/quickstart/eval_ppo.py --model runs/quickstart/ppo/model.zip
```

**LLM · PA**

Set `OPENAI_MODEL` and `OPENAI_API_KEY` to try up to five predefined actions.

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_closed_action.py --seeds 42 --max-steps 5
```

**LLM · CLI**

Set `OPENAI_MODEL` and `OPENAI_API_KEY` to try up to five simulated tool interactions.

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_open_tool.py --seeds 42 --max-steps 5
```

## 📝 Citation and Contact

If you use PivotBench in your research, please cite the version you used. For questions or feedback, contact Mojieming Wei (<wmjm@std.uestc.edu.cn>).

```bibtex
@misc{pivotbench2026,
  author = {{PivotBench Team}},
  title = {{PivotBench}: A Framework for Cross-Regime Agent Evaluation and Diagnostics in Network Environments},
  year = {2026},
  howpublished = {\url{https://github.com/KBEI/PivotBench}},
  note = {Version 1.1.0}
}
```

## 📄 License

The PivotBench framework, example scenarios and suites, documentation, examples, scripts and tests use the [Apache License 2.0](https://kbei.github.io/PivotBench/docs/license/). Third-party resources are subject to their respective licenses.

## ⭐ Star History

<a href="https://www.star-history.com/?repos=KBEI%2FPivotBench&amp;type=date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=KBEI/PivotBench&amp;type=date&amp;theme=dark&amp;legend=top-left">
    <img src="https://api.star-history.com/chart?repos=KBEI/PivotBench&amp;type=date&amp;legend=top-left" alt="View PivotBench star history on Star History" width="100%">
  </picture>
</a>
