import dotenv from 'dotenv';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const bridgeDirectory = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: path.join(bridgeDirectory, '.env') });

const port = Number(process.env.WA_BRIDGE_PORT || 8002);
const sessionsDir = path.resolve(bridgeDirectory, process.env.WA_SESSIONS_DIR || './sessions');
const mediaDir = path.resolve(bridgeDirectory, process.env.WA_MEDIA_DIR || './media');
const backendWebhookUrl = process.env.BACKEND_WEBHOOK_URL || 'http://127.0.0.1:8001/api/whatsapp-web/webhook';
const bridgeSecret = process.env.WA_BRIDGE_SECRET || '';

if (!Number.isInteger(port) || port < 1 || port > 65535) {
  throw new Error('WA_BRIDGE_PORT must be an integer between 1 and 65535');
}

try {
  const webhookUrl = new URL(backendWebhookUrl);
  if (!['http:', 'https:'].includes(webhookUrl.protocol)) {
    throw new Error();
  }
} catch {
  throw new Error('BACKEND_WEBHOOK_URL must be a valid HTTP or HTTPS URL');
}

export const config = {
  port,
  sessionsDir,
  mediaDir,
  backendWebhookUrl,
  bridgeSecret
};
