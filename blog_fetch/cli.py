"""blog-fetch command-line entry point."""
from __future__ import annotations

import argparse
import logging
import sys
import time
from collections import Counter
from pathlib import Path

from blog_fetch.discovery import discover
from blog_fetch.extractor import extract
from blog_fetch.fetcher import Fetcher
from blog_fetch.writer import write_article


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="blog-fetch",
        description="Discover and batch-fetch a whole blog as clean Markdown.",
    )
    p.add_argument("url", help="Site root or index URL (e.g. https://example.com/ or .../articles.html)")
    p.add_argument("--out", default="./output", help="Output root directory (default: ./output)")
    p.add_argument("--max", type=int, default=None, help="Max number of articles to fetch")
    p.add_argument("--delay", type=float, default=1.0, help="Per-domain delay between requests (s)")
    p.add_argument("--only-discover", action="store_true", help="Print URLs and exit, no fetch")
    p.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")
    p.add_argument("--quiet", action="store_true", help="Errors only")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    level = logging.INFO
    if args.verbose:
        level = logging.DEBUG
    elif args.quiet:
        level = logging.ERROR
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    fetcher = Fetcher(delay=args.delay)
    print(f"[discover] {args.url}", file=sys.stderr)
    source, urls = discover(args.url, fetcher)
    print(f"[discover] source={source} found={len(urls)}", file=sys.stderr)

    if args.max is not None:
        urls = urls[: args.max]

    if args.only_discover:
        for u in urls:
            print(u)
        return 0

    if not urls:
        print("[discover] no URLs found; exiting", file=sys.stderr)
        return 1

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    counts: Counter[str] = Counter()
    written = 0
    failed_urls: list[str] = []

    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] {url}", file=sys.stderr)
        html = fetcher.get_text(url)
        if not html:
            counts["fetch_failed"] += 1
            failed_urls.append(url)
            continue
        result = extract(html, url)
        counts[result.extractor] += 1
        if not result.markdown:
            failed_urls.append(url)
            continue
        path = write_article(out_root, url, result)
        if path:
            written += 1
            print(f"      -> {path}  [{result.extractor}, {len(result.markdown)} chars]", file=sys.stderr)

    elapsed = time.monotonic() - start
    print("", file=sys.stderr)
    print(f"[done] wrote {written}/{len(urls)} articles in {elapsed:.1f}s", file=sys.stderr)
    print(f"[done] extractor breakdown: {dict(counts)}", file=sys.stderr)
    if failed_urls:
        print(f"[done] {len(failed_urls)} URL(s) had no extractable content:", file=sys.stderr)
        for u in failed_urls[:10]:
            print(f"        - {u}", file=sys.stderr)
        if len(failed_urls) > 10:
            print(f"        ... and {len(failed_urls)-10} more", file=sys.stderr)
    return 0 if written else 2


if __name__ == "__main__":
    raise SystemExit(main())
