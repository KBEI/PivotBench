// Run after a production build.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {bibtex, repository} = require('./sources');
const useCases = require('./src/components/UseCases/useCases.json');

const root = path.resolve(process.argv[2] || 'build');
function primaryTabs(html) {
  const nav = html.match(/<nav\b[^>]*>[\s\S]*?<\/nav>/)[0];
  return [...nav.matchAll(/<a\b[^>]*class="[^"]*navbar__link[^"]*"[^>]*href="([^"]+)"[^>]*>([^<]+)<\/a>/g)].slice(0, 4);
}

function languageLinks(html) {
  const nav = html.match(/<nav\b[^>]*>[\s\S]*?<\/nav>/)[0];
  return Object.fromEntries([...nav.matchAll(/<a\b[^>]*\blang="([^"]+)"[^>]*>/g)]
    .map(([link, lang]) => [lang, link.match(/\bhref="([^"]+)"/)[1]]));
}

for (const locale of ['', 'zh-Hans']) {
  const base = path.join(root, locale);
  const read = file => fs.readFileSync(path.join(base, file), 'utf8');
  const home = read('index.html');
  const headline = locale
    ? '面向网络环境的智能体跨模式评测与诊断框架'
    : 'A Framework for Cross-Regime Agent Evaluation and Diagnostics in Network Environments';
  const heroText = home.match(/<header\b[^>]*>[\s\S]*?<\/header>/)?.[0].replace(/<[^>]+>/g, '');
  assert(heroText?.includes(headline), `Unexpected homepage headline in ${base}`);
  assert(home.includes(locale ? '统一评测' : 'Unified evaluation'));
  assert(read('docs/concepts/index.html').includes(locale ? '评测模式' : 'evaluation regime'));
  const tabs = primaryTabs(home);
  const names = locale
    ? ['框架指南', '场景集', '智能体接入', '评测与诊断']
    : ['Guide', 'Scenarios', 'Agent Integration', 'Evaluation &amp; Diagnostics'];
  assert.deepEqual(tabs.map(tab => tab[2]), names);
  const starts = ['benchmark', 'scenarios', 'interfaces', 'reports'];
  const search = JSON.parse(read('search-index.json'));
  const titles = new Set(search[0].documents.map(doc => doc.u));
  const docsPrefix = tabs[0][1].slice(0, -'benchmark/'.length);
  const missing = read('404.html');
  const homes = languageLinks(home);
  assert.deepEqual(Object.keys(homes).sort(), ['en', 'zh-Hans']);
  assert.equal(homes[locale || 'en'] + 'docs/', docsPrefix);
  assert.deepEqual(languageLinks(missing), homes, '404 language menu must return to localized homepages');
  assert.doesNotMatch(missing, /\bhref="[^"]*\/404(?:\.html)?\/"/, 'Broken 404 metadata or navigation');
  for (const [lang, url] of Object.entries(homes)) {
    assert.equal(languageLinks(read('docs/quickstart/index.html'))[lang], url + 'docs/quickstart/');
  }
  for (const file of fs.readdirSync(path.join(base, 'docs'), {recursive: true})) {
    if (path.basename(file) !== 'index.html') continue;
    const url = docsPrefix + file.split(path.sep).join('/').slice(0, -'index.html'.length);
    assert(titles.has(url), `Missing from site search: ${url}`);
  }
  assert(search.some(group => group.documents.some(doc => doc.t.includes('easy_train_00'))
    && group.index.invertedIndex.length), `Missing searchable example text in ${base}`);
  for (const [i, slug] of starts.entries()) {
    const href = tabs[i][1];
    assert(href.endsWith(`/docs/${slug}/`) && href.includes('/zh-Hans/') === Boolean(locale), href);
  }
  const hero = home.match(/<header\b[^>]*>([\s\S]*?)<\/header>/)[1];
  const links = [...hero.matchAll(/<a\b[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/g)];
  assert.equal(links.length, 2);
  for (const [index, slug] of ['quickstart', 'benchmark'].entries()) {
    const href = links[index][1];
    assert(href.endsWith(`/${locale ? 'zh-Hans/' : ''}docs/${slug}/`), href);
    assert.equal(href.includes('/zh-Hans/'), Boolean(locale));
  }
  const reporting = read('docs/reporting/index.html');
  const quickstart = read('docs/quickstart/index.html');
  const sections = ['use-cases', 'examples', 'quickstart'].map(id => home.indexOf('id="' + id + '"'));
  assert(sections[0] >= 0 && sections[0] < sections[1] && sections[1] < sections[2]);
  const cases = home.slice(sections[0], sections[1]);
  const demo = home.slice(sections[1], sections[2]);
  assert.match(demo, /<h2 id="training-title">[^<]+<\/h2>\s*<p>[^<]+<\/p>/);
  assert(demo.includes(locale ? '<strong>企业网络示例场景集</strong>' : '<strong>Enterprise Network Example Scenarios</strong>'));
  assert(cases.includes(locale ? '>应用场景</h2>' : '>Use Cases</h2>'));
  assert(cases.includes('/docs/scenarios/') && cases.includes('/docs/collections/design/'));
  assert.equal((cases.match(/<h3>/g) || []).length, useCases.length);
  assert.equal((cases.match(/<a /g) || []).length, 2);
  assert(!/官方场景集|可自定义|Official collection|Custom task/.test(cases));
  const label = locale ? '结果记录与复现' : 'Reporting and Reproducibility';
  assert(home.includes('id="news-title"') && reporting.includes(label));
  const guide = ['benchmark', 'install', 'quickstart', 'concepts', 'how-it-works', 'api', 'safety', 'changelog', 'citation', 'license'];
  const citation = read('docs/citation/index.html');
  assert(home.indexOf('id="citation"') > sections[2]);
  const citationSection = home.split('id="citation"')[1].split('</section>')[0];
  assert(!citationSection.includes('href="' + docsPrefix + 'citation/"'));
  // Keep the reporting contact visible without embedding the policy.
  // 确认页面保留联络方式，不嵌入完整安全政策。
  const safety = read('docs/safety/index.html');
  const intro = citationSection.match(/<p\b[^>]*>([\s\S]*?)<\/p>/)?.[1];
  const email = intro?.match(/href="mailto:([^"]+)"/)?.[1];
  assert(email && intro.includes('PivotBench'), 'Missing contact in homepage citation paragraph');
  assert(safety.includes('id="report-security"'));
  assert(safety.includes(locale ? '私密报告渠道' : 'private reporting channel'));
  const reportSection = safety.split('id="report-security"')[1].split(/<h2\b|<\/article>/)[0];
  assert(reportSection.includes(`href="mailto:${email}"`) && !reportSection.includes('<details'));

  const excerpt = html => html.match(/<details\b[^>]*>[\s\S]*?<\/details>/)?.[0] || '';
  assert(excerpt(read('docs/collections/contribute/index.html')).includes('public_files'));
  assert(read('docs/license/index.html').includes('href="https://www.apache.org/licenses/LICENSE-2.0"'));
  assert(citation.includes('PivotBench Team'), 'Missing software authorship');
  assert(citation.includes('href="' + homes[locale || 'en'] + 'pivotbench.bib"'));
  assert.equal(read('pivotbench.bib').trim(), bibtex);
  const compact = text => text.replace(/<[^>]+>/g, '').replace(/\s/g, '');
  for (const page of [home, citation]) {
    assert(compact(page).includes(compact(bibtex)), 'Missing software citation in ' + base);
  }
  const changes = read('docs/changelog/index.html');
  const logTitle = locale ? '框架更新日志' : 'Framework changelog';
  assert(changes.includes(`<h1>${logTitle}</h1>`) && /<h2[^>]*>v\d/.test(changes), 'Missing framework release history');
  const sidebar = html => html.match(/<aside\b[^>]*theme-doc-sidebar-container[\s\S]*?<\/aside>/)[0];
  for (const slug of guide) {
    const page = read('docs/' + slug + '/index.html');
    const menu = sidebar(page);
    assert.deepEqual([...menu.matchAll(/href="[^"]*\/docs\/([^/"]+)\/"/g)].map(m => m[1]), guide);
    assert.equal((menu.match(/theme-doc-sidebar-item-category-level-1/g) || []).length, 3);
    if (guide.indexOf(slug) < 6) assert(page.includes('easy_train_00'), slug);
  }
  const evaluation = [
    'reports', 'protocol', 'evaluation', 'process-diagnostics', 'failure-analysis',
    'compare-agents', 'task-variants', 'replay', 'report-fields', 'reporting',
  ];
  for (const slug of evaluation) {
    const page = read('docs/' + slug + '/index.html');
    const menu = sidebar(page);
    assert.deepEqual([...menu.matchAll(/href="[^"]*\/docs\/([^/"]+)\/"/g)].map(m => m[1]), evaluation);
    assert.equal((menu.match(/theme-doc-sidebar-item-category-level-1/g) || []).length, 3);
    if (slug === 'replay') {
      assert(page.includes('pivotbench-replay') && page.includes('pivotbench-stream'), slug);
    } else {
      assert(page.includes('easy_train_00'), slug);
    }
  }
  const agents = [
    'interfaces', 'agent-loop', 'agentic', 'rl', 'llm-actions', 'open-tool',
    'external-policy', 'agent-batch', 'agent-faq',
  ];
  for (const slug of agents) {
    const page = read('docs/' + slug + '/index.html');
    const menu = sidebar(page);
    assert.deepEqual([...menu.matchAll(/href="[^"]*\/docs\/([^/"]+)\/"/g)].map(m => m[1]), agents);
    assert.equal((menu.match(/theme-doc-sidebar-item-category-level-1/g) || []).length, 3);
    assert(page.includes('easy_train_00'), slug);
  }
  const catalog = read('docs/scenarios/index.html');
  const collectionMenu = sidebar(catalog);
  assert.equal((collectionMenu.match(/theme-doc-sidebar-item-category-level-1/g) || []).length, 5);
  assert.equal((collectionMenu.match(/<a [^>]*href=/g) || []).length, 23);
  for (const slug of ['loading', 'design', 'contribute']) {
    assert(catalog.includes('/docs/collections/' + slug + '/'), slug);
  }
  for (const slug of ['scoring', 'gateway', 'results', 'suites']) {
    assert(read('docs/collections/' + slug + '/index.html').includes('policy_check'), slug);
  }
  const run = read('docs/collections/run/index.html');
  assert(run.includes('--scenario-set-root') && run.includes('benchmark_report.json'));
  assert.equal((quickstart.match(/role="tab"/g) || []).length, 4);
  const regimes = locale
    ? ['规则 · 预定义动作', 'RL · 预定义动作', 'LLM · 预定义动作', 'LLM · 命令行']
    : ['Rule · PA', 'RL · PA', 'LLM · PA', 'LLM · CLI'];
  for (const term of regimes) {
    for (const page of [demo, home.slice(sections[2]), quickstart]) {
      assert(page.replace(/<[^>]+>/g, '').includes(term), `Missing ${term} in ${base}`);
    }
  }
  for (const slug of ['interfaces', 'api', 'compare-agents']) {
    const page = read('docs/' + slug + '/index.html');
    const table = page.match(/<table[^>]*class="regime-table"[^>]*>[\s\S]*?<\/table>/)?.[0];
    assert(table, 'Missing regime table in ' + slug);
    for (const column of locale ? ['智能体范式', '交互设置'] : ['Agent paradigm', 'Interaction setting']) {
      assert(table.includes('data-label="' + column + '"'), column);
    }
  }
  const workflow = read('docs/how-it-works/index.html');
  for (const term of ['Result Check', 'State Check', 'Event Matching']) {
    assert(workflow.includes(term), `Missing ${term} in ${base}`);
  }
  const install = read('docs/install/index.html');
  for (const page of [home, install, quickstart]) {
    assert(page.includes('Releases'), 'Missing Releases download guidance');
    assert(!page.includes('href="https://github.com/KBEI/PivotBench/releases'), 'Releases guidance must not be a link');
  }
  assert(install.includes('href="' + repository + '"'));
  assert(!home.includes('.py --help'));
  assert(!fs.existsSync(path.join(base, 'files')));
}

// Inspect emitted bundles and search indexes as well as the rendered pages.
for (const file of fs.readdirSync(root, {recursive: true})) {
  const name = file.split(path.sep).join('/');
  const fullPath = path.join(root, file);
  if (!fs.statSync(fullPath).isFile()) continue;
  assert(!/(^|\/)files\//.test(name), name);
  if (!/\.(html|js|json|xml)$/.test(name)) continue;
  const content = fs.readFileSync(fullPath, 'utf8');
  if (name.endsWith('.js')) {
    assert.doesNotMatch(content, /(?:presets|themes):\[\[?"(?:[a-z]:[\\/]|\/)/i,
      'Absolute path in client configuration: ' + name);
  }
  assert(!/@inproceedings|PivotBench Contributors|\/docs\/reporting\/#paper/i.test(content), name);
  assert(!content.includes('archive/refs/heads/main.zip'), 'Legacy main ZIP link: ' + name);
  if (name.endsWith('.html')) {
    if (/^(?:zh-Hans\/)?(?:docs\/.+\/)?index\.html$/.test(name)) {
      const nav = content.match(/<nav\b[^>]*>[\s\S]*?<\/nav>/)[0];
      assert(nav.includes('href="' + repository + '"'), name);
      const footer = content.match(/<footer\b[^>]*\btheme-layout-footer\b[^>]*>([\s\S]*?)<\/footer>/)?.[1];
      assert(footer, name);
      assert.equal((content.match(/<footer\b[^>]*\btheme-layout-footer\b/g) || []).length, 1, name);
      const main = content.match(/<main\b[^>]*>[\s\S]*?<\/main>/)?.[0];
      if (name.includes('docs/')) {
        assert(main?.includes(footer) && main.indexOf(footer) > main.indexOf('</article>'), name);
        assert(main.indexOf(footer) > main.lastIndexOf('pagination-nav'), name);
      } else {
        assert(!main?.includes(footer), name);
      }
      assert.doesNotMatch(footer, /<a\b/i, name);
      assert.equal(footer.replace(/<[^>]+>/g, '').trim(), 'Copyright © 2026 PivotBench Team.', name);
    }
    if (/^(?:zh-Hans\/)?docs\/.+\/index\.html$/.test(name)) {
      const active = primaryTabs(content).filter(tab => tab[0].includes('navbar__link--active'));
      assert.equal(active.length, 1, name);
      assert.match(content, /<aside\b[^>]*theme-doc-sidebar-container/, name);
      if (content.includes('docs-doc-id-generated-changelogs/')) {
        const versions = [...content.matchAll(/<h2[^>]*>(v[^<]+)</g)].map(match => match[1]);
        assert(versions.length > 0, name);
        assert.equal((content.match(/class="release-entry"/g) || []).length, versions.length, name);
        assert.equal((content.match(/class="release-latest"/g) || []).length, 1, name);
        const links = [...content.matchAll(/class="table-of-contents__link[^"]*">([^<]+)</g)];
        assert.deepEqual(links.map(match => match[1]), versions, name);
      }
    }
    for (const [meta] of content.matchAll(/<meta\b[^>]*>/gi)) {
      if (!/\bname=["']robots["']/i.test(meta)) continue;
      assert.doesNotMatch(meta, /\b(?:noindex|nofollow)\b/i, 'Public page must stay indexable: ' + name);
    }
  }
}
console.log('Verified bilingual site and source links');
