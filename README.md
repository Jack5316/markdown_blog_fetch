# blog-fetch

A general-purpose CLI that takes one URL and dumps an entire blog as clean Markdown.

Inspired by [42md's](https://42md.cc/blog/web-fetch-upgrade) `--site` mode. Probes a site for an index (RSS / sitemap / `llms.txt` / HTML link list), then batch-fetches each article and runs it through a layered extractor that degrades gracefully:

1. **trafilatura** — handles ~95% of modern blogs
2. **readability-lxml + markdownify** — handles older or minimal HTML
3. **text-density heuristic** — domain-agnostic last-resort that picks the densest low-link-ratio element and walks it to Markdown (catches legacy layouts like Paul Graham's `<font>`-in-nested-tables)

No per-domain hacks.

## Open-source build prompt/plan

For people who want to build a similar app themselves, see `OPEN_SOURCE_PROMPT_AND_PLAN.md` for a complete reusable prompt and a full implementation plan.

## Install

```bash
pip install -r requirements.txt
# or, as an installed CLI:
pip install -e .
```

## Use

```bash
# discover only — print the URL list, don't download
python -m blog_fetch https://stephango.com/ --only-discover

# fetch everything to ./output/<domain>/
python -m blog_fetch https://stephango.com/

# fetch first N for sanity-checking, custom delay, custom output dir
python -m blog_fetch https://paulgraham.com/articles.html --max 5 --delay 0.5 --out ./out
```

## Output

```
output/
└── paulgraham.com/
    ├── greatwork.md
    ├── kids.md
    └── ...
```

Each file:

```markdown
---
title: "How to Do Great Work"
source: https://paulgraham.com/greatwork.html
fetched: 2026-04-20T12:00:00Z
published: 2023-07
extractor: density
---

July 2023

If you collected lists of techniques for doing great work in a lot of different fields, ...
```

## CLI

```
blog-fetch URL [--out DIR] [--max N] [--delay SECONDS] [--only-discover]
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--out` | `./output` | Output root directory |
| `--max` | unlimited | Cap on number of articles |
| `--delay` | `1.0` | Per-domain delay between requests (seconds) |
| `--only-discover` | off | Print discovered URLs and exit |
