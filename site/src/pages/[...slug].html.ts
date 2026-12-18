import { getCollection } from 'astro:content';
import type { APIRoute } from 'astro';

export async function getStaticPaths() {
  const guides = await getCollection('docs', page => page.id.startsWith('docs/'));
  return guides.map(page => ({ params: { slug: page.id.slice(5) } }));
}

// Old GitHub Pages links include .html and often a heading fragment.
export const GET: APIRoute = ({ params }) => {
  const href = import.meta.env.BASE_URL + 'docs/' + params.slug!.split('/').map(encodeURIComponent).join('/') + '/';
  return new Response(`<!doctype html><html lang="en"><meta charset="utf-8">
    <title>Synapse documentation</title>
    <link rel="canonical" href="${href}">
    <a href="${href}">Continue to the guide</a>
    <script>location.replace(document.querySelector('a').href + location.search + location.hash)</script>
    <noscript><meta http-equiv="refresh" content="0;url=${href}"></noscript></html>`);
};
