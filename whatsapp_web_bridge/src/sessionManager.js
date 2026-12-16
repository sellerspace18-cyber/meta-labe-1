import { mkdir, readdir, rm } from 'node:fs/promises';
import path from 'node:path';
import makeWASocket, {
  DisconnectReason,
  fetchLatestBaileysVersion,
  useMultiFileAuthState
} from 'baileys';
import pino from 'pino';
import qrcode from 'qrcode-terminal';
import { config } from './config.js';

const logger = pino({ level: process.env.LOG_LEVEL || 'info' });
const sessions = new Map();
const sessionIdPattern = /^[a-zA-Z0-9_-]{2,40}$/;
const reconnectDelayMs = 5000;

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
      loggingOut: false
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
    void notifyBackend({ event_type: 'session_status', session_id: sessionId, status });
  }
}

function scheduleReconnect(sessionId, session) {
  if (session.reconnectTimer || session.loggingOut) {
    return;
  }
  session.reconnectTimer = setTimeout(() => {
    session.reconnectTimer = null;
    connectSession(sessionId).catch(() => {
      logger.error({ session_id: sessionId }, 'WhatsApp session reconnect failed');
    });
  }, reconnectDelayMs);
}

async function connectSession(sessionId) {
  const session = getOrCreateSession(sessionId);
  if (session.status === 'CONNECTING' || session.status === 'CONNECTED') {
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
        session.last_error = null;
        updateStatus(sessionId, session, 'CONNECTED', null);
      }
      if (connection === 'close') {
        session.socket = null;
        const statusCode = lastDisconnect?.error?.output?.statusCode;
        const errorMessage = lastDisconnect?.error?.message || 'Unknown disconnect';
        session.last_error = errorMessage;
        logger.warn(
          { session_id: sessionId, statusCode, error: errorMessage },
          'WhatsApp session closed'
        );
        if (session.loggingOut) {
          return;
        }

        if (statusCode === DisconnectReason.loggedOut) {
          updateStatus(sessionId, session, 'LOGGED_OUT', null);
          void rm(path.join(config.sessionsDir, sessionId), { recursive: true, force: true }).catch(() => {
            logger.error({ session_id: sessionId }, 'Unable to clear logged-out WhatsApp credentials');
          });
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
    updateStatus(sessionId, session, 'DISCONNECTED', null);
    throw error;
  }

  return getSessionStatus(sessionId);
}

function extractText(message) {
  let content = message.message;
  while (content) {
    const wrappedContent = content.ephemeralMessage?.message
      || content.viewOnceMessage?.message
      || content.viewOnceMessageV2?.message
      || content.documentWithCaptionMessage?.message
      || content.editedMessage?.message?.protocolMessage?.editedMessage;
    if (!wrappedContent) {
      break;
    }
    content = wrappedContent;
  }

  return content?.conversation
    || content?.extendedTextMessage?.text
    || content?.imageMessage?.caption
    || content?.videoMessage?.caption
    || '';
}

async function forwardInboundMessage(sessionId, message) {
  const key = message.key || {};
  const conversationId = key.remoteJid;
  const text = extractText(message);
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
    key.fromMe
    || !conversationId
    || conversationId === 'status@broadcast'
    || conversationId.endsWith('@g.us')
  ) {
    return;
  }

  if (!text) {
    return;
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
  const rawTimestamp = message.messageTimestamp;
  const numericTimestamp = Number(rawTimestamp?.toString?.() ?? rawTimestamp);
  await notifyBackend({
    event_type: 'inbound_message',
    session_id: sessionId,
    message_id: key.id || '',
    conversation_id: conversationId,
    phone_number: phoneJid.split('@')[0].split(':')[0],
    text,
    timestamp: Number.isFinite(numericTimestamp) ? numericTimestamp : Math.floor(Date.now() / 1000)
  });
}

export async function startSession(sessionId) {
  assertSessionId(sessionId);
  return connectSession(sessionId);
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

export async function sendMessage(sessionId, phoneNumber, text) {
  assertSessionId(sessionId);
  if (typeof phoneNumber !== 'string' || !/^\+?[0-9]{7,15}$/.test(phoneNumber)) {
    throw new Error('phone_number must contain 7 to 15 digits, optionally prefixed with +');
  }
  if (typeof text !== 'string' || !text.trim()) {
    throw new Error('text must be a non-empty string');
  }

  const session = getOrCreateSession(sessionId);
  if (session.status !== 'CONNECTED' || !session.socket) {
    throw new Error('WhatsApp session is not connected');
  }

  const jid = `${phoneNumber.replace(/^\+/, '')}@s.whatsapp.net`;
  return session.socket.sendMessage(jid, { text: text.trim() });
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
  return getSessionStatus(sessionId);
}

export function getSessionStatus(sessionId) {
  const session = getOrCreateSession(sessionId);
  return {
    session_id: sessionId,
    status: session.status,
    qr: session.qr,
    last_error: session.last_error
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
