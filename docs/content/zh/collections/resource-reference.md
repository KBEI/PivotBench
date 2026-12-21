# 资源配置

场景集根目录定位清单、场景和套件。资源根目录定位运行服务所需的文件。网关示例中，`scenarios/access.yaml` 用相对路径 `../resources/compose.yaml` 指向服务定义，移动整个目录后仍可解析。

| 字段 | 类型 | 何时使用 |
| --- | --- | --- |
| `resource_source` | 字符串 | 选择资源适配器，示例显式指定 `local` |
| `resource_root` | 路径 | 根据适配器提供文件或目录。相对路径从场景文件所在目录解析 |
| `isolation.offline` | 布尔值 | 示例设为 `true`。独立检查网络和端口设置 |
| `x-pivotbench.nodes` | Compose 顶层扩展中的映射 | 默认同名匹配。名称不同时显式提供逻辑节点到服务的映射 |
| `simulated_get` | 服务能力中的映射 | 在模拟后端定义路径对应的状态码与正文 |
| `frozen_resources` | 冻结输出 | 核对资源摘要和已固定的镜像 ID，资源变化后重新冻结 |

## 选择资源来源

| 标识 | 输入 |
| --- | --- |
| `local`、`compose` | Compose 文件或项目目录。有多个候选文件时指定文件 |
| `image` | 预构建镜像，或者仅含镜像引用且没有 `build` 的项目 |
| `dockerfile` | 本地构建上下文。离线 Compose 使用显式 YAML 和已缓存的镜像 |
| `vulhub` | 单独取得的本地资源副本 |

模拟响应和实际服务需要分别验证。容器运行前阅读[安全指南](../safety.md)。参见[服务定义](../custom-resources.md)与[正反例检查](gateway.md)。
