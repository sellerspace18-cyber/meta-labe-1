# Meta Lab — current state

## Architecture
- `logger/ -> database/ -> providers/ -> backend/ -> frontend/`
- `whatsapp_web_bridge/` is a standalone, isolated Baileys service.

## WhatsApp Web
- Standalone Baileys bridge handles multiple sessions and inbound/outbound text, image, and audio.
- Authenticated SSE updates the session grid and customer inbox without idle database polling.
- Outbound replies and media remain explicit, human-approved actions.

## Verification
- Python suite: `.\venv\Scripts\pytest.exe`
- Frontend: `npm.cmd run lint` and `npm.cmd run build`
