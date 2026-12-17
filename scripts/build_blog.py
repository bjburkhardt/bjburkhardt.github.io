#!/usr/bin/env python3
"""Build standalone SEO-friendly HTML pages for every post in posts/*.md and update sitemap.xml."""
from __future__ import annotations

import html
import json
import os
import re
import shutil
from urllib.parse import quote
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = ROOT / "posts"
OUT_DIR = Path(os.environ.get("BUILD_OUT_DIR", str(ROOT / "_site")))


def get_base_url() -> str:
    cname = ROOT / "CNAME"
    if cname.exists():
        domain = cname.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        if domain:
            return f"https://{domain.rstrip('/')}"
    return "https://bjburkhardt.github.io"


def parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    m = re.match(r"^---\s*\r?\n([\s\S]*?)\r?\n---\s*\r?\n([\s\S]*)$", raw.strip())
    if not m:
        return {}, raw.strip()
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z0-9_]+)\s*:\s*(.*)$", line)
        if kv:
            val = kv.group(2).strip()
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1].replace('\\"', '"').replace("\\'", "'")
            meta[kv.group(1)] = val
    return meta, m.group(2).strip()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "article"


def inline_md(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", escaped)
    escaped = re.sub(r"`(.+?)`", r'<code class="bg-slate-100 px-1.5 py-0.5 rounded text-sm">\1</code>', escaped)
    escaped = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        r'<a href="\2" target="_blank" rel="noopener" class="text-[#5C2D91] underline font-semibold hover:text-[#44206d]">\1</a>',
        escaped,
    )
    return escaped


def md_to_html(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    in_ul = False
    in_ol = False
    para: list[str] = []

    def flush_para() -> None:
        if para:
            out.append(f'<p class="text-slate-700 leading-relaxed mb-4">{inline_md(" ".join(para))}</p>')
            para.clear()

    def close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    for line in lines:
        s = line.strip()
        if not s:
            flush_para()
            close_lists()
            continue
        if s.startswith("### "):
            flush_para()
            close_lists()
            out.append(f'<h3 class="text-lg font-bold text-[#0A192F] mt-6 mb-2">{inline_md(s[4:])}</h3>')
        elif s.startswith("## "):
            flush_para()
            close_lists()
            out.append(f'<h2 class="text-xl font-extrabold text-[#0A192F] mt-8 mb-3">{inline_md(s[3:])}</h2>')
        elif s.startswith("# "):
            flush_para()
            close_lists()
            out.append(f'<h2 class="text-2xl font-extrabold text-[#0A192F] mt-8 mb-3">{inline_md(s[2:])}</h2>')
        elif s.startswith("- ") or s.startswith("* "):
            flush_para()
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append('<ul class="list-disc pl-6 space-y-2 text-slate-700 mb-5">')
                in_ul = True
            out.append(f"<li>{inline_md(s[2:])}</li>")
        elif re.match(r"^\d+\.\s+", s):
            flush_para()
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append('<ol class="list-decimal pl-6 space-y-2 text-slate-700 mb-5">')
                in_ol = True
            item_text = re.sub(r"^\d+\.\s+", "", s)
            out.append(f"<li>{inline_md(item_text)}</li>")
        elif s.startswith("> "):
            flush_para()
            close_lists()
            out.append(f'<blockquote class="border-l-4 border-[#5C2D91] pl-4 italic text-slate-600 my-4">{inline_md(s[2:])}</blockquote>')
        else:
            para.append(s)

    flush_para()
    close_lists()
    return "\n".join(out)


def render_post_page(post: dict[str, str], base_url: str) -> str:
    title = html.escape(post["title"])
    seo_title = html.escape(post["seoTitle"])
    seo_desc = html.escape(post["seoDesc"])
    category = html.escape(post["category"])
    category_url = f'../../?cat={quote(post["category"])}#blog'
    date = html.escape(post["date"])
    canonical = f'{base_url}/blog/{post["slug"]}/'
    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "BlogPosting",
            "headline": post["title"],
            "description": post["seoDesc"],
            "datePublished": post["date"],
            "author": {"@type": "Person", "name": "Brandon Burkhardt"},
            "publisher": {"@type": "Organization", "name": "loanDepot.com, LLC"},
            "mainEntityOfPage": canonical,
        },
        ensure_ascii=False,
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{seo_title}</title>
  <meta name="description" content="{seo_desc}">
  <link rel="canonical" href="{canonical}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{seo_title}">
  <meta property="og:description" content="{seo_desc}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="{base_url}/og-image.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:image" content="{base_url}/og-image.png">
  <link rel="icon" type="image/png" href="{base_url}/favicon.png">
  <link rel="apple-touch-icon" href="{base_url}/favicon.png">
  <script src="https://cdn.tailwindcss.com"></script>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Playfair+Display:wght@700;800&display=swap" rel="stylesheet">
  <style>
    body {{ font-family: 'Inter', system-ui, sans-serif; }}
    .font-serif-display {{ font-family: 'Playfair Display', Georgia, serif; }}
  </style>
  <script type="application/ld+json">{ld_json}</script>
