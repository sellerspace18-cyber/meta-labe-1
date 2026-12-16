# Meta Lab — current state

## Architecture
- `logger/ -> database/ -> providers/ -> backend/ -> frontend/`
- `whatsapp_web_bridge/` is a standalone, isolated Baileys service.

## WhatsApp Web
- Standalone Baileys bridge handles multiple sessions and inbound/outbound text, image, and audio.
- Session identity, display names, disconnect states, reconnect backoff, send cooldowns, and presence updates are tracked per bridge session.
- Customer profiles, messages, drafts, analysis, deletion, and hourly send limits are scoped to `(session_id, phone_number)`.
- Authenticated SSE updates the active session inbox and marks unread activity on other sessions.
- AI analysis is opt-in with `WA_AUTO_ANALYZE=false` by default; manual analysis remains available.
- The frontend separates session management, customer listing, and conversation actions; large images are resized before upload.
- Outbound replies and media remain explicit, human-approved actions.

## Verification
- Python suite: `.\venv\Scripts\pytest.exe`
- Frontend: `npm.cmd run lint` and `npm.cmd run build`

## External Traffic Gateway
- Central outbound protection and inbound webhook accounting are available through `/api/gateway/*`.
- Traffic rules are persisted per provider; 403/429/5xx/connection failures open circuits after 3 consecutive outbound failures.
- Existing Meta, WhatsApp, Sandbox, Pages, and DeepSeek external call paths use the gateway when present.
- The `Traffic & Shield` ads-configuration tab provides rule edits, circuit resets, filtered logs, and log pruning.
