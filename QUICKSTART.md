# Quickstart

External review path for Crawl Scouter.

## 1. Environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
pip install -e ".[dev]"
playwright install chromium
```

Mac / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
pip install -e ".[dev]"
playwright install chromium
```

Optional real LLM calls:

```bash
pip install -r requirements-llm.txt
# or
pip install -e ".[llm]"
```

## 2. Smoke Test

Windows PowerShell:

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -m py_compile schemas.py fetcher.py robots.py detection.py rendering.py api_candidates.py playwright_phase2.py llm_layer.py protocol_builder.py report_text.py report_html.py scouter.py
python -m mypy
python -c "import scouter; import schemas; assert schemas.VERSION == '0.8.1'"
scouter --version
```

Mac / Linux:

```bash
export PYTHONIOENCODING="utf-8"
python -m py_compile schemas.py fetcher.py robots.py detection.py rendering.py api_candidates.py playwright_phase2.py llm_layer.py protocol_builder.py report_text.py report_html.py scouter.py
python -m mypy
python -c "import scouter; import schemas; assert schemas.VERSION == '0.8.1'"
scouter --version
```

## 3. Full Test

Windows PowerShell:

```powershell
$env:PYTHONPATH = ".."
$env:PYTHONIOENCODING = "utf-8"
cd tests
Get-ChildItem -Filter "test_*.py" | Sort-Object Name | ForEach-Object {
  python $_.Name
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

Mac / Linux:

```bash
export PYTHONPATH=".."
export PYTHONIOENCODING="utf-8"
cd tests
for f in test_*.py; do
  python "$f" || exit 1
done
```

## 4. Generate Reports

```bash
scouter https://quotes.toscrape.com/ --html --out reports/quotes_toscrape.html
scouter https://quotes.toscrape.com/ --json --out reports/quotes_toscrape.json
scouter https://quotes.toscrape.com/ --agent-prompt --json --out reports/quotes_toscrape_protocol.json
scouter https://quotes.toscrape.com/ --html --out-dir reports
```

Default output directory:

```bash
export SCOUTER_OUTPUT_DIR="reports"
scouter https://quotes.toscrape.com/ --html
scouter https://quotes.toscrape.com/ --json
```

Output priority: `--out` > `--out-dir` > `SCOUTER_OUTPUT_DIR` > stdout.

Expected:

- `diagnostic_version` is `0.8.1`.
- `diagnostic_ua` is `CharlesSmith/0.8.1`.
- HTML includes `Best Path`, `Best Path Trace`, and `Execution Protocol`.
- JSON includes `protocol.best_path_trace`, `selector_hints`, and `wait_condition`.
