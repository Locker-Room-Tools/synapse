import { readFileSync } from 'node:fs';
import { micromark } from 'micromark';

export const repo = 'https://github.com/Locker-Room-Tools/synapse';

// Editorial headlines for the original archive. New versions use the release notes directly.
const highlights: Record<string, { title: string; summary?: string }> = {
  'v0.9.0': { title: 'Agent plugins and verified call paths' },
  'v0.8.0': { title: 'Trace calls across your codebase', summary: 'Follow a call path, jump to a line of source and inspect several symbols in one request. Automatic watchers now share a process on macOS and Linux.' },
  'v0.8.0rc5': { title: 'Compact inspection for two symbols' },
  'v0.8.0rc4': { title: 'Faster inspection of large files' },
  'v0.8.0rc3': { title: 'Updated workspace indexes' },
  'v0.8.0rc2': { title: 'Branch snapshots and workspace caches' },
  'v0.8.0rc1': { title: 'Call paths and source windows' },
  'v0.7.0': { title: 'Preview source while indexing' },
  'v0.6.11': { title: 'Faster refresh after edits' },
  'v0.6.10': { title: 'Updated Zig support' },
  'v0.6.9': { title: 'Faster symbol ranking' },
  'v0.6.8': { title: 'Quicker indexing for large workspaces' },
  'v0.6.7': { title: 'Decorators on exported TypeScript classes' },
  'v0.6.6': { title: 'Cleaner C navigation' },
  'v0.6.5': { title: 'Reuse compiled parser queries' },
  'v0.6.4': { title: 'Python declarations inside control flow' },
  'v0.6.3': { title: 'Use locally installed grammars' },
  'v0.6.2': { title: 'Isolate linked Git worktrees' },
  'v0.6.1': { title: 'Updated development dependencies' },
  'v0.6.0': { title: 'Discover related class methods' },
  'v0.5.5': { title: 'Support for 22 agent adapters' },
  'v0.5.4': { title: 'Better discovery for crowded names' },
  'v0.5.3': { title: 'Refined agent instructions' },
  'v0.5.2': { title: 'Navigation guidance update' },
  'v0.5.1': { title: 'Updated managed skills' },
  'v0.5.0': { title: 'A new default MCP toolset' },
  'v0.4.0': { title: 'MCP dependency update' },
  'v0.3.1': { title: 'Watch mode on Windows' },
  'v0.3.0': { title: 'Full-text symbol search' },
  'v0.2.4': { title: 'First public project layout' },
};

function plain(text: string) {
  return text.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/[*\x60]/g, '').replace(/\s+/g, ' ').trim();
}

function release(tag: string, published: string, prerelease: boolean, markdown: string, name?: string, archive = false) {
  const highlight = highlights[tag];
  const heading = markdown.match(/^#{2,3} (.+)$/m)?.[1];
  const paragraph = markdown.replace(/^#{1,6} .+$/gm, '').trim()
    .split(/\r?\n\s*\r?\n|\r?\n(?=[-*] )/).find(p => !/^(?:\x60\x60\x60|<!--)/.test(p));
  const lead = plain((paragraph || '').replace(/^[-*>] /, ''));
  const summary = highlight?.summary ?? (lead.length <= 220 ? lead : lead.slice(0, 217).replace(/\s+\S*$/, '') + '…');
  const title = highlight?.title ?? plain(name || (heading && !/^(Changed|Added|Fixed|Removed|What's Changed|Upgrading from .*)$/i.test(heading) && heading) || 'Synapse ' + tag);
  const date = published.slice(0, 10);
  const when = new Date(date).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  return {
    tag, date, when, prerelease, archive, title, summary,
    breaking: /\*\*Breaking:\*\*|^#{2,3} Breaking changes/im.test(markdown),
    html: micromark(markdown.trim()),
  };
}

interface Published { tag: string; published: string; prerelease: boolean }
const published: Published[] = JSON.parse(readFileSync('.releases.json', 'utf8'));
published.sort((a, b) => b.published.localeCompare(a.published));

// These versions predate or lack a GitHub Release. Never infer publication from a new heading.
const archive = new Set(['v0.5.1', 'v0.3.1', 'v0.3.0', 'v0.2.4']);
const versions = new Map(published.map(item => [item.tag, item]));
const sections = readFileSync('../CHANGELOG.md', 'utf8').split(/^## /m);
export const releases = sections.flatMap(section => {
  const match = /^\[([^\]]+)\] - (\d{4}-\d\d-\d\d)\s*\n/.exec(section);
  if (!match) return [];
  const tag = 'v' + match[1];
  const item = versions.get(tag);
  if (!item && !archive.has(tag)) return [];
  const markdown = section.slice(match[0].length)
    .replaceAll('](https://synapse.lockertools.org/', '](' + import.meta.env.BASE_URL)
    .replace(/\]\((docs|plugins)\//g, '](' + repo + '/blob/main/$1/');
  return [release(tag, match[2], item?.prerelease ?? false, markdown, undefined, !item)];
});
for (const { tag } of published) {
  if (!releases.some(item => item.tag === tag)) throw new Error('Missing changelog entry for ' + tag);
}

export const changelog = import.meta.env.BASE_URL + 'changelog/';
export const pageSize = 3;
export const pagePath = (page: number, all: boolean) =>
  [all ? 'all' : '', page > 1 ? String(page) : ''].filter(Boolean).join('/');
export const pageUrl = (page: number, all: boolean) => {
  const path = pagePath(page, all);
  return path ? changelog + path + '/' : changelog;
};
export const notesUrl = (tag: string) => changelog + 'release/' + tag + '/';
export const stable = releases.filter(r => !r.prerelease && !r.archive);
export type Release = typeof releases[number];
