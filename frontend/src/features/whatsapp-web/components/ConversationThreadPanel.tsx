"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Bot, RotateCcw, Trash2, UserRound } from "lucide-react";

import { AskAIButton, CopyButton, DetailDrawer, EmptyState, Icon } from "@/components/ui";
import {
  fetchWhatsAppQuickReplies,
  whatsappMediaUrl,
  type WhatsAppQuickReply,
} from "../api";
import styles from "../WhatsAppWebFeature.module.css";
import type {
  WhatsAppCustomer,
  WhatsAppMessage,
  WhatsAppThreadResponse,
  WhatsAppUpdateCustomerProfileRequest,
} from "../types";

interface ConversationThreadPanelProps {
  sessionId: string;
  sessionLabel: string;
  sessionColor: string;
  customer: WhatsAppCustomer | null;
  thread: WhatsAppThreadResponse | null;
  canSend: boolean;
  loading: boolean;
  working: string;
  onAnalyze: () => Promise<boolean>;
  onSaveProfile: (fields: WhatsAppUpdateCustomerProfileRequest) => Promise<boolean>;
  onDeleteThread: () => Promise<boolean>;
  onDeleteMessage: (messageId: number | string) => Promise<boolean>;
  onApproveDraft: (draftId: number | string, text: string) => Promise<boolean>;
  onDiscardDraft: (draftId: number | string) => Promise<boolean>;
  onSendText: (text: string) => Promise<boolean>;
  onSendMedia: (file: File, caption: string) => Promise<boolean>;
  onPauseAI: () => Promise<boolean>;
  onResumeAI: () => Promise<boolean>;
}

function formatTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function analysisTags(message: WhatsAppMessage) {
  return [
    message.extracted_product ? `Product: ${message.extracted_product}` : "",
    message.extracted_intent ? `Intent: ${message.extracted_intent}` : "",
    message.extracted_tone ? `Tone: ${message.extracted_tone}` : "",
  ].filter(Boolean);
}

function linkedText(text: string) {
  return text.split(/(https?:\/\/[^\s<>"']+)/gi).map((part, index) => {
    let safeUrl: URL | null = null;
    try {
      safeUrl = new URL(part);
    } catch {
      safeUrl = null;
    }
    if (safeUrl && (safeUrl.protocol === "http:" || safeUrl.protocol === "https:")) {
      return (
        <a href={safeUrl.href} key={`${index}-${part}`} target="_blank" rel="noopener noreferrer">
          {part}
        </a>
      );
    }
    return part;
  });
}

async function compressImage(file: File): Promise<File> {
  if (!file.type.startsWith("image/")) return file;
  const image = await createImageBitmap(file);
  try {
    if (image.width <= 1280 && image.height <= 1280) return file;
    const scale = 1280 / Math.max(image.width, image.height);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.width * scale);
    canvas.height = Math.round(image.height * scale);
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Image compression is unavailable in this browser.");
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (result) => result ? resolve(result) : reject(new Error("The image could not be compressed.")),
        "image/jpeg",
        0.8,
      );
    });
    const filename = file.name.replace(/\.[^.]+$/, "") || "image";
    return new File([blob], `${filename}.jpg`, { type: "image/jpeg", lastModified: Date.now() });
  } finally {
    image.close();
  }
}

