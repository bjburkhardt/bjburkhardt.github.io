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
    lines = m.group(1).splitlines()
    i = 0
    while i < len(lines):
        kv = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", lines[i])
        if kv:
            key = kv.group(1).strip()
            val = kv.group(2).strip()
            if re.match(r"^[>|][-+0-9]*$", val):
                is_literal = val.startswith("|")
                block: list[str] = []
                i += 1
                while i < len(lines) and (re.match(r"^[ \t]+", lines[i]) or lines[i].strip() == ""):
                    block.append(re.sub(r"^[ \t]+", "", lines[i]))
                    i += 1
                while block and block[-1] == "":
                    block.pop()
                if is_literal:
                    val = "\n".join(block).strip()
                else:
                    val = re.sub(r"\s+", " ", " ".join(block)).strip()
                meta[key] = val
                continue
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1].replace('\\"', '"').replace("\\'", "'")
            meta[key] = val
        i += 1
    return meta, m.group(2).strip()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "article"


def inline_md(text: str) -> str:
    escaped = html.escape(text)
    placeholders: list[str] = []

    def stash(html_snip: str) -> str:
        idx = len(placeholders)
        placeholders.append(html_snip)
        return f"\x00PH{idx}\x00"

    # Images: ![alt](src)
    def repl_img(m: re.Match[str]) -> str:
        alt = m.group(1).strip()
        src = m.group(2).strip()
        if not re.match(r"^(https?://|/|\.{1,2}/)", src):
            return m.group(0)
        alt_attr = html.escape(alt, quote=True)
        src_attr = html.escape(src, quote=True)
        cap = f'<figcaption class="mt-2 text-xs text-slate-500 text-center italic">{alt}</figcaption>' if alt else ""
        return stash(
            f'<figure class="my-6"><img src="{src_attr}" alt="{alt_attr}" loading="lazy" '
            f'class="w-full rounded-2xl border border-slate-200 shadow-sm object-cover" />{cap}</figure>'
        )

    escaped = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", repl_img, escaped)

    # Markdown links: [label](url) supporting http(s), /, #, mailto:, tel:
    def repl_link(m: re.Match[str]) -> str:
        label = m.group(1)
        url = m.group(2).strip()
        if not re.match(r"^(https?://|/|#|mailto:|tel:|\.{1,2}/)", url):
            return m.group(0)
        is_ext = bool(re.match(r"^https?://", url))
        extra = ' target="_blank" rel="noopener noreferrer"' if is_ext else ""
        return stash(
            f'<a href="{url}"{extra} class="text-[#5C2D91] underline font-semibold hover:text-[#44206d] break-words">{label}</a>'
        )

    escaped = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", repl_link, escaped)

    # Bare URLs: https://... or http://...
    def repl_bare_url(m: re.Match[str]) -> str:
        raw_url = m.group(1)
        trailing = ""
        while raw_url and raw_url[-1] in ".,;:!?)":
            trailing = raw_url[-1] + trailing
            raw_url = raw_url[:-1]
        return stash(
            f'<a href="{raw_url}" target="_blank" rel="noopener noreferrer" '
            f'class="text-[#5C2D91] underline font-semibold hover:text-[#44206d] break-words">{raw_url}</a>'
        ) + trailing

    escaped = re.sub(r"(https?://[^\s<]+)", repl_bare_url, escaped)

    # Inline formatting
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", escaped)
    escaped = re.sub(r"`(.+?)`", r'<code class="bg-slate-100 px-1.5 py-0.5 rounded text-sm">\1</code>', escaped)

    for idx, val in enumerate(placeholders):
        escaped = escaped.replace(f"\x00PH{idx}\x00", val)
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
        elif re.match(r"^!\[[^\]]*\]\([^)\s]+\)$", s):
            flush_para()
            close_lists()
            out.append(inline_md(s))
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
    cover = post.get("coverImage", "").strip()
    if cover:
        og_img_url = cover if cover.startswith("http") else f'{base_url}/{cover.lstrip("/")}'
        cover_html = f'<div class="mb-6"><img src="{html.escape(cover, quote=True)}" alt="{title}" class="w-full max-h-[420px] object-cover rounded-2xl border border-slate-200 shadow-sm" /></div>'
    else:
        og_img_url = f"{base_url}/og-image.png"
        cover_html = ""
    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "BlogPosting",
            "headline": post["title"],
            "description": post["seoDesc"],
            "datePublished": post["date"],
            "author": {"@type": "Person", "name": "Brandon Burkhardt"},
            "publisher": {"@type": "Organization", "name": "loanDepot.com, LLC"},
            "image": og_img_url,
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
  <meta property="og:image" content="{og_img_url}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:image" content="{og_img_url}">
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
  <div class="h-1.5 w-full bg-gradient-to-r from-[#410161] via-[#5C2D91] to-[#A6CE39]"></div>

  <header class="sticky top-0 z-40 bg-[#0A192F]/95 backdrop-blur border-b border-slate-800 text-white">
    <div class="max-w-6xl mx-auto px-4 sm:px-6">
      <div class="flex items-center justify-between h-16 gap-3">
        <div class="flex items-center gap-2.5 min-w-0">
          <a href="../../" class="focus:outline-none bg-white px-2.5 py-1 rounded-xl shadow-sm hover:opacity-95 transition shrink-0" aria-label="Team Burkhardt Home">
            <img src="data:image/png;base64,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" alt="Team Burkhardt" class="h-9 sm:h-10 w-auto object-contain" />
          </a>
        </div>

        <nav class="hidden md:flex items-center gap-1" aria-label="Primary Navigation">
          <a href="../../" class="px-3 py-2 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10 transition">Home</a>

          <div class="relative group">
            <a href="../../#loan-programs" class="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10 transition whitespace-nowrap">
              Knowledge Base
              <svg class="w-3.5 h-3.5 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M19 9l-7 7-7-7"/></svg>
            </a>
            <div class="hidden group-hover:block group-focus-within:block absolute left-0 top-full pt-1.5 w-[480px] z-50">
              <div class="bg-[#0A192F] border border-slate-700 rounded-2xl shadow-2xl p-4">
                <div class="grid grid-cols-2 gap-4">
                  <div class="space-y-4">
                    <div>
                      <div class="px-2.5 pb-1.5 mb-1.5 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Guides &amp; Information</div>
                      <a href="../../#loan-down-payment" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Down Payment (20% Myth)</a>
                      <a href="../../#loan-first-time-buyer" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">First-Time Homebuyer</a>
                      <a href="../../#process" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Loan Process &amp; Docs</a>
                      <a href="../../#partners" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Agents &amp; Builders</a>
                      <a href="../../#events" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Seminars &amp; Events</a>
                    </div>
                    <div>
                      <div class="px-2.5 pb-1.5 mb-1.5 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Non-QM &amp; Creative</div>
                      <a href="../../#loan-bank-statement" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Non-QM Bank Statement</a>
                      <a href="../../#loan-dscr" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Non-QM DSCR</a>
                      <a href="../../#loan-itin" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Non-QM ITIN</a>
                    </div>
                  </div>
                  <div class="space-y-4">
                    <div>
                      <div class="px-2.5 pb-1.5 mb-1.5 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Standard &amp; Zero-Down</div>
                      <a href="../../#loan-conventional" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Conventional</a>
                      <a href="../../#loan-fha" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">FHA</a>
                      <a href="../../#loan-va" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">VA</a>
                      <a href="../../#loan-usda" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">USDA</a>
                      <a href="../../#loan-dpa" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Down Payment Assistance</a>
                    </div>
                    <div>
                      <div class="px-2.5 pb-1.5 mb-1.5 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Your Home</div>
                      <a href="../../#home-search" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Home Search Launcher</a>
                      <a href="../../#homebot" class="block w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Homebot</a>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="relative group">
            <a href="../../#calculator" class="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10 transition">
              Calculators
              <svg class="w-3.5 h-3.5 opacity-80" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M19 9l-7 7-7-7"/></svg>
            </a>
            <div class="hidden group-hover:block group-focus-within:block absolute left-0 top-full pt-1.5 w-60 z-50">
              <div class="bg-[#0A192F] border border-slate-700 rounded-xl shadow-2xl p-1.5 space-y-0.5">
                <a href="../../#calculator" class="block w-full text-left px-3.5 py-2 rounded-lg text-xs font-semibold text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Payment Calculator</a>
                <a href="../../#refinance" class="block w-full text-left px-3.5 py-2 rounded-lg text-xs font-semibold text-slate-200 hover:bg-[#5C2D91] hover:text-white transition">Refinance &amp; Live Rates</a>
              </div>
            </div>
          </div>

          <a href="../../#blog" class="px-3 py-2 rounded-lg text-sm font-semibold bg-[#5C2D91] text-white transition">Blog</a>
          <a href="../../#about" class="px-2.5 lg:px-3 py-2 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10 transition whitespace-nowrap">About &amp; Contact</a>
        </nav>

        <div class="flex items-center gap-1.5 sm:gap-2 shrink-0">
          <a href="../../#get-started"
             class="hidden sm:inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#A6CE39] hover:bg-[#96BE2B] text-[#0A192F] text-sm font-bold shadow-sm transition">
            Get Started
          </a>
          <button id="mobileMenuBtn" type="button" onclick="toggleMobileMenu()" aria-label="Toggle Menu" aria-expanded="false"
                  class="md:hidden inline-flex items-center justify-center p-2 rounded-lg border border-slate-700 text-slate-200 hover:bg-white/10 focus:outline-none">
            <svg id="menuIconOpen" class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16" />
            </svg>
            <svg id="menuIconClose" class="w-6 h-6 hidden" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>
      </div>

      <div id="mobileMenu" class="hidden md:hidden pb-4 pt-2 border-t border-slate-800 space-y-1">
        <a href="../../" class="block w-full text-left px-3 py-2.5 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10">Home</a>
        <div>
          <button type="button" onclick="toggleMobileGroup('mobileLoansSub','mobileLoansCaret')" class="flex items-center justify-between w-full text-left px-3 py-2.5 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10">
            <span>Knowledge Base</span>
            <span id="mobileLoansCaret" class="text-xs text-[#A6CE39]">▾</span>
          </button>
          <div id="mobileLoansSub" class="hidden pl-3 space-y-0.5 border-l border-slate-700 ml-3 my-1">
            <div class="px-3 pt-2 pb-1 mb-1 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Guides &amp; Information</div>
            <a href="../../#loan-down-payment" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Down Payment (20% Myth)</a>
            <a href="../../#loan-first-time-buyer" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">First-Time Homebuyer</a>
            <a href="../../#process" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Loan Process &amp; Docs</a>
            <a href="../../#partners" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Agents &amp; Builders</a>
            <a href="../../#events" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Seminars &amp; Events</a>
            <div class="px-3 pt-3 pb-1 mb-1 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Standard &amp; Zero-Down</div>
            <a href="../../#loan-conventional" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Conventional</a>
            <a href="../../#loan-fha" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">FHA</a>
            <a href="../../#loan-va" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">VA</a>
            <a href="../../#loan-usda" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">USDA</a>
            <a href="../../#loan-dpa" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Down Payment Assistance</a>
            <div class="px-3 pt-3 pb-1 mb-1 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Non-QM &amp; Creative</div>
            <a href="../../#loan-bank-statement" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Non-QM Bank Statement</a>
            <a href="../../#loan-dscr" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Non-QM DSCR</a>
            <a href="../../#loan-itin" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Non-QM ITIN</a>
            <div class="px-3 pt-3 pb-1 mb-1 text-xs font-extrabold uppercase tracking-wider text-[#A6CE39] border-b border-slate-700/80">Your Home</div>
            <a href="../../#home-search" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Home Search Launcher</a>
            <a href="../../#homebot" class="block w-full text-left px-3 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Homebot</a>
          </div>
        </div>
        <div>
          <button type="button" onclick="toggleMobileGroup('mobileCalcSub','mobileCalcCaret')" class="flex items-center justify-between w-full text-left px-3 py-2.5 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10">
            <span>Calculators</span>
            <span id="mobileCalcCaret" class="text-xs text-[#A6CE39]">▾</span>
          </button>
          <div id="mobileCalcSub" class="hidden pl-3 space-y-0.5 border-l border-slate-700 ml-3 my-1">
            <a href="../../#calculator" class="block w-full text-left px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Payment Calculator</a>
            <a href="../../#refinance" class="block w-full text-left px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-300 hover:bg-white/10">Refinance &amp; Live Rates</a>
          </div>
        </div>
        <a href="../../#blog" class="block w-full text-left px-3 py-2.5 rounded-lg text-sm font-semibold bg-[#5C2D91] text-white">Blog</a>
        <a href="../../#quick-match" class="block w-full text-left px-3 py-2.5 rounded-lg text-sm font-semibold text-[#A6CE39] hover:bg-white/10">4-Tap Quick Match</a>
        <a href="../../#about" class="block w-full text-left px-3 py-2.5 rounded-lg text-sm font-semibold text-slate-200 hover:bg-white/10">About &amp; Contact</a>
        <div class="pt-2">
          <a href="../../#get-started"
             class="block w-full text-center px-4 py-2.5 rounded-lg bg-[#A6CE39] hover:bg-[#96BE2B] text-[#0A192F] text-sm font-bold">
            Get Started
          </a>
        </div>
      </div>
    </div>
  </header>

  <main class="flex-1 max-w-3xl w-full mx-auto px-4 py-8 sm:py-10">
    <a href="../../#blog" class="inline-flex items-center gap-1.5 text-sm font-bold text-[#5C2D91] hover:text-[#410161] mb-4">← Back to All Articles</a>
    <article class="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 sm:p-10">
      <div class="flex flex-wrap items-center gap-2 mb-4">
        <a href="{category_url}" class="px-2.5 py-1 rounded-full bg-[#F3EDFC] hover:bg-[#5C2D91] text-[#5C2D91] hover:text-white text-xs font-bold transition">{category}</a>
        <span class="text-xs text-slate-400 font-medium">{date}</span>
      </div>
      <h1 class="font-serif-display text-3xl sm:text-4xl font-extrabold text-[#0A192F] leading-tight mb-6">{title}</h1>
      <div class="border-t border-slate-100 pt-6">
        {cover_html}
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
          class="px-4 py-2.5 rounded-xl bg-[#A6CE39] text-[#0A192F] text-sm font-extrabold hover:bg-[#95bc2e]">Get Started</a>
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
          <a href="../../#get-started"
             class="inline-flex justify-center items-center px-4 py-2 rounded-lg bg-[#A6CE39] hover:bg-[#96BE2B] text-[#0A192F] text-xs font-bold transition">
            Get Started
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
  <script>
    function toggleMobileMenu() {{
      const menu = document.getElementById('mobileMenu');
      const openIcon = document.getElementById('menuIconOpen');
      const closeIcon = document.getElementById('menuIconClose');
      const btn = document.getElementById('mobileMenuBtn');
      const isHidden = menu.classList.toggle('hidden');
      openIcon.classList.toggle('hidden', !isHidden);
      closeIcon.classList.toggle('hidden', isHidden);
      if (btn) btn.setAttribute('aria-expanded', String(!isHidden));
    }}
    function toggleMobileGroup(subId, caretId) {{
      const sub = document.getElementById(subId);
      const caret = document.getElementById(caretId);
      const hidden = sub.classList.toggle('hidden');
      if (caret) caret.textContent = hidden ? '▾' : '▴';
    }}
  </script>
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
    images_dir = ROOT / "images"
    if images_dir.exists():
        shutil.copytree(images_dir, OUT_DIR / "images")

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
            "coverImage": meta.get("coverImage", "").strip(),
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
