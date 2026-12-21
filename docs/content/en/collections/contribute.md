# Contribute a collection

The site builds its catalog from `scenarios/registry.yaml`. It can list collections included in the repository and link to [independently published collections](publish.md). In the collection documentation, include names and summaries in both languages, the version, license, resource requirements, maintainer and a reproducible example.

## Include files in the repository

For `gateway-lab`, preserve the five relative paths under `scenarios/gateway-lab/`. Supply matching `index.md` pages under `docs/content/en/collections/gateway-lab/` and `docs/content/zh/collections/gateway-lab/`. Match filenames across languages for additional chapters.

Add an entry under `scenario_sets` in `scenarios/registry.yaml`. Match the manifest ID and resolve `path` relative to the registry. This example leaves the registry’s `default` value unchanged.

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

Run `python scripts/maintain_scenarios.py --check` at the project root. The basic gateway example should yield one scenario, two suites and three instances. The catalog sums schedules across suites, counting overlapping tasks separately.

## Link a changelog

Keep `CHANGELOG.md` (English) and `CHANGELOG.zh-CN.md` (Simplified Chinese) at the collection root and set `changelog: true` in its registry entry. The site adds a page under Reference and links the catalog version to it.

Start each file with a level-one title. Use a level-two heading for each version, such as `## v1.0.0`. Append ` · YYYY-MM-DD` if the release date is known. List the same versions in both languages, newest first. The latest version must match the collection manifest. Explain whether changes affect comparisons with earlier results.

## Host independently

Use `source: community` and retain bilingual names and summaries. Omit `path` and supply an HTTPS documentation `url`, a `version` and three nonnegative integers named `scenarios`, `suites` and `instances`. The collection publisher maintains these counts. PivotBench does not download external collections automatically.

[Catalog maintenance guide (docs/README.md)](../../../../docs/README.md)
