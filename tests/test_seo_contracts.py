"""SEO-0.1-A Automated SEO/GEO Contract Validators & Baseline Probes.

Reusable offline validators enforce DataSpeakAI's Technical SEO, structured-data
(/seo skill rules), GEO/AI search readiness, public/ hygiene, and widget backlink
contracts across SEO-0 through SEO-5.

Note: Baseline probes for SEO-I01..SEO-I04 deterministically reproduce the
pre-SEO-1 state and will be flipped to pass-state assertions when SEO-1 lands.
"""

from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET

import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL_ORIGIN = "https://www.dataspeak.live"
LEGACY_WIDGET_URL = "https://dataspeak.ai"
LEGACY_VERCEL_HOST = "dataspeak-ai.vercel.app"

TITLE_MIN_LEN = 50
TITLE_MAX_LEN = 60
DESCRIPTION_MIN_LEN = 140
DESCRIPTION_MAX_LEN = 160

REQUIRED_AI_AND_SEARCH_BOTS = (
    "Googlebot",
    "Bingbot",
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "PerplexityBot",
    "Applebot-Extended",
)

DISALLOWED_PRIVATE_PREFIXES = (
    "/dashboard/",
    "/platform/",
    "/admin/",
    "/login",
    "/signup",
    "/forgot-password",
    "/verify-email",
    "/checkout/",
    "/api/",
)

BANNED_COMMERCIAL_SCHEMA_TYPES = {"FAQPage", "HowTo"}

LEAKED_PUBLIC_FILES = (
    "CSV_ANALYTICS_UNIT_TESTING.md",
    "dashboards-5-domains.html",
    "external-website-demo.html",
)

REQUIRED_OG_TAGS = ("og:title", "og:description", "og:url", "og:image", "og:type")
REQUIRED_TWITTER_TAGS = ("twitter:card", "twitter:title", "twitter:description", "twitter:image")


class _SeoHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.title_parts: list[str] = []
        self.in_h1 = False
        self.current_h1_parts: list[str] = []
        self.h1_texts: list[str] = []
        self.in_jsonld = False
        self.current_jsonld_parts: list[str] = []
        self.jsonld_blocks: list[str] = []
        self.meta_name: dict[str, str] = {}
        self.meta_property: dict[str, str] = {}
        self.canonical_hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t == "title":
            self.in_title = True
        elif t == "h1":
            self.in_h1 = True
            self.current_h1_parts = []
        elif t == "meta":
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            content = attr_map.get("content", "")
            if name:
                self.meta_name[name] = content
            if prop:
                self.meta_property[prop] = content
        elif t == "link":
            rels = [r.lower() for r in attr_map.get("rel", "").split()]
            if "canonical" in rels and attr_map.get("href"):
                self.canonical_hrefs.append(attr_map["href"])
        elif t == "script" and attr_map.get("type", "").lower() == "application/ld+json":
            self.in_jsonld = True
            self.current_jsonld_parts = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t == "h1" and self.in_h1:
            self.in_h1 = False
            self.h1_texts.append("".join(self.current_h1_parts).strip())
        elif t == "script" and self.in_jsonld:
            self.in_jsonld = False
            self.jsonld_blocks.append("".join(self.current_jsonld_parts).strip())

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if self.in_h1:
            self.current_h1_parts.append(data)
        if self.in_jsonld:
            self.current_jsonld_parts.append(data)


def _collect_schema_types(node: Any) -> list[str]:
    types: list[str] = []
    if isinstance(node, dict):
        raw_type = node.get("@type")
        if isinstance(raw_type, str):
            types.append(raw_type)
        elif isinstance(raw_type, list):
            types.extend(item for item in raw_type if isinstance(item, str))
        for value in node.values():
            types.extend(_collect_schema_types(value))
    elif isinstance(node, list):
        for item in node:
            types.extend(_collect_schema_types(item))
    return types


