# Meta Lab — current state

## Architecture
- `logger/ -> database/ -> providers/ -> backend/ -> frontend/`
- `whatsapp_web_bridge/` is a standalone, isolated Baileys service.

## Latest completed
- Phase 8: DeepSeek AI chat.
- Phase 9: `whatsapp_web_bridge/` connected live via Baileys.
- Step 2: Channel-agnostic conversation storage and backend bridge integration implemented.
- Step 3: DeepSeek understanding and human-approved draft replies implemented.
- Step 4: Isolated `/whatsapp-web` frontend with explicit session, analysis, approval, and send actions.
- Step 5: Bridge status/LID cleanup and authenticated customer/message CRUD implemented.

## Next active
- Verify full integration against the running WhatsApp Web API.
