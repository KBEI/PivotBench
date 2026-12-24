// Keep each version as a Markdown heading for Docusaurus anchors, search
// and TOC. The adjacent badge and optional date are only presentation.
function block(tag, className, children, props = {}) {
  return {
    type: 'releaseBlock',
    data: {hName: tag, hProperties: {className: [className], ...props}},
    children,
  };
}

module.exports = function changelogTimeline({latest}) {
  return (tree, file) => {
    if (!/[/\\]generated-changelogs[/\\]/.test(file.path)) return;
    const content = [];
    let entry;
    for (const node of tree.children) {
      if (node.type !== 'heading' || node.depth !== 2) {
        (entry ? entry.children : content).push(node);
        continue;
      }
      const title = node.children[0]?.value;
      const match = /^v(\S+)(?:\s+·\s+(\d{4}-\d{2}-\d{2}|\d{4}\.\d{1,2}\.\d{1,2}))?$/.exec(title);
      if (!match || node.children.length !== 1 || node.children[0].type !== 'text') {
        throw new Error('Expected ## vVERSION optionally followed by · YYYY-MM-DD or · YYYY.M.D in ' + file.path);
      }
      const [, version, date] = match;
      node.children[0].value = 'v' + version;
      node.data = {hProperties: {id: 'v' + version.replaceAll('.', '-')}};
      const heading = block('div', 'release-heading', [node]);
      if (!entry) {
        heading.children.push(block('span', 'release-latest', [{type: 'text', value: latest}]));
      }
      if (date) {
        const dateTime = date.includes('.')
          ? date.split('.').map(part => part.padStart(2, '0')).join('-')
          : date;
        heading.children.push(block('time', 'release-date', [{type: 'text', value: date}], {dateTime}));
      }
      entry = block('section', 'release-entry', [heading]);
      content.push(entry);
    }
    tree.children = content;
  };
};
