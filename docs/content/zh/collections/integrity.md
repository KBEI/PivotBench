# 版本与完整性校验

在复现实验或交换任务之前，分别检查场景集标识、发布文件和运行资源。

## 固定套件来源

在源码根目录将以下内容保存为 `selection.yaml`。这是对已有套件的引用，场景集标识和版本必须与本地副本一致。

```yaml
scenario_set:
  scenario_set_id: enterprise-network-example
  version: "1.0.0"
suite: easy/test
```

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("enterprise-network-example")
print(collection.verify())
suite = load_suite("selection.yaml", scenario_set_root=collection)
print(suite.suite_id, len(suite.iter_runs()))
```

本例输出 `189` 和 `easy_test 50`，分别表示[通过校验的文件数](enterprise-network-example/verification.md)、套件 ID 和回合数。`verify()` 按清单核对文件及其 SHA-256，校验失败时抛出 `ConfigError`。

核对来源时，将清单摘要与发布者在归档外公布的同版本摘要比对。没有清单时，比对归档摘要。

## 保存运行条件

资源摘要按文件字节计算。例如，网关示例中的 `resources/compose.yaml` 从 LF 改为 CRLF 后，资源摘要和 `evaluation_config_digest` 都会改变。跨系统复评时请保留原始文件。

容器评测还需核对 `frozen_resources.sha256` 和已固定的 `frozen_resources.image_ids`。更换资源后重新冻结实例。冻结方法见[评测协议](../protocol.md)，需保存的运行条件见[结果记录与复现](../reporting.md)。

已有自定义任务的套件引用示例见[评测套件配置](suite-reference.md)。