def validate_public_dir_hygiene(public_dir: Path) -> list[str]:
    violations: list[str] = []
    if not public_dir.exists():
        return [f"Missing public directory: {public_dir}"]
    for path in sorted(public_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(public_dir).as_posix()
        if path.suffix.lower() == ".md":
            violations.append(f"Markdown doc exposed in public/: {rel}")
        if path.name in LEAKED_PUBLIC_FILES:
            violations.append(f"Internal/demo file exposed in public/: {rel}")
    return violations


def validate_robots_txt(text: str) -> list[str]:
    violations: list[str] = []
    if f"Sitemap: {CANONICAL_ORIGIN}/sitemap.xml" not in text:
        violations.append(f"Missing Sitemap directive pointing to {CANONICAL_ORIGIN}/sitemap.xml")

    groups: dict[str, list[tuple[str, str]]] = {}
    current_agents: list[str] = []
    saw_rule = False
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        key_l = key.lower()
        if key_l == "user-agent":
            if saw_rule:
                current_agents = []
                saw_rule = False
            current_agents.append(value)
            groups.setdefault(value, [])
        elif key_l in ("allow", "disallow") and current_agents:
            saw_rule = True
            for agent in current_agents:
                groups.setdefault(agent, []).append((key_l, value))

    wildcard_disallows = {val for directive, val in groups.get("*", []) if directive == "disallow"}
    for prefix in DISALLOWED_PRIVATE_PREFIXES:
        if prefix not in wildcard_disallows:
            violations.append(f"Missing Disallow rule for private prefix '{prefix}' under User-agent: *")

    for bot in REQUIRED_AI_AND_SEARCH_BOTS:
        rules = groups.get(bot, [])
        has_blanket_disallow = any(d == "disallow" and v == "/" for d, v in rules)
        has_public_allow = any(d == "allow" and v == "/" for d, v in rules)
        if has_blanket_disallow and not has_public_allow:
            violations.append(f"Required crawler '{bot}' is blanket-blocked in robots.txt")

    return violations


def validate_llms_txt(text: str) -> list[str]:
    violations: list[str] = []
    lines = [line.strip() for line in text.splitlines()]
    if not any(line.startswith("# ") and len(line) > 2 for line in lines):
        violations.append("llms.txt missing '# <Title>' H1 heading")
    if not any(line.startswith("> ") and len(line) > 2 for line in lines):
        violations.append("llms.txt missing '> <Summary>' blockquote")
    if not any(line.startswith("## ") and len(line) > 3 for line in lines):
        violations.append("llms.txt missing '## <Section>' heading")
    if CANONICAL_ORIGIN not in text:
        violations.append(f"llms.txt missing canonical origin {CANONICAL_ORIGIN}")
    if LEGACY_VERCEL_HOST in text:
        violations.append(f"llms.txt references legacy host {LEGACY_VERCEL_HOST}")
    if re.search(r"https://dataspeak\.ai(?:/|\b)", text):
        violations.append(f"llms.txt references legacy domain {LEGACY_WIDGET_URL}")
    return violations


def validate_sitemap_xml(xml_text: str) -> list[str]:
    violations: list[str] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return [f"Invalid sitemap.xml syntax: {exc}"]

    if not root.tag.endswith("urlset"):
        return [f"Expected <urlset> root tag, got <{root.tag}>"]

    locs: list[str] = []
    for elem in root.iter():
        if elem.tag.endswith("loc") and elem.text:
            locs.append(elem.text.strip())

    if not locs:
        return ["sitemap.xml contains zero <loc> entries"]

    seen: set[str] = set()
    for loc in locs:
        if not loc.startswith(CANONICAL_ORIGIN):
            violations.append(f"Non-canonical sitemap URL: {loc}")
        if loc in seen:
            violations.append(f"Duplicate sitemap URL: {loc}")
        seen.add(loc)
        path = loc[len(CANONICAL_ORIGIN):]
        for prefix in DISALLOWED_PRIVATE_PREFIXES:
            if path.startswith(prefix):
                violations.append(f"Private route exposed in sitemap.xml: {loc}")
    return violations


def validate_html_head_and_jsonld(html_text: str, expected_canonical: str | None = None) -> list[str]:
    parser = _SeoHtmlParser()
    parser.feed(html_text)
    violations: list[str] = []

    title = "".join(parser.title_parts).strip()
    if not title:
        violations.append("Missing <title> tag")
    elif not (TITLE_MIN_LEN <= len(title) <= TITLE_MAX_LEN):
        violations.append(f"<title> length {len(title)} outside {TITLE_MIN_LEN}-{TITLE_MAX_LEN}: '{title}'")

    desc = parser.meta_name.get("description", "").strip()
    if not desc:
        violations.append("Missing <meta name='description'>")
    elif not (DESCRIPTION_MIN_LEN <= len(desc) <= DESCRIPTION_MAX_LEN):
        violations.append(
            f"Meta description length {len(desc)} outside {DESCRIPTION_MIN_LEN}-{DESCRIPTION_MAX_LEN}"
        )

    non_empty_h1s = [h for h in parser.h1_texts if h]
    if len(non_empty_h1s) != 1:
        violations.append(f"Expected exactly 1 non-empty <h1>, found {len(non_empty_h1s)}")

    if len(parser.canonical_hrefs) != 1:
        violations.append(f"Expected exactly 1 canonical <link>, found {len(parser.canonical_hrefs)}")
    else:
        canonical = parser.canonical_hrefs[0]
        if not canonical.startswith(CANONICAL_ORIGIN):
            violations.append(f"Canonical URL does not start with {CANONICAL_ORIGIN}: {canonical}")
        if expected_canonical and canonical != expected_canonical:
            violations.append(f"Canonical URL mismatch: expected {expected_canonical}, got {canonical}")

    for tag in REQUIRED_OG_TAGS:
        if not parser.meta_property.get(tag, "").strip():
            violations.append(f"Missing OpenGraph meta tag: {tag}")

    for tag in REQUIRED_TWITTER_TAGS:
        if not parser.meta_name.get(tag, "").strip():
            violations.append(f"Missing Twitter meta tag: {tag}")

    if not parser.jsonld_blocks:
        violations.append("Missing JSON-LD <script type='application/ld+json'>")
    else:
        for idx, raw in enumerate(parser.jsonld_blocks):
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                violations.append(f"Invalid JSON-LD block #{idx}: {exc}")
                continue
            context = data.get("@context", "") if isinstance(data, dict) else ""
            if "schema.org" not in str(context):
                violations.append(f"JSON-LD block #{idx} missing https://schema.org @context")
            found_types = _collect_schema_types(data)
            if not found_types:
                violations.append(f"JSON-LD block #{idx} missing @type")
            for banned in BANNED_COMMERCIAL_SCHEMA_TYPES:
                if banned in found_types:
                    violations.append(f"Banned commercial schema @type '{banned}' found in JSON-LD block #{idx}")

    return violations


def validate_widget_backlink(text: str) -> list[str]:
    violations: list[str] = []
    if re.search(r"https://dataspeak\.ai(?:/|\b)", text):
        violations.append(f"Widget contains legacy backlink {LEGACY_WIDGET_URL}")
    if CANONICAL_ORIGIN not in text:
        violations.append(f"Widget missing canonical backlink {CANONICAL_ORIGIN}")
    return violations


# ---------------------------------------------------------------------------
# Enforced live SEO-0 contracts
# ---------------------------------------------------------------------------


def test_seo_i06_public_directory_contains_no_dev_or_demo_leaks() -> None:
    assert validate_public_dir_hygiene(REPO_ROOT / "public") == []
    for filename in LEAKED_PUBLIC_FILES:
        assert not (REPO_ROOT / "public" / filename).exists(), f"{filename} still in public/"
        assert (REPO_ROOT / "docs" / "testing" / filename).exists(), f"{filename} missing from docs/testing/"


def test_seo_i05_ci_and_env_example_use_canonical_www_marketing_url() -> None:
    workflow = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8"))
    deploy_steps = workflow["jobs"]["deploy-frontend"]["steps"]
    build_step = next(step for step in deploy_steps if step.get("name") == "Build Frontend Bundle")
    marketing_expr = build_step["env"]["VITE_MARKETING_URL"]
    assert f"'{CANONICAL_ORIGIN}'" in marketing_expr

    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert f"VITE_MARKETING_URL={CANONICAL_ORIGIN}" in env_example
    lines = [line.strip() for line in env_example.splitlines()]
    assert "VITE_APP_URL=" in lines
    assert "VITE_MARKETING_URL=" in lines


# ---------------------------------------------------------------------------
# Validator self-tests (SEO-0.1-A-T01 & SEO-0.1-A-T02)
# ---------------------------------------------------------------------------


def _build_compliant_html(jsonld_payload: dict[str, Any] | None = None) -> str:
    payload = jsonld_payload or {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "Organization", "name": "DataSpeakAI", "url": CANONICAL_ORIGIN},
            {"@type": "SoftwareApplication", "name": "DataSpeakAI", "applicationCategory": "BusinessApplication"},
        ],
    }
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <title>DataSpeakAI — Conversational BI, NL-to-SQL &amp; Hybrid RAG</title>
  <meta name="description" content="Query PostgreSQL, MySQL, and PDF documents in plain English with read-only sqlglot AST safety, Hybrid RAG citations, and an embeddable chatbot widget." />
  <link rel="canonical" href="{CANONICAL_ORIGIN}/" />
  <meta property="og:title" content="DataSpeakAI" />
  <meta property="og:description" content="Conversational BI and Hybrid RAG platform." />
  <meta property="og:url" content="{CANONICAL_ORIGIN}/" />
  <meta property="og:image" content="{CANONICAL_ORIGIN}/og/default.png" />
  <meta property="og:type" content="website" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="DataSpeakAI" />
  <meta name="twitter:description" content="Conversational BI and Hybrid RAG platform." />
  <meta name="twitter:image" content="{CANONICAL_ORIGIN}/og/default.png" />
  <script type="application/ld+json">{json.dumps(payload)}</script>
