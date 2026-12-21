# 创建评测套件

[清单](specification.md)标识场景集，[场景文件](scoring.md)定义一次任务。现在决定用哪些种子运行这项任务。每种评测模式都运行两个测试回合，RL 示例还需一个训练实例。因此在 `suites/` 下新建两个文件。

## 1. 安排两次测试

保存为 `gateway-lab/suites/test.yaml`。四种评测模式共用这两个测试实例。

```yaml
suite_id: gateway_checks
scenarios:
  - path: ../scenarios/access.yaml
    scenario_id: gateway_access
seeds: [42, 43]
max_steps: 3
```

命令中的 `--suite test` 对应文件名，报告中的 `gateway_checks` 来自 `suite_id`。场景路径相对于套件文件解析。`scenario_id` 与 [access.yaml](sources.md) 中的标识一致。

## 2. 单独安排 PPO 训练

保存为 `gateway-lab/suites/train.yaml`。训练只使用种子 0。训练和测试共享同一套网关规则。

```yaml
suite_id: gateway_train
scenarios:
  - path: ../scenarios/access.yaml
    scenario_id: gateway_access
seeds: [0]
max_steps: 3
```

## 3. 核对文件和回合安排

核对清单、场景和套件的相对位置。路径解析规则见[资源引用](resource-reference.md)。

```text
gateway-lab/
├── manifest.yaml
├── resources/
│   └── compose.yaml
├── scenarios/
│   └── access.yaml
└── suites/
    ├── test.yaml
    └── train.yaml
```

完成后，可用仓库中的 `examples/gateway-lab/` 逐个核对这五个文件。下文命令仍读取你在源码根目录创建的 `gateway-lab/`。

在源码根目录保存 `inspect_collection.py` 并运行。每行依次为套件名、套件标识、场景标识、种子和步数上限。

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("gateway-lab")
for name in sorted(collection.names("suites")):
    suite = load_suite(collection.suite_path(name), scenario_set_root=collection)
    for scenario, seed, budget in suite.iter_runs():
        print(name, suite.suite_id, scenario.scenario_id, seed, budget)
```

```bash
python inspect_collection.py
```

```text
test gateway_checks gateway_access 42 3
test gateway_checks gateway_access 43 3
train gateway_train gateway_access 0 3
```

接下来[验证场景与计分](gateway.md)，检查两个测试回合的结果。

需要更改目录、默认套件或共享配置时，请参阅[场景集清单](manifest-reference.md)和[评测套件配置](suite-reference.md)。
