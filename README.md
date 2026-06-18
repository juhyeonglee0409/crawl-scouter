# scouter-charles v0.10.1 Pipeline Contract

Current specification: `SPEC_Charles_v0_10_1.md`.

Charles v0.10.1 is v0.10.0 plus bounded API body summary classification for profile-intent public JSON endpoints.

The default path remains conservative: `scouter URL --json --out report.json`
uses `httpx` first and keeps v0.8 behavior. When Phase 1 sees a checkpoint,
HTTP 429, or another access boundary, v0.10.1 records that signal and can run a
profile-aware Phase 2 with `curl_cffi` when the operator provides an approved
browser profile.

## CLI

```powershell
scouter https://target.example --json --out report.json
scouter https://target.example --engage --transport curl_cffi --profile profile.json --json --out report.json
scouter https://target.example --engage --transport curl_cffi --profile profile.json --save-raw --out-dir run_output
scouter https://target.example --json --no-browser-probe --out report.json
```

Useful options:

- `--transport httpx|curl_cffi|playwright`
- `--profile profile.json`
- `--save-raw` to store allowed diagnostic artifacts
- `--browser-probe` / `--no-browser-probe`
- `--max-requests N`
- `--max-runtime SECONDS`
- `--force` for overwriting an explicit `--out` file

Auto-generated output names never overwrite existing files; a numeric suffix is
added on collision. Explicit `--out` fails if the file exists unless `--force`
is set.

## Profile Format

Profile values are used in memory. Reports and generated protocols store only
whether a profile was provided, header names, cookie names, and transport type.
They do not store cookie/header values.

```json
{
  "type": "browser",
  "transport": "curl_cffi",
  "user_agent": "Mozilla/5.0 Example Browser",
  "headers": {
    "X-Trace": "synthetic"
  },
  "cookies": {
    "_gate": "example-cookie",
    "session_csrf": "example-token",
    "callback_url": "https://target.example"
  }
}
```

## Engage Phase 2

When Phase 1 records an access boundary and a profile or `curl_cffi` transport
is available, Charles performs a second fetch with Chrome impersonation and the
approved profile values. If it receives HTTP 200 with actual HTML and no
detected boundary, it records `checkpoint_cleared=true`.

If Next.js RSC scripts are present, v0.10.1 counts `self.__next_f.push(...)`
entries and summarizes payload array candidates. A generated Arthur protocol may
select:

```json
{
  "best_path": "rsc_payload",
  "transport": "curl_cffi",
  "profile_required": true,
  "collection_plan": {
    "source": "next_rsc_payload"
  }
}
```

## Browser Probe

When the generated protocol is `best_path=manual_review` or has
`gate_status=restricted`, Charles runs a bounded Playwright browser probe by
default. The probe diagnoses visibility and access boundaries; it does not
bypass login, CAPTCHA, security checkpoints, or rate limits.

The probe records structured fields including:

- rendered URL, title, status code, HTML length, and visible text sample
- candidate links, forms, and buttons with URL query values redacted
- `checkpoint_detected`, `captcha_detected`, `login_required_likely`,
  `rate_limited`, and `visible_content_likely`
- `url_resolution_needed`, `url_candidates`, and
  `profile_or_session_likely_needed`
- artifact state fields such as `browser_probe_screenshot_saved` and
  `browser_probe_raw_saved`

Use `--no-browser-probe` to disable this diagnostic when a run must avoid any
browser render step.

## Artifact Safety

Charles stores profile values in memory only. Report/protocol JSON may record
profile presence, transport type, header names, cookie names, and artifact status
fields, but never cookie/header/token values.

`--save-raw` is required before browser-probe artifacts can be written. Without
`--save-raw`, `browser_probe_artifacts_allowed=false` and no screenshot or raw
HTML is written.

Raw HTML from browser_probe and Engage Profile Phase 2 is not saved when a
profile/session context is present. The corresponding status fields are set to
`browser_probe_raw_saved=false` or `raw_artifact_saved=false` with a
`disabled_profile_or_session_context` reason.

Screenshots can contain visible page content. Browser-probe screenshots are
saved only when `--save-raw` is explicit and no profile/session context is
present. In profile/session contexts they are suppressed with
`browser_probe_screenshot_saved=false` and
`browser_probe_screenshot_save_reason=disabled_profile_or_session_context`.

## GitHub Safety

Fixtures and docs use synthetic domains and values only, such as
`https://target.example`, `_gate`, `session_csrf`, `example-cookie`, and
`example-token`. Do not commit real target domains, real cookie values, browser
profile exports, raw HTML from private runs, or generated reports containing
site-specific data.

