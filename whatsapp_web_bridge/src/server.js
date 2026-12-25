import { readFile } from 'node:fs/promises';
import path from 'node:path';
import express from 'express';
import pino from 'pino';
import { config } from './config.js';
import {
  autoStartSavedSessions,
  getSessionStatus,
  fetchProfilePicture,
  listSessions,
  logoutSession,
  sendMessage,
  startSession
} from './sessionManager.js';

const app = express();
const logger = pino({ level: process.env.LOG_LEVEL || 'info' });

app.use(express.json({ limit: '26mb' }));

app.get('/health', (_request, response) => {
  response.json({ status: 'ok', service: 'whatsapp-web-bridge' });
});

app.use((request, response, next) => {
  if (config.bridgeSecret && request.get('X-Bridge-Secret') !== config.bridgeSecret) {
    response.status(401).json({ error_code: 'BRIDGE_AUTH_ERR', message: 'Invalid or missing bridge secret' });
    return;
  }
  next();
});

app.get('/sessions', async (_request, response) => {
  try {
    response.json({ sessions: await listSessions() });
  } catch {
    response.status(500).json({ error_code: 'INTERNAL_ERR', message: 'Unable to list sessions' });
  }
});

app.post('/sessions/:sessionId/start', async (request, response) => {
  try {
    response.status(200).json(await startSession(request.params.sessionId));
  } catch (error) {
    const invalidSession = error.message.startsWith('session_id must match');
    response.status(invalidSession ? 400 : 500).json({
      error_code: invalidSession ? 'INVALID_SESSION_ID' : 'SESSION_START_ERR',
      message: invalidSession ? error.message : 'Unable to start session'
    });
  }
});

app.get('/sessions/:sessionId/status', (request, response) => {
  try {
    response.json(getSessionStatus(request.params.sessionId));
  } catch (error) {
    response.status(400).json({ error_code: 'INVALID_SESSION_ID', message: error.message });
  }
});

app.get('/sessions/:sessionId/contacts/:jid/avatar', async (request, response) => {
  const { sessionId, jid } = request.params;
  if (!/^[a-zA-Z0-9_-]{2,40}$/.test(sessionId) || !/^[0-9]+(?::[0-9]+)?@(?:s\.whatsapp\.net|lid)$/.test(jid)) {
    response.status(400).json({ error_code: 'INVALID_CONTACT_JID', message: 'Invalid WhatsApp contact JID' });
    return;
  }
  response.json({
    avatar_url: await fetchProfilePicture(sessionId, jid)
  });
});

app.post('/sessions/:sessionId/logout', async (request, response) => {
  try {
    response.json(await logoutSession(request.params.sessionId));
  } catch {
    response.status(500).json({ error_code: 'SESSION_LOGOUT_ERR', message: 'Unable to log out session' });
  }
});

app.post('/messages/send', async (request, response) => {
  const {
    session_id: sessionId,
    phone_number: phoneNumber,
    text,
    media_type: mediaType,
    media_base64: mediaBase64,
    mime_type: mimeType,
    caption
  } = request.body || {};
  try {
    const result = await sendMessage(sessionId, phoneNumber, text, {
      mediaType,
      mediaBase64,
      mimeType,
      caption
    });
    response.json({
      status: 'sent',
      message_id: result?.key?.id || null,
      media_filename: result?.media_filename || null
    });
  } catch (error) {
    const invalidInput = /must /.test(error.message);
    const cooldown = error.code === 'SEND_COOLDOWN';
    const sessionState = error.code === 'SESSION_BANNED' || error.code === 'SESSION_NOT_CONNECTED';
    response.status(cooldown ? 429 : invalidInput ? 400 : sessionState ? 409 : 500).json({
      error_code: cooldown
        ? 'SEND_COOLDOWN'
        : error.code === 'SESSION_BANNED'
          ? 'SESSION_BANNED'
          : invalidInput
            ? 'INVALID_MESSAGE'
            : sessionState
              ? 'SESSION_NOT_CONNECTED'
              : 'MESSAGE_SEND_ERR',
      message: cooldown || invalidInput || sessionState ? error.message : 'Unable to send message'
    });
  }
});

app.get('/media/:filename', async (request, response) => {
  const filename = request.params.filename;
  if (
    typeof filename !== 'string'
    || path.basename(filename) !== filename
    || !/^[A-Za-z0-9_-]{2,40}_[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp|gif|ogg|mp3|m4a|wav|aac|opus|mp4|mov|pdf|doc|docx|txt|csv|zip)$/i.test(filename)
  ) {
    response.status(400).json({ error_code: 'INVALID_MEDIA_FILENAME', message: 'Invalid media filename' });
    return;
  }
  const mediaPath = path.resolve(config.mediaDir, filename);
  if (!mediaPath.startsWith(`${path.resolve(config.mediaDir)}${path.sep}`)) {
    response.status(400).json({ error_code: 'INVALID_MEDIA_FILENAME', message: 'Invalid media filename' });
    return;
  }
  try {
    const content = await readFile(mediaPath);
    response.type(path.extname(filename)).send(content);
  } catch (error) {
    if (error.code === 'ENOENT') {
      response.status(404).json({ error_code: 'MEDIA_NOT_FOUND', message: 'Media file was not found' });
      return;
    }
    logger.error({ error_code: 'MEDIA_READ_ERR' }, 'Unable to read WhatsApp media');
    response.status(500).json({ error_code: 'MEDIA_READ_ERR', message: 'Unable to read media file' });
  }
});

app.use((error, _request, response, _next) => {
  if (error && (error.type === 'entity.too.large' || error.status === 413)) {
    response.status(413).json({
      error_code: 'PAYLOAD_TOO_LARGE',
      message: 'Media payload is too large (max 16 MB raw / 25 MB JSON overhead).'
    });
    return;
  }
  logger.error('Request could not be processed');
  response.status(400).json({ error_code: 'INVALID_REQUEST', message: 'Request body must be valid JSON' });
});

app.listen(config.port, () => {
  logger.info({ port: config.port }, 'WhatsApp Web bridge listening');
  void autoStartSavedSessions().catch((error) => {
    logger.error({ error: error.message }, 'Unable to automatically start saved WhatsApp sessions');
  });
});
