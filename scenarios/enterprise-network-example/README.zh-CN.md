# 企业网络示例场景集

**场景集 ID** `enterprise-network-example` · **场景集版本** `1.0.0` · **模式** `pivotbench.scenario-set/v1` · **协议** `standard@1.0.0`

[English](README.md) · [更新日志](https://kbei.github.io/PivotBench/zh-Hans/docs/collections/enterprise-network-example/changelog/) · [加载说明](https://kbei.github.io/PivotBench/zh-Hans/docs/collections/enterprise-network-example/loading/)

## 目录结构

<!-- site:shared -->

```text
enterprise-network-example/
├── manifest.yaml
├── sources/
├── profiles/
├── suites/
├── metadata/
│   └── checksums.json
├── README.md
├── README.zh-CN.md
├── CHANGELOG.md
└── CHANGELOG.zh-CN.md
```

<!-- /site -->

## 场景划分

本场景集包含 165 个场景、3 份共享配置和 18 个评测套件。场景集与框架独立版本化。复制时请保留完整目录，确保 `manifest.yaml` 中的相对路径有效。

| 划分 | Easy | Medium | Hard | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 训练（Train） | 10 | 10 | 10 | 30 |
| 开发（Dev） | 5 | 5 | 5 | 15 |
| 常规测试（Test） | 10 | 10 | 10 | 30 |
| 表面扰动（Surface perturbation） | 10 | 10 | 10 | 30 |
| 结构分布外（Structural OOD） | 0 | 20 | 40 | 60 |
| **合计** | **35** | **55** | **75** | **165** |

- `sources/` 按难度与划分组织，结构分布外场景进一步按结构变体分类。`profiles/` 提供 `easy`、`medium`、`hard` 三份配置，均显式指定评测协议 `standard@1.0.0`。
- `suites/` 记录场景顺序、种子、预算和评分选项。每个场景使用 42 至 46 五个种子，共 825 个场景与种子组合。Easy、Medium、Hard 每回合预算依次为 50、75、100 步。
- `metadata/` 包含场景元信息、划分清单和 SHA-256 校验清单。使用逻辑路径加载套件，例如 `easy/test`。报告中的套件 ID 为 `easy_test`。
- 常规测试、表面扰动和结构分布外场景的 `metadata.pair_id` 指向对应常规测试场景的 ID。每次比较同一难度下的一组变体和一组常规测试。训练和开发划分不参与这种配对。
- 评测所用的 Docker 资源单独提供。场景源含评测端的参考信息。被评测的智能体只应接收接口约定的观测，公开测试划分不能用于声称隐藏测试结果。

<a id="digest"></a>

## 校验副本

在包含本说明的目录中，使用已安装 PivotBench 的 Python 运行。

```python
from hashlib import sha256
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

scenario_set = load_scenario_set(".")
assert scenario_set.identity == {"scenario_set_id": "enterprise-network-example", "version": "1.0.0"}
expected = "3cf5d6fa9f0922de55c6afd65e1ba77fbce46cebe5f6948e69c9e5b628c11610"
assert sha256(scenario_set.checksums_path.read_bytes()).hexdigest() == expected
assert scenario_set.verify() == 189
assert len(scenario_set.names("scenarios")) == 165
suites = scenario_set.names("suites")
assert len(suites) == 18
assert sum(len(load_suite(name, scenario_set_root=scenario_set).iter_runs()) for name in suites) == 825
```

清单覆盖 189 个文件，不包括中英文说明、两份更新日志和清单自身。

## 维护

在公开仓库根目录运行维护脚本 `scripts/maintain_scenarios.py`。先用 `python -m pip install .` 安装框架。注册表中的 `paired-v1` 为这套场景集启用配对校验。默认检查模式不会写入文件。修改场景源或套件后，用 `--write` 更新两个索引和校验清单。可通过 `--root` 指定这套示例场景集的副本。

```bash
python scripts/maintain_scenarios.py --check
python scripts/maintain_scenarios.py --root scenarios/enterprise-network-example --write
python scripts/maintain_scenarios.py --check
```

发布新版本时先更新清单版本，并审核定义及生成文件的差异。审核后再将脚本输出的摘要同步到中英文场景集说明和发布校验测试 `tests/test_official_scenario_set.py`。脚本不会自动改写这些固定值。