</head>
<body class="bg-slate-50 text-slate-900 min-h-screen flex flex-col">
  <header class="bg-white border-b border-slate-200 sticky top-0 z-30">
    <div class="max-w-4xl mx-auto px-4 py-3.5 flex items-center justify-between gap-3">
      <a href="../../#blog" class="text-sm font-bold text-[#5C2D91] hover:text-[#44206d] flex items-center gap-1.5">
        ← Back to All Articles
      </a>
      <div class="flex items-center gap-2">
        <a href="../../#calculator" class="hidden sm:inline-flex px-3.5 py-2 rounded-lg border border-slate-300 text-xs font-bold text-[#0A192F] hover:bg-slate-100">
          Payment Estimator
        </a>
        <a href="https://www.loandepot.com/loan-officers/bburkhardt/" target="_blank" rel="noopener"
          class="px-4 py-2 rounded-lg bg-[#A6CE39] hover:bg-[#95bc2e] text-[#0A192F] text-xs font-extrabold">
          Get Pre-Qualified ↗
        </a>
      </div>
    </div>
  </header>

  <main class="flex-1 max-w-3xl w-full mx-auto px-4 py-10">
    <article class="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 sm:p-10">
      <div class="flex flex-wrap items-center gap-2 mb-4">
        <a href="{category_url}" class="px-2.5 py-1 rounded-full bg-[#F3EDFC] hover:bg-[#5C2D91] text-[#5C2D91] hover:text-white text-xs font-bold transition">{category}</a>
        <span class="text-xs text-slate-400 font-medium">{date}</span>
      </div>
      <h1 class="font-serif-display text-3xl sm:text-4xl font-extrabold text-[#0A192F] leading-tight mb-6">{title}</h1>
      <div class="border-t border-slate-100 pt-6">
        {post["body_html"]}
      </div>
    </article>

    <section class="mt-8 bg-[#0A192F] text-white rounded-2xl p-6 sm:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-5">
      <div>
        <p class="text-xs uppercase tracking-wider text-[#A6CE39] font-bold mb-1">Have a Scenario Like This?</p>
        <h2 class="text-xl font-extrabold">Talk Through Your Numbers With Brandon</h2>
        <p class="text-sm text-slate-300 mt-1">Serving Austin, Leander, and all of Central Texas.</p>
      </div>
      <div class="flex flex-wrap gap-2.5 shrink-0">
        <a href="tel:5125853153" class="px-4 py-2.5 rounded-xl bg-white text-[#0A192F] text-sm font-bold hover:bg-slate-100">Call (512) 585-3153</a>
        <a href="https://www.loandepot.com/loan-officers/bburkhardt/" target="_blank" rel="noopener"
          class="px-4 py-2.5 rounded-xl bg-[#A6CE39] text-[#0A192F] text-sm font-extrabold hover:bg-[#95bc2e]">Get Pre-Qualified ↗</a>
      </div>
    </section>
  </main>

  <footer class="bg-[#0A192F] text-slate-300 text-xs py-6 px-4 mt-12">
    <div class="max-w-4xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2 text-center sm:text-left">
      <p><strong class="text-white">Brandon Burkhardt</strong> · Loan Consultant · NMLS #917247 · loanDepot.com, LLC (NMLS #174457)</p>
      <p>1320 Arrow Point Dr., Suite 501 Office#8, Cedar Park, TX 78613</p>
    </div>
  </footer>
</body>
</html>
"""


def main() -> None:
    base_url = get_base_url()
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Copy root static files into _site
    for name in ["index.html", "robots.txt", "CNAME", "og-image.png", "favicon.png"]:
        src = ROOT / name
        if src.exists():
            shutil.copy2(src, OUT_DIR / name)

    if POSTS_DIR.exists():
        shutil.copytree(POSTS_DIR, OUT_DIR / "posts")

    posts: list[dict[str, str]] = []
    for md_file in sorted(POSTS_DIR.glob("*.md"), reverse=True):
        meta, body = parse_frontmatter(md_file.read_text(encoding="utf-8"))
        title = meta.get("title") or md_file.stem
        slug = slugify(meta.get("slug") or md_file.stem)
        excerpt = meta.get("excerpt") or re.sub(r"\s+", " ", body)[:155].strip()
        seo_title = meta.get("seoTitle") or f"{title} | Brandon Burkhardt"
        seo_desc = meta.get("seoDesc") or excerpt
        post = {
            "title": title,
            "slug": slug,
            "category": meta.get("category") or "Homebuying",
            "date": meta.get("date") or "",
            "seoTitle": seo_title,
            "seoDesc": seo_desc,
            "body_html": md_to_html(body),
        }
        posts.append(post)
        post_dir = OUT_DIR / "blog" / slug
        post_dir.mkdir(parents=True, exist_ok=True)
        (post_dir / "index.html").write_text(render_post_page(post, base_url), encoding="utf-8")

    # Build sitemap.xml
    urls = [f'  <url><loc>{base_url}/</loc><changefreq>weekly</changefreq></url>']
    for post in posts:
        urls.append(f'  <url><loc>{base_url}/blog/{post["slug"]}/</loc><changefreq>monthly</changefreq></url>')
    sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n"
    (OUT_DIR / "sitemap.xml").write_text(sitemap, encoding="utf-8")

    # Ensure robots.txt points to the right sitemap
    robots = f"User-agent: *\nAllow: /\nSitemap: {base_url}/sitemap.xml\n"
    (OUT_DIR / "robots.txt").write_text(robots, encoding="utf-8")

    print(f"Built {len(posts)} blog post pages + sitemap.xml into {OUT_DIR}")


if __name__ == "__main__":
    main()
