import { mkdir, readdir, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import makeWASocket, {
  DisconnectReason,
  downloadMediaMessage,
  fetchLatestBaileysVersion,
  useMultiFileAuthState
} from 'baileys';
import pino from 'pino';
import qrcode from 'qrcode-terminal';
import { config } from './config.js';

const logger = pino({ level: process.env.LOG_LEVEL || 'info' });
const sessions = new Map();
const profilePictureCache = new Map();
const sessionIdPattern = /^[a-zA-Z0-9_-]{2,40}$/;
const reconnectDelaysMs = [5000, 15000, 30000, 60000];
const maxReconnectAttempts = 5;
const sendCooldownMs = 2000;
const mediaExtensions = {
  'image/jpeg': 'jpg',
  'image/png': 'png',
  'image/webp': 'webp',
  'image/gif': 'gif',
  'audio/ogg': 'ogg',
  'audio/mpeg': 'mp3',
  'audio/mp4': 'm4a',
  'audio/aac': 'aac',
  'audio/wav': 'wav',
  'audio/x-wav': 'wav',
  'audio/opus': 'opus',
  'video/mp4': 'mp4',
  'video/quicktime': 'mov',
  'application/pdf': 'pdf',
  'application/msword': 'doc',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
  'text/plain': 'txt',
  'text/csv': 'csv',
  'application/zip': 'zip'
};

function assertSessionId(sessionId) {
  if (typeof sessionId !== 'string' || !sessionIdPattern.test(sessionId)) {
    throw new Error('session_id must match ^[a-zA-Z0-9_-]{2,40}$');
  }
}

function getOrCreateSession(sessionId) {
  assertSessionId(sessionId);
  if (!sessions.has(sessionId)) {
    sessions.set(sessionId, {
      status: 'IDLE',
      qr: null,
      last_error: null,
      socket: null,
      reconnectTimer: null,
      generation: 0,
      loggingOut: false,
      reconnectAttempts: 0,
      phone_number: null,
      lastSendAt: 0
    });
  }
  return sessions.get(sessionId);
}

async function notifyBackend(payload) {
  const headers = { 'Content-Type': 'application/json' };
  if (config.bridgeSecret) {
    headers['X-Bridge-Secret'] = config.bridgeSecret;
  }

  try {
    const response = await fetch(config.backendWebhookUrl, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(5000)
    });
    if (!response.ok) {
      const body = await response.text().catch(() => '');
      logger.warn(
        { status: response.status, body },
        'Backend webhook returned a non-success status'
      );
    }
  } catch {
    logger.warn('Backend webhook is unavailable');
  }
}

function updateStatus(sessionId, session, status, qr = session.qr) {
  const changed = session.status !== status || session.qr !== qr;
  session.status = status;
  session.qr = qr;
  if (changed) {
    void notifyBackend({
      event_type: 'session_status',
      session_id: sessionId,
      status,
      last_error: session.last_error,
      phone_number: session.phone_number
    });
  }
}

function scheduleReconnect(sessionId, session) {
  if (session.reconnectTimer || session.loggingOut || session.reconnectAttempts >= maxReconnectAttempts) {
    return;
  }
  const attempt = ++session.reconnectAttempts;
  const delay = reconnectDelaysMs[Math.min(attempt - 1, reconnectDelaysMs.length - 1)];
  session.reconnectTimer = setTimeout(() => {
    session.reconnectTimer = null;
    connectSession(sessionId).catch(() => {
      logger.error({ session_id: sessionId }, 'WhatsApp session reconnect failed');
    });
  }, delay);
}

