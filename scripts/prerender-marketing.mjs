import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { build } from "vite";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR = path.resolve(__dirname, "..");
const DIST_DIR = path.join(ROOT_DIR, "dist");
const SSR_OUT_DIR = path.join(ROOT_DIR, ".prerender-ssr");

const HEAD_START = "<!-- seo-head:start -->";
const HEAD_END = "<!-- seo-head:end -->";
const ROOT_DIV = '<div id="root"></div>';

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function escapeXml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&apos;");
}

function buildHeadBlock({ meta, jsonLd, resolveCanonicalUrl, resolveOgImageUrl }) {
  const canonicalUrl = resolveCanonicalUrl(meta.canonicalPath);
  const ogImageUrl = resolveOgImageUrl(meta.ogImage);
  const robots = meta.indexable ? "index, follow" : "noindex, nofollow";

  const lines = [
    HEAD_START,
    `    <title>${escapeHtml(meta.title)}</title>`,
    `    <meta name="description" content="${escapeHtml(meta.description)}" />`,
    `    <meta name="robots" content="${robots}" />`,
    `    <link rel="canonical" href="${escapeHtml(canonicalUrl)}" />`,
    `    <meta property="og:title" content="${escapeHtml(meta.title)}" />`,
    `    <meta property="og:description" content="${escapeHtml(meta.description)}" />`,
    `    <meta property="og:url" content="${escapeHtml(canonicalUrl)}" />`,
    `    <meta property="og:image" content="${escapeHtml(ogImageUrl)}" />`,
    `    <meta property="og:type" content="website" />`,
    `    <meta property="og:site_name" content="DataSpeakAI" />`,
    `    <meta name="twitter:card" content="summary_large_image" />`,
    `    <meta name="twitter:title" content="${escapeHtml(meta.title)}" />`,
    `    <meta name="twitter:description" content="${escapeHtml(meta.description)}" />`,
    `    <meta name="twitter:image" content="${escapeHtml(ogImageUrl)}" />`,
  ];

  for (const block of jsonLd) {
    const json = JSON.stringify(block).replaceAll("</script>", "<\\/script>");
    lines.push(`    <script type="application/ld+json">${json}</script>`);
  }

  lines.push(`    ${HEAD_END}`);
  return lines.join("\n");
}

function replaceSeoHead(template, headBlock) {
  const startIdx = template.indexOf(HEAD_START);
  const endIdx = template.indexOf(HEAD_END);
  if (startIdx === -1 || endIdx === -1 || endIdx < startIdx) {
    throw new Error(`dist/index.html is missing ${HEAD_START} / ${HEAD_END} markers`);
  }
  return template.slice(0, startIdx) + headBlock + template.slice(endIdx + HEAD_END.length);
}

function routeOutputPath(routePath) {
  if (routePath === "/") {
    return path.join(DIST_DIR, "index.html");
  }
  const clean = routePath.replace(/^\/+|\/+$/g, "");
  return path.join(DIST_DIR, clean, "index.html");
}

function buildSitemapXml(indexableRoutes, resolveCanonicalUrl) {
  const urls = indexableRoutes.map((route) => {
    const loc = escapeXml(resolveCanonicalUrl(route.canonicalPath));
    const lines = ["  <url>", `    <loc>${loc}</loc>`];
    if (route.lastmod) lines.push(`    <lastmod>${escapeXml(route.lastmod)}</lastmod>`);
    if (route.changefreq) lines.push(`    <changefreq>${escapeXml(route.changefreq)}</changefreq>`);
    if (typeof route.priority === "number") lines.push(`    <priority>${route.priority.toFixed(1)}</priority>`);
    lines.push("  </url>");
    return lines.join("\n");
  });

  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...urls,
    "</urlset>",
    "",
  ].join("\n");
}

function buildRssXml(posts, resolveCanonicalUrl) {
  const items = posts.map((post) => {
    const link = escapeXml(resolveCanonicalUrl(post.path));
    const pubDate = new Date(`${post.publishedAt}T00:00:00Z`).toUTCString();
    return [
      "    <item>",
      `      <title>${escapeXml(post.title)}</title>`,
      `      <link>${link}</link>`,
      `      <guid isPermaLink="true">${link}</guid>`,
      `      <description>${escapeXml(post.metaDescription)}</description>`,
      `      <pubDate>${escapeXml(pubDate)}</pubDate>`,
      `      <category>${escapeXml(post.category)}</category>`,
      "    </item>",
    ].join("\n");
  });

  const channelLink = escapeXml(resolveCanonicalUrl("/blog"));
  const selfLink = escapeXml(resolveCanonicalUrl("/rss.xml"));
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
    "  <channel>",
    "    <title>DataSpeakAI Engineering Blog</title>",
    `    <link>${channelLink}</link>`,
    "    <description>Code-grounded engineering deep-dives on sqlglot AST safety, Hybrid FAISS + BM25 RAG, lightweight widgets, and fail-closed citations.</description>",
    "    <language>en-us</language>",
    `    <atom:link href="${selfLink}" rel="self" type="application/rss+xml" />`,
    ...items,
    "  </channel>",
    "</rss>",
    "",
  ].join("\n");
}

