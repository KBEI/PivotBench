# 加载与运行

| 目标 | 运行入口 | 预期规模 |
| --- | --- | --- |
| 熟悉一次评测 | [快速开始](../../quickstart.md) | `easy_train_00` × 5 个种子 |
| 检查一个完整的测试套件 | [运行评测套件](../run.md) | `easy/test`，50 个回合 |
| 比较表面扰动 | [开展对照实验](experiments.md) | 两份报告，50 对回合 |

## 核对实际运行范围

在[评测套件表](suites.md)中查找 `easy/test`。对应报告的套件 ID 应为 `easy_test`，包含 10 个场景、每个场景 5 个种子，每回合最多 50 步。

若使用独立副本，先[校验版本](verification.md)，再把命令中的 `--scenario-set-root` 设为包含 `manifest.yaml` 的目录。
