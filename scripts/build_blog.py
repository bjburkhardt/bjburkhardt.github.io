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
    return "https://brandonjburkhardt.com"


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


def render_post_page(post: dict[str, str], all_posts: list[dict[str, str]], base_url: str) -> str:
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
    others = [p for p in all_posts if p["slug"] != post["slug"]]
    same_cat = [p for p in others if p["category"] == post["category"]]
    diff_cat = [p for p in others if p["category"] != post["category"]]
    related = (same_cat + diff_cat)[:3]
    related_cards = []
    for rp in related:
        r_cat = html.escape(rp["category"])
        r_title = html.escape(rp["title"])
        r_date = html.escape(rp["date"])
        r_slug = rp["slug"]
        related_cards.append(
            f'<a href="../{r_slug}/" class="group block bg-white rounded-2xl p-5 border border-slate-200 hover:border-[#5C2D91] shadow-sm hover:shadow-md transition flex flex-col justify-between">'
            f'<div>'
            f'<div class="flex items-center justify-between gap-2 mb-2">'
            f'<span class="text-[11px] font-bold uppercase tracking-wider text-[#5C2D91]">{r_cat}</span>'
            f'<span class="text-[11px] text-slate-400 shrink-0">{r_date}</span>'
            f'</div>'
            f'<h3 class="text-sm font-bold text-slate-900 group-hover:text-[#5C2D91] transition leading-snug">{r_title}</h3>'
            f'</div>'
            f'<div class="mt-3 text-xs font-bold text-[#0A192F] group-hover:text-[#5C2D91]">Read Article →</div>'
            f'</a>'
        )
    related_html = ""
    if related_cards:
        related_html = (
            '<section class="mt-10">'
            '<div class="flex items-center justify-between mb-4">'
            '<h2 class="text-xl font-extrabold text-[#0A192F]">Keep Reading</h2>'
            '<a href="../../#blog" class="text-xs font-bold text-[#5C2D91] hover:underline">All Articles →</a>'
            '</div>'
            '<div class="grid sm:grid-cols-3 gap-4">' + "".join(related_cards) + '</div>'
            '</section>'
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
    {related_html}
  </main>

  <footer class="bg-[#0A192F] text-slate-300 border-t border-slate-800 mt-12">
    <div class="max-w-6xl mx-auto px-4 sm:px-6 py-8 text-center sm:text-left">
      <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div class="space-y-1 text-xs sm:text-sm leading-relaxed">
          <p class="font-bold text-white text-base">Brandon Burkhardt</p>
          <p class="text-[#CBB2F5]">Loan Consultant</p>
          <p>NMLS: 917247</p>
          <p>1320 Arrow Point Dr., Suite 501 Office#8, Cedar Park, TX 78613</p>
          <p class="pt-1 text-slate-400 text-xs">
            NMLS#174457 - <a href="https://www.nmlsconsumeraccess.org/" target="_blank" rel="noopener noreferrer" class="underline hover:text-[#A6CE39]">NMLS Consumer Access</a> | &copy;2009-2026 loanDepot.com, LLC all rights reserved
          </p>
          <div class="pt-2 inline-flex items-center justify-center sm:justify-start gap-2 text-slate-200 text-xs font-semibold">
            <svg class="w-6 h-6 shrink-0 text-white" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M12 2L2 9v2h2v10h16V11h2V9L12 2zm6 17H6v-8.5l6-4.2 6 4.2V19z"/>
              <rect x="8.5" y="12.5" width="7" height="1.6"/>
              <rect x="8.5" y="15.3" width="7" height="1.6"/>
            </svg>
            <span>Equal Housing Lender</span>
          </div>
        </div>
        <div class="flex flex-col sm:items-end gap-3">
          <div class="flex flex-wrap justify-center sm:justify-end gap-x-4 gap-y-1.5 text-xs font-semibold text-slate-300">
            <a href="../../" class="hover:text-[#A6CE39] transition">Home</a>
            <a href="../../#loan-programs" class="hover:text-[#A6CE39] transition">Loan Options</a>
            <a href="../../#process" class="hover:text-[#A6CE39] transition">Loan Process</a>
            <a href="../../#calculator" class="hover:text-[#A6CE39] transition">Payment Calculator</a>
            <a href="../../#refinance" class="hover:text-[#A6CE39] transition">Refinance &amp; Rates</a>
            <a href="../../#quick-match" class="hover:text-[#A6CE39] transition">Quick Match</a>
            <a href="../../#blog" class="hover:text-[#A6CE39] transition">Blog</a>
            <a href="../../#partners" class="hover:text-[#A6CE39] transition">Agents &amp; Builders</a>
            <a href="../../#about" class="hover:text-[#A6CE39] transition">About &amp; Contact</a>
          </div>
          <a href="https://www.loandepot.com/loan-officers/bburkhardt/" target="_blank" rel="noopener noreferrer"
             class="inline-flex justify-center items-center px-4 py-2 rounded-lg bg-[#A6CE39] hover:bg-[#96BE2B] text-[#0A192F] text-xs font-bold transition">
            Get Pre-Qualified ↗
          </a>
          <div class="flex flex-wrap items-center justify-center sm:justify-end gap-x-3 gap-y-2 text-xs text-slate-300">
            <a href="tel:5125853153" class="inline-flex items-center gap-1 font-semibold hover:text-[#A6CE39] transition"><span>📞</span><span>Call Me</span></a>
            <span class="text-slate-600">·</span>
            <a href="sms:5125853153?body=Hi%20Brandon%2C%20I%20have%20a%20mortgage%20question" class="inline-flex items-center gap-1 font-semibold hover:text-[#A6CE39] transition"><span>💬</span><span>Text Me</span></a>
            <span class="text-slate-600">·</span>
            <a href="https://bookings.cloud.microsoft/bookwithme/user/5f343589fcd0452d8298f276ba52e118%40loandepot.com?anonymous&ismsaljsauthenabled" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 font-semibold text-[#CBB2F5] hover:text-[#A6CE39] transition"><span>📅</span><span>Schedule With Me ↗</span></a>
            <span class="text-slate-600">·</span>
            <a href="https://maps.app.goo.gl/eirjrSnhV8ohFEjFA" target="_blank" rel="noopener noreferrer" class="text-slate-400 hover:text-[#A6CE39]">Google Profile ↗</a>
            <span class="text-slate-600">·</span>
            <div class="inline-flex items-center gap-1.5" aria-label="loanDepot Social Media">
              <a href="https://www.instagram.com/loandepot/" target="_blank" rel="noopener noreferrer" aria-label="loanDepot on Instagram" title="loanDepot Instagram" class="inline-flex items-center justify-center w-6 h-6 rounded-md bg-white/10 hover:bg-[#A6CE39] hover:text-[#0A192F] text-slate-200 transition">
                <svg class="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24"><path d="M7.75 2h8.5A5.75 5.75 0 0122 7.75v8.5A5.75 5.75 0 0116.25 22h-8.5A5.75 5.75 0 012 16.25v-8.5A5.75 5.75 0 017.75 2zm0 2A3.75 3.75 0 004 7.75v8.5A3.75 3.75 0 007.75 20h8.5A3.75 3.75 0 0020 16.25v-8.5A3.75 3.75 0 0016.25 4h-8.5zm8.75 1.5a1.25 1.25 0 110 2.5 1.25 1.25 0 010-2.5zM12 7a5 5 0 110 10 5 5 0 010-10zm0 2a3 3 0 100 6 3 3 0 000-6z"/></svg>
              </a>
              <a href="https://www.facebook.com/loandepotdotcom" target="_blank" rel="noopener noreferrer" aria-label="loanDepot on Facebook" title="loanDepot Facebook" class="inline-flex items-center justify-center w-6 h-6 rounded-md bg-white/10 hover:bg-[#A6CE39] hover:text-[#0A192F] text-slate-200 transition">
                <svg class="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24"><path d="M13.5 9H16l.5-3h-3V4.5c0-.85.25-1.5 1.5-1.5H16.5V.3A21 21 0 0014.1 0C11.7 0 10 1.45 10 4.1V6H7.5v3H10v9h3.5V9z"/></svg>
              </a>
              <a href="https://x.com/loandepot" target="_blank" rel="noopener noreferrer" aria-label="loanDepot on X" title="loanDepot X" class="inline-flex items-center justify-center w-6 h-6 rounded-md bg-white/10 hover:bg-[#A6CE39] hover:text-[#0A192F] text-slate-200 transition">
                <svg class="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>
              </a>
              <a href="https://www.linkedin.com/company/loandepot/" target="_blank" rel="noopener noreferrer" aria-label="loanDepot on LinkedIn" title="loanDepot LinkedIn" class="inline-flex items-center justify-center w-6 h-6 rounded-md bg-white/10 hover:bg-[#A6CE39] hover:text-[#0A192F] text-slate-200 transition">
                <svg class="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24"><path d="M4.98 3.5A2.49 2.49 0 002.5 6a2.49 2.49 0 002.48 2.5A2.49 2.49 0 007.46 6 2.49 2.49 0 004.98 3.5zM2.75 9.75h4.45V21H2.75V9.75zm7.15 0h4.26v1.54h.06c.59-1.12 2.04-2.3 4.2-2.3 4.49 0 5.33 2.95 5.33 6.79V21h-4.45v-4.63c0-1.1-.02-2.52-1.54-2.52-1.54 0-1.78 1.2-1.78 2.44V21H9.9V9.75z"/></svg>
              </a>
              <a href="https://www.youtube.com/@Loandepotmortgage" target="_blank" rel="noopener noreferrer" aria-label="loanDepot on YouTube" title="loanDepot YouTube" class="inline-flex items-center justify-center w-6 h-6 rounded-md bg-white/10 hover:bg-[#A6CE39] hover:text-[#0A192F] text-slate-200 transition">
                <svg class="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24"><path d="M23.498 6.186a3.016 3.016 0 00-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 00.502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 002.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 002.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>
              </a>
            </div>
          </div>
        </div>
      </div>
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

    for post in posts:
        post_dir = OUT_DIR / "blog" / post["slug"]
        post_dir.mkdir(parents=True, exist_ok=True)
        (post_dir / "index.html").write_text(render_post_page(post, posts, base_url), encoding="utf-8")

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
