"""Layered general-purpose article extractor.

L1: trafilatura
L2: readability-lxml + markdownify
L3: text-density heuristic (domain-agnostic; catches legacy table/font HTML)
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from lxml import etree, html as lxml_html

log = logging.getLogger(__name__)

MIN_ACCEPTABLE_CHARS = 200

STRIP_TAGS = {"script", "style", "nav", "header", "footer", "aside", "form",
              "noscript", "iframe", "svg", "button", "input", "select"}


@dataclass
class Extracted:
    title: str
    markdown: str
    published: Optional[str]
    extractor: str  # "trafilatura" | "readability" | "density" | "failed"


# ----------------------------- title / date ----------------------------------

def _extract_title(html: str, fallback: str = "") -> str:
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        return fallback
    og = soup.find("meta", attrs={"property": "og:title"})
    if og and og.get("content"):
        return _clean_title(og["content"])
    twitter = soup.find("meta", attrs={"name": "twitter:title"})
    if twitter and twitter.get("content"):
        return _clean_title(twitter["content"])
    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True):
        return _clean_title(h1.get_text(strip=True))
    title = soup.find("title")
    if title and title.get_text(strip=True):
        return _clean_title(title.get_text(strip=True))
    return fallback


def _clean_title(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    # Strip generic " | sitename" / " - sitename" / " — sitename" suffix when long
    for sep in [" | ", " — ", " – ", " - "]:
        if sep in t:
            head, tail = t.rsplit(sep, 1)
            if len(head) >= 8 and len(tail) <= 40:
                t = head
                break
    return t.strip()


_DATE_PATTERNS = [
    re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"),
    re.compile(r"\b(\d{4}-\d{2})\b"),
    re.compile(
        r"\b(?:January|February|March|April|May|June|July|August|"
        r"September|October|November|December)\s+\d{4}\b"
    ),
]


def _extract_published(html: str, body_text: str) -> Optional[str]:
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = None
    if soup is not None:
        meta = soup.find("meta", attrs={"property": "article:published_time"})
        if meta and meta.get("content"):
            return meta["content"].strip()
        meta = soup.find("meta", attrs={"name": "date"}) or soup.find("meta", attrs={"name": "pubdate"})
        if meta and meta.get("content"):
            return meta["content"].strip()
        t = soup.find("time")
        if t:
            dt = t.get("datetime") or t.get_text(strip=True)
            if dt:
                return dt.strip()
    # Sniff a date in the first ~500 chars of body text (catches PG's "April 2024")
    head = body_text[:500] if body_text else ""
    for pat in _DATE_PATTERNS:
        m = pat.search(head)
        if m:
            return m.group(0)
    return None


# ----------------------------- L1: trafilatura --------------------------------

def _try_trafilatura(html: str, url: str) -> Optional[str]:
    try:
        import trafilatura
    except ImportError:  # pragma: no cover
        return None
    try:
        md = trafilatura.extract(
            html,
            url=url,
            output_format="markdown",
            include_links=True,
            include_images=True,
            include_tables=False,
            favor_recall=True,
        )
    except Exception as e:
        log.debug("trafilatura raised %s on %s", e, url)
        return None
    if md and len(md.strip()) >= MIN_ACCEPTABLE_CHARS:
        return md.strip()
    return None


# ----------------------------- L2: readability --------------------------------

def _try_readability(html: str, url: str) -> Optional[str]:
    try:
        from readability import Document
        from markdownify import markdownify as html_to_md
    except ImportError:  # pragma: no cover
        return None
    try:
        doc = Document(html)
        content_html = doc.summary(html_partial=True)
    except Exception as e:
        log.debug("readability raised %s on %s", e, url)
        return None
    if not content_html:
        return None
    # Resolve relative links inside the readability output
    content_html = _absolutize_html(content_html, url)
    # Unwrap layout tables (single-cell wrappers) so they don't render as md tables.
    content_html = _unwrap_layout_tables(content_html)
    try:
        md = html_to_md(
            content_html,
            heading_style="ATX",
            strip=["script", "style"],
        )
    except Exception as e:
        log.debug("markdownify raised %s on %s", e, url)
        return None
    md = _normalize_md(md)
    if md and len(md) >= MIN_ACCEPTABLE_CHARS:
        return md
    return None


def _absolutize_html(html: str, base: str) -> str:
    try:
        root = lxml_html.fromstring(html)
    except Exception:
        return html
    for tag, attr in (("a", "href"), ("img", "src")):
        for el in root.iter(tag):
            v = el.get(attr)
            if v:
                el.set(attr, urljoin(base, v))
    return lxml_html.tostring(root, encoding="unicode")


def _unwrap_layout_tables(html: str) -> str:
    """Neutralize layout tables (tables-for-visual-structure) by renaming
    <table>/<tr>/<td>/<tbody>/<thead>/<th> to <div> unless the table has real
    data semantics (presence of <th> inside a <table>).

    This prevents markdownify from emitting noisy `| --- |` markdown-table rows
    around what is really just a paragraph of text, and also handles fragments
    that contain bare <tr>/<td> without an enclosing <table> (which readability
    occasionally produces).
    """
    try:
        root = lxml_html.fromstring(html)
    except Exception:
        return html

    # First pass: protect real data tables that contain <th>
    protected: set = set()
    for table in root.iter("table"):
        if table.find(".//th") is not None:
            protected.add(table)
            for desc in table.iter():
                protected.add(desc)

    # Second pass: rename layout-table tags to divs
    for el in list(root.iter()):
        if not isinstance(el.tag, str):
            continue
        if el in protected:
            continue
        tag = el.tag.lower()
        if tag in ("table", "tbody", "thead", "tfoot", "tr", "td", "th", "colgroup", "col"):
            el.tag = "div"

    return lxml_html.tostring(root, encoding="unicode")


# ----------------------------- L3: density heuristic --------------------------

def _try_density(html: str, url: str) -> Optional[str]:
    try:
        root = lxml_html.fromstring(html)
    except Exception as e:
        log.debug("density: lxml parse failed on %s: %s", url, e)
        return None

    # Strip noise
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.lower() in STRIP_TAGS:
            el.getparent().remove(el) if el.getparent() is not None else None

    best = None
    best_score = 0.0
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        text = _text_content(el)
        n = len(text)
        if n < 500:
            continue
        link_text = sum(len(_text_content(a)) for a in el.iter("a"))
        link_ratio = link_text / max(1, n)
        if link_ratio >= 0.5:
            continue
        # tag count inside (excluding self)
        tag_count = sum(1 for _ in el.iter()) - 1
        density = n / (1 + tag_count)
        # Prefer larger blocks slightly
        score = density * (1 + 0.0005 * n)
        if score > best_score:
            best_score = score
            best = el

    if best is None:
        return None

    md = _walk_to_md(best, url)
    md = _normalize_md(md)
    if md and len(md) >= MIN_ACCEPTABLE_CHARS:
        return md
    return None


def _text_content(el) -> str:
    try:
        return "".join(el.itertext())
    except Exception:
        return ""


# ---------- minimal HTML→Markdown walker for L3 ----------

INLINE_TAGS = {"a", "b", "strong", "i", "em", "u", "code", "span", "font", "small", "sup", "sub"}
BLOCK_TAGS = {"p", "div", "section", "article", "blockquote", "table", "tr", "td", "th",
              "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre"}


def _walk_to_md(el, base_url: str) -> str:
    out: list[str] = []
    _render(el, out, base_url, list_depth=0, in_pre=False)
    text = "".join(out)
    # Collapse any 3+ blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def _render(el, out: list, base_url: str, list_depth: int, in_pre: bool) -> None:
    tag = el.tag.lower() if isinstance(el.tag, str) else None
    text = el.text or ""

    if tag is None or tag in STRIP_TAGS:
        return

    if tag == "br":
        out.append("\n")
        if el.tail:
            out.append(el.tail)
        return

    if tag == "hr":
        out.append("\n\n---\n\n")
        if el.tail:
            out.append(el.tail)
        return

    if tag == "pre":
        code_text = _text_content(el)
        out.append("\n\n```\n" + code_text.rstrip() + "\n```\n\n")
        if el.tail:
            out.append(el.tail)
        return

    if tag == "code" and not in_pre:
        out.append("`" + text)
        for child in el:
            _render(child, out, base_url, list_depth, in_pre)
        out.append("`")
        if el.tail:
            out.append(el.tail)
        return

    if tag == "a":
        href = el.get("href") or ""
        if href:
            href = urljoin(base_url, href)
        link_text_parts: list = []
        if text:
            link_text_parts.append(text)
        for child in el:
            _render(child, link_text_parts, base_url, list_depth, in_pre)
        link_text = "".join(p if isinstance(p, str) else "" for p in link_text_parts).strip()
        if link_text and href:
            out.append(f"[{link_text}]({href})")
        else:
            out.append(link_text or href)
        if el.tail:
            out.append(el.tail)
        return

    if tag == "img":
        src = el.get("src") or ""
        alt = el.get("alt") or ""
        if src:
            out.append(f"![{alt}]({urljoin(base_url, src)})")
        if el.tail:
            out.append(el.tail)
        return

    if tag in ("b", "strong"):
        inner = [text] if text else []
        for child in el:
            _render(child, inner, base_url, list_depth, in_pre)
        body = "".join(p if isinstance(p, str) else "" for p in inner).strip()
        if body:
            out.append(f"**{body}**")
        if el.tail:
            out.append(el.tail)
        return

    if tag in ("i", "em"):
        inner = [text] if text else []
        for child in el:
            _render(child, inner, base_url, list_depth, in_pre)
        body = "".join(p if isinstance(p, str) else "" for p in inner).strip()
        if body:
            out.append(f"*{body}*")
        if el.tail:
            out.append(el.tail)
        return

    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = int(tag[1])
        inner = [text] if text else []
        for child in el:
            _render(child, inner, base_url, list_depth, in_pre)
        body = "".join(p if isinstance(p, str) else "" for p in inner).strip()
        if body:
            out.append(f"\n\n{'#' * level} {body}\n\n")
        if el.tail:
            out.append(el.tail)
        return

    if tag in ("ul", "ol"):
        out.append("\n")
        idx = 1
        for child in el:
            if isinstance(child.tag, str) and child.tag.lower() == "li":
                marker = f"{idx}. " if tag == "ol" else "- "
                idx += 1
                inner: list = []
                if child.text:
                    inner.append(child.text)
                for sub in child:
                    _render(sub, inner, base_url, list_depth + 1, in_pre)
                body = "".join(p if isinstance(p, str) else "" for p in inner).strip()
                indent = "  " * list_depth
                out.append(f"{indent}{marker}{body}\n")
        out.append("\n")
        if el.tail:
            out.append(el.tail)
        return

    if tag == "blockquote":
        inner: list = []
        if text:
            inner.append(text)
        for child in el:
            _render(child, inner, base_url, list_depth, in_pre)
        body = "".join(p if isinstance(p, str) else "" for p in inner).strip()
        if body:
            quoted = "\n".join("> " + line for line in body.split("\n"))
            out.append("\n\n" + quoted + "\n\n")
        if el.tail:
            out.append(el.tail)
        return

    if tag in ("p", "div", "section", "article", "td", "tr", "table"):
        if text:
            out.append(text)
        for child in el:
            _render(child, out, base_url, list_depth, in_pre)
        if tag in ("p", "div", "section", "article"):
            out.append("\n\n")
        elif tag == "tr":
            out.append("\n")
        elif tag == "td":
            out.append(" ")
        if el.tail:
            out.append(el.tail)
        return

    # default: inline pass-through
    if text:
        out.append(text)
    for child in el:
        _render(child, out, base_url, list_depth, in_pre)
    if el.tail:
        out.append(el.tail)


def _normalize_md(md: str) -> str:
    if not md:
        return ""
    # Collapse runs of spaces (but not newlines)
    md = re.sub(r"[ \t]+", " ", md)
    # Trim trailing whitespace per line
    md = "\n".join(line.rstrip() for line in md.split("\n"))
    # Collapse 3+ blank lines
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


# ----------------------------- public API ------------------------------------

def extract(html: str, url: str) -> Extracted:
    """Run the layered extractor. Always returns an Extracted (may be empty)."""
    if not html:
        return Extracted("", "", None, "failed")

    body = _try_trafilatura(html, url)
    used = "trafilatura"
    if body is None:
        body = _try_readability(html, url)
        used = "readability"
    if body is None:
        body = _try_density(html, url)
        used = "density"
    if body is None:
        used = "failed"
        body = ""

    title = _extract_title(html, fallback=_slug_from_url(url))
    published = _extract_published(html, body) if body else None
    return Extracted(title=title, markdown=body, published=published, extractor=used)


def _slug_from_url(url: str) -> str:
    p = urlparse(url)
    parts = [seg for seg in p.path.split("/") if seg]
    if not parts:
        return p.netloc or url
    last = parts[-1]
    if "." in last:
        last = last.rsplit(".", 1)[0]
    return last
