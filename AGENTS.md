# Crawl Scouter

## Build & Test

Install:

```bash
pip install -r requirements.txt
pip install -e ".[dev]"
playwright install chromium
pip install -e ".[llm]"  # optional: real --llm API calls
```

Run all tests from repo root:

Mac / Linux:

```bash
export PYTHONPATH=".."
export PYTHONIOENCODING="utf-8"
cd tests
for f in test_*.py; do
  python "$f" || exit 1
done
```

Windows PowerShell:

```powershell
$env:PYTHONPATH='..'
$env:PYTHONIOENCODING='utf-8'
cd tests
Get-ChildItem -Filter 'test_*.py' | Sort-Object Name | ForEach-Object {
  python $_.Name
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

Syntax/import smoke:

```bash
python -m py_compile schemas.py fetcher.py robots.py detection.py rendering.py api_candidates.py playwright_phase2.py llm_layer.py protocol_builder.py report_text.py report_html.py scouter.py
python -m mypy
python -c "import scouter; import schemas; assert schemas.VERSION == '0.8.1'"
scouter --version
scouter https://example.com/ --html --out-dir reports
```

## Definition of Done

- All `tests/test_*.py` pass, `0 FAIL`.
- `python -m mypy` succeeds with `0` issues; keep `check_untyped_defs` and `disallow_incomplete_defs` enabled.
- `python -c "import scouter"` succeeds.
- `pip install -e .`, `scouter --version`, and `scouter --help` succeed.
- `schemas.VERSION == "0.8.1"`.
- New behavior has a synthetic fixture test; no live-site test.
- Architecture or CLI changes update `README.md` and `PROGRESS_CHECKLIST.md`.

## Architecture

- `schemas.py`: shared dataclasses, enums, constants, confidence helpers.
- `fetcher.py`: HTTP client, UA/delay policy, response probing.
- `robots.py`: robots.txt handling and sitemap candidate validation.
- `detection.py`: challenge, anti-bot, Unknown Mitigation, visible-content profile.
- `rendering.py`: framework markers and SSR/CSR judgment.
- `api_candidates.py`: HEAD verification for API candidates.
- `playwright_phase2.py`: browser Phase 2 runner; keep Playwright import lazy.
- `llm_layer.py`: optional LLM interpretation; sanitize structured data and lazy-import Anthropic.
- `protocol_builder.py`: rule-based execution protocol builder; read ScoutReport only.
- `report_text.py`: text report formatter.
- `report_html.py`: HTML report formatter, Best Path, risk/work logic.
- `scouter.py`: orchestration, JSON serialization, CLI.

Dependency direction:

```text
schemas -> fetcher -> robots/api_candidates
schemas -> detection -> rendering
schemas + fetcher + rendering -> playwright_phase2
schemas -> llm_layer -> scouter
schemas -> protocol_builder -> scouter
schemas -> report_text/report_html
all feature modules -> scouter
```

`scouter.py` is the top. No module imports `scouter.py`.

## Conventions

- Tests are standalone scripts, not pytest; end with `sys.exit(0 if failed == 0 else 1)`.
- Use dataclasses for report/result records.
- Network requests go through `Fetcher`.
- Default diagnostic UA comes from `schemas.DEFAULT_UA`: `CharlesSmith/{VERSION}`.
- Static analysis additions go in `signals_pro.py`.
- Network validation additions go in the owning module, not reports.
- LLM payloads use sanitized structured data only; never send raw HTML.
- Preserve `signals_pro.py`, `bigarray_v0_2.py`, and `extract_arrays_v0_2.py` unless the task explicitly targets them.

## Boundaries

- Output diagnostic state, risk, and cost variables; do not output legal verdicts.
- Challenge handling records signals only; no automatic bypass, solver, or stealth flow.
- Risk is based on likely harm: overload, fraud, aggressive retry, sensitive data exposure.
- Keep confidence/evidence separate from the headline judgment.

## User Context

- User messages are short and high-stakes.
- Treat statements as instructions or context; avoid turning them into unnecessary questions.
- If corrected, adjust without defending the old path.
- Skip general disclaimers and broad theory.
- Carry work to verification and report the next queued work, priority, and remaining risk.
