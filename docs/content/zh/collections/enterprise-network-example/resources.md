# 资源依赖

查看[评测套件](suites.md)和[校验版本](verification.md)只需框架和场景集文件。容器评测还需以下资源，使用前请阅读[安全指南](../../safety.md)。

| 依赖 | 配置 |
| --- | --- |
| Vulhub 资源 | 由使用方单独提供。专用适配器识别 `PIVOTBENCH_VULHUB_ROOT` 和本地 `vulhub/`。通用接口使用 `resource_root`。 |
| 客户端镜像 | 默认引用 `pivotbench/attacker-kali:latest`。 |
| 容器环境 | Linux 容器引擎和 Compose。 |

复现实验时，按[结果记录模板](../../reporting.md)记录资源版本。
