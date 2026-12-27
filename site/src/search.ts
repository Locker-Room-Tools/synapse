import { getCollection, render } from 'astro:content';

export const matches: [string, string][] = [
  ['installation', 'docs/installation/'],
  ['opencode plugin', 'docs/installation/#opencode-plugin'],
  ['codex plugin', 'docs/installation/#codex'],
  ['claude plugin', 'docs/installation/#claude-code'],
  ['synapse@locker-room-tools', 'docs/installation/#codex-and-claude-code-plugins'],
  ['synapse install', 'docs/installation/#global-install'],
  ['synapse uninstall', 'docs/installation/#uninstall'],
  ['synapse status', 'docs/installation/#first-request-in-a-repository'],
  ['synapse init', 'docs/installation/#first-request-in-a-repository'],
  ['synapse doctor', 'docs/installation/#data-and-daemon-lifecycle'],
  ['synapse watch', 'docs/installation/#data-and-daemon-lifecycle'],
  ['synapse cache', 'docs/installation/#automatic-index-cleanup'],
];

for (const page of await getCollection('docs')) {
  if (page.data.draft || !page.data.pagefind) continue;
  matches.push([page.data.title.toLowerCase(), page.id + '/']);
  if (page.id === 'docs/tools') {
    for (const { slug, text } of (await render(page)).headings) {
      const tool = text.match(/^synapse_\w+/);
      if (tool) matches.push([tool[0], page.id + '/#' + slug]);
    }
  }
}
