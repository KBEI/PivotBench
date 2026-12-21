---
slug: /collections/loading
---

# 加载场景集

[English](../en/scenarios.md)

[快速开始](quickstart.md)在 `easy_train_00` 上运行了 5 个回合。现在可以从它所属的[企业网络示例场景集](collections/enterprise-network-example/index.md)中了解一组完整示例任务。已有其他场景集时，换成对应的本地路径和套件名即可。

## 查看本地副本

完成[安装](install.md)后，在源码根目录打开 Python，执行以下代码。请保留 `collection` 变量，下一页会继续使用。

```python
from pivotbench.scenario import load_scenario_set

collection = load_scenario_set("enterprise-network-example")
print(collection.identity)
print(len(collection.names("scenarios")), len(collection.names("suites")))
print([s for s in collection.names("suites") if s.startswith("easy/")])
```

```text
{'scenario_set_id': 'enterprise-network-example', 'version': '1.0.0'}
165 18
['easy/dev', 'easy/perturb', 'easy/test', 'easy/train']
```

`identity` 来自场景集根目录的 `manifest.yaml`。这里列出的 165 个场景和 18 个套件还没有展开种子。只查看清单时，无需准备容器镜像。

## 选择加载方式

| 手头有什么 | 传给 `load_scenario_set` 的值 |
| --- | --- |
| 在源码根目录使用已注册的本地条目 | [目录](catalog.mdx)卡片上的标识，例如 `"enterprise-network-example"` |
| 本地目录或清单文件 | 如 `"scenarios/enterprise-network-example"` 或该目录下的 `manifest.yaml` 路径 |
| 只有外部项目链接 | 先按发布方说明取得完整副本，再使用本地路径 |

同名文件或目录优先于注册标识。省略参数时，框架优先读取 `PIVOTBENCH_SCENARIO_SET_ROOT`，未设置该变量时，使用 `scenarios/registry.yaml` 中 `default` 指定的场景集。清单目录与[服务资源目录](collections/resource-reference.md)用途不同。

加载套件时，Python 使用 `scenario_set_root=`，框架命令行使用 `--scenario-set-root`。后面的网关教学脚本单独定义了 `--root`。

继续[选择评测套件](collections/selection.md)。如果你希望从零定义任务，请从[场景集设计](collections/design.md)开始。
