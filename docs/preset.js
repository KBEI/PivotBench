const classic = require('@docusaurus/preset-classic').default;
const changelogTimeline = require('./changelogTimeline');

// Reuse the Markdown headers as field labels when narrow screens stack each row.
function regimeTables() {
  const text = node => node.value ?? node.children.map(text).join('');
  return tree => {
    for (const table of tree.children.filter(node => node.tagName === 'table')) {
      const head = table.children.find(node => node.tagName === 'thead');
      const labels = head?.children.find(node => node.tagName === 'tr')
        ?.children.filter(node => node.tagName === 'th').map(text);
      if (!['智能体范式', 'Agent paradigm'].includes(labels?.[0])) continue;
      table.properties.className = ['regime-table'];
      const body = table.children.find(node => node.tagName === 'tbody');
      for (const row of body.children.filter(node => node.tagName === 'tr')) {
        row.children.filter(node => node.tagName === 'td').forEach((cell, i) => {
          cell.properties['data-label'] = labels[i];
        });
      }
    }
  };
}

// Keep the repository guides editable and linkable without a second translation tree.
module.exports = function guides(context) {
  const zh = context.i18n.currentLocale === 'zh-Hans';
  return classic(context, {
    docs: {
      path: zh ? 'content/zh' : 'content/en',
      routeBasePath: 'docs',
      sidebarPath: require.resolve(zh ? './.generated/sidebars-zh.json' : './.generated/sidebars-en.json'),
      breadcrumbs: true,
      beforeDefaultRemarkPlugins: [[changelogTimeline, {latest: zh ? '最新版本' : 'Latest'}]],
      rehypePlugins: [regimeTables],
    },
    blog: false,
    sitemap: false,
    theme: {customCss: require.resolve('./src/css/custom.css')},
  });
};
