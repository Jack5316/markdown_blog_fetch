# Open-Source Prompt and Build Plan

This document contains a complete, reusable prompt and execution plan for building a `blog-fetch` style tool from scratch.

## 1) Product Goal

Build a Python CLI that takes one root blog URL and outputs all discoverable posts as clean Markdown files with frontmatter metadata.

Core requirements:

- Discover article URLs via RSS, sitemap, `llms.txt`, or HTML link pages.
- Fetch pages politely (retry, timeout, configurable delay).
- Extract readable article content without per-domain rules.
- Write Markdown files into `output/<domain>/`.
- Include metadata (`title`, `source`, `fetched`, `published`, `extractor`).

## 2) Complete Build Prompt (Copy/Paste)

Use this prompt with your coding assistant:

```text
Build a production-ready Python CLI named blog-fetch.

Objective:
Given one blog URL, discover article links and export every article into clean Markdown files.

Non-negotiable constraints:
1) No per-domain hardcoding.
2) Layered extraction strategy:
   - First: trafilatura
   - Fallback: readability-lxml + markdownify
   - Last resort: generic text-density heuristic (low link density, high text density)
3) Output frontmatter for every file:
   - title
   - source
   - fetched (UTC ISO8601)
   - published (if available)
   - extractor (which strategy succeeded)
4) CLI usage:
   blog-fetch URL [--out DIR] [--max N] [--delay SECONDS] [--only-discover]
5) Discovery sources:
   - RSS/Atom feeds
   - sitemap.xml (and sitemap index)
   - llms.txt
   - HTML index pages with article-like links
6) Include a polite fetcher:
   - user-agent
   - timeout
   - retries
   - per-request sleep delay
7) Filenames should be slug-based and stable.
8) Codebase structure:
   - blog_fetch/cli.py
   - blog_fetch/discovery.py
   - blog_fetch/fetcher.py
   - blog_fetch/extractor.py
   - blog_fetch/writer.py
   - blog_fetch/__main__.py
9) Packaging:
   - pyproject.toml with console script blog-fetch
10) README:
   - install
   - usage examples
   - explanation of extraction layers
   - output example

Implementation details:
- Python >= 3.9
- dependencies:
  trafilatura, readability-lxml, markdownify, feedparser, lxml, requests, beautifulsoup4, python-slugify
- Keep modules focused and testable.
- Add type hints for public functions.
- Keep markdown output readable and normalized.

Acceptance criteria:
1) `python -m blog_fetch <url> --only-discover` prints discovered article URLs.
2) `python -m blog_fetch <url>` writes markdown files to output/<domain>/.
3) Works on both modern and legacy blog layouts.
4) No domain-specific parsing hacks required.
```

## 3) Engineering Plan

### Step A - Bootstrap project

1. Create package skeleton and CLI entrypoint.
2. Add dependencies to `requirements.txt` / `pyproject.toml`.
3. Implement argument parsing in `cli.py`.

### Step B - URL discovery pipeline

1. Try feed discovery and parse RSS/Atom entries.
2. Try sitemap discovery and recursively parse sitemap indexes.
3. Parse `llms.txt` if present.
4. Fallback to HTML link extraction from likely index pages.
5. Normalize URLs, deduplicate, and filter obvious non-article pages.

### Step C - Fetching layer

1. Implement resilient `GET` with timeout/retry.
2. Add stable user-agent header.
3. Add configurable delay between requests.
4. Return text plus final URL after redirects.

### Step D - Extraction layer

1. Attempt `trafilatura` extraction.
2. On failure, attempt `readability-lxml` + `markdownify`.
3. On failure, run text-density extraction:
   - score by text length and link ratio
   - prefer paragraph-rich nodes
   - convert selected subtree to markdown-like text
4. Extract title and optional published date from available metadata.

### Step E - Writer

1. Create output directory `output/<domain>/`.
2. Slugify title/URL to deterministic filename.
3. Write frontmatter + markdown body.
4. Prevent empty writes; skip with warning if extraction failed.

### Step F - CLI orchestration

1. Run discovery.
2. Optionally print only list (`--only-discover`).
3. Iterate with optional max cap (`--max`).
4. Fetch + extract + write each article.
5. Print concise progress and summary.

### Step G - Documentation and release

1. README with install/usage/output.
2. `.gitignore` for local artifacts.
3. MIT license file.
4. Tag first release.

## 4) Optional Enhancements

- Concurrent fetching with per-domain rate limit.
- Resume mode to skip existing files.
- JSONL index file for metadata aggregation.
- `--include` / `--exclude` URL pattern filters.
- Optional HTML snapshot archive.

## 5) Suggested Open-Source Checklist

- [ ] Add `LICENSE` (MIT).
- [ ] Add contribution guide.
- [ ] Add issue templates.
- [ ] Add basic tests for discovery and extraction.
- [ ] Add CI for lint + tests.
- [ ] Publish first release notes.

