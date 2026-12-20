"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";

import { CopyButton, EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import {
  fetchChannels,
  fetchMessages,
  sendMessage,
  verifyChannels,
} from "./api";
import styles from "./MessagingFeature.module.css";
import type {
  MessagingChannel,
  MessagingDirection,
  MessagingMessage,
  SendMessageRequest,
} from "./types";

function metadataValue(raw: unknown, key: string): string | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const value = (raw as Record<string, unknown>)[key];
  return typeof value === "string" || typeof value === "number"
    ? String(value)
    : null;
}

function channelPhone(channel: MessagingChannel) {
  return metadataValue(channel.raw_json, "display_phone_number")
    || metadataValue(channel.raw_json, "phone_number")
    || channel.phone_number_id
    || channel.external_account_id
    || "Not provided";
}

function formatDate(value: string | null | undefined) {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function channelName(channel: MessagingChannel) {
  return channel.display_name || channelPhone(channel);
}

function providerSlug(channel: MessagingChannel) {
  return channel.platform === "WHATSAPP" ? "meta-whatsapp" : "meta-pages";
}

export function MessagingFeature() {
  const [channels, setChannels] = useState<MessagingChannel[]>([]);
  const [messages, setMessages] = useState<MessagingMessage[]>([]);
  const [channelsLoading, setChannelsLoading] = useState(true);
  const [messagesLoading, setMessagesLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);
  const [sending, setSending] = useState(false);
  const [channelError, setChannelError] = useState("");
  const [messageError, setMessageError] = useState("");
  const [sendError, setSendError] = useState("");
  const [notice, setNotice] = useState("");
  const [channelFilter, setChannelFilter] = useState("");
  const [directionFilter, setDirectionFilter] = useState<MessagingDirection | "">("");
  const [selectedChannelId, setSelectedChannelId] = useState("");
  const [recipient, setRecipient] = useState("");
  const [text, setText] = useState("");
  const [pendingSend, setPendingSend] = useState<SendMessageRequest | null>(null);

  useEffect(() => {
    let active = true;
    Promise.allSettled([fetchChannels(), fetchMessages()])
      .then(([channelResult, messageResult]) => {
        if (!active) return;
        if (channelResult.status === "fulfilled") {
          setChannels(channelResult.value);
          const firstActiveWhatsApp = channelResult.value.find(
            (channel) => channel.platform === "WHATSAPP" && channel.status === "ACTIVE",
          );
          if (firstActiveWhatsApp) setSelectedChannelId(String(firstActiveWhatsApp.id));
        } else {
          setChannelError(channelResult.reason instanceof Error
            ? channelResult.reason.message
            : "Messaging channels could not be loaded.");
        }
        if (messageResult.status === "fulfilled") {
          setMessages(messageResult.value);
        } else {
          setMessageError(messageResult.reason instanceof Error
            ? messageResult.reason.message
            : "Messages could not be loaded.");
        }
        setChannelsLoading(false);
        setMessagesLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const activeWhatsAppChannels = useMemo(
    () => channels.filter(
      (channel) => channel.platform === "WHATSAPP" && channel.status === "ACTIVE",
    ),
    [channels],
  );

  const visibleMessages = useMemo(
    () => messages.filter((message) =>
      (!channelFilter || String(message.channel_id ?? "") === channelFilter)
      && (!directionFilter || message.direction === directionFilter),
    ),
    [channelFilter, directionFilter, messages],
  );

  async function refreshMessages() {
    setMessagesLoading(true);
    setMessageError("");
    try {
      const rows = await fetchMessages();
      setMessages(rows);
    } catch (requestError) {
      setMessageError(requestError instanceof Error
        ? requestError.message
        : "Messages could not be refreshed.");
    } finally {
      setMessagesLoading(false);
    }
  }

  async function verifyLiveChannels() {
    if (!window.confirm("Verify configured WhatsApp channels with Meta now?")) return;
    setVerifying(true);
    setChannelError("");
    setNotice("");
    try {
      await verifyChannels();
      const rows = await fetchChannels();
      setChannels(rows);
      const activeChannel = rows.find(
        (channel) => channel.platform === "WHATSAPP" && channel.status === "ACTIVE",
      );
      if (activeChannel && !rows.some((channel) => String(channel.id) === selectedChannelId)) {
        setSelectedChannelId(String(activeChannel.id));
      }
      setNotice("Live WhatsApp channel verification completed.");
    } catch (requestError) {
      setChannelError(requestError instanceof Error
        ? requestError.message
        : "Live channel verification failed.");
    } finally {
      setVerifying(false);
    }
  }

  function prepareSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSendError("");
    setNotice("");
    const channel = activeWhatsAppChannels.find(
      (item) => String(item.id) === selectedChannelId,
    );
    if (!channel) {
      setSendError("Choose an active WhatsApp channel before continuing.");
      return;
    }
    setPendingSend({
      platform: channel.platform,
      channel_id: channel.id,
      to_number: recipient.trim(),
      text: text.trim(),
    });
  }

  async function confirmSend() {
    if (!pendingSend) return;
    setSending(true);
    setSendError("");
    setNotice("");
    try {
      await sendMessage(pendingSend);
      setPendingSend(null);
      setRecipient("");
      setText("");
      setNotice("Message sent successfully.");
      await refreshMessages();
    } catch (requestError) {
      setSendError(requestError instanceof Error
        ? requestError.message
        : "The message could not be sent.");
    } finally {
      setSending(false);
    }
  }

  return (
    <>
      <PageHeading
        eyebrow="MESSAGING WORKSPACE"
        title="Messaging"
        description="Review stored channels and message history, verify live WhatsApp channels on demand, and send messages only after explicit confirmation."
      />

      <div className={styles.featureGrid}>
        <Panel
          title="Messaging channels"
          action={<span className="panel-kicker">MYSQL · STORED CHANNELS</span>}
        >
          <p className="panel-copy">
            Channel metadata comes from the messaging API. Live verification contacts Meta only after confirmation.
          </p>
          {channelError && <ErrorMessage>{channelError}</ErrorMessage>}
          {notice && <p className="success-message" role="status">{notice}</p>}
          {channelsLoading ? (
            <EmptyState>Loading stored channels…</EmptyState>
          ) : channels.length === 0 ? (
            <EmptyState>No stored messaging channels yet. Verify live WhatsApp channels to discover one.</EmptyState>
          ) : (
            <div className={styles.channelCards}>
              {channels.map((channel) => (
                <article className={styles.channelCard} key={channel.id}>
                  <div className={styles.channelHeader}>
                    <div>
                      <p className={styles.channelName}>{channelName(channel)}</p>
                    <span className="table-subtext">{channel.platform} · ID {channel.id} <CopyButton value={String(channel.id)} label="Copy ID" /></span>
                    </div>
                    <span className={`status-tag ${channel.status === "ACTIVE" ? "status-live" : ""}`}>
                      {channel.status}
                    </span>
                  </div>
                  <dl className={styles.channelMeta}>
                    <div><dt>Phone number</dt><dd>{channelPhone(channel)}{channelPhone(channel) !== "Not provided" && <CopyButton value={channelPhone(channel)} label="Copy phone" />}</dd></div>
                    <div><dt>Quality rating</dt><dd>{metadataValue(channel.raw_json, "quality_rating") || "Not provided"}</dd></div>
                    <div><dt>Provider slug</dt><dd>{providerSlug(channel)}</dd></div>
                    <div><dt>Last verified</dt><dd>{metadataValue(channel.raw_json, "last_verified_at") || "Not recorded"}</dd></div>
                    <div><dt>Updated</dt><dd>{formatDate(channel.updated_at)}</dd></div>
                  </dl>
                </article>
              ))}
            </div>
          )}
          <div className="action-row">
            <button
              className="button button-primary"
              type="button"
              onClick={() => void verifyLiveChannels()}
              disabled={verifying || channelsLoading}
            >
              {verifying ? "Verifying…" : "Verify Live Channels"}
            </button>
            <span className="muted">No live Meta calls are made automatically.</span>
          </div>
        </Panel>

        <Panel title="Webhook information" action={<span className="panel-kicker">INBOUND CALLBACK</span>}>
          <p className="panel-copy">Configure your Meta webhook callback with this path:</p>
          <code className={styles.webhookPath}>/api/messaging/webhook</code>
          <p className="panel-copy">
            Set the callback URL and subscribe to the required messaging events in Meta. The verify token is configured in
            {" "}<strong>/ads-configuration</strong> under <code>META_WHATSAPP_VERIFY_TOKEN</code>; its value is never shown here.
          </p>
        </Panel>

        <Panel
          title="Messages log"
          action={<span className="panel-kicker">INBOUND &amp; OUTBOUND</span>}
        >
          <div className="filter-row">
            <label className="field">
              <span>Channel</span>
              <select value={channelFilter} onChange={(event) => setChannelFilter(event.target.value)}>
                <option value="">All channels</option>
                {channels.map((channel) => (
                  <option key={channel.id} value={channel.id}>{channelName(channel)}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Direction</span>
              <select
                value={directionFilter}
                onChange={(event) => {
                  const value = event.target.value;
                  setDirectionFilter(value === "INBOUND" || value === "OUTBOUND" ? value : "");
                }}
              >
                <option value="">All directions</option>
                <option value="INBOUND">Inbound</option>
                <option value="OUTBOUND">Outbound</option>
              </select>
            </label>
            <button
              className="button button-secondary"
              type="button"
              onClick={() => void refreshMessages()}
              disabled={messagesLoading}
            >
              {messagesLoading ? "Refreshing…" : "Refresh"}
            </button>
          </div>
          {messageError && <ErrorMessage>{messageError}</ErrorMessage>}
          {messagesLoading ? (
            <EmptyState>Loading stored messages…</EmptyState>
          ) : visibleMessages.length === 0 ? (
            <EmptyState>No stored messages match these filters.</EmptyState>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Direction</th>
                    <th>Channel</th>
                    <th>Sender / recipient</th>
                    <th>Type</th>
                    <th>Message</th>
                    <th>Status</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleMessages.map((message) => (
                    <tr key={message.id}>
                      <td>{message.direction}</td>
                      <td>{message.platform}</td>
                      <td>{(message.direction === "INBOUND" ? message.sender_id : message.recipient_id) || "—"}{(message.direction === "INBOUND" ? message.sender_id : message.recipient_id) && <CopyButton value={(message.direction === "INBOUND" ? message.sender_id : message.recipient_id) ?? ""} label="Copy number" />}</td>
                      <td>{message.message_type || "—"}</td>
                      <td><div className={styles.messageBody}>{message.body || "—"}{message.body && <CopyButton value={message.body} label="Copy message" />}</div></td>
                      <td>{message.status}</td>
                      <td>{formatDate(message.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel title="Send a WhatsApp message" action={<span className="panel-kicker">CONFIRM BEFORE SEND</span>}>
          <p className="panel-copy">Sending contacts Meta and is never triggered by loading this page.</p>
          {sendError && <ErrorMessage>{sendError}</ErrorMessage>}
          <form className={styles.sendForm} onSubmit={prepareSend}>
            <label className="field">
              <span>Active WhatsApp channel</span>
              <select
                required
                value={selectedChannelId}
                onChange={(event) => setSelectedChannelId(event.target.value)}
                disabled={activeWhatsAppChannels.length === 0}
              >
                <option value="">Choose a channel</option>
                {activeWhatsAppChannels.map((channel) => (
                  <option key={channel.id} value={channel.id}>
                    {channel.display_name || channelPhone(channel)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Recipient phone number</span>
              <input
                required
                type="tel"
                autoComplete="tel"
                placeholder="2126…"
                value={recipient}
                onChange={(event) => setRecipient(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Message</span>
              <textarea
                required
                maxLength={2000}
                rows={4}
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            </label>
            <button
              className="button button-primary"
              type="submit"
              disabled={activeWhatsAppChannels.length === 0 || sending}
            >
              Review message
            </button>
          </form>
          {activeWhatsAppChannels.length === 0 && (
            <p className="notice-banner">An active WhatsApp channel is required before sending.</p>
          )}
          {pendingSend && (
            <div className={styles.confirmation} role="group" aria-label="Confirm message send">
              <p>
                Send this message to <strong>{pendingSend.to_number}</strong> using{" "}
                <strong>{activeWhatsAppChannels.find((channel) => channel.id === pendingSend.channel_id)?.display_name || "the selected WhatsApp channel"}</strong>?
                <br />{pendingSend.text}
              </p>
              <div className={styles.confirmationActions}>
                <button
                  className="button button-secondary"
                  type="button"
                  onClick={() => setPendingSend(null)}
                  disabled={sending}
                >
                  Cancel
                </button>
                <button
                  className="button button-primary"
                  type="button"
                  onClick={() => void confirmSend()}
                  disabled={sending}
                >
                  {sending ? "Sending…" : "Confirm & Send"}
                </button>
              </div>
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}