async function connectSession(sessionId, forceReconnect = false) {
  const session = getOrCreateSession(sessionId);
  if (forceReconnect) {
    session.reconnectAttempts = 0;
    if (session.reconnectTimer) {
      clearTimeout(session.reconnectTimer);
      session.reconnectTimer = null;
    }
  }
  if (session.status === 'CONNECTED' && forceReconnect && session.socket) {
    const previousSocket = session.socket;
    session.socket = null;
    previousSocket.end(new Error('Manual WhatsApp session reconnect requested'));
    updateStatus(sessionId, session, 'DISCONNECTED', null);
  }
  if (
    session.status === 'CONNECTING'
    || session.status === 'CONNECTED'
    || session.status === 'QR_READY'
  ) {
    return getSessionStatus(sessionId);
  }

  session.loggingOut = false;
  const generation = ++session.generation;
  updateStatus(sessionId, session, 'CONNECTING', null);

  let socket;
  try {
    await mkdir(config.sessionsDir, { recursive: true });
    const authDirectory = path.join(config.sessionsDir, sessionId);
    const { state, saveCreds } = await useMultiFileAuthState(authDirectory);
    if (generation !== session.generation) {
      return getSessionStatus(sessionId);
    }

    const { version } = await fetchLatestBaileysVersion();
    socket = makeWASocket({
      version,
      auth: state,
      browser: ['MetaLab', 'Chrome', '1.0.0'],
      logger: pino({ level: 'warn' }),
      syncFullHistory: false,
      markOnlineOnConnect: true
    });
    session.socket = socket;

    socket.ev.on('creds.update', () => {
      void saveCreds().catch(() => {
        logger.error({ session_id: sessionId }, 'Unable to save WhatsApp session credentials');
      });
    });

    socket.ev.on('connection.update', ({ connection, lastDisconnect, qr }) => {
      if (session.socket !== socket) {
        return;
      }

      if (qr) {
        qrcode.generate(qr, { small: true });
        updateStatus(sessionId, session, 'QR_READY', qr);
      }
      if (connection === 'open') {
        session.phone_number = socket.user?.id?.split(':')[0]?.split('@')[0] || null;
        session.last_error = null;
        session.reconnectAttempts = 0;
        updateStatus(sessionId, session, 'CONNECTED', null);
      }
      if (connection === 'close') {
        session.socket = null;
        const statusCode = lastDisconnect?.error?.output?.statusCode;
        const errorMessage = lastDisconnect?.error?.message || 'Unknown disconnect';
        session.last_error = errorMessage;
        if (session.loggingOut) {
          return;
        }

        if (statusCode === DisconnectReason.loggedOut) {
          logger.warn(
            { session_id: sessionId, statusCode, error: errorMessage },
            'WhatsApp session logged out; automatic reconnect stopped'
          );
          session.last_error = errorMessage;
          updateStatus(sessionId, session, 'LOGGED_OUT', null);
          void rm(path.join(config.sessionsDir, sessionId), { recursive: true, force: true }).catch(() => {
            logger.error({ session_id: sessionId }, 'Unable to clear logged-out WhatsApp credentials');
          });
          return;
        }

        if (statusCode === 403) {
          logger.warn(
            { session_id: sessionId, statusCode, error: errorMessage },
            'WhatsApp session is banned or forbidden; automatic reconnect stopped'
          );
          session.last_error = errorMessage;
          updateStatus(sessionId, session, 'BANNED', null);
          return;
        }

        if (statusCode === DisconnectReason.connectionReplaced || statusCode === 440) {
          logger.warn(
            { session_id: sessionId, statusCode, error: errorMessage },
            'WhatsApp session was replaced; automatic reconnect stopped'
          );
          session.last_error = errorMessage;
          updateStatus(sessionId, session, 'REPLACED', null);
          return;
        }

        logger.warn(
          { session_id: sessionId, statusCode, error: errorMessage },
          'WhatsApp session closed'
        );
        session.last_error = errorMessage;
        if (session.reconnectAttempts >= maxReconnectAttempts) {
          updateStatus(sessionId, session, 'DISCONNECTED', null);
          logger.warn(
            { session_id: sessionId, attempts: session.reconnectAttempts },
            'WhatsApp reconnect limit reached; automatic reconnect stopped'
          );
          return;
        }
        updateStatus(sessionId, session, 'DISCONNECTED', null);
        scheduleReconnect(sessionId, session);
      }
    });

    socket.ev.on('messages.upsert', ({ type, messages }) => {
      logger.info({ session_id: sessionId, type, count: messages.length }, 'messages.upsert received');
      if (type !== 'notify' && type !== 'append') {
        return;
      }
      for (const message of messages) {
        void forwardInboundMessage(sessionId, message);
      }
    });
  } catch (error) {
    if (session.socket === socket) {
      session.socket = null;
    }
    session.last_error = error instanceof Error ? error.message : 'Unable to connect WhatsApp session';
    updateStatus(sessionId, session, 'DISCONNECTED', null);
    if (!session.loggingOut) {
      scheduleReconnect(sessionId, session);
    }
    throw error;
  }

  return getSessionStatus(sessionId);
}

