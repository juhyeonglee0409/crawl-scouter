# CrawlScouter v0.10.0 Release Notes

v0.10.0 = v0.9 Engage profile + protocol JSON contract/risk ordering/MCP JSON.

- Added `diagnostic_findings` to ExecutionProtocol for API/sitemap/RSC provenance.
- Fixed risk ordering so `profile_cleared` does not override robots, login, or terms risk.
- Added MCP `scout_json` and `scout_protocol` tools while keeping `scout_site`.
- Preserved profile secret redaction in report/protocol JSON.
- Added bounded Playwright `browser_probe` diagnostics for `manual_review` or
  `restricted` protocols. It records page visibility, checkpoint/CAPTCHA/login
  and rate-limit signals, URL resolution hints, and candidate links/forms/buttons
  without bypassing access gates.
- Added `--browser-probe` and `--no-browser-probe` CLI controls.
- Hardened artifact handling: browser-probe artifacts require explicit
  `--save-raw`; raw HTML and screenshots are suppressed in profile/session
  contexts; reports include saved/not-saved status and reasons.
- Sanitized browser-probe target/rendered/candidate URLs so query values are not
  preserved in report/protocol JSON.
