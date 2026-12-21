const {themes} = require('prism-react-renderer');
const {bibtex, prepareSources, preprocess, repository} = require('./sources');

const collections = prepareSources();

/** @type {import('@docusaurus/types').Config} */
module.exports = {
  title: 'PivotBench',
  tagline: 'Documentation',
  favicon: 'img/mark.svg',
  url: process.env.DOCS_URL || 'http://localhost:3000',
  baseUrl: process.env.DOCS_BASE_URL || '/',
  trailingSlash: true,
  noIndex: false,
  onBrokenLinks: 'throw',
  onBrokenAnchors: 'throw',
  markdown: {
    format: 'detect',
    hooks: {onBrokenMarkdownLinks: 'throw'},
    // The MDX loader and the page metadata extractor read the same source separately.
    preprocessor: preprocess,
    parseFrontMatter({filePath, fileContent, defaultParseFrontMatter}) {
      return defaultParseFrontMatter({filePath, fileContent: preprocess({filePath, fileContent})});
    },
  },
  i18n: {
    defaultLocale: 'en',
    locales: ['en', 'zh-Hans'],
    localeConfigs: {
      en: {label: 'English'},
      'zh-Hans': {label: '简体中文'},
    },
  },
  // These identifiers also appear in the public client bundle.
  // 浏览器端会保留这些标识，避免写入本机的绝对路径。
  presets: ['./preset.js'],
  themes: [['@easyops-cn/docusaurus-search-local', {
    docsDir: 'content', hashed: true, language: ['en', 'zh'], indexBlog: false,
    // Keep local site search available regardless of the crawler indexing setting.
    forceIgnoreNoIndex: true,
    searchBarPosition: 'right', highlightSearchTermsOnTargetPage: true,
  }]],
  customFields: {bibtex, collections},
  themeConfig: {
    colorMode: {defaultMode: 'light', respectPrefersColorScheme: true},
    navbar: {
      title: 'PivotBench',
      logo: {alt: '', src: 'img/mark.svg'},
      items: [
        {type: 'docSidebar', sidebarId: 'benchmark', label: 'Guide', position: 'left'},
        {to: '/docs/scenarios/', label: 'Scenarios', position: 'left',
          activeBaseRegex: '/docs/(scenarios|collections|custom-resources)(/|$)'},
        {type: 'docSidebar', sidebarId: 'agents', label: 'Agent Integration', position: 'left'},
        {type: 'docSidebar', sidebarId: 'evaluation', label: 'Evaluation & Diagnostics', position: 'left'},
        {type: 'search', position: 'right'},
        {type: 'localeDropdown', position: 'right'},
        {href: repository, label: 'GitHub', position: 'right', className: 'navbar-github'},
      ],
    },
    prism: {
      theme: themes.github, darkTheme: themes.dracula,
      additionalLanguages: ['bash', 'powershell', 'python', 'yaml'],
    },
    footer: {
      copyright: 'Copyright © 2026 PivotBench Team.',
    },
  },
};
