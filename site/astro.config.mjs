import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import { satteri } from '@astrojs/markdown-satteri';

const base = (process.env.SITE_BASE || '/').replace(/\/$/, '') + '/';
const repo = 'https://github.com/Locker-Room-Tools/synapse';

// Keep repository-relative links usable both on GitHub and on Pages.
const guideLinks = {
  name: 'synapse-guides',
  heading(node, ctx) {
    if (node.depth !== 1) return;
    // Starlight supplies the title. Keep the old GitHub Pages fragment.
    const id = ctx.textContent(node).toLowerCase().replace(/[^a-z0-9]+/g, '-');
    return { type: 'html', value: '<span id="' + id + '"></span>' };
  },
  link(node, ctx) {
    if (node.url.startsWith('../../') || /^\.\.\/(backends|research|src)\//.test(node.url)) {
      ctx.setField(node, 'url', repo + '/blob/main/' + node.url.replace(/^(\.\.\/){1,2}/, ''));
      return;
    }
    const match = node.url.match(/^((?:\.\.\/)?[\w-]+)\.md(#.*)?$/);
    if (match) {
      // The collection index is already at /docs/. Each guide adds a directory.
      const slug = match[1];
      const root = ['index', 'installation', 'tools', 'architecture', 'provider-troubleshooting'].includes(slug)
        ? base + 'docs/' : '../';
      ctx.setField(node, 'url', root + (slug === 'index' ? '' : slug + '/') + (match[2] || ''));
    }
  },
};

export default defineConfig({
  site: process.env.SITE_ORIGIN || 'https://synapse.lockertools.org',
  base,
  trailingSlash: 'always',
  devToolbar: { enabled: false },
  markdown: { processor: satteri({ mdastPlugins: [guideLinks] }) },
  integrations: [
    starlight({
      title: 'Synapse',
      markdown: { processedDirs: ['../docs'] },
      description: 'Explore the design and evaluation of Synapse, a local code index for AI agents.',
      favicon: '/assets/synapse-logo.svg',
      social: [{ icon: 'github', label: 'GitHub', href: repo }],
      customCss: ['./src/theme.css', './src/docs.css'],
      pagefind: {
        ranking: { metaWeights: { title: 12 }, termSimilarity: 15 },
      },
      components: {
        Header: './src/DocsHeader.astro',
        PageTitle: './src/DocsTitle.astro',
        MobileMenuFooter: './src/DocsFooter.astro',
        Head: './src/Head.astro',
        SiteTitle: './src/Brand.astro',
        ThemeProvider: '@locker-room-tools/web-kit/ThemeProvider.astro',
        ThemeSelect: '@locker-room-tools/web-kit/ThemeButton.astro',
      },
      sidebar: [
        { label: 'Getting started', items: ['docs', 'docs/installation'] },
        { label: 'Reference', items: ['docs/tools', 'docs/language-support', 'docs/architecture', 'docs/provider-lifecycle', 'docs/provider-troubleshooting', 'docs/provider-onboarding', 'docs/extensions', 'docs/adrs/README'] },
        { label: 'Research', collapsed: true, items: [
          'docs/research/inspection', 'docs/research/lazy-lookup', 'docs/research/large-lookup',
          'docs/research/python-imports', 'docs/research/registrations',
        ] },
      ],
    }),
  ],
});