</head>
<body>
  <h1>Ask your databases and documents in plain English</h1>
</body>
</html>"""


def test_html_and_jsonld_validator_accepts_compliant_and_rejects_banned_schema() -> None:
    assert validate_html_head_and_jsonld(_build_compliant_html(), expected_canonical=f"{CANONICAL_ORIGIN}/") == []

    faq_html = _build_compliant_html(
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": []}
    )
    faq_errors = validate_html_head_and_jsonld(faq_html)
    assert any("Banned commercial schema @type 'FAQPage'" in err for err in faq_errors)

    howto_graph_html = _build_compliant_html(
        {"@context": "https://schema.org", "@graph": [{"@type": "HowTo", "name": "Demo"}]}
    )
    howto_errors = validate_html_head_and_jsonld(howto_graph_html)
    assert any("Banned commercial schema @type 'HowTo'" in err for err in howto_errors)


def test_robots_llms_sitemap_and_widget_validators() -> None:
    robots_ok = "\n".join(
        [
            "User-agent: *",
            "Allow: /",
            *[f"Disallow: {p}" for p in DISALLOWED_PRIVATE_PREFIXES],
            *[f"User-agent: {b}\nAllow: /" for b in REQUIRED_AI_AND_SEARCH_BOTS],
            f"Sitemap: {CANONICAL_ORIGIN}/sitemap.xml",
        ]
    )
    assert validate_robots_txt(robots_ok) == []
    assert validate_robots_txt("User-agent: GPTBot\nDisallow: /\n")

    llms_ok = f"# DataSpeakAI\n> Conversational BI platform.\n## Pages\n- [Home]({CANONICAL_ORIGIN}/): Landing page\n"
    assert validate_llms_txt(llms_ok) == []
    assert validate_llms_txt(f"# DataSpeakAI\n> Summary\n## Pages\n{LEGACY_VERCEL_HOST}")

    sitemap_ok = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>{CANONICAL_ORIGIN}/</loc></url>
  <url><loc>{CANONICAL_ORIGIN}/pricing</loc></url>
</urlset>"""
    assert validate_sitemap_xml(sitemap_ok) == []
    assert validate_sitemap_xml(f"<urlset><url><loc>{CANONICAL_ORIGIN}/dashboard/chat</loc></url></urlset>")

    assert validate_widget_backlink(f'<a href="{CANONICAL_ORIGIN}">DataSpeakAI</a>') == []
    assert validate_widget_backlink(f'<a href="{LEGACY_WIDGET_URL}">DataSpeakAI</a>')


