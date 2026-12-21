const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const buildSidebars = require('./sidebars');

const repository = 'https://github.com/KBEI/PivotBench';
exports.repository = repository;
exports.bibtex = fs.readFileSync(path.join(__dirname, 'static', 'pivotbench.bib'), 'utf8').trim();

// Validate repository references before rendering a label or a public excerpt.
// 先核对仓库引用，再显示文件名或标记为可公开的文档片段。
const commonFiles = [
  'LICENSE',
  'docs/README.md',
  'examples/gateway.py',
  'scenarios/registry.yaml',
  'examples/quickstart/suite.yaml',
  'examples/quickstart/rule.py',
  'examples/quickstart/_lib/__init__.py',
  'examples/quickstart/_lib/rule_policy.py',
  'examples/quickstart/train_ppo.py',
  'examples/quickstart/eval_ppo.py',
  'examples/quickstart/_lib/ppo.py',
  'examples/quickstart/llm_closed_action.py',
  'examples/quickstart/llm_open_tool.py',
  'examples/quickstart/_lib/llm.py',
  'examples/quickstart/_lib/suite.py',
];

let files = commonFiles;

function repositoryReference(lang, label, file) {
  if (!files.includes(file)) throw new Error('Review new public reference: ' + file);
  if (file === 'LICENSE') return `[${label}](https://www.apache.org/licenses/LICENSE-2.0)`;
  if (!file.endsWith('/README.md') && !file.endsWith('/README.zh-CN.md')) return label;

  // Only include excerpts explicitly marked for the website.
  // 只嵌入明确标记为网站内容的段落。
  const doc = fs.readFileSync(path.join(__dirname, '..', file), 'utf8');
  const excerpts = [...doc.matchAll(/<!-- site:(zh|en|shared) -->([\s\S]*?)<!-- \/site -->/g)];
  if (!excerpts.length && file !== 'docs/README.md') return label;
  const matching = excerpts.filter(([, key]) => key === lang || key === 'shared');
  if (matching.length !== 1) throw new Error(`Expected one ${lang} excerpt in ${file}`);
  const body = matching[0][2].trim();
  return `<details>\n<summary>${label}</summary>\n\n${body}\n\n</details>`;
}

// Materialize ordinary Markdown so the sidebar, search and language switcher
// use the same routes as hand-written chapters, including on GitHub Pages.
function prepareChangelogs(registry, lang) {
  const output = path.join(__dirname, 'content', lang, 'generated-changelogs');
  fs.mkdirSync(output, {recursive: true});
  const pages = new Map([['framework.md', {
    source: lang === 'zh' ? 'CHANGELOG.zh-CN.md' : 'CHANGELOG.md',
    slug: '/changelog',
  }]]);
  for (const item of registry) {
    if (!item.changelog) continue;
    pages.set('collection-' + item.id + '.md', {
      source: item.changelogFiles[lang],
      slug: item.changelog.slice('/docs'.length, -1),
    });
  }
  const label = lang === 'zh' ? '更新日志' : 'Changelog';
  for (const [name, {source, slug}] of pages) {
    const markdown = fs.readFileSync(path.join(__dirname, '..', source), 'utf8');
    fs.writeFileSync(path.join(output, name),
      `---\nslug: ${slug}\nsidebar_label: ${label}\ntoc_max_heading_level: 2\n---\n\n${markdown}`);
  }
  // A disabled or unregistered collection must not leave a searchable page.
  for (const name of fs.readdirSync(output)) {
    if (/^collection-[a-z0-9-]+\.md$/.test(name) && !pages.has(name)) {
      fs.unlinkSync(path.join(output, name));
    }
  }
}

exports.prepareSources = function prepareSources() {
  const registry = JSON.parse(execFileSync(process.env.PIVOTBENCH_PYTHON || 'python',
    ['-B', 'scripts/maintain_scenarios.py', '--catalog'],
    {cwd: path.resolve(__dirname, '..'), encoding: 'utf8'}));
  files = [...commonFiles, ...registry.flatMap(item => item.files || [])];
  const catalog = registry.map(({files, changelogFiles, ...item}) => item);
  const output = path.join(__dirname, '.generated');
  fs.mkdirSync(output, {recursive: true});
  for (const lang of ['en', 'zh']) {
    prepareChangelogs(registry, lang);
    const sidebars = buildSidebars(catalog, lang);
    fs.writeFileSync(path.join(output, 'sidebars-' + lang + '.json'), JSON.stringify(sidebars));
  }
  return catalog;
};

exports.preprocess = function preprocess({filePath, fileContent}) {
  const lang = filePath.match(/(?:^|[/\\])content[/\\](en|zh)[/\\]/)?.[1];
  if (!lang) return fileContent;
  // The web navbar and sidebar replace the first line of GitHub navigation.
  return fileContent
    .replace('../../static/img/figure-2.png', '/img/figure-2.png')
    // Keep the locale prefix without appending a slash to the BibTeX filename.
    // 保留语言路径，避免在 BibTeX 文件名后追加斜杠。
    .replace('../../static/pivotbench.bib', 'pathname:///pivotbench.bib')
    .replace('<!-- settings -->', "import Tabs from '@theme/Tabs';\nimport TabItem from '@theme/TabItem';\nimport RegimeLabel from '@site/src/components/RegimeLabel';\n\n<Tabs className=\"guide-settings\">")
    .replace(/<!-- setting (\w+) -->\r?\n### (.+)/g, '<TabItem value="$1" label={<RegimeLabel label="$2"/>}>')
    .replaceAll('<!-- end-setting -->', '</TabItem>')
    .replace('<!-- end-settings -->', '</Tabs>')
    .replace(/^\[(English|简体中文)\]\(\.\.\/(en|zh)\/[^)]+\).*$/m, '')
    .replace(/\[([^\]\n]+)\]\((?:\.\.\/){3,5}([^#)]+)\)/g,
      (_, label, file) => repositoryReference(lang, label, file));
};
