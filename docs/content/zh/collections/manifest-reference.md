# 场景集清单

`manifest.yaml` 位于场景集根目录，决定框架如何识别和定位文件。运行输出中的 `frozen/manifest.yaml` 记录具体实例，两者用途不同。

| 字段 | 类型与默认值 | 约束与示例 |
| --- | --- | --- |
| `schema` | 必填字符串 | 固定为 `pivotbench.scenario-set/v1` |
| `scenario_set_id` | 必填字符串 | 稳定标识，如 `gateway-lab`。注册时与条目键名一致 |
| `version` | 必填字符串 | 如 `"1.0.0"`，引用时逐项核对标识和版本 |
| `directories` | 可选映射 | 默认目录是 `scenarios/` 和 `suites/`，例如 `directories: {scenarios: sources}` |
| `suite_paths` | 默认 `suite` | `suite` 相对套件文件，`scenario_set` 相对场景集根目录 |
| `defaults.suite` | 可选字符串 | 默认套件的逻辑名称，例如 `test`。没有默认值时显式选择套件 |
| `profiles` | 可选映射 | 名称到共享配置文件的相对路径 |
| `metadata` | 可选映射 | 名称到元数据文件的相对路径 |
| `checksums` | 可选路径 | 文件摘要清单，供 `collection.verify()` 使用 |

## 修改目录后的检查

清单引用的文件必须位于场景集内。修改场景目录或 `suite_paths` 时，同步检查套件内的场景路径。再次列出 `collection.names("scenarios")` 和 `collection.names("suites")`，逐个加载并核对实例数。

参见[最小清单](specification.md)、[共享配置](profiles.md)与[评测套件配置](suite-reference.md)。
