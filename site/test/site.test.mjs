import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

const origin = process.env.SITE_ORIGIN || 'https://synapse.lockertools.org';
const base = (process.env.SITE_BASE || '/').replace(/\/$/, '') + '/';
const html = file => readFileSync('dist/' + file, 'utf8');

test('the overview leads to Quick start and the documentation is searchable', () => {
  assert.ok(html('index.html').includes('href="' + base + 'docs/"'));
  assert.ok(html('index.html').includes('rel="canonical" href="' + new URL(base, origin).href + '"'));
  assert.ok(html('docs/index.html').includes('href="https://lockertools.org/"'));
  assert.match(html('docs/index.html'), /<h1[^>]*>Quick start<\/h1>/);
  assert.ok(existsSync('dist/pagefind/pagefind.js'));
});

test('Quick Install and the guide share commands and keep a plain installation link', () => {
  const overview = html('index.html');
  const docs = html('docs/index.html');
  assert.match(overview, /<dialog id="quick-install"/);
  assert.match(overview, /All install methods →/);
  assert.match(overview, /Continue setup →/);
  assert.ok(overview.includes('href="' + base + 'docs/installation/"'));
  const ids = ['fresh', 'upgrade', 'plugin-opencode'];
  assert.match(html('docs/installation/index.html'), /id="opencode-plugin"/);
  assert.ok(overview.includes('opencode plugin add @locker-room-tools/synapse-opencode'));
  const pluginsPublished = existsSync('dist/changelog/release/v0.9.0/index.html');
  const installation = readFileSync('../docs/installation.md', 'utf8');
  for (const id of ['plugin-codex', 'plugin-claude']) {
    for (const page of [overview, docs]) {
      assert.equal(page.includes('id="install-' + id + '"'), pluginsPublished);
    }
    if (pluginsPublished) ids.push(id);
  }
  for (const id of ids) {
    const command = new RegExp('id="install-' + id + '"[\\s\\S]*?<code[^>]*>([\\s\\S]+?)</code>');
    const example = overview.match(command)?.[1];
    assert.ok(example, id);
    if (id.startsWith('plugin-')) assert.ok(installation.includes(example), id);
    assert.equal(docs.match(command)?.[1], example);
  }
  for (const [, id] of docs.matchAll(/data-guide="([^"]+)"/g)) assert.ok(docs.includes('id="' + id + '"'));
  assert.ok(docs.includes('data-guide="guide-install"'));
  assert.ok(docs.includes('id="cli-setup"'));
  for (const agent of ['codex', 'claude-code', 'opencode']) {
    assert.ok(docs.includes(`synapse doctor --path . --agent ${agent} --scope user`), agent);
  }
  assert.match(docs, /data-code="Use Synapse to open the definition of Leaf/);
  assert.match(docs, /Troubleshooting/);
  assert.ok(html('docs/installation/index.html').includes('href="' + base + 'docs/#try-your-first-query"'));
  assert.ok(docs.includes('href="' + base + 'docs/provider-troubleshooting/"'));
});

test('the product menu follows the reader across the site', () => {
  for (const route of ['', 'docs/', 'changelog/']) {
    const menu = html(route + 'index.html').match(/<nav id="products"[\s\S]*?<\/nav>/)?.[0];
    assert.ok(menu, route);
    assert.ok(menu.includes('href="' + base + '" aria-current="true"'));
    for (const product of ['synod', 'synapse', 'rdt']) {
      const url = 'https://' + product + '.lockertools.org/';
      if (product !== 'synapse') assert.ok(menu.includes('href="' + url + '"'));
    }
    assert.ok(menu.includes('https://lockertools.org/products/'));
  }
});

test('exact search results lead to published pages and anchors', () => {
  const data = html('docs/index.html').match(/data-matches="([^"]+)"/)[1];
  const matches = new Map(JSON.parse(data.replaceAll('&quot;', '"')));
  assert.equal(matches.get('quick start'), 'docs/');
  assert.equal(matches.get('synapse_inspect'), 'docs/tools/#synapse_inspect');
  for (const [query, url] of matches) {
    const [page, anchor] = url.split('#');
    const content = html(page + 'index.html');
    if (anchor) assert.ok(content.includes('id="' + anchor + '"'), query + ' → ' + url);
  }
});