export async function fetchProfilePicture(sessionId, jid) {
  if (!jid) return null;
  const cacheKey = `${sessionId}:${jid}`;
  if (profilePictureCache.has(cacheKey)) {
    return profilePictureCache.get(cacheKey);
  }
  const socket = sessions.get(sessionId)?.socket;
  if (!socket) return null;
  try {
    const url = await socket.profilePictureUrl(jid, 'image');
    profilePictureCache.set(cacheKey, url || null);
    return url || null;
  } catch {
    profilePictureCache.set(cacheKey, null);
    return null;
  }
}

function unwrapMessage(message) {
  let content = message.message;
  while (content) {
    const wrappedContent = content.ephemeralMessage?.message
      || content.viewOnceMessage?.message
      || content.viewOnceMessageV2?.message
      || content.viewOnceMessageV2Extension?.message
      || content.documentWithCaptionMessage?.message
      || content.editedMessage?.message?.protocolMessage?.editedMessage;
    if (!wrappedContent) {
      break;
    }
    content = wrappedContent;
  }

  return content;
}

function extractText(content) {
  return content?.conversation
    || content?.extendedTextMessage?.text
    || content?.imageMessage?.caption
    || content?.videoMessage?.caption
    || content?.documentMessage?.caption
    || '';
}

async function forwardInboundMessage(sessionId, message) {
  const key = message.key || {};
  const conversationId = key.remoteJid;
  const content = unwrapMessage(message);
  const messageType = content?.imageMessage
    ? 'image'
    : content?.videoMessage
      ? 'video'
    : content?.audioMessage
      ? 'audio'
      : content?.documentMessage
        ? 'document'
      : 'text';
  let text = extractText(content);
  if (!text && messageType !== 'text') {
    text = `[${messageType === 'image' ? 'Image' : 'Audio'}]`;
  }
  let mediaFilename = null;
  let mediaMime = null;
  logger.info(
    {
      session_id: sessionId,
      remoteJid: conversationId,
      fromMe: Boolean(key.fromMe),
      hasText: Boolean(text),
      messageKeys: Object.keys(message.message || {})
    },
    'Processing inbound WhatsApp message'
  );

  if (
    !conversationId
    || conversationId === 'status@broadcast'
    || conversationId.endsWith('@g.us')
  ) {
    return;
  }

  if (key.fromMe) {
    const phoneJid = key.remoteJidAlt || key.participantAlt || conversationId;
    await notifyBackend({
      event_type: 'inbound_message',
      session_id: sessionId,
      message_id: key.id || '',
      conversation_id: conversationId,
      phone_number: phoneJid.split('@')[0].split(':')[0],
      text,
      from_me: true,
      message_type: 'text'
    });
    return;
  }

  if (!text) {
    return;
  }

  if (messageType !== 'text') {
    try {
      const buffer = await downloadMediaMessage(
        message,
        'buffer',
        {},
        { logger, reuploadRequest: sessions.get(sessionId)?.socket?.updateMediaMessage }
      );
      if (Buffer.isBuffer(buffer)) {
        mediaMime = content.imageMessage?.mimetype
          || content.videoMessage?.mimetype
          || content.documentMessage?.mimetype
          || content.audioMessage?.mimetype
          || 'application/octet-stream';
        const extension = mediaExtensions[mediaMime]
          || (messageType === 'image' ? 'jpg' : messageType === 'video' ? 'mp4' : messageType === 'document' ? 'bin' : 'ogg');
        const safeMessageId = String(key.id || randomUUID()).replace(/[^A-Za-z0-9._-]/g, '_');
        mediaFilename = `${sessionId}_${safeMessageId}.${extension}`;
        await mkdir(config.mediaDir, { recursive: true });
        await writeFile(path.join(config.mediaDir, mediaFilename), buffer);
      }
    } catch (error) {
      logger.warn({ session_id: sessionId }, 'Unable to download inbound WhatsApp media');
    }
  }

  let phoneJid = key.remoteJidAlt || key.participantAlt;
  if (!phoneJid && conversationId.endsWith('@lid')) {
    try {
      phoneJid = await sessions.get(sessionId)?.socket?.signalRepository?.lidMapping?.getPNForLID?.(conversationId);
    } catch (error) {
      logger.warn(
        { session_id: sessionId, error: error.message },
        'Unable to resolve WhatsApp LID to phone JID'
      );
    }
  }
  phoneJid = phoneJid || conversationId;
  const pushName = typeof message.pushName === 'string' ? message.pushName.trim() : '';
  const avatarUrl = await fetchProfilePicture(sessionId, conversationId);
  const rawTimestamp = message.messageTimestamp;
  const numericTimestamp = Number(rawTimestamp?.toString?.() ?? rawTimestamp);
  await notifyBackend({
    event_type: 'inbound_message',
    session_id: sessionId,
    message_id: key.id || '',
    conversation_id: conversationId,
    phone_number: phoneJid.split('@')[0].split(':')[0],
    text,
    message_type: messageType,
    media_filename: mediaFilename,
    media_mime: mediaMime,
    push_name: pushName || null,
    avatar_url: avatarUrl,
    timestamp: Number.isFinite(numericTimestamp) ? numericTimestamp : Math.floor(Date.now() / 1000)
  });
}

