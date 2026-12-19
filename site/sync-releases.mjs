import { existsSync, writeFileSync } from 'node:fs';

const cache = '.releases.json';
if (existsSync(cache) && !process.argv.includes('--refresh')) process.exit(0);

const headers = { Accept: 'application/vnd.github+json' };
if (process.env.GH_TOKEN) headers.Authorization = 'Bearer ' + process.env.GH_TOKEN;
const releases = [];
for (let page = 1; ; page++) {
  const url = 'https://api.github.com/repos/Locker-Room-Tools/synapse/releases?per_page=100&page=' + page;
  const response = await fetch(url, { headers, signal: AbortSignal.timeout(30000) });
  if (!response.ok) throw new Error('Cannot load releases: ' + response.status);
  const items = await response.json();
  for (const item of items) {
    if (item.draft || !item.published_at || !/^v\d+\.\d+\.\d+(?:(?:a|b|rc|\.dev)\d+)?$/.test(item.tag_name)) continue;
    releases.push({
      tag: item.tag_name, published: item.published_at, prerelease: item.prerelease,
    });
  }
  if (items.length < 100) break;
}
if (!releases.some(item => !item.prerelease)) throw new Error('Missing published releases');
writeFileSync(cache, JSON.stringify(releases));
console.log('Loaded', releases.length, 'published releases');
