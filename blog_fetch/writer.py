"""Write extracted articles as Markdown with YAML frontmatter."""
from __future__ import annotations

import datetime as _dt
import logging
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from slugify import slugify

from blog_fetch.extractor import Extracted

log = logging.getLogger(__name__)


def _yaml_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _slug_for(url: str, title: str) -> str:
    p = urlparse(url)
    parts = [seg for seg in p.path.split("/") if seg]
    candidate = ""
    if parts:
        last = parts[-1]
        if "." in last:
            last = last.rsplit(".", 1)[0]
        candidate = last
    if not candidate:
        candidate = title or "untitled"
    s = slugify(candidate, max_length=120, lowercase=True)
    return s or "untitled"


def write_article(
    out_root: Path,
    url: str,
    extracted: Extracted,
) -> Optional[Path]:
    if not extracted.markdown:
        return None

    netloc = urlparse(url).netloc
    folder = out_root / netloc
    folder.mkdir(parents=True, exist_ok=True)

    slug = _slug_for(url, extracted.title)
    path = folder / f"{slug}.md"
    # On collision, append short suffix
    if path.exists():
        i = 2
        while True:
            cand = folder / f"{slug}-{i}.md"
            if not cand.exists():
                path = cand
                break
            i += 1

    fetched = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fm_lines = [
        "---",
        f'title: "{_yaml_escape(extracted.title or slug)}"',
        f"source: {url}",
        f"fetched: {fetched}",
    ]
    if extracted.published:
        fm_lines.append(f'published: "{_yaml_escape(extracted.published)}"')
    fm_lines.append(f"extractor: {extracted.extractor}")
    fm_lines.append("---")
    fm_lines.append("")

    body = extracted.markdown.rstrip() + "\n"
    path.write_text("\n".join(fm_lines) + body, encoding="utf-8")
    return path
