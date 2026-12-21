# 提取共享配置

[两个网关场景](suites.md)都使用离线隔离和事件驱动观测。可以在同一个 `gateway-lab/` 中统一维护这两项配置。只有一个场景时可跳过本节，直接[验证与发布](publish.md)。

## 提取默认值

在 `gateway-lab/` 下新建 `profiles/gateway.yaml`。

```yaml
defaults:
  isolation: {offline: true}
  benchmark:
    observation: {mode: event_driven}
```

在 `manifest.yaml` 顶层添加以下映射。

```yaml
profiles:
  gateway: profiles/gateway.yaml
```

从 `scenarios/access.yaml` 和 `scenarios/recheck.yaml` 中移除顶层的 `isolation` 和 `benchmark` 两段，保留 `benchmark_actions` 和其余字段，再追加以下引用。

```yaml
profile: gateway
```

## 核对生效配置

默认的 `merge/v1` 按键合并映射，场景中的值优先，列表整体替换。`scenario_id` 保留在场景文件中，`defaults` 内不能嵌套引用另一个共享配置。

同一份 YAML 映射内的键必须唯一，包括 `<<` 引用的每个来源。合并多个来源时，写成 `<<: [*first, *second]`。当前映射可显式覆盖继承的值。

`evaluation_protocol` 始终整段替换。场景或运行参数显式指定协议时，未填写的版本号和 RL 动作语义检查选项采用该协议的默认值。例如，将 `standard` 改为 `{name: custom}` 后，默认开启严格检查。

提取默认值时保持网络和节点的声明顺序。框架会将顺序计入评测配置摘要，自动按键名排序可能改变摘要。核对每个场景的隔离设置、观测方式和[评测协议](../protocol.md)，发布新版本前重新验证[正反例](gateway.md)。
