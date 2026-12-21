# 贡献场景集

网站根据 `scenarios/registry.yaml` 生成场景集目录。目录既能展示随仓库提供的场景集，也能链接到[独立发布](publish.md)的场景集。请在场景集说明中提供中英文名称和任务简介、版本、许可证、资源要求、维护者及可复现的运行示例。

## 随仓库提供

以 `gateway-lab` 为例，保留五个文件的相对路径，将完整目录放在 `scenarios/gateway-lab/`。在 `docs/content/zh/collections/gateway-lab/` 和 `docs/content/en/collections/gateway-lab/` 中提供对应的 `index.md`，多篇文档使用相同文件名。

在 `scenarios/registry.yaml` 的 `scenario_sets` 下登记一项。键名应与清单标识一致，`path` 相对于注册表。本例保留注册表中 `default` 的原值。

```yaml
  gateway-lab:
    path: gateway-lab
    source: community
    name: {zh: 网关访问策略验证, en: Gateway Access Policy}
    summary:
      zh: 检查网关是否允许读取公告并拒绝访问受限页面。
      en: Check that the gateway serves public notices and denies restricted pages.
    tags: [HTTP, Docker]
```

在源码根目录执行 `python scripts/maintain_scenarios.py --check`。基础版网关应统计出 1 个场景、2 个套件和 3 个实例。网站按套件累加实例数，重叠任务会分别计入。

## 关联更新日志

在场景集根目录维护英文 `CHANGELOG.md` 和中文 `CHANGELOG.zh-CN.md`，在注册条目中加入 `changelog: true`。构建时，网站会在场景集侧栏的「参考」分组中加入更新日志，并将目录中的版本号链接到该页。

两个文件都以一级标题开头，各版本使用二级标题，例如 `## v1.0.0`。如有发布日期，可在版本号后加 ` · YYYY-MM-DD`。中英文列出相同的版本，按从新到旧的顺序排列，最新版本须与场景集清单一致。说明本次变更是否影响已有评测结果的可比性。

## 独立托管

使用 `source: community`，保留双语名称和简介。省略 `path`，提供 HTTPS 文档地址 `url`、`version` 及 `scenarios`、`suites`、`instances` 三个非负整数。场景集发布者负责更新这三项数量。框架不会自动下载外部场景集。

[网站目录维护说明（docs/README.md）](../../../../docs/README.md)
