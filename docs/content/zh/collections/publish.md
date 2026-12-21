# 验证与发布

场景集可以独立发布。其他研究者下载后即可从本地加载，无需在网站目录中登记。

## 检查待发布副本

沿用[创建套件](manifest.md)时检查过的 `gateway-lab/`。在它的上一级目录（源码根目录）新建 `verify.py`，检查场景集中的所有套件。验证其他场景集时，将 `gateway-lab` 换成本地路径。

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("gateway-lab")
print(collection.identity)
print("Scenarios", len(collection.names("scenarios")))
for name in collection.names("suites"):
    suite = load_suite(collection.suite_path(name), scenario_set_root=collection)
    print(name, suite.suite_id, len(suite.iter_runs()))
```

```bash
python verify.py
```

基础目录应显示 `Scenarios 1`、`test gateway_checks 2` 和 `train gateway_train 1`。[添加复查场景](suites.md)后应有两个场景，并多出 `compare gateway_compare 4`。

将副本移到另一个目录后再次检查相对路径。用[评测脚本](agents.md)的 `--root` 指向发布副本并指定新的输出目录。若使用了自定义策略，随包提供运行代码或注明对应源码版本、依赖和命令。

## 发布前检查

1. 核对场景集标识、版本和兼容的框架版本。
2. 用 `iter_runs()` 展开每个套件，对照划分说明检查数量、种子、预算和配对标识。说明有重叠的划分，并保持共同事件标识稳定。
3. 核对路径和[文件摘要](integrity.md)。列明资源版本，区分随包文件和使用者需要另行提供的依赖。
4. 注明许可证和维护者。按[共享指南](../safety.md)清理凭据、本机路径和私有轨迹。
5. 提供带版本的归档、稳定链接、归档摘要、使用说明和变更记录。

网站目录的登记方式见[贡献场景集](contribute.md)。