async function main() {
  const baseIndexPath = path.join(DIST_DIR, "index.html");
  if (!fs.existsSync(baseIndexPath)) {
    throw new Error("dist/index.html not found; run vite build before prerendering.");
  }

  const baseTemplate = fs.readFileSync(baseIndexPath, "utf-8");
  if (!baseTemplate.includes(ROOT_DIV)) {
    throw new Error(`dist/index.html is missing expected ${ROOT_DIV} placeholder.`);
  }

  try {
    await build({
      root: ROOT_DIR,
      logLevel: "warn",
      build: {
        ssr: path.join(ROOT_DIR, "src", "entry-prerender.tsx"),
        outDir: SSR_OUT_DIR,
        emptyOutDir: true,
        rollupOptions: {
          output: {
            format: "esm",
            entryFileNames: "entry-prerender.mjs",
          },
        },
      },
    });

    const entryUrl = pathToFileURL(path.join(SSR_OUT_DIR, "entry-prerender.mjs")).href;
    const ssrModule = await import(entryUrl);
    const {
      renderMarketingRoute,
      getIndexableRoutes,
      getNoindexShellRoutes,
      getBlogPostsForRss,
      resolveCanonicalUrl,
      resolveOgImageUrl,
    } = ssrModule;

    const indexableRoutes = getIndexableRoutes();
    for (const route of indexableRoutes) {
      const { html, meta, jsonLd } = renderMarketingRoute(route.path);
      if (!/<h1\b[^>]*>[\s\S]*?<\/h1>/i.test(html)) {
        throw new Error(`Prerendered HTML for ${route.path} is missing a non-empty <h1>`);
      }

      const headBlock = buildHeadBlock({
        meta,
        jsonLd,
        resolveCanonicalUrl,
        resolveOgImageUrl,
      });
      const finalHtml = replaceSeoHead(baseTemplate, headBlock).replace(
        ROOT_DIV,
        `<div id="root">${html}</div>`
      );
      const outPath = routeOutputPath(route.path);
      fs.mkdirSync(path.dirname(outPath), { recursive: true });
      fs.writeFileSync(outPath, finalHtml, "utf-8");
      console.log(`[prerender] ${route.path} -> ${path.relative(ROOT_DIR, outPath)}`);
    }

    const noindexRoutes = getNoindexShellRoutes();
    for (const route of noindexRoutes) {
      const headBlock = buildHeadBlock({
        meta: route,
        jsonLd: [],
        resolveCanonicalUrl,
        resolveOgImageUrl,
      });
      const shellHtml = replaceSeoHead(baseTemplate, headBlock);
      const outPath = routeOutputPath(route.path);
      fs.mkdirSync(path.dirname(outPath), { recursive: true });
      fs.writeFileSync(outPath, shellHtml, "utf-8");
      console.log(`[prerender:noindex] ${route.path} -> ${path.relative(ROOT_DIR, outPath)}`);
    }

    const sitemapXml = buildSitemapXml(indexableRoutes, resolveCanonicalUrl);
    const sitemapPath = path.join(DIST_DIR, "sitemap.xml");
    fs.writeFileSync(sitemapPath, sitemapXml, "utf-8");
    console.log(`[prerender] sitemap.xml (${indexableRoutes.length} URL(s)) -> dist/sitemap.xml`);

    const blogPosts = getBlogPostsForRss();
    const rssXml = buildRssXml(blogPosts, resolveCanonicalUrl);
    const rssPath = path.join(DIST_DIR, "rss.xml");
    fs.writeFileSync(rssPath, rssXml, "utf-8");
    console.log(`[prerender] rss.xml (${blogPosts.length} item(s)) -> dist/rss.xml`);
  } finally {
    fs.rmSync(SSR_OUT_DIR, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error("[prerender] Failed:", err);
  process.exit(1);
});