test('the overview, changelog and guides share the Character cover with page-specific metadata', () => {
  const cover = readFileSync('../assets/brand/synapse-social-dark.png');
  for (const file of readdirSync('dist', { recursive: true })) {
    const route = file.replaceAll('\\', '/');
    if (route !== 'index.html' && !(/^(docs|changelog)\//.test(route) && route.endsWith('/index.html'))) continue;
    const page = html(file);
    const entries = [...page.matchAll(/<meta (?:name|property)="([^"]+)" content="([^"]*)"/g)];
    const meta = key => {
      const tags = entries.filter(([, name]) => name === key);
      assert.equal(tags.length, 1, file + ' must have one ' + key);
      return tags[0][2];
    };
    assert.equal(meta('og:type'), file === 'index.html' ? 'website' : 'article');
    assert.equal(meta('og:url'), new URL(base + route.replace(/index\.html$/, ''), origin).href);
    assert.ok(page.includes('<title>' + meta('og:title')));
    assert.ok(meta('og:description') && meta('og:image:alt'));
    assert.equal(meta('twitter:card'), 'summary_large_image');
    assert.equal(meta('og:image:width'), '1280');
    assert.equal(meta('og:image:height'), '640');
    const image = new URL(meta('og:image'));
    assert.equal(image.origin, new URL(origin).origin);
    assert.ok(image.pathname.startsWith(base));
    assert.deepEqual(readFileSync('dist/' + image.pathname.slice(base.length)), cover);
  }
});

function assertLocalLinks(directory, siteBase = base) {
  const readPage = file => readFileSync(join(directory, file), 'utf8');
  for (const file of readdirSync(directory, { recursive: true }).filter(f => f.endsWith('.html'))) {
    const page = new URL(siteBase + file, origin);
    for (const [, ref] of readPage(file).matchAll(/\b(?:href|src)="([^"]+)"/g)) {
      const url = new URL(ref, page);
      if (url.origin !== page.origin) continue;
      assert.ok(url.pathname.startsWith(siteBase), file + ' escapes the base with ' + ref);
      // Starlight canonicalizes the Pages error document to /404/.
      if (file === '404.html' && ref === new URL(siteBase + '404/', origin).href) continue;
      const target = url.pathname.slice(siteBase.length).replace(/\/$/, '/index.html') || 'index.html';
      assert.ok(existsSync(join(directory, target)), file + ' links to missing ' + ref);
      if (url.hash) {
        const id = decodeURIComponent(url.hash.slice(1));
        assert.ok(readPage(target).includes('id="' + id + '"'), file + ' links to missing ' + ref);
      }
    }
  }
}

test('local pages, fragments and assets resolve inside the deployment base', () => {
  assertLocalLinks('dist');
});

test('the local link check catches missing pages and fragments', t => {
  const directory = mkdtempSync(join(tmpdir(), 'synapse-links-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const index = join(directory, 'index.html');
  writeFileSync(index, '<a href="/project/#guide">Guide</a>');
  assert.throws(() => assertLocalLinks(directory, '/project/'), /links to missing \/project\/#guide/);
  writeFileSync(index, '<a href="/project/#guide">Guide</a><h1 id="guide">Guide</h1>');
  assertLocalLinks(directory, '/project/');
  writeFileSync(index, '<a href="/project/missing/">Missing page</a>');
  assert.throws(() => assertLocalLinks(directory, '/project/'), /links to missing \/project\/missing\//);
});

test('all guides retain a single title and their old entry points', () => {
  for (const file of readdirSync('../docs', { recursive: true }).filter(name => name.endsWith('.md') && name !== 'index.md')) {
    const slug = file.slice(0, -3);
    const page = html('docs/' + slug + '/index.html');
    assert.equal(page.match(/<h1\b/g)?.length, 1, file);
    const legacy = html(slug + '.html');
    assert.ok(legacy.includes('href="' + base + 'docs/' + slug + '/"'), file);
    assert.ok(legacy.includes('location.hash'), file);
  }
  assert.ok(html('docs/index.html').includes('id="get-started-with-codex"'));
  const repo = 'https://github.com/Locker-Room-Tools/synapse/blob/main/';
  assert.ok(html('docs/research/inspection/index.html').includes(repo + 'research/inspect_replay.py'));
  assert.ok(html('docs/installation/index.html').includes(repo + 'research/navigation/NATIVE-0.9-110.md#codex-readiness'));
  const architecture = html('docs/architecture/index.html');
  assert.ok(architecture.includes(repo + 'backends/go/main.go'));
  assert.ok(architecture.includes(repo + 'src/synapse/core/semantics/lsp.py'));
});

test('the architecture guide connects navigation, trust and host-only lookups', () => {
  assert.ok(html('index.html').includes('href="' + base + 'docs/architecture/"'));
  const page = html('docs/architecture/index.html');
  const flow = page.match(/<div id="architecture-flow">([\s\S]*?)<\/div>/)?.[1];
  assert.ok(flow);
  assert.equal(flow.match(/<li>/g)?.length, 3);
  for (const tool of ['synapse_orient', 'synapse_inspect']) {
    assert.ok(flow.includes('href="' + base + 'docs/tools/#' + tool + '"'));
  }
  for (const anchor of ['semantic-backend-architecture', 'initial-backend-contract',
    'admission-and-fallback', 'jvm-lookups-for-python-hosts']) {
    assert.ok(page.includes('id="' + anchor + '"'), anchor);
  }
  const overview = page.slice(page.indexOf('<div id="architecture-flow">'), page.indexOf('id="initial-backend-contract"'));
  assert.doesNotMatch(overview, /blob\/main\/research\//);
  for (const name of ['SYNAPSE_TRUSTED_WORKSPACE', 'inspect_java_call_target', 'inspect_kotlin_java_call_target']) {
    assert.ok(overview.includes(name), name);
  }
  const repo = 'https://github.com/Locker-Room-Tools/synapse/blob/main/';
  for (const [, href] of page.matchAll(/href="([^"]+)"/g)) {
    if (href.startsWith(repo)) assert.ok(existsSync('../' + href.slice(repo.length).split('#')[0]), href);
  }
});

test('both Observatory scenes and all three call views ship on the overview', () => {
  const overview = html('index.html');
  for (const theme of ['light', 'dark']) assert.ok(overview.includes(base + 'star-observatory-' + theme + '.png'));
  for (const label of ['Definition', 'Caller', 'Callee']) assert.ok(overview.includes('aria-controls="' + label + '"'));
});

test('Journal and Timeline link to the same published releases', () => {
  const versions = JSON.parse(readFileSync('.releases.json', 'utf8'));
  const published = versions.filter(item => !item.prerelease)
    .sort((a, b) => b.published.localeCompare(a.published));
  const links = page => [...page.matchAll(/href="[^"]*\/changelog\/release\/([^/"]+)\/"/g)].map(m => m[1]);
  const home = html('index.html');
  assert.ok(home.includes('href="' + base + 'changelog/"'));
  assert.deepEqual(links(home), published.slice(0, 3).map(item => item.tag));
  assert.equal(home.includes('class="feature illustrated"'), existsSync('src/art/' + published[0].tag + '.astro'));

  function timeline(prefix) {
    const tags = [];
    for (let page = 1; ; page++) {
      const file = 'changelog/' + prefix + (page > 1 ? page + '/' : '') + 'index.html';
      if (!existsSync('dist/' + file)) break;
      const content = html(file);
      assert.doesNotMatch(content, /<p[^>]*>\s*<\/p>/);
      const entries = links(content);
      assert.ok(entries.length > 0 && entries.length <= 3);
      tags.push(...entries);
    }
    assert.equal(new Set(tags).size, tags.length);
    return tags;
  }
  const stable = timeline('');
  const all = versions.some(v => v.prerelease) ? timeline('all/') : stable;
  for (const { tag, prerelease } of versions) {
    assert.equal(stable.includes(tag), !prerelease, tag);
    assert.ok(all.includes(tag), tag);
    assert.ok(html('changelog/release/' + tag + '/index.html').includes('/releases/tag/' + tag + '"'));
  }
  assert.deepEqual(all.sort(), readdirSync('dist/changelog/release').sort());
});

test('historical versions keep their source and Unreleased stays private', () => {
  assert.match(html('changelog/release/v0.5.1/index.html'), /\/blob\/main\/CHANGELOG\.md/);
  assert.ok(!existsSync('dist/changelog/release/vUnreleased'));
});
