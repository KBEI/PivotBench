# 版本校验

以下检查以 `enterprise-network-example@1.0.0` 为例。请将路径换成本地场景集目录。

## 核对版本与文件

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

scenario_set = load_scenario_set("scenarios/enterprise-network-example")
assert scenario_set.identity == {"scenario_set_id": "enterprise-network-example", "version": "1.0.0"}
assert scenario_set.verify() == 189
```

本版[校验清单](../../../../../scenarios/enterprise-network-example/metadata/checksums.json)覆盖 189 个文件，不包括清单自身、场景集说明和两份更新日志。

## 核对实例总量

```python
names = scenario_set.names("suites")
suites = [load_suite(name, scenario_set_root=scenario_set) for name in names]
assert len(scenario_set.names("scenarios")) == 165
assert len(suites) == 18
assert sum(len(suite.iter_runs()) for suite in suites) == 825
```