export async function startSession(sessionId) {
  assertSessionId(sessionId);
  return connectSession(sessionId, true);
}

export async function autoStartSavedSessions() {
  let directoryEntries;
  try {
    directoryEntries = await readdir(config.sessionsDir, { withFileTypes: true });
  } catch (error) {
    if (error.code === 'ENOENT') {
      return;
    }
    throw error;
  }

  const sessionDirectories = directoryEntries.filter(
    (entry) => entry.isDirectory() && sessionIdPattern.test(entry.name)
  );
  await Promise.all(sessionDirectories.map(async (entry) => {
    try {
      await connectSession(entry.name);
    } catch (error) {
      logger.error(
        { session_id: entry.name, error: error.message },
        'Unable to automatically start saved WhatsApp session'
      );
    }
  }));
}

export async function sendMessage(sessionId, phoneNumber, text, media = {}) {
  assertSessionId(sessionId);
  if (typeof phoneNumber !== 'string' || !/^\+?[0-9]{7,15}$/.test(phoneNumber)) {
    throw new Error('phone_number must contain 7 to 15 digits, optionally prefixed with +');
  }
  const mediaType = media.mediaType;
  if (mediaType !== undefined && !['image', 'video', 'audio', 'document'].includes(mediaType)) {
    throw new Error('media_type must be image, video, audio, or document');
  }
  if (!mediaType && (typeof text !== 'string' || !text.trim())) {
    throw new Error('text must be a non-empty string');
  }

  const session = getOrCreateSession(sessionId);
  if (session.status !== 'CONNECTED' || !session.socket) {
    const error = new Error(
      session.status === 'BANNED'
        ? 'WhatsApp session is banned or forbidden'
        : 'WhatsApp session is not connected'
    );
    error.code = session.status === 'BANNED' ? 'SESSION_BANNED' : 'SESSION_NOT_CONNECTED';
    throw error;
  }
  let content;
  let buffer;
  let mimeType = '';
  if (!mediaType) {
    content = { text: text.trim() };
  } else {
    if (typeof media.mediaBase64 !== 'string' || !media.mediaBase64) {
      throw new Error('media_base64 must contain encoded media');
    }
    buffer = Buffer.from(media.mediaBase64, 'base64');
    if (!buffer.length || buffer.toString('base64') !== media.mediaBase64) {
      throw new Error('media_base64 must contain encoded media');
    }
    mimeType = typeof media.mimeType === 'string' ? media.mimeType : '';
    if (mediaType === 'document'
      ? !mimeType.startsWith('application/')
      : !mimeType.startsWith(`${mediaType}/`)) {
      throw new Error('mime_type must match media_type');
    }
    content = mediaType === 'image'
      ? { image: buffer, caption: String(media.caption || '') }
      : mediaType === 'video'
        ? { video: buffer, mimetype: mimeType, caption: String(media.caption || '') }
        : mediaType === 'document'
          ? { document: buffer, mimetype: mimeType, fileName: 'whatsapp-document', caption: String(media.caption || '') }
          : { audio: buffer, mimetype: mimeType, ptt: true };
  }
  const now = Date.now();
  if (now - session.lastSendAt < sendCooldownMs) {
    const error = new Error('WhatsApp send cooldown: wait at least 2 seconds between sends.');
    error.code = 'SEND_COOLDOWN';
    throw error;
  }
  session.lastSendAt = now;

  const jid = `${phoneNumber.replace(/^\+/, '')}@s.whatsapp.net`;
  try {
    await session.socket.sendPresenceUpdate('composing', jid);
  } catch {
    logger.debug({ session_id: sessionId }, 'Unable to send WhatsApp composing presence');
  }
  await new Promise((resolve) => setTimeout(resolve, 600));
  let result;
  try {
    result = await session.socket.sendMessage(jid, content);
  } finally {
    try {
      await session.socket.sendPresenceUpdate('paused', jid);
    } catch {
      logger.debug({ session_id: sessionId }, 'Unable to send WhatsApp paused presence');
    }
  }
  if (!mediaType) {
    return result;
  }
  const extension = mediaExtensions[mimeType] || (mediaType === 'image' ? 'jpg' : 'ogg');
  const safeMessageId = String(result?.key?.id || randomUUID()).replace(/[^A-Za-z0-9._-]/g, '_');
  const mediaFilename = `${sessionId}_${safeMessageId}.${extension}`;
  await mkdir(config.mediaDir, { recursive: true });
  await writeFile(path.join(config.mediaDir, mediaFilename), buffer);
  return { ...result, media_filename: mediaFilename };
}