# ---------------------------------------------------------------------------
# Enforced live SEO-1 contracts (flipped from SEO-0 baseline probes)
# ---------------------------------------------------------------------------


def test_seo_i01_i02_index_html_and_prerendered_dist_contracts() -> None:
    index_html = (REPO_ROOT / "index.html").read_text(encoding="utf-8")
    violations = validate_html_head_and_jsonld(index_html, expected_canonical=f"{CANONICAL_ORIGIN}/")
    # Source index.html stays an empty <div id="root"></div>; prerender injects <h1> into dist/index.html.
    non_h1_violations = [v for v in violations if "Expected exactly 1 non-empty <h1>" not in v]
    assert non_h1_violations == []

    # Verify OG default image is a valid 1200x630 PNG.
    og_path = REPO_ROOT / "public" / "og" / "default.png"
    assert og_path.is_file(), "public/og/default.png must exist"
    png_bytes = og_path.read_bytes()
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    width = int.from_bytes(png_bytes[16:20], "big")
    height = int.from_bytes(png_bytes[20:24], "big")
    assert (width, height) == (1200, 630), f"Expected 1200x630 OG image, got {width}x{height}"

    # Verify public/_headers preserves caching invariants and security headers.
    headers_text = (REPO_ROOT / "public" / "_headers").read_text(encoding="utf-8")
    assert "Cache-Control: no-cache, no-store, must-revalidate" in headers_text
    assert "Cache-Control: public, max-age=31536000, immutable" in headers_text
    assert "X-Content-Type-Options: nosniff" in headers_text
    assert "Referrer-Policy: strict-origin-when-cross-origin" in headers_text

    # When dist/ has been built, verify full prerendered HTML, auth noindex shells, and sitemap.xml.
    dist_index = REPO_ROOT / "dist" / "index.html"
    if dist_index.is_file():
        dist_html = dist_index.read_text(encoding="utf-8")
        assert validate_html_head_and_jsonld(dist_html, expected_canonical=f"{CANONICAL_ORIGIN}/") == []
        for auth_route in ("login", "signup", "forgot-password", "verify-email"):
            auth_file = REPO_ROOT / "dist" / auth_route / "index.html"
            assert auth_file.is_file(), f"Missing noindex shell for /{auth_route}"
            auth_html = auth_file.read_text(encoding="utf-8")
            assert 'content="noindex, nofollow"' in auth_html
            assert "application/ld+json" not in auth_html


