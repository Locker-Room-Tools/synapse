import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import { satteri } from '@astrojs/markdown-satteri';

const base = (process.env.SITE_BASE || '/').replace(/\/$/, '') + '/';
const repo = 'https://github.com/Locker-Room-Tools/synapse';
const repoRoot = new URL('../', import.meta.url).pathname;
const docsRoot = repoRoot + 'docs/';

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
    if (!ctx.fileURL?.pathname.startsWith(docsRoot) || /^(?:[a-z][a-z\d+.-]*:|[/?#]|$)/i.test(node.url)) return;

    const target = new URL(node.url, ctx.fileURL);
    const suffix = target.search + target.hash;
    if (target.pathname.startsWith(docsRoot) && target.pathname.endsWith('.md')) {
      const slug = target.pathname.slice(docsRoot.length, -3);
      ctx.setField(node, 'url', base + 'docs/' + (slug === 'index' ? '' : slug + '/') + suffix);
    } else if (target.pathname.startsWith(repoRoot)) {
      ctx.setField(node, 'url', repo + '/blob/main/' + target.pathname.slice(repoRoot.length) + suffix);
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
        { label: 'Concepts and architecture', items: ['docs/architecture', 'docs/provider-lifecycle', 'docs/adrs/README'] },
        { label: 'Reference', items: ['docs/tools', 'docs/language-support', 'docs/provider-troubleshooting'] },
        { label: 'Contributing', items: ['docs/project-structure', 'docs/extensions', 'docs/provider-onboarding'] },
        { label: 'Research', collapsed: true, items: [
          'docs/research/inspection', 'docs/research/lazy-lookup', 'docs/research/large-lookup',
          'docs/research/python-imports', 'docs/research/registrations',
        ] },
      ],
    }),
  ],
});
