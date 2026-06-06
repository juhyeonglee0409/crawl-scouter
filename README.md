# Crawl Scouter

**Know how to scrape a site before you write a single line of code.**

Scouter is a pre-scraping diagnostic tool. Give it a URL, and it tells you the best way to collect data from that site — what rendering method it uses, where the data lives, what's blocking you, and how much work it'll take.

```
$ scouter https://books.toscrape.com/

Best Path: requests
Estimated Work: ~50 requests, ~2 min
Data: 1,000 products in html.article.product_pod (name, price, availability)
Rendering: SSR_PARTIAL — pagination needed, no JS required
Blockers: none
```

No code written. No trial and error. No "let me try Playwright... no wait, maybe requests... actually it's an API."

Scouter answers the question you should ask first but usually ask last: **How should I approach this site?**

---

## Why

Most scraping projects start with code and end with frustration. You write a scraper, hit a 403, switch tools, hit a CAPTCHA, add headers, get blocked again. Half your time goes to figuring out *how* to scrape — not scraping.

Scouter does that figuring-out step. In under 30 seconds, it tells you:

- **Best Path** — `requests`, `playwright`, `api_direct`, `sitemap`, or `manual_review`
- **Data Location** — where the data lives (HTML tables, embedded JSON, hidden APIs, framework hydration)
- **Blockers & Risks** — bot detection, login requirements, rate limits, PII presence
- **Estimated Work** — total requests, estimated time, pagination strategy
- **Execution Protocol** — a machine-readable JSON spec that a coding agent (Codex, Claude Code) can turn into a working scraper

That last one is the key. Scouter doesn't just diagnose — it generates a complete protocol that an AI coding agent can execute. URL in, scraper spec out.

---

## Install

```bash
pip install crawl-scouter
playwright install chromium
```

From source:

```bash
git clone https://github.com/juhyeonglee0409/crawl-scouter.git
cd crawl-scouter
pip install -e .
playwright install chromium
```

Optional — LLM interpretation layer (requires Anthropic API key):

```bash
pip install crawl-scouter[llm]
```

---

## Usage

Basic diagnosis:

```bash
scouter https://example.com/
```

JSON output:

```bash
scouter https://example.com/ --json
```

HTML report:

```bash
scouter https://example.com/ --html --out report.html
```

With LLM interpretation:

```bash
export ANTHROPIC_API_KEY="sk-..."
scouter https://example.com/ --llm --html --out report.html
```

Generate an agent prompt (for Codex / Claude Code):

```bash
scouter https://example.com/ --agent-prompt --json
```

---

## What Scouter Checks

**Phase 1 — Lightweight HTTP probe** (runs on every URL):

| Check | What it does |
|---|---|
| Rendering detection | SSR, CSR, SSR_HYDRATED, SSR_PARTIAL — with confidence score |
| Data location | HTML tables, script JSON, JSON-LD, framework hydration (Next.js, Nuxt, SvelteKit) |
| API candidates | Hidden API endpoints with grade (A–D) + HEAD verification |
| Bot detection | 20+ provider signatures + Unknown Mitigation fallback |
| robots.txt | RFC 9309 compliant parsing via Protego |
| Sitemap discovery | 15+ candidate paths, recursive index support, .xml.gz |
| Pagination | page/offset/cursor/infinite scroll + totalCount + time estimation |
| Official paths | Public APIs, data exports, Korean platform routing (Naver/Kakao) |

**Phase 2 — Playwright browser** (only when needed: CSR, challenges, login):

| Check | What it does |
|---|---|
| JavaScript rendering | Full browser execution, captures rendered DOM |
| XHR/Fetch interception | Records actual API calls the page makes |
| Challenge detection | Verifies if bot detection passes or blocks |
| Cookie capture | Records session cookies for authenticated paths |

Phase 2 runs automatically when Phase 1 detects CSR or a verification gate. If Playwright isn't needed, it's skipped — keeping diagnosis fast.

---

## Example Output

```
======================================================================
Crawl Scout Report
======================================================================
URL: https://books.toscrape.com/

── Phase 1 — Lightweight ──
- HTTP: 200 / text/html / 51,294 bytes
- Rendering: SSR_PARTIAL (confidence 1.00)
  · data array: html.article.product_pod (20 items)
  · sample keys: name, price, availability
  · total items: 1,000 (pagination needed)
- Selectors: stable (0% random class names)

── Access ──
- robots.txt: no restrictions
- Bot detection: none
- Login required: no

── Best Path ──
→ requests (no JS needed)
  Estimated: ~50 requests, ~2 min at polite delay
  Pagination: offset-based, 20 per page

── Execution Protocol ──
  connection_test: GET https://books.toscrape.com/ → expect 200
  collection: requests + BeautifulSoup
  pagination: page=1..50, delay 2s
  storage: JSON-lines, one record per product
  verification: assert len(records) ≈ 1,000
======================================================================
```

---

## The Philosophy Behind This Tool

Scouter stops at the diagnosis. It tells you what the wire is made of — it doesn't cut it for you.

When Scouter encounters a verification gate it can't pass, it reports `manual_review` and stops. It doesn't attempt to bypass bot detection aggressively. It doesn't generate protocols for sites that actively block automated access.

This is by design. Scouter is part of a larger ecosystem built on a simple principle: **tools are neutral; intent and method draw the line.**

The full philosophy is in *Isaac's Gunsmith for Digital Cowboy* — a manifesto on data access, defense, and where a toolmaker stops. (Coming soon.)

---

## Architecture

```
URL
 │
 ▼
Phase 1: HTTP probe (fast, lightweight)
 ├─ rendering detection
 ├─ data location + array scoring
 ├─ API candidate discovery
 ├─ bot detection (20+ signatures)
 ├─ robots.txt (RFC 9309)
 ├─ sitemap discovery
 └─ pagination analysis
 │
 ├─ SSR/static? → done
 └─ CSR/challenge? → Phase 2
                      │
                      ▼
                    Phase 2: Playwright browser
                     ├─ JS rendering
                     ├─ XHR/Fetch interception
                     ├─ challenge verification
                     └─ cookie capture
                      │
                      ▼
                    Merge Phase 1 + Phase 2
 │
 ▼
Best Path recommendation
 │
 ▼
Execution Protocol (JSON)
 │
 ▼
Agent Prompt (optional — feed to Codex/Claude Code)
```

Each module is independent. Replace any part without breaking the rest.

---

## Tests

```bash
cd tests
python -m pytest test_*.py     # or run individually
```

513 tests. 9 live-site QA passes. See `artifacts/qa/` for QA reports.

---

## Roadmap

Scouter is the first tool in the Isaac's Gunsmith ecosystem:

```
Charles (Scouter) — diagnose          ✅ v0.8.1
Arthur            — collect            🔧 next
Pearson           — store + version    ⬜
Susan             — verify             ⬜
```

---

## License

MIT

---

## Contributing

Issues and PRs welcome. If Scouter misdiagnoses a site, open an issue with the URL — that's the most valuable feedback.

---

*Built by [Isaac](https://github.com/juhyeonglee0409). UA: `CharlesSmith/0.8.1`.*