def test_seo_i03_crawl_and_geo_files_enforced() -> None:
    robots_path = REPO_ROOT / "public" / "robots.txt"
    llms_path = REPO_ROOT / "public" / "llms.txt"
    assert robots_path.is_file(), "public/robots.txt must exist"
    assert llms_path.is_file(), "public/llms.txt must exist"

    assert validate_robots_txt(robots_path.read_text(encoding="utf-8")) == []
    assert validate_llms_txt(llms_path.read_text(encoding="utf-8")) == []

    dist_sitemap = REPO_ROOT / "dist" / "sitemap.xml"
    if dist_sitemap.is_file():
        assert validate_sitemap_xml(dist_sitemap.read_text(encoding="utf-8")) == []


def test_seo_i04_widget_backlink_and_ci_build_order_enforced() -> None:
    widget_app = (REPO_ROOT / "src" / "widget" / "ui" / "WidgetApp.tsx").read_text(encoding="utf-8")
    widget_bundle = (REPO_ROOT / "public" / "widget.js").read_text(encoding="utf-8")
    assert validate_widget_backlink(widget_app) == []
    assert validate_widget_backlink(widget_bundle) == []

    workflow_text = (REPO_ROOT / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(workflow_text)
    deploy_steps = workflow["jobs"]["deploy-frontend"]["steps"]
    build_step = next(step for step in deploy_steps if step.get("name") == "Build Frontend Bundle")
    run_lines = [line.strip() for line in build_step["run"].splitlines() if line.strip()]
    assert run_lines.index("npm run build:widget") < run_lines.index("npm run build")

    smoke_step = next(
        step for step in deploy_steps if step.get("name") == "Post-deploy Cloudflare Pages smoke check"
    )
    assert "MARKETING_URL" in smoke_step["env"]
    smoke_run = smoke_step["run"]
    for token in ("/robots.txt", "/sitemap.xml", "/llms.txt", "canonical"):
        assert token in smoke_run


# ---------------------------------------------------------------------------
# Enforced live SEO-2 contracts (GitHub SEO, Vercel noindex, off-site runbooks)
# ---------------------------------------------------------------------------


def test_seo_2_readme_vercel_and_offsite_runbooks() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert CANONICAL_ORIGIN in readme
    assert LEGACY_VERCEL_HOST not in readme
    for keyword in ("NL-to-SQL", "Hybrid RAG", "sqlglot", "PostgreSQL", "Embeddable Chatbot Widget"):
        assert keyword in readme
    for topic in (
        "nl-to-sql",
        "rag",
        "hybrid-search",
        "business-intelligence",
        "sqlglot",
        "conversational-ai",
        "fastapi",
        "react",
        "postgresql",
        "erd",
        "chatbot-widget",
        "analytics",
    ):
        assert topic in readme

    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["git"]["deploymentEnabled"] is False
    header_rules = vercel_cfg.get("headers") or []
    assert any(
        rule.get("source") == "/(.*)"
        and any(
            h.get("key") == "X-Robots-Tag" and h.get("value") == "noindex, nofollow"
            for h in rule.get("headers", [])
        )
        for rule in header_rules
    ), "vercel.json must send X-Robots-Tag: noindex, nofollow on /(.*)"

    runbook_path = REPO_ROOT / "docs" / "seo" / "DOMAIN_AND_SEARCH_CONSOLE_RUNBOOK.md"
    assert runbook_path.is_file()
    runbook = runbook_path.read_text(encoding="utf-8")
    for token in ("301", CANONICAL_ORIGIN, "curl -I", "Google Search Console", "Bing Webmaster Tools", "IndexNow"):
        assert token in runbook

    kit_path = REPO_ROOT / "docs" / "seo" / "DIRECTORY_AND_LAUNCH_KIT.md"
    assert kit_path.is_file()
    kit = kit_path.read_text(encoding="utf-8")
    assert CANONICAL_ORIGIN in kit
    for competitor in ("Julius AI", "Chatbase", "Draxlr", "BlazeSQL"):
        assert competitor in kit
    for platform in (
        "AlternativeTo",
        "SaaSHub",
        "G2",
        "Product Hunt",
        "Peerlist",
        "BetaList",
        "MicroLaunch",
        "There's An AI For That",
        "Toolify",
        "LinkedIn",
        "YouTube",
    ):
        assert platform in kit


# ---------------------------------------------------------------------------
# Enforced live SEO-3 contracts (BoFU pages, Pricing, Security, Use Cases)
# ---------------------------------------------------------------------------

SEO_3_INDEXABLE_ROUTES = (
    "/",
    "/pricing",
    "/security",
    "/alternatives",
    "/alternatives/julius-ai",
    "/alternatives/chatbase",
    "/alternatives/draxlr-blazesql",
    "/chat-with-postgresql",
    "/sql-and-pdf-chatbot",
)


SEO_4_INDEXABLE_ROUTES = (
    "/tools",
    "/tools/sql-safety-checker",
    "/tools/sql-to-erd",
)


SEO_5_INDEXABLE_ROUTES = (
    "/blog",
    "/blog/sqlglot-ast-sql-injection-prevention",
    "/blog/hybrid-faiss-bm25-rrf-cross-encoder-rag",
    "/blog/lightweight-embeddable-ai-chatbot-widget-origin-hmac",
    "/blog/fail-closed-citation-grounding-sql-rag",
)


def test_seo_3_llms_sitemap_and_prerendered_routes() -> None:
    llms_text = (REPO_ROOT / "public" / "llms.txt").read_text(encoding="utf-8")
    for route in (*SEO_3_INDEXABLE_ROUTES, *SEO_4_INDEXABLE_ROUTES, *SEO_5_INDEXABLE_ROUTES):
        expected_url = f"{CANONICAL_ORIGIN}/" if route == "/" else f"{CANONICAL_ORIGIN}{route}"
        assert expected_url in llms_text, f"public/llms.txt missing live SEO URL: {expected_url}"

    # Verify /tools (SEO-4) and /blog (SEO-5) are both linked in MarketingLayout and LandingPage
    marketing_layout = (REPO_ROOT / "src" / "app" / "components" / "marketing" / "MarketingLayout.tsx").read_text(
        encoding="utf-8"
    )
    landing_page = (REPO_ROOT / "src" / "app" / "pages" / "LandingPage.tsx").read_text(encoding="utf-8")
    for src, name in ((marketing_layout, "MarketingLayout.tsx"), (landing_page, "LandingPage.tsx")):
        assert 'to="/tools"' in src, f"{name} must link to /tools in SEO-4"
        assert 'to="/blog"' in src, f"{name} must link to /blog in SEO-5"

    # Zero Three.js / Recharts / dashboard imports in MarketingLayout
    for forbidden in ("three", "recharts", "DashboardLayout", "landing3d", "@xyflow/react"):
        assert forbidden not in marketing_layout, f"MarketingLayout must not import {forbidden}"

    dist_index = REPO_ROOT / "dist" / "index.html"
    if not dist_index.is_file():
        return

    sitemap_text = (REPO_ROOT / "dist" / "sitemap.xml").read_text(encoding="utf-8")
    assert validate_sitemap_xml(sitemap_text) == []
    for route in (*SEO_3_INDEXABLE_ROUTES, *SEO_4_INDEXABLE_ROUTES, *SEO_5_INDEXABLE_ROUTES):
        expected_url = f"{CANONICAL_ORIGIN}/" if route == "/" else f"{CANONICAL_ORIGIN}{route}"
        assert f"<loc>{expected_url}</loc>" in sitemap_text, f"dist/sitemap.xml missing {expected_url}"

        html_path = (
            REPO_ROOT / "dist" / "index.html"
            if route == "/"
            else REPO_ROOT / "dist" / route.lstrip("/") / "index.html"
        )
        assert html_path.is_file(), f"Missing prerendered HTML for {route}: {html_path}"
        html_text = html_path.read_text(encoding="utf-8")
        violations = validate_html_head_and_jsonld(html_text, expected_canonical=expected_url)
        assert violations == [], f"SEO violations on {route}: {violations}"

    # Verify RSS 2.0 feed contains all 4 blog articles with canonical URLs
    rss_path = REPO_ROOT / "dist" / "rss.xml"
    assert rss_path.is_file(), "dist/rss.xml missing"
    rss_root = ET.fromstring(rss_path.read_text(encoding="utf-8"))
    assert rss_root.tag == "rss"
    rss_items = rss_root.findall("./channel/item")
    assert len(rss_items) == 4
    rss_links = {item.findtext("link") for item in rss_items}
    for route in SEO_5_INDEXABLE_ROUTES[1:]:
        assert f"{CANONICAL_ORIGIN}{route}" in rss_links

    # Verify non-landing marketing JS chunks carry zero WebGLRenderer bleed
    # and non-ERD marketing chunks carry zero React Flow bleed.
    assets_dir = REPO_ROOT / "dist" / "assets"
    if assets_dir.is_dir():
        for chunk in assets_dir.glob("*.js"):
            if chunk.name.startswith("HeroDataLattice3D-"):
                continue
            if any(
                chunk.name.startswith(prefix)
                for prefix in (
                    "MarketingLayout-",
                    "PricingMarketingPage-",
                    "SecurityMarketingPage-",
                    "AlternativesHubPage-",
                    "ComparisonPage-",
                    "UseCasePage-",
                    "ToolsHubPage-",
                    "SqlSafetyCheckerPage-",
                    "SqlToErdToolPage-",
                    "BlogIndexPage-",
                    "BlogArticlePage-",
                )
            ):
                content = chunk.read_text(encoding="utf-8", errors="ignore")
                assert "WebGLRenderer" not in content, f"Three.js WebGLRenderer leaked into {chunk.name}"
                assert "react-flow__renderer" not in content, f"@xyflow/react leaked into {chunk.name}"
