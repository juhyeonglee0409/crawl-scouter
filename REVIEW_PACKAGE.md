# Crawl Scouter v0.8 Review Package

Generated: 20260604_040826
Package: crawl-scouter 0.8
Verification: 511 PASS / 0 FAIL
PyPI check: python -m pip index versions crawl-scouter
Install check: python -m pip install crawl-scouter

Recommended source review commands:

`powershell
python -m pip install -e .
scouter --version
scouter --help
cd tests
foreach ($f in Get-ChildItem -Filter 'test_*.py' | Sort-Object Name) { python $f.Name; if ($LASTEXITCODE -ne 0) { exit 1 } }
`

Included:
- Source modules
- Packaging metadata
- README, QUICKSTART, CHANGELOG, LICENSE, AGENTS
- docs/ handover and memo files
- tests/test_*.py only
- QA summaries and release smoke outputs

Excluded:
- caches
- generated reports
- egg-info/build artifacts
- old release snapshots
