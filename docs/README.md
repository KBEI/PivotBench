# PivotBench 文档站 · Documentation

直接阅读[中文快速开始](https://kbei.github.io/PivotBench/zh-Hans/docs/quickstart/)或[英文快速开始](https://kbei.github.io/PivotBench/docs/quickstart/)无需 Node.js。先在仓库根目录用 Python 3.10+ 执行 `python -m pip install .`。构建网站时，在 `docs/` 下使用 Node.js 24 和 pnpm 11.25.0。

The site uses Docusaurus 3.10.2. Node.js is only needed to build or preview the site. Install the framework first with `python -m pip install .` from the repository root. Run the following commands in `docs/` with Node.js 24 and pnpm 11.25.0.

```bash
pnpm install --frozen-lockfile --ignore-scripts
pnpm run build
pnpm run serve --host 127.0.0.1 --port 3000 --no-open
```

本地预览地址为 `http://127.0.0.1:3000/`，中文首页为 `http://127.0.0.1:3000/zh-Hans/`。下表链接指向官网。

Preview locally at `http://127.0.0.1:3000/` or `http://127.0.0.1:3000/zh-Hans/`. The links below open the public website.

| 入口 · Page | 官网 · Website |
| --- | --- |
| 简体中文 | [中文首页](https://kbei.github.io/PivotBench/zh-Hans/) |
| English | [English home](https://kbei.github.io/PivotBench/) |
| 评测诊断示例 · Evaluation and diagnostics example | [简体中文](https://kbei.github.io/PivotBench/zh-Hans/#examples) · [English](https://kbei.github.io/PivotBench/#examples) |
| 框架指南 · Guide | [简体中文](https://kbei.github.io/PivotBench/zh-Hans/docs/benchmark/) · [English](https://kbei.github.io/PivotBench/docs/benchmark/) |
| 软件引用 · Software citation | [简体中文](https://kbei.github.io/PivotBench/zh-Hans/docs/citation/) · [English](https://kbei.github.io/PivotBench/docs/citation/) |
| 场景集 · Scenarios | [简体中文](https://kbei.github.io/PivotBench/zh-Hans/docs/scenarios/) · [English](https://kbei.github.io/PivotBench/docs/scenarios/) |
| 智能体接入 · Agent Integration | [简体中文](https://kbei.github.io/PivotBench/zh-Hans/docs/interfaces/) · [English](https://kbei.github.io/PivotBench/docs/interfaces/) |
| 评测与诊断 · Evaluation & Diagnostics | [简体中文](https://kbei.github.io/PivotBench/zh-Hans/docs/reports/) · [English](https://kbei.github.io/PivotBench/docs/reports/) |

### 网站构建 · Site build

顶栏指向 [GitHub 仓库](https://github.com/KBEI/PivotBench)，源码请前往 Releases 下载最新版。更改仓库地址时同步更新 `sources.js` 和中英文安装与快速开始页。

The navigation links to the [GitHub repository](https://github.com/KBEI/PivotBench). Download the latest source release from Releases. Keep `sources.js` and both translations of Installation and Quick Start in sync.

本地和部署使用同一套页面。仓库内的 Markdown 可直接链接示例文件，网站保留对应名称，不复制文件。框架指南的十篇文档分为入门、理解框架和参考。评测与诊断的十篇文档分为评测基础、过程诊断和结果与复现。

Local and hosted builds use the same pages. Links to example files in the repository render as plain text on the site. The ten Guide pages cover Getting Started, Understanding PivotBench and Reference. The ten Evaluation & Diagnostics pages cover Evaluation Basics, Process Diagnostics and Results and Reproducibility.

智能体接入的九篇文档分为接入基础、接入智能体和进阶接入。`agent-loop.md`、四种策略和 `agent-batch.md` 共用冻结实例。维护示例时请同步中英文代码块，用本地固定回复验证两步试跑和五个种子的报告。

The nine Agent Integration pages cover integration basics, four agent settings and advanced integration. Keep code blocks synchronized across languages. Test the shared frozen instances from `agent-loop.md` with the offline policies and `agent-batch.md`, checking both two steps and the full five-seed reports.

```bash
pnpm run build
node check-publication.js build
python ../scripts/maintain_scenarios.py --build build
```

### 更新日志 · Changelogs

框架日志来自仓库根目录的 `CHANGELOG.md` 和 `CHANGELOG.zh-CN.md`，分别生成[英文更新日志](https://kbei.github.io/PivotBench/docs/changelog/)和[中文更新日志](https://kbei.github.io/PivotBench/zh-Hans/docs/changelog/)。场景集在自己的目录中维护同名文件，注册项设为 `changelog: true`。版本标题采用 `## v1.0.0`，有发布日期时可在版本号后加 ` · YYYY.M.D` 或 ` · YYYY-MM-DD`。网站按文件顺序生成时间线，首条标记为最新版本，三级标题可用于区分新增、修复等内容。两种语言的版本顺序须一致，最新版本分别与框架包或场景集清单匹配。

The repository root and each opted-in local collection maintain separate English and Chinese logs. Use a heading such as `## v1.0.0` for each version, optionally followed by ` · YYYY.M.D` or ` · YYYY-MM-DD` for a known release date. The timeline marks the first entry as the latest. Use level-three headings for groups of changes. Each pair must list matching versions and start with the current package or manifest version.

网站构建或开发服务启动时生成日志页。请勿直接编辑 `content/*/generated-changelogs/`，也无需将日志加入 `sections`。修改后重新构建或重启开发服务。

The site generates the pages on build or startup. Leave them out of `sections` and edit the originals, then rebuild or restart the dev server.

### 首页应用场景 · Homepage use cases

在 `src/components/UseCases/useCases.json` 中维护应用方向的顺序、中英文标题和说明。`kind` 对应同目录下 `index.jsx` 中的插图。增删注册表中的场景集不会改变首页的应用方向。

Edit `src/components/UseCases/useCases.json` to change the order, titles and descriptions in both languages. Each `kind` selects an illustration in the adjacent `index.jsx`. Registering a collection leaves the homepage use cases unchanged.

### 新增场景集 · Add a collection

[中文流程](https://kbei.github.io/PivotBench/zh-Hans/docs/collections/publish/) · [English walkthrough](https://kbei.github.io/PivotBench/docs/collections/publish/)

框架、官网、CI 共用 `scenarios/registry.yaml`。网站构建时调用 Python 读取该文件，生成目录、章节导航和文件引用列表。默认调用 `python`，可以设置 `PIVOTBENCH_PYTHON` 指向虚拟环境的解释器。修改注册信息后重新构建，开发预览时重启服务。

The site runs the framework's catalog command during startup and build. Set `PIVOTBENCH_PYTHON` to select an interpreter if needed. Restart the dev server or rebuild after changing the registry. Each collection needs one entry under `scenario_sets`.

```yaml
  gateway-lab:
    path: gateway-lab
    source: official
    name: {zh: 网关访问策略验证, en: Gateway Access Policy}
    summary:
      zh: 检查网关是否允许访问公开公告并拒绝访问受限页面。
      en: Check that the gateway serves public notices and denies restricted pages.
    tags: [HTTP, Docker]
```

- `path` 相对于注册表。版本来自清单，数量按场景文件、套件和实际运行安排自动计算。每套场景集管理自己的种子、预算与默认套件。默认校验清单、场景、套件引用和已声明的校验和。使用配对划分及相应索引格式的场景集可指定 `validation: paired-v1`。
- `path` is relative to the registry. Version and counts come from the manifest, files and expanded schedules. The default checks validate definitions, references and declared checksums. Use `validation: paired-v1` for collections that follow the paired split and index format.
- 站内页面放在 `content/{en,zh}/collections/<id>/`，至少包含 `index.md`。可选的 `sections` 在注册条目中指定分组、译名和顺序。每个页面只出现一次。`public_files` 仅可选用 `README.md`、`README.zh-CN.md`、`manifest.yaml`、`metadata/checksums.json`，用于校验文档引用。
- Place local chapters in both language directories, starting with `index.md`. Optionally add `sections` and `public_files` inside the entry. List each page exactly once. The optional `public_files` list validates references to the four filenames above.

```yaml
    sections:
      - label: {zh: 概述, en: Overview}
        pages: [index]
      - label: {zh: 使用指南, en: Usage}
        pages: [loading, verification]
    public_files: [manifest.yaml]
```

外部社区条目使用 `source: community` 和 `url: https://…`，省略 `path` 和 `sections`，另填 `version`、`scenarios`、`suites`、`instances`。外部条目不会参与本地加载。Externally hosted community projects provide a complete HTTPS URL, version and counts instead of a local directory and chapters.

### 检查构建 · Verify a build

在 `docs/` 下运行。Run from `docs/`.

```bash
python ../scripts/maintain_scenarios.py --check
pnpm run build
python ../scripts/maintain_scenarios.py --build build
```

在 `sidebars.js` 中维护框架与通用指南。场景集侧栏由注册信息和页面生成。静态输出为 `build/`。指定子路径时使用 `DOCS_URL` 和 `DOCS_BASE_URL`。CI 仅验证构建。

Maintain shared guides in `sidebars.js`. The registry and chapters supply collection sidebars. For subpath hosting set `DOCS_URL` and `DOCS_BASE_URL` before building. CI checks the output without deploying it.

### 维护官方场景集 / Maintaining official collections

<!-- site:zh -->

官方场景集由项目维护者在 `scenarios/` 下提供完整副本，并在 `scenarios/registry.yaml` 中登记为 `source: official`。`sections` 指定中英文分组和页面顺序，每篇独立文档只登记一次。`public_files` 限定文档可引用的文件名，不会自动公开文件内容。

在项目根目录运行 `python scripts/maintain_scenarios.py --check`，再到 `docs/` 运行 `pnpm run build` 和 `node check-publication.js build`，核对两种语言的目录、导航和搜索。

<!-- /site -->

<!-- site:en -->

Project maintainers include each official collection under `scenarios/` and register it with `source: official` in `scenarios/registry.yaml`. Use `sections` to define bilingual groups and chapter order. List each chapter once. The `public_files` list restricts which filenames the documentation can reference. It does not publish their contents.

Run `python scripts/maintain_scenarios.py --check` at the project root. In `docs/`, run `pnpm run build` and `node check-publication.js build` to check the catalog, navigation and search in both languages.

<!-- /site -->

[贡献场景集](https://kbei.github.io/PivotBench/zh-Hans/docs/collections/contribute/) · [Contribute a collection](https://kbei.github.io/PivotBench/docs/collections/contribute/)

### 文档引用 · Document references

网站维护说明只在网页中展开 `site:zh` 和 `site:en` 注释标明的段落。场景集 README 可用 `site:shared` 标出共用的目录结构。只将允许公开的说明文字放在标记内。代码、配置和数据文件的相对链接只显示名称。

The site displays only the marked `site:en` or `site:zh` excerpts of the maintenance guide. A registered collection README can mark its directory layout with `site:shared`. Keep these excerpts limited to public documentation. Links to source, configuration and data files show their names only.