export function ConversationThreadPanel({
  sessionId,
  sessionLabel,
  sessionColor,
  customer,
  thread,
  canSend,
  loading,
  working,
  onAnalyze,
  onSaveProfile,
  onDeleteThread,
  onDeleteMessage,
  onApproveDraft,
  onDiscardDraft,
  onSendText,
  onSendMedia,
  onPauseAI,
  onResumeAI,
}: ConversationThreadPanelProps) {
  const [editingProfile, setEditingProfile] = useState(false);
  const [profileDraft, setProfileDraft] = useState<WhatsAppUpdateCustomerProfileRequest>({});
  const [draftEdit, setDraftEdit] = useState<{ key: string | null; text: string }>({
    key: null,
    text: "",
  });
  const [replyText, setReplyText] = useState("");
  const [mediaFile, setMediaFile] = useState<File | null>(null);
  const [mediaSending, setMediaSending] = useState(false);
  const [deleteThreadConfirmation, setDeleteThreadConfirmation] = useState(false);
  const [deleteMessageConfirmation, setDeleteMessageConfirmation] = useState<number | string | null>(null);
  const [localError, setLocalError] = useState("");
  const [quickReplies, setQuickReplies] = useState<WhatsAppQuickReply[]>([]);
  const [showJumpButton, setShowJumpButton] = useState(false);
  const mediaFileInput = useRef<HTMLInputElement>(null);
  const messagesRef = useRef<HTMLDivElement>(null);
  const nearBottomRef = useRef(true);
  const messages = thread?.messages ?? [];
  const drafts = thread?.drafts ?? [];
  const pendingDraft = drafts.find((draft) => draft.status === "PENDING_APPROVAL") ?? null;
  const pendingDraftKey = pendingDraft
    ? `${pendingDraft.id}:${pendingDraft.original_draft ?? ""}`
    : null;
  const draftText = draftEdit.key === pendingDraftKey
    ? draftEdit.text
    : pendingDraft?.original_draft ?? "";
  const busy = Boolean(working) || mediaSending;
  const aiControlDisabled = busy || !sessionId.trim() || !customer;

  useEffect(() => {
    void fetchWhatsAppQuickReplies()
      .then(setQuickReplies)
      .catch((error) => setLocalError(error instanceof Error ? error.message : "Quick replies could not be loaded."));
  }, []);

  useEffect(() => {
    const element = messagesRef.current;
    if (!element) return;
    nearBottomRef.current = true;
    setShowJumpButton(false);
    element.scrollTop = element.scrollHeight;
  }, [sessionId, customer?.phone_number]);

  useEffect(() => {
    const element = messagesRef.current;
    if (!element) return;
    if (nearBottomRef.current) {
      element.scrollTop = element.scrollHeight;
      setShowJumpButton(false);
    } else {
      setShowJumpButton(true);
    }
  }, [messages.length]);

  function startEditingProfile() {
    if (!customer) return;
    setProfileDraft({
      extracted_name: customer.extracted_name ?? "",
      last_product: customer.last_product ?? "",
      last_intent: customer.last_intent ?? "",
      last_tone: customer.last_tone ?? "",
      anomaly_flag: Boolean(customer.anomaly_flag),
      anomaly_reason: customer.anomaly_reason ?? "",
    });
    setEditingProfile(true);
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields: WhatsAppUpdateCustomerProfileRequest = {
      extracted_name: profileDraft.extracted_name?.toString().trim() || null,
      last_product: profileDraft.last_product?.toString().trim() || null,
      last_intent: profileDraft.last_intent?.toString().trim() || null,
      last_tone: profileDraft.last_tone?.toString().trim() || null,
      anomaly_flag: Boolean(profileDraft.anomaly_flag),
      anomaly_reason: profileDraft.anomaly_reason?.toString().trim() || null,
    };
    if (await onSaveProfile(fields)) setEditingProfile(false);
  }

  async function sendReply(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    if (!canSend) return;
    if (mediaFile) {
      await sendMedia();
      return;
    }
    if (!replyText.trim()) return;
    if (await onSendText(replyText.trim())) setReplyText("");
  }

  async function sendMedia() {
    if (!mediaFile || !canSend) return;
    setMediaSending(true);
    setLocalError("");
    try {
      const preparedFile = await compressImage(mediaFile);
      const sent = await onSendMedia(preparedFile, replyText.trim());
      if (!sent) return;
      setMediaFile(null);
      setReplyText("");
      if (mediaFileInput.current) mediaFileInput.current.value = "";
    } catch (error) {
      setLocalError(error instanceof Error ? error.message : "The media could not be prepared or sent.");
    } finally {
      setMediaSending(false);
    }
  }

  async function downloadMedia(filename: string) {
    setLocalError("");
    try {
      const response = await fetch(whatsappMediaUrl(filename, sessionId), {
        credentials: "include",
      });
      if (!response.ok) {
        throw new Error(
          response.status === 404
            ? "The media file is missing or unavailable."
            : "The media download failed.",
        );
      }
      const disposition = response.headers.get("Content-Disposition") || "";
      const filenameMatch = disposition.match(/filename="([^"]+)"/i);
      const downloadName = filenameMatch?.[1] || filename;
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = downloadName;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (error) {
      setLocalError(error instanceof Error ? error.message : "The media download failed.");
    }
  }

  return (
    <div className={styles.threadPanel}>
      {customer && (
        <header className={styles.chatHeader}>
          <div className={styles.chatIdentity}>
            <span className={styles.chatAvatar} style={{ background: `color-mix(in srgb, ${sessionColor} 22%, #fff)`, borderColor: sessionColor }}>
              {customer.avatar_url
                ? <img src={customer.avatar_url} alt="" onError={(event) => { event.currentTarget.style.display = "none"; }} />
                : null}
              <span>{(customer.display_name || customer.extracted_name || customer.phone_number).split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase()}</span>
            </span>
            <div>
              <strong className={styles.chatPhone}>{customer.display_name || customer.extracted_name || `+${customer.phone_number.replace(/\D/g, "")}`}</strong>
              <span className={styles.chatPhoneSecondary}>+{customer.phone_number.replace(/\D/g, "")}</span>
              <span className={styles.chatMeta}>
                <span className={styles.sessionColorDot} style={{ backgroundColor: sessionColor }} />
                {sessionLabel || sessionId}
              </span>
            </div>
            <CopyButton value={customer.phone_number} label="Copy phone" />
          </div>
          <div className={styles.headerActions}>
            <button
              className={styles.iconTextButton}
              type="button"
              disabled={aiControlDisabled}
              onClick={() => void (customer.ai_paused ? onResumeAI() : onPauseAI())}
            >
              <Bot size={15} />
              AI {customer.ai_paused ? "OFF" : "ON"}
            </button>
            <button className={styles.iconButton} type="button" title="Customer details" aria-label="Customer details" onClick={startEditingProfile}>
              <UserRound size={15} />
            </button>
            <button className={styles.iconButton} type="button" title="Re-analyze" aria-label="Re-analyze" disabled={busy || loading} onClick={() => void onAnalyze()}>
              <RotateCcw size={15} />
            </button>
            {customer && (
              <AskAIButton
                scope="whatsapp_thread"
                title="Conversation Summary"
                buttonLabel="Ask AI"
                questionPlaceholder="Ask about intent or a possible reply (never sent)"
                data={{
                  customer_context: { product: customer.last_product, intent: customer.last_intent, tone: customer.last_tone },
                  recent_messages: messages.slice(-20).map((message) => ({
                    direction: message.direction,
                    timestamp: message.message_timestamp,
                    text: message.text.slice(0, 800),
                  })),
                }}
              />
            )}
            <button
              className={`${styles.iconButton} ${styles.dangerIconButton}`}
              type="button"
              title="Delete thread"
              aria-label="Delete thread"
              disabled={busy || loading}
              onClick={() => {
                if (!deleteThreadConfirmation) { setDeleteThreadConfirmation(true); return; }
                setDeleteThreadConfirmation(false);
                void onDeleteThread();
              }}
            >
              <Trash2 size={15} />
            </button>
          </div>
        </header>
      )}
      {!customer ? (
        <EmptyState>
          {!sessionId
            ? "Select a WhatsApp number and customer to open a conversation."
            : "Select a customer profile to load its conversation."}
        </EmptyState>
      ) : (
        <>
          <DetailDrawer
            title={`Edit customer profile · ${customer.phone_number}`}
            open={editingProfile}
            onOpenChange={setEditingProfile}
          >
            <form className={styles.profileForm} onSubmit={(event) => void saveProfile(event)}>
              <label className="field">
                <span>Extracted name</span>
                <input
                  value={profileDraft.extracted_name?.toString() ?? ""}
                  onChange={(event) => setProfileDraft((current) => ({ ...current, extracted_name: event.target.value }))}
                />
              </label>
              <label className="field">
                <span>Last product</span>
                <input
                  value={profileDraft.last_product?.toString() ?? ""}
                  onChange={(event) => setProfileDraft((current) => ({ ...current, last_product: event.target.value }))}
                />
              </label>
              <label className="field">
                <span>Last intent</span>
                <input
                  value={profileDraft.last_intent?.toString() ?? ""}
                  onChange={(event) => setProfileDraft((current) => ({ ...current, last_intent: event.target.value }))}
                />
              </label>
              <label className="field">
                <span>Last tone</span>
                <input
                  value={profileDraft.last_tone?.toString() ?? ""}
                  onChange={(event) => setProfileDraft((current) => ({ ...current, last_tone: event.target.value }))}
                />
              </label>
              <label className={styles.checkboxField}>
                <input
                  type="checkbox"
                  checked={Boolean(profileDraft.anomaly_flag)}
                  onChange={(event) => setProfileDraft((current) => ({ ...current, anomaly_flag: event.target.checked }))}
                />
                <span>Anomaly flag</span>
              </label>
              <label className="field">
                <span>Anomaly reason</span>
                <input
                  value={profileDraft.anomaly_reason?.toString() ?? ""}
                  onChange={(event) => setProfileDraft((current) => ({ ...current, anomaly_reason: event.target.value }))}
                />
              </label>
              <div className={styles.profileActions}>
                <button className="button button-primary" type="submit" disabled={busy}>Save</button>
                <button className="button button-secondary" type="button" disabled={busy} onClick={() => setEditingProfile(false)}>Cancel</button>
              </div>
            </form>
          </DetailDrawer>

          {localError && <p className="error-message" role="alert">{localError}</p>}
          {loading ? (
            <EmptyState>Loading conversation…</EmptyState>
          ) : (
            <div className={styles.conversationContent}>
              <div
                ref={messagesRef}
                className={styles.messages}
                aria-live="polite"
                onScroll={(event) => {
                  const element = event.currentTarget;
                  const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
                  nearBottomRef.current = distance < 80;
                  if (nearBottomRef.current) setShowJumpButton(false);
                }}
              >
                {messages.map((message) => (
                  <article
                    key={message.id}
                    className={`${styles.message} ${message.direction === "OUTBOUND" ? styles.outbound : ""}`}
                  >
                    <div className={styles.messageHeader}>
                      <strong>{message.direction}</strong>
                      <time dateTime={message.message_timestamp}>{formatTime(message.message_timestamp)}</time>
                    </div>
                    <div className={styles.messageTextRow}>
                      {(() => {
                        const interactive = typeof message.interactive_reply === "string"
                          ? message.interactive_reply
                          : message.interactive_reply?.button_reply?.title
                            || message.interactive_reply?.button_reply?.text
                            || message.interactive_reply?.list_reply?.title
                            || message.interactive_reply?.list_reply?.text
                            || message.interactive_reply?.text
                            || message.button_reply?.title
                            || message.button_reply?.text
                            || message.list_reply?.title
                            || message.list_reply?.text;
                        const text = message.text || interactive || "—";
                        return (
                          <>
                            <p>{linkedText(text)}</p>
                          </>
                        );
                      })()}
                    </div>
                    {message.message_type === "image" && message.media_filename && (
                      <>
                        <Image
                          className={styles.messageMedia}
                          src={whatsappMediaUrl(message.media_filename, sessionId)}
                          alt={message.text || "WhatsApp image"}
                          width={640}
                          height={480}
                          unoptimized
                        />
                        <button
                          className="button button-secondary"
                          type="button"
                          onClick={() => void downloadMedia(message.media_filename as string)}
                        >
                          Download
                        </button>
                      </>
                    )}
                    {message.message_type === "audio" && message.media_filename && (
                      <>
                        <audio className={styles.messageMedia} controls src={whatsappMediaUrl(message.media_filename, sessionId)}>
                          Audio playback is not supported by this browser.
                        </audio>
                        <button
                          className="button button-secondary"
                          type="button"
                          onClick={() => void downloadMedia(message.media_filename as string)}
                        >
                          Download
                        </button>
                      </>
                    )}
                    {message.message_type === "video" && message.media_filename && (
                      <>
                        <video className={styles.messageMedia} controls src={whatsappMediaUrl(message.media_filename, sessionId)}>
                          Video playback is not supported.
                        </video>
                        <button
                          className="button button-secondary"
                          type="button"
                          onClick={() => void downloadMedia(message.media_filename as string)}
                        >
                          Download
                        </button>
                      </>
                    )}
                    {message.message_type === "document" && message.media_filename && (
                      <button
                        className="button button-secondary"
                        type="button"
                        onClick={() => void downloadMedia(message.media_filename as string)}
                      >
                        Download document
                      </button>
                    )}
                    {analysisTags(message).length > 0 && (
                      <div className={styles.tags}>
                        {analysisTags(message).map((tag) => <span className={styles.tag} key={tag}>{tag}</span>)}
                      </div>
                    )}
                    <div className={styles.messageActions}>
                      {message.text && <CopyButton value={message.text} label="Copy message" />}
                      {message.media_filename && (
                        <button
                          className={styles.hoverIconButton}
                          type="button"
                          title="Download"
                          aria-label="Download media"
                          onClick={() => void downloadMedia(message.media_filename as string)}
                        >
                          <Icon name="download" />
                        </button>
                      )}
                      <button
                        className={styles.hoverIconButton}
                        type="button"
                        title="Delete message"
                        aria-label="Delete message"
                        disabled={busy}
                        onClick={() => {
                          if (deleteMessageConfirmation !== message.id) {
                            setDeleteMessageConfirmation(message.id);
                            return;
                          }
                          setDeleteMessageConfirmation(null);
                          void onDeleteMessage(message.id);
                        }}
                      >
                        {working === `delete-message-${message.id}`
                          ? "Deleting…"
                          : deleteMessageConfirmation === message.id
                            ? "Confirm Delete"
                            : "Delete"}
                      </button>
                      {deleteMessageConfirmation === message.id && (
                        <button
                          className="button button-secondary"
                          type="button"
                          disabled={busy}
                          onClick={() => setDeleteMessageConfirmation(null)}
                        >
                          Cancel
                        </button>
                      )}
                    </div>
                  </article>
                ))}
                {thread && messages.length === 0 && <EmptyState>No stored messages in this conversation.</EmptyState>}
              </div>
              {showJumpButton && (
                <button
                  className={styles.jumpToLatest}
                  type="button"
                  onClick={() => {
                    const element = messagesRef.current;
                    if (element) element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
                    nearBottomRef.current = true;
                    setShowJumpButton(false);
                  }}
                >
                  ↓ New messages
                </button>
              )}

              {pendingDraft && (
                <section className={styles.draftCard} aria-label="Pending draft approval">
                  <h3>Pending Draft Approval</h3>
                  <label className={`field ${styles.field}`}>
                    <span>Edit draft before approval</span>
                    <textarea
                      value={draftText}
                      onChange={(event) => setDraftEdit({
                        key: pendingDraftKey,
                        text: event.target.value,
                      })}
                    />
                  </label>
                  <div className={styles.draftActions}>
                    <CopyButton value={draftText} label="Copy draft" />
                    <button
                      className="button button-primary"
                      type="button"
                      disabled={!draftText.trim() || !canSend || busy}
                      onClick={() => void onApproveDraft(pendingDraft.id, draftText)}
                    >
                      {working === "approve" ? "Sending…" : "Approve & Send"}
                    </button>
                    <button
                      className="button button-danger"
                      type="button"
                      disabled={busy}
                      onClick={() => void onDiscardDraft(pendingDraft.id)}
                    >
                      {working === "discard" ? "Discarding…" : "Discard"}
                    </button>
                  </div>
                </section>
              )}

              <section className={styles.replyBox}>
                {quickReplies.length > 0 && (
                  <div className={styles.replyActions}>
                    {quickReplies.map((reply) => (
                      <button
                        key={reply.id}
                        className="button button-secondary"
                        type="button"
                        onClick={() => setReplyText(reply.body)}
                        title={reply.body}
                      >
                        {reply.title}
                      </button>
                    ))}
                  </div>
                )}
                <form className={styles.composerForm} onSubmit={(event) => void sendReply(event)}>
                  {mediaFile && (
                    <div className={styles.attachmentChip}>
                      <Icon name="paperclip" />
                      <span>{mediaFile.name}</span>
                      <button type="button" aria-label="Remove attachment" onClick={() => {
                        setMediaFile(null);
                        if (mediaFileInput.current) mediaFileInput.current.value = "";
                      }}>×</button>
                    </div>
                  )}
                  <div className={styles.composerBar}>
                    <input
                      ref={mediaFileInput}
                      className={styles.hiddenFileInput}
                      type="file"
                      accept="image/*,video/*,audio/*,.pdf,.doc,.docx,.txt,.csv,.zip"
                      onChange={(event) => {
                        const selectedFile = event.target.files?.[0] ?? null;
                        if (selectedFile && !/^(image|video|audio)\//.test(selectedFile.type)
                          && !/\.(pdf|doc|docx|txt|csv|zip)$/i.test(selectedFile.name)) {
                          setLocalError("Choose an image, video, audio, or document file.");
                          setMediaFile(null);
                          return;
                        }
                        setLocalError("");
                        setMediaFile(selectedFile);
                      }}
                    />
                    <button
                      className={styles.paperclipButton}
                      type="button"
                      aria-label="Attach file"
                      disabled={!canSend || busy}
                      onClick={() => mediaFileInput.current?.click()}
                    >
                      <Icon name="paperclip" />
                    </button>
                    <textarea
                      value={replyText}
                      onChange={(event) => setReplyText(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" && !event.shiftKey) {
                          event.preventDefault();
                          void sendReply();
                        }
                        if (event.key === "/" && !replyText && quickReplies[0]) {
                          event.preventDefault();
                          setReplyText(quickReplies[0].body);
                        }
                      }}
                      placeholder={mediaFile ? "Add a caption…" : "Write a message…"}
                      rows={1}
                      maxLength={4000}
                    />
                    <button
                      className={styles.smartSendButton}
                      type="submit"
                      disabled={(!replyText.trim() && !mediaFile) || !canSend || busy}
                    >
                      {busy ? <Icon name="spinner" className="fa-spin" /> : <Icon name="paper-plane" />}
                      <span>Send</span>
                    </button>
                  </div>
                  {!canSend && <p className={styles.selectedFile}>This number is disconnected. Reconnect it before sending.</p>}
                </form>
              </section>
            </div>
          )}
        </>
      )}
    </div>
  );
}