export async function logoutSession(sessionId) {
  assertSessionId(sessionId);
  const session = getOrCreateSession(sessionId);
  session.loggingOut = true;
  session.generation += 1;
  if (session.reconnectTimer) {
    clearTimeout(session.reconnectTimer);
    session.reconnectTimer = null;
  }
  try {
    if (session.socket) {
      await session.socket.logout();
      session.socket = null;
    }
    await rm(path.join(config.sessionsDir, sessionId), { recursive: true, force: true });
  } catch (error) {
    session.loggingOut = false;
    throw error;
  }
  updateStatus(sessionId, session, 'LOGGED_OUT', null);
  const result = getSessionStatus(sessionId);
  return result;
}

export function getSessionStatus(sessionId) {
  const session = getOrCreateSession(sessionId);
  return {
    session_id: sessionId,
    status: session.status,
    qr: session.qr,
    last_error: session.last_error,
    phone_number: session.phone_number
  };
}

export async function listSessions() {
  let directoryEntries = [];
  try {
    directoryEntries = await readdir(config.sessionsDir, { withFileTypes: true });
  } catch (error) {
    if (error.code !== 'ENOENT') {
      throw error;
    }
  }

  const sessionIds = new Set(sessions.keys());
  for (const entry of directoryEntries) {
    if (entry.isDirectory() && sessionIdPattern.test(entry.name)) {
      sessionIds.add(entry.name);
    }
  }

  return [...sessionIds].sort().map((sessionId) => getSessionStatus(sessionId));
}
