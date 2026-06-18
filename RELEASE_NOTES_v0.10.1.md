# scouter-charles v0.10.1 Release Notes

v0.10.1 = v0.10.0 patch release for bounded API body summary support and profile-intent endpoint promotion.

- Bumped package/runtime version and default UA to `CharlesSmith/0.10.1`.
- Added bounded in-memory JSON body summary handling for allowed XHR/fetch API responses.
- Added CHZZK channel API profile classification for `service/v1/channels/{hash}` when channel identity fields are present.
- Kept videos, clips, and other contextual endpoints out of profile-primary promotion.
- Preserved raw JSON body, raw HTML, screenshot, token, cookie, and auth-value storage prohibitions.
- Added regression coverage for CHZZK API body capture and protocol promotion behavior.

