"""Site index discovery: RSS / sitemap / llms.txt / HTML link list."""
from __future__ import annotations

import logging
import re
from typing import Iterable, Optional
from urllib.parse import urljoin, urlparse, urlunparse

import feedparser
from bs4 import BeautifulSoup
from lxml import etree

from blog_fetch.fetcher import Fetcher

log = logging.getLogger(__name__)

COMMON_FEEDS = (
    "/feed.xml",
    "/index.xml",
    "/rss.xml",
    "/atom.xml",
    "/feed",
    "/rss",
    "/feed/",
    "/rss/",
    "/feeds/posts/default",
    "/?feed=rss2",
)

COMMON_SITEMAPS = (
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/sitemap-index.xml",
    "/sitemap.xml.gz",
)

COMMON_LLMS = (
    "/llms.txt",
    "/llms-full.txt",
)

ASSET_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".css", ".js", ".mjs", ".map", ".woff", ".woff2", ".ttf", ".eot",
    ".pdf", ".zip", ".tar", ".gz", ".mp3", ".mp4", ".mov", ".webm",
    ".xml", ".json", ".rss", ".atom",
}

NAV_PATH_BLOCKLIST = {
    "", "/", "/about", "/about/", "/contact", "/contact/",
    "/index.html", "/home", "/home/", "/search", "/search/",
    "/archive", "/archive/", "/archives", "/archives/",
    "/tag", "/tag/", "/tags", "/tags/",
    "/category", "/category/", "/categories", "/categories/",
    "/author", "/author/", "/authors", "/authors/",
    "/feed", "/feed/", "/rss", "/rss/", "/atom", "/atom/",
    "/login", "/signup", "/register",
    "/now", "/now/", "/uses", "/uses/",
    "/cv", "/resume",
}


def _site_root(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def _normalize(url: str) -> str:
    """Strip fragment, normalize trailing slash for comparison."""
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc, p.path or "/", p.params, p.query, ""))


def _looks_like_feed(text: str) -> bool:
    head = text.lstrip()[:512].lower()
    return ("<rss" in head or "<feed" in head or "<?xml" in head) and (
        "rss" in head or "atom" in head or "<channel" in head or "<entry" in head
    )


def _parse_feed(text: str) -> list[str]:
    feed = feedparser.parse(text)
    urls = []
    for entry in feed.entries:
        link = entry.get("link")
        if link:
            urls.append(link)
    return urls


def _from_html_alternate(html: str, base: str, fetcher: Fetcher) -> list[str]:
    """Find <link rel=alternate type=application/rss|atom+xml> and parse it."""
    soup = BeautifulSoup(html, "lxml")
    candidates: list[str] = []
    for link in soup.find_all("link", rel=True):
        rels = link.get("rel") or []
        rels = [r.lower() for r in (rels if isinstance(rels, list) else [rels])]
        if "alternate" not in rels:
            continue
        ltype = (link.get("type") or "").lower()
        if "rss" in ltype or "atom" in ltype or "xml" in ltype:
            href = link.get("href")
            if href:
                candidates.append(urljoin(base, href))
    seen: set[str] = set()
    out: list[str] = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _try_feeds(fetcher: Fetcher, root: str, hint_html: Optional[str], hint_url: str) -> list[str]:
    feed_urls: list[str] = []
    if hint_html:
        feed_urls.extend(_from_html_alternate(hint_html, hint_url, fetcher))
    for path in COMMON_FEEDS:
        feed_urls.append(root + path)

    seen: set[str] = set()
    for fu in feed_urls:
        if fu in seen:
            continue
        seen.add(fu)
        text = fetcher.get_text(fu)
        if not text or not _looks_like_feed(text):
            continue
        urls = _parse_feed(text)
        if urls:
            log.info("discovery: found %d urls via feed %s", len(urls), fu)
            return urls
    return []


def _parse_sitemap_xml(text: str, fetcher: Fetcher, depth: int = 0) -> list[str]:
    if depth > 3:
        return []
    try:
        root = etree.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except Exception as e:
        log.debug("sitemap parse failed: %s", e)
        return []
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    tag = etree.QName(root.tag).localname
    out: list[str] = []
    if tag == "sitemapindex":
        for loc in root.findall(".//sm:sitemap/sm:loc", ns) or root.findall(".//sitemap/loc"):
            sub_url = (loc.text or "").strip()
            if not sub_url:
                continue
            sub = fetcher.get_text(sub_url)
            if sub:
                out.extend(_parse_sitemap_xml(sub, fetcher, depth + 1))
    else:
        for loc in root.findall(".//sm:url/sm:loc", ns) or root.findall(".//url/loc"):
            u = (loc.text or "").strip()
            if u:
                out.append(u)
    return out


def _try_sitemaps(fetcher: Fetcher, root: str) -> list[str]:
    for path in COMMON_SITEMAPS:
        url = root + path
        text = fetcher.get_text(url)
        if not text:
            continue
        urls = _parse_sitemap_xml(text, fetcher)
        if urls:
            log.info("discovery: found %d urls via sitemap %s", len(urls), url)
            return urls
    return []


def _try_llms(fetcher: Fetcher, root: str) -> list[str]:
    for path in COMMON_LLMS:
        url = root + path
        text = fetcher.get_text(url)
        if not text:
            continue
        urls = re.findall(r"https?://\S+", text)
        urls = [u.rstrip(").,;:\"'") for u in urls]
        if urls:
            log.info("discovery: found %d urls via %s", len(urls), url)
            return urls
    return []


def _is_article_link(url: str, base_netloc: str) -> bool:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return False
    if p.netloc != base_netloc:
        return False
    path = p.path or "/"
    if path in NAV_PATH_BLOCKLIST:
        return False
    last = path.rsplit("/", 1)[-1].lower()
    for ext in ASSET_EXTS:
        if last.endswith(ext):
            return False
    if path.startswith(("/wp-admin", "/wp-login", "/wp-content", "/static/", "/assets/")):
        return False
    return True


def _crawl_html_index(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    base_netloc = urlparse(base_url).netloc
    seen: set[str] = set()
    out: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        absurl = urljoin(base_url, href)
        absurl = _normalize(absurl)
        if absurl == _normalize(base_url):
            continue
        if not _is_article_link(absurl, base_netloc):
            continue
        if absurl in seen:
            continue
        seen.add(absurl)
        out.append(absurl)
    return out


def discover(url: str, fetcher: Fetcher) -> tuple[str, list[str]]:
    """Probe the site for an article index. Returns (source_label, url_list)."""
    root = _site_root(url)
    hint_html = fetcher.get_text(url)

    feeds = _try_feeds(fetcher, root, hint_html, url)
    if feeds:
        return ("feed", _dedupe(feeds))

    sitemaps = _try_sitemaps(fetcher, root)
    if sitemaps:
        return ("sitemap", _dedupe(sitemaps))

    llms = _try_llms(fetcher, root)
    if llms:
        return ("llms", _dedupe(llms))

    if hint_html:
        crawled = _crawl_html_index(hint_html, url)
        if crawled:
            log.info("discovery: found %d urls via HTML index crawl of %s", len(crawled), url)
            return ("html-index", _dedupe(crawled))

    return ("none", [])


def _dedupe(urls: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for u in urls:
        n = _normalize(u)
        if n in seen:
            continue
        seen.add(n)
        out.append(u)
    return out
