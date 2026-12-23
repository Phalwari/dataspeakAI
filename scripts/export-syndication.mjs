import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { build } from "vite";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR = path.resolve(__dirname, "..");
const SSR_OUT_DIR = path.join(ROOT_DIR, ".syndication-ssr");
const OUT_DIR = path.join(ROOT_DIR, "docs", "seo", "syndication");
const CANONICAL_ORIGIN = "https://www.dataspeak.live";

function buildArticleBodyMarkdown(post) {
  const lines = [post.excerpt, ""];
  for (const section of post.sections) {
    lines.push(`## ${section.heading}`, "");
    for (const p of section.paragraphs) {
      lines.push(p, "");
    }
    if (section.code) {
      lines.push(
        `*Source: \`${section.code.filename}\`*`,
        "",
        `\`\`\`${section.code.language}`,
        section.code.snippet,
        "```",
        ""
      );
    }
  }
  lines.push("## Key Technical Questions", "");
  for (const qa of post.geoQaBlocks) {
    lines.push(`### ${qa.question}`, "", qa.answer, "");
  }
  lines.push("---", "");
  lines.push(
    `*Originally published on the [DataSpeakAI Engineering Blog](${CANONICAL_ORIGIN}${post.path}).*`,
    ""
  );
  return lines.join("\n");
}

function buildDevToDraft(post) {
  const tags = post.tags.slice(0, 4).join(", ");
  return [
    "---",
    `title: "${post.title}"`,
    "published: false",
    `description: "${post.metaDescription}"`,
    `tags: ${tags}`,
    `canonical_url: ${CANONICAL_ORIGIN}${post.path}`,
    "---",
    "",
    buildArticleBodyMarkdown(post),
  ].join("\n");
}

function buildHashnodeDraft(post) {
  const tags = post.tags.map((t) => `"${t}"`).join(", ");
  return [
    "---",
    `title: "${post.title}"`,
    `slug: "${post.slug}"`,
    `subtitle: "${post.excerpt}"`,
    `canonical_url: ${CANONICAL_ORIGIN}${post.path}`,
    `tags: [${tags}]`,
    "---",
    "",
    buildArticleBodyMarkdown(post),
  ].join("\n");
}

function buildMediumDraft(post) {
  return [
    "---",
    `title: "${post.title}"`,
    `canonical_url: ${CANONICAL_ORIGIN}${post.path}`,
    "import_note: Use Medium Story -> Import a story with the canonical_url above.",
    "---",
    "",
    `# ${post.title}`,
    "",
    buildArticleBodyMarkdown(post),
  ].join("\n");
}

function buildChecklist(posts) {
  const rows = posts.map(
    (p) =>
      `| ${p.shortTitle} | ${CANONICAL_ORIGIN}${p.path} | [ ] Indexed | [ ] Dev.to | [ ] Hashnode | [ ] Medium |`
  );
  return [
    "# Canonical Syndication Checklist (48–72h Post-Indexing)",
    "",
    "Wait until Google Search Console confirms the canonical `https://www.dataspeak.live/blog/<slug>` URL is indexed (typically 48–72 hours after deploy) before cross-posting.",
    "",
    "1. Confirm HTTP `200` and `<link rel=\"canonical\">` on the live URL.",
    "2. Paste the matching draft from `docs/seo/syndication/<slug>/`.",
    "3. Keep `canonical_url` pointed verbatim at `https://www.dataspeak.live/blog/<slug>`.",
    "4. Do **not** publish before Google indexes the primary URL.",
    "",
    "| Article | Canonical URL | GSC Indexed | Dev.to | Hashnode | Medium |",
    "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ...rows,
    "",
  ].join("\n");
}

async function main() {
  try {
    await build({
      root: ROOT_DIR,
      logLevel: "warn",
      build: {
        ssr: path.join(ROOT_DIR, "src", "app", "content", "blog", "index.ts"),
        outDir: SSR_OUT_DIR,
        emptyOutDir: true,
        rollupOptions: {
          output: {
            format: "esm",
            entryFileNames: "blog-index.mjs",
          },
        },
      },
    });

    const entryUrl = pathToFileURL(path.join(SSR_OUT_DIR, "blog-index.mjs")).href;
    const mod = await import(entryUrl);
    const posts = mod.BLOG_POSTS ?? [];
    if (!Array.isArray(posts) || posts.length === 0) {
      throw new Error("BLOG_POSTS export missing or empty.");
    }

    fs.mkdirSync(OUT_DIR, { recursive: true });
    for (const post of posts) {
      const dir = path.join(OUT_DIR, post.slug);
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(path.join(dir, "devto.md"), buildDevToDraft(post), "utf-8");
      fs.writeFileSync(path.join(dir, "hashnode.md"), buildHashnodeDraft(post), "utf-8");
      fs.writeFileSync(path.join(dir, "medium.md"), buildMediumDraft(post), "utf-8");
      console.log(`[syndication] exported ${post.slug} -> devto.md, hashnode.md, medium.md`);
    }

    fs.writeFileSync(path.join(OUT_DIR, "CHECKLIST.md"), buildChecklist(posts), "utf-8");
    console.log(`[syndication] wrote CHECKLIST.md (${posts.length} article(s))`);
  } finally {
    fs.rmSync(SSR_OUT_DIR, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error("[syndication] Failed:", err);
  process.exit(1);
});
