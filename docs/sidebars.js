const group = (label, items) => ({type: 'category', label, collapsible: false, items});

// Only collections with local chapters need their own Docusaurus sidebar.
function collectionSidebar({id, path, sections, changelog}, lang) {
  if (!/^\/docs\/collections\/[a-z0-9-]+\/$/.test(path)) {
    throw new Error(`Invalid local documentation path for ${id}: ${path}`);
  }
  const prefix = path.slice('/docs/'.length);
  const groups = sections.map(({label, pages}) => group(label[lang], pages.map(page => prefix + page)));
  if (changelog) {
    const index = sections.findIndex(section => section.label.en === 'Reference');
    const page = 'generated-changelogs/collection-' + id;
    if (index >= 0) groups[index].items.push(page);
    else groups.push(group(lang === 'zh' ? '参考' : 'Reference', [page]));
  }
  return [
    `collection-${id}`,
    [
      {type: 'ref', id: 'catalog', customProps: {collectionId: id}},
      ...groups,
    ],
  ];
}

module.exports = (catalog, lang) => ({
  benchmark: [
    group('Getting Started', ['benchmark', 'install', 'quickstart']),
    group('Understanding PivotBench', ['concepts', 'how-it-works']),
    group('Reference', ['api', 'safety', 'generated-changelogs/framework', 'citation', 'license']),
  ],
  collections: [
    'catalog',
    group('Use an existing collection', [
      'scenarios', 'collections/selection', 'collections/run', 'collections/integrity',
    ]),
    group('Create a collection', [
      'collections/design', 'collections/specification', 'custom-resources', 'collections/sources',
      'collections/scoring', 'collections/manifest',
    ]),
    group('Run and validate', ['collections/gateway', 'collections/agents', 'collections/results']),
    group('Extend and publish', [
      'collections/suites', 'collections/profiles', 'collections/comparisons',
      'collections/publish', 'collections/contribute',
    ]),
    group('Configuration reference', [
      'collections/manifest-reference', 'collections/scenario-reference',
      'collections/suite-reference', 'collections/resource-reference',
    ]),
  ],
  agents: [
    group('Integration basics', ['interfaces', 'agent-loop']),
    group('Connect an agent', ['agentic', 'rl', 'llm-actions', 'open-tool']),
    group('Advanced integration', ['external-policy', 'agent-batch', 'agent-faq']),
  ],
  evaluation: [
    group('Evaluation basics', ['reports', 'protocol', 'evaluation']),
    group('Process diagnostics', [
      'process-diagnostics', 'failure-analysis', 'compare-agents', 'task-variants',
    ]),
    group('Results and reproducibility', ['replay', 'report-fields', 'reporting']),
  ],
  ...Object.fromEntries(catalog.filter(item => item.sections).map(item => collectionSidebar(item, lang))),
});
