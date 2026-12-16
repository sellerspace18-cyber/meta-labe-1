"use client";

import QRCode from "qrcode";
import Image from "next/image";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { API_BASE, ApiError } from "@/services/api";
import {
  analyzeWhatsAppCustomer,
  approveWhatsAppDraft,
  deleteCustomerThread,
  deleteMessage,
  discardWhatsAppDraft,
  getCustomerThread,
  listCustomers,
  listSessions,
  fetchWhatsAppSessionStatus,
  logoutWhatsAppSession,
  sendWhatsAppMedia,
  sendWhatsAppMessage,
  startWhatsAppSession,
  updateCustomerProfile,
  whatsappMediaUrl,
} from "./api";
import styles from "./WhatsAppWebFeature.module.css";
import type {
  WhatsAppCustomer,
  WhatsAppMessage,
  WhatsAppSession,
  WhatsAppThreadResponse,
  WhatsAppUpdateCustomerProfileRequest,
} from "./types";

function missingValue(value: string | null | undefined) {
  return value || "—";
}

function formatTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function sessionStatusClass(status: string) {
  return status === "CONNECTED" ? "status-tag status-live" : "status-tag";
}

function analysisTags(message: WhatsAppMessage) {
  const tags = [
    message.extracted_product ? `Product: ${message.extracted_product}` : "",
    message.extracted_intent ? `Intent: ${message.extracted_intent}` : "",
    message.extracted_tone ? `Tone: ${message.extracted_tone}` : "",
  ].filter(Boolean);
  return [...new Set(tags)];
}

function linkedText(text: string) {
  return text.split(/(https?:\/\/[^\s<]+)/g).map((part, index) => {
    if (/^https?:\/\//i.test(part)) {
      return (
        <a href={part} key={`${index}-${part}`} target="_blank" rel="noopener noreferrer">
          {part}
        </a>
      );
    }
    return part;
  });
}

export function WhatsAppWebFeature() {
  const [sessions, setSessions] = useState<WhatsAppSession[]>([]);
  const [addSessionId, setAddSessionId] = useState("wa_backup_1");
  const [sendSessionId, setSendSessionId] = useState("");
  const [customers, setCustomers] = useState<WhatsAppCustomer[]>([]);
  const [selectedPhone, setSelectedPhone] = useState("");
  const [thread, setThread] = useState<WhatsAppThreadResponse | null>(null);
  const [draftText, setDraftText] = useState("");
  const [replyText, setReplyText] = useState("");
  const [qrImages, setQrImages] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [threadLoading, setThreadLoading] = useState(false);
  const [working, setWorking] = useState("");
  const [logoutConfirmation, setLogoutConfirmation] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [liveStream, setLiveStream] = useState(true);
  const [liveNotice, setLiveNotice] = useState("");
  const [editingProfile, setEditingProfile] = useState(false);
  const [profileDraft, setProfileDraft] = useState<WhatsAppUpdateCustomerProfileRequest>({});
  const [deleteThreadConfirmation, setDeleteThreadConfirmation] = useState(false);
  const [deleteMessageConfirmation, setDeleteMessageConfirmation] = useState<number | string | null>(null);
  const mediaFileInput = useRef<HTMLInputElement>(null);
  const [mediaFile, setMediaFile] = useState<File | null>(null);
  const previousSendCustomer = useRef("");
  const previousPreferredSession = useRef<string | null | undefined>(undefined);

  const safeSessions = useMemo(() => (Array.isArray(sessions) ? sessions : []), [sessions]);
  const connectedSessions = useMemo(
    () => safeSessions.filter((item) => item.status === "CONNECTED"),
    [safeSessions],
  );
  const safeCustomers = Array.isArray(customers) ? customers : [];
  const messages = Array.isArray(thread?.messages) ? thread.messages : [];
  const drafts = Array.isArray(thread?.drafts) ? thread.drafts : [];
  const pendingDraft = drafts.find((draft) => draft.status === "PENDING_APPROVAL") ?? null;

  const selectedCustomer = useMemo(
    () => (Array.isArray(customers) ? customers : [])
      .find((customer) => customer.phone_number === selectedPhone) ?? null,
    [customers, selectedPhone],
  );

  useEffect(() => {
    let active = true;
    Promise.allSettled([listSessions(), listCustomers()])
      .then(([sessionResult, customerResult]) => {
        if (!active) return;
        if (sessionResult.status === "fulfilled") {
          const rows = Array.isArray(sessionResult.value) ? sessionResult.value : [];
          setSessions(rows);
        } else {
          setError(sessionResult.reason instanceof Error
            ? sessionResult.reason.message
            : "Stored WhatsApp sessions could not be loaded.");
        }

        if (customerResult.status === "fulfilled") {
          const rows = Array.isArray(customerResult.value) ? customerResult.value : [];
          setCustomers(rows);
        } else {
          setError((current) => [
            current,
            customerResult.reason instanceof Error
              ? customerResult.reason.message
              : "Stored customer profiles could not be loaded.",
          ].filter(Boolean).join(" "));
        }
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const qrSessions = safeSessions.filter((item) => item.status === "QR_READY" && item.qr);
    Promise.all(qrSessions.map(async (item) => [
      item.session_id,
      await QRCode.toDataURL(item.qr as string, { width: 320, margin: 2 }),
    ] as const))
      .then((entries) => {
        if (active) setQrImages(Object.fromEntries(entries));
      })
      .catch((qrError: unknown) => {
        if (active) setError(qrError instanceof Error ? qrError.message : "A session QR code could not be rendered.");
      });
    return () => {
      active = false;
    };
  }, [safeSessions]);

  useEffect(() => {
    if (!liveStream) return;
    const source = new EventSource(`${API_BASE}/api/whatsapp-web/events`, { withCredentials: true });
    let active = true;
    const handleEvent = (event: MessageEvent<string>, type: string) => {
      let data: Record<string, unknown> = {};
      try {
        data = JSON.parse(event.data) as Record<string, unknown>;
      } catch {
        setError("The live WhatsApp event could not be read.");
      }
      if (type === "inbound_message") {
        const phone = typeof data.phone_number === "string" ? data.phone_number : "a customer";
        const message = typeof data.text === "string" ? data.text : "New message";
        setLiveNotice(`${phone}: ${message}`);
      }
      void Promise.allSettled([
        listSessions(),
        listCustomers(),
        selectedPhone ? getCustomerThread(selectedPhone) : Promise.resolve(null),
      ]).then(([sessionResult, customerResult, threadResult]) => {
        if (!active) return;
        if (sessionResult.status === "fulfilled") setSessions(sessionResult.value);
        if (customerResult.status === "fulfilled") setCustomers(customerResult.value);
        if (threadResult.status === "fulfilled" && threadResult.value) {
          setThread(threadResult.value);
          setDraftText(
            threadResult.value.drafts.find((draft) => draft.status === "PENDING_APPROVAL")?.original_draft ?? "",
          );
        }
      });
    };
    const onStatus = (event: Event) => handleEvent(event as MessageEvent<string>, "session_status");
    const onInbound = (event: Event) => handleEvent(event as MessageEvent<string>, "inbound_message");
    const onDraft = (event: Event) => handleEvent(event as MessageEvent<string>, "draft_update");
    source.addEventListener("session_status", onStatus);
    source.addEventListener("inbound_message", onInbound);
    source.addEventListener("draft_update", onDraft);
    source.onerror = () => {
      if (active) setError("Live WhatsApp stream disconnected; reconnecting automatically.");
    };
    return () => {
      active = false;
      source.close();
    };
  }, [liveStream, selectedPhone]);

  useEffect(() => {
    const preferred = selectedCustomer?.last_session_id;
    const customerChanged = previousSendCustomer.current !== selectedPhone;
    const preferenceChanged = previousPreferredSession.current !== preferred;
    previousSendCustomer.current = selectedPhone;
    previousPreferredSession.current = preferred;
    if (
      !customerChanged
      && !preferenceChanged
      && connectedSessions.some((item) => item.session_id === sendSessionId)
    ) return;
    setSendSessionId(
      connectedSessions.find((item) => item.session_id === preferred)?.session_id
        ?? connectedSessions[0]?.session_id
        ?? "",
    );
  }, [selectedPhone, selectedCustomer?.last_session_id, connectedSessions, sendSessionId]);

  async function loadThread(phoneNumber: string) {
    setSelectedPhone(phoneNumber);
    setThreadLoading(true);
    setThread(null);
    setDraftText("");
    setEditingProfile(false);
    setDeleteThreadConfirmation(false);
    setDeleteMessageConfirmation(null);
    setError("");
    try {
      const value = await getCustomerThread(phoneNumber);
      setThread(value);
      const threadDrafts = Array.isArray(value.drafts) ? value.drafts : [];
      setDraftText(threadDrafts.find((draft) => draft.status === "PENDING_APPROVAL")?.original_draft ?? "");
    } catch (requestError) {
      setError(requestError instanceof Error
        ? requestError.message
        : "The selected customer's conversation could not be loaded.");
    } finally {
      setThreadLoading(false);
    }
  }

  function startEditingProfile() {
    if (!selectedCustomer) return;
    setProfileDraft({
      extracted_name: selectedCustomer.extracted_name ?? "",
      last_product: selectedCustomer.last_product ?? "",
      last_intent: selectedCustomer.last_intent ?? "",
      last_tone: selectedCustomer.last_tone ?? "",
      anomaly_flag: Boolean(selectedCustomer.anomaly_flag),
      anomaly_reason: selectedCustomer.anomaly_reason ?? "",
    });
    setEditingProfile(true);
  }

  async function saveProfile() {
    if (!selectedPhone) return;
    setWorking("profile");
    setError("");
    setNotice("");
    try {
      const payload: WhatsAppUpdateCustomerProfileRequest = {
        extracted_name: profileDraft.extracted_name?.toString().trim() || null,
        last_product: profileDraft.last_product?.toString().trim() || null,
        last_intent: profileDraft.last_intent?.toString().trim() || null,
        last_tone: profileDraft.last_tone?.toString().trim() || null,
        anomaly_flag: Boolean(profileDraft.anomaly_flag),
        anomaly_reason: profileDraft.anomaly_reason?.toString().trim() || null,
      };
      await updateCustomerProfile(selectedPhone, payload);
      setEditingProfile(false);
      await refreshCustomers();
      setNotice("Customer profile updated.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The customer profile could not be updated.");
    } finally {
      setWorking("");
    }
  }

  async function deleteThread() {
    if (!selectedPhone) return;
    if (!deleteThreadConfirmation) {
      setDeleteThreadConfirmation(true);
      return;
    }
    setWorking("delete-thread");
    setDeleteThreadConfirmation(false);
    setError("");
    setNotice("");
    try {
      await deleteCustomerThread(selectedPhone);
      setSelectedPhone("");
      setThread(null);
      setEditingProfile(false);
      await refreshCustomers();
      setNotice("Customer thread deleted.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The customer thread could not be deleted.");
    } finally {
      setWorking("");
    }
  }

  async function removeMessage(messageId: number | string) {
    if (deleteMessageConfirmation !== messageId) {
      setDeleteMessageConfirmation(messageId);
      return;
    }
    setWorking(`delete-message-${messageId}`);
    setDeleteMessageConfirmation(null);
    setError("");
    setNotice("");
    try {
      await deleteMessage(messageId);
      await Promise.all([refreshThread(), refreshCustomers()]);
      setNotice("Message deleted.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The message could not be deleted.");
    } finally {
      setWorking("");
    }
  }

  function upsertSession(value: WhatsAppSession) {
    setSessions((current) => [
      ...current.filter((item) => item.session_id !== value.session_id),
      value,
    ]);
  }

  async function refreshStatus(targetSessionId: string) {
    setWorking(`status-${targetSessionId}`);
    setError("");
    try {
      upsertSession(await fetchWhatsAppSessionStatus(targetSessionId));
      setNotice(`${targetSessionId} status refreshed.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Session status could not be refreshed.");
    } finally {
      setWorking("");
    }
  }

  async function startSession(targetSessionId: string) {
    setWorking(`start-${targetSessionId}`);
    setError("");
    setNotice("");
    try {
      upsertSession(await startWhatsAppSession({ session_id: targetSessionId.trim() }));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The WhatsApp session could not be started.");
    } finally {
      setWorking("");
    }
  }

  async function logoutSession(targetSessionId: string) {
    if (logoutConfirmation !== targetSessionId) {
      setLogoutConfirmation(targetSessionId);
      return;
    }
    setWorking(`logout-${targetSessionId}`);
    setError("");
    setNotice("");
    try {
      await logoutWhatsAppSession({ session_id: targetSessionId });
      setSessions((current) => current.filter((item) => item.session_id !== targetSessionId));
      setLogoutConfirmation("");
      setNotice(`${targetSessionId} logged out and removed.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The WhatsApp session could not be logged out.");
    } finally {
      setWorking("");
    }
  }

  async function refreshCustomers() {
    setWorking("customers");
    setError("");
    try {
      const value = await listCustomers();
      setCustomers(Array.isArray(value) ? value : []);
      setNotice("Customer profiles refreshed.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Customer profiles could not be refreshed.");
    } finally {
      setWorking("");
    }
  }

  async function refreshThread() {
    if (!selectedPhone) return;
    setThreadLoading(true);
    setError("");
    try {
      const value = await getCustomerThread(selectedPhone);
      setThread(value);
      const threadDrafts = Array.isArray(value.drafts) ? value.drafts : [];
      setDraftText(threadDrafts.find((draft) => draft.status === "PENDING_APPROVAL")?.original_draft ?? "");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The conversation could not be refreshed.");
    } finally {
      setThreadLoading(false);
    }
  }

  async function analyzeCustomer() {
    if (!selectedPhone) return;
    setWorking("analyze");
    setError("");
    setNotice("");
    try {
      await analyzeWhatsAppCustomer({ phone_number: selectedPhone });
      await Promise.all([refreshThread(), refreshCustomers()]);
      setNotice("Conversation analysis completed.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The conversation could not be analyzed.");
    } finally {
      setWorking("");
    }
  }

  async function approveDraft() {
    if (!pendingDraft || !sendSessionId) return;
    setWorking("approve");
    setError("");
    setNotice("");
    try {
      await approveWhatsAppDraft(pendingDraft.id, { draft: draftText }, sendSessionId);
      setNotice("Draft approved and sent.");
      await Promise.all([refreshThread(), refreshCustomers()]);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The draft could not be approved and sent.");
    } finally {
      setWorking("");
    }
  }

  async function discardDraft() {
    if (!pendingDraft) return;
    setWorking("discard");
    setError("");
    setNotice("");
    try {
      await discardWhatsAppDraft(pendingDraft.id);
      setNotice("Draft discarded.");
      await refreshThread();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The draft could not be discarded.");
    } finally {
      setWorking("");
    }
  }

  async function sendReply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedPhone || !replyText.trim() || !sendSessionId) return;
    setWorking("send");
    setError("");
    setNotice("");
    try {
      await sendWhatsAppMessage(sendSessionId, {
        phone_number: selectedPhone,
        message: replyText.trim(),
      });
      setReplyText("");
      setNotice("Reply sent.");
      await Promise.all([refreshThread(), refreshCustomers()]);
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The reply could not be sent.";
      const emergencyStopActive = requestError instanceof ApiError && requestError.http_status === 423;
      setError(emergencyStopActive || /423|EMERGENCY STOP/i.test(message)
        ? `Emergency Stop is active; the reply was not sent. ${message}`
        : message);
    } finally {
      setWorking("");
    }
  }

  async function sendMedia() {
    if (!selectedPhone || !sendSessionId || !mediaFile) return;
    setWorking("send-media");
    setError("");
    setNotice("");
    try {
      await sendWhatsAppMedia(sendSessionId, selectedPhone, mediaFile, replyText.trim());
      setMediaFile(null);
      setReplyText("");
      if (mediaFileInput.current) mediaFileInput.current.value = "";
      setNotice("Media sent.");
      await Promise.all([refreshThread(), refreshCustomers()]);
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The media could not be sent.";
      const emergencyStopActive = requestError instanceof ApiError && requestError.http_status === 423;
      setError(emergencyStopActive || /423|EMERGENCY STOP/i.test(message)
        ? `Emergency Stop is active; the media was not sent. ${message}`
        : message);
    } finally {
      setWorking("");
    }
  }

  async function refreshAll() {
    setWorking("refresh-all");
    setError("");
    try {
      const results = await Promise.all([
        listSessions(),
        listCustomers(),
        selectedPhone ? getCustomerThread(selectedPhone) : Promise.resolve(null),
      ]);
      setSessions(results[0]);
      setCustomers(results[1]);
      if (results[2]) {
        setThread(results[2]);
        setDraftText(results[2].drafts.find((draft) => draft.status === "PENDING_APPROVAL")?.original_draft ?? "");
      }
      setNotice("WhatsApp data refreshed.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "WhatsApp data could not be refreshed.");
    } finally {
      setWorking("");
    }
  }

  return (
    <>
      <PageHeading
        eyebrow="WHATSAPP WEB"
        title="WhatsApp Web"
        description="Manage isolated WhatsApp Web sessions and review stored customer conversations. Starting, analyzing, approving, and sending require an explicit action."
      />

      {liveNotice && (
        <div className={styles.liveNotice} role="status">
          <span>{liveNotice}</span>
          <button type="button" onClick={() => setLiveNotice("")} aria-label="Dismiss notification">
            ×
          </button>
        </div>
      )}

      <Panel
        title="Sessions Grid"
        action={
          <div className={styles.liveActions}>
            <button className="button button-secondary" type="button" disabled={working === "refresh-all"} onClick={() => void refreshAll()}>
              {working === "refresh-all" ? "Refreshing…" : "Refresh"}
            </button>
            <span className="panel-kicker">BAILEYS SESSIONS</span>
          </div>
        }
      >
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {notice && <p className="success-message" role="status">{notice}</p>}
        <form
          className={styles.addSession}
          onSubmit={(event) => {
            event.preventDefault();
            if (addSessionId.trim()) void startSession(addSessionId.trim());
          }}
        >
          <label className="field">
            <span>New session ID</span>
            <input value={addSessionId} onChange={(event) => setAddSessionId(event.target.value)} placeholder="wa_backup_1" />
          </label>
          <button className="button button-primary" type="submit" disabled={!addSessionId.trim() || Boolean(working)}>
            {working.startsWith("start-") ? "Starting…" : "+ Add Session"}
          </button>
        </form>
        {safeSessions.length === 0 ? (
          <EmptyState>{loading ? "Loading WhatsApp sessions…" : "No sessions yet. Add a session to connect WhatsApp Web."}</EmptyState>
        ) : (
          <div className={styles.sessionsGrid}>
            {safeSessions.map((item) => (
              <article className={styles.sessionCard} key={item.session_id}>
                <div className={styles.sessionCardHeader}>
                  <strong>{item.session_id}</strong>
                  <span className={sessionStatusClass(item.status)}>{item.status}</span>
                </div>
                {item.last_error && <p className={styles.lastError} role="alert">{item.last_error}</p>}
                {item.status === "QR_READY" && qrImages[item.session_id] && (
                  <Image
                    className={styles.qrImage}
                    src={qrImages[item.session_id]}
                    alt={`Scan QR code for ${item.session_id}`}
                    width={184}
                    height={184}
                    unoptimized
                  />
                )}
                <div className={styles.sessionActions}>
                  <button className="button button-primary" type="button" disabled={Boolean(working)} onClick={() => void startSession(item.session_id)}>
                    {item.status === "CONNECTED" ? "Reconnect" : "Start"}
                  </button>
                  <button className="button button-secondary" type="button" disabled={Boolean(working)} onClick={() => void refreshStatus(item.session_id)}>
                    {working === `status-${item.session_id}` ? "Refreshing…" : "Refresh Status"}
                  </button>
                  {logoutConfirmation === item.session_id ? (
                    <>
                      <button className="button button-danger" type="button" disabled={Boolean(working)} onClick={() => void logoutSession(item.session_id)}>
                        {working === `logout-${item.session_id}` ? "Removing…" : "Confirm Logout / Remove"}
                      </button>
                      <button className="button button-secondary" type="button" disabled={Boolean(working)} onClick={() => setLogoutConfirmation("")}>
                        Cancel
                      </button>
                    </>
                  ) : (
                    <button className="button button-danger" type="button" disabled={Boolean(working)} onClick={() => void logoutSession(item.session_id)}>
                      Logout / Remove
                    </button>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </Panel>

      <div className={styles.inbox}>
        <Panel
          title="Customer profiles"
          action={
            <div className={styles.liveActions}>
              <button
                className={`button ${liveStream ? "button-primary" : "button-secondary"}`}
                type="button"
                aria-pressed={liveStream}
                onClick={() => setLiveStream((current) => !current)}
              >
                {liveStream ? "Pause Live Stream" : "Resume Live Stream"}
              </button>
              <button className="button button-secondary" type="button" disabled={working === "customers"} onClick={() => void refreshCustomers()}>
                {working === "customers" ? "Refreshing…" : "Refresh"}
              </button>
            </div>
          }
        >
          {loading ? (
            <EmptyState>Loading stored customer profiles…</EmptyState>
          ) : safeCustomers.length === 0 ? (
            <EmptyState>No stored customer profiles.</EmptyState>
          ) : (
            <div className={styles.customerList}>
              {safeCustomers.map((customer) => (
                <button
                  className={`${styles.customerButton} ${selectedPhone === customer.phone_number ? styles.selectedCustomer : ""}`}
                  key={customer.phone_number}
                  type="button"
                  onClick={() => void loadThread(customer.phone_number)}
                >
                  <span className={styles.customerTop}>
                    <strong>{customer.phone_number}</strong>
                    {customer.anomaly_flag && <span className={styles.anomalyBadge}>ANOMALY</span>}
                  </span>
                  <span className={styles.customerMeta}>
                    <span>{missingValue(customer.extracted_name)}</span>
                    <span>Product: {missingValue(customer.last_product)}</span>
                    <span>Intent: {missingValue(customer.last_intent)}</span>
                    <span>Tone: {missingValue(customer.last_tone)}</span>
                    <span>{customer.total_messages} messages</span>
                    <span className={styles.pendingBadge}>
                      Pending Draft: {typeof customer.pending_drafts_count === "number" ? customer.pending_drafts_count : 0}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          )}
        </Panel>

        <Panel title="Conversation inbox" action={selectedCustomer ? <span className="panel-kicker">PHONE-LINKED THREAD</span> : undefined}>
          {!selectedCustomer ? (
            <EmptyState>Select a customer profile to load its conversation.</EmptyState>
          ) : (
            <>
              <div className={styles.customerHeader}>
                <div>
                  <h2>{selectedCustomer.phone_number}</h2>
                  <div className={styles.customerSummary}>
                    <span>{missingValue(selectedCustomer.extracted_name)}</span>
                    <span>Product: {missingValue(selectedCustomer.last_product)}</span>
                    <span>Intent: {missingValue(selectedCustomer.last_intent)}</span>
                    <span>Tone: {missingValue(selectedCustomer.last_tone)}</span>
                    <span>Anomaly reason: {missingValue(selectedCustomer.anomaly_reason)}</span>
                    {selectedCustomer.anomaly_flag && <span className={styles.anomalyBadge}>ANOMALY</span>}
                  </div>
                </div>
                <div className={styles.headerActions}>
                  <button className="button button-secondary" type="button" disabled={Boolean(working) || threadLoading} onClick={() => startEditingProfile()}>
                    Edit Profile
                  </button>
                  <button className="button button-secondary" type="button" disabled={Boolean(working) || threadLoading} onClick={() => void analyzeCustomer()}>
                    {working === "analyze" ? "Analyzing…" : "Re-analyze with DeepSeek"}
                  </button>
                  <button className="button button-danger" type="button" disabled={Boolean(working) || threadLoading} onClick={() => void deleteThread()}>
                    {working === "delete-thread"
                      ? "Deleting…"
                      : deleteThreadConfirmation
                        ? "Confirm Delete"
                        : "Delete Thread"}
                  </button>
                  {deleteThreadConfirmation && (
                    <button className="button button-secondary" type="button" disabled={Boolean(working)} onClick={() => setDeleteThreadConfirmation(false)}>
                      Cancel
                    </button>
                  )}
                </div>
              </div>
              {editingProfile && (
                <form
                  className={styles.profileForm}
                  onSubmit={(event) => {
                    event.preventDefault();
                    void saveProfile();
                  }}
                >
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
                    <button className="button button-primary" type="submit" disabled={Boolean(working)}>Save</button>
                    <button className="button button-secondary" type="button" disabled={Boolean(working)} onClick={() => setEditingProfile(false)}>Cancel</button>
                  </div>
                </form>
              )}
              {error && <ErrorMessage>{error}</ErrorMessage>}
              {threadLoading ? (
                <EmptyState>Loading conversation…</EmptyState>
              ) : (
                <>
                  <div className={styles.messages} aria-live="polite">
                    {messages.map((message) => (
                      <article
                        key={message.id}
                        className={`${styles.message} ${message.direction === "OUTBOUND" ? styles.outbound : ""}`}
                      >
                        <div className={styles.messageHeader}>
                          <strong>{message.direction}</strong>
                          <time dateTime={message.message_timestamp}>{formatTime(message.message_timestamp)}</time>
                        </div>
                        <p>{linkedText(missingValue(message.text))}</p>
                        {message.message_type === "image" && message.media_filename && (
                          <Image
                            className={styles.messageMedia}
                            src={whatsappMediaUrl(message.media_filename)}
                            alt={message.text || "WhatsApp image"}
                            width={640}
                            height={480}
                            unoptimized
                          />
                        )}
                        {message.message_type === "audio" && message.media_filename && (
                          <audio className={styles.messageMedia} controls src={whatsappMediaUrl(message.media_filename)}>
                            Audio playback is not supported by this browser.
                          </audio>
                        )}
                        {analysisTags(message).length > 0 && (
                          <div className={styles.tags}>
                            {analysisTags(message).map((tag) => <span className={styles.tag} key={tag}>{tag}</span>)}
                          </div>
                        )}
                        <div className={styles.messageActions}>
                          <button
                            className="button button-danger"
                            type="button"
                            disabled={Boolean(working)}
                            onClick={() => void removeMessage(message.id)}
                          >
                            {deleteMessageConfirmation === message.id
                              ? "Confirm Delete"
                              : "Delete"}
                          </button>
                          {deleteMessageConfirmation === message.id && (
                            <button
                              className="button button-secondary"
                              type="button"
                              disabled={Boolean(working)}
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

                  {pendingDraft && (
                    <section className={styles.draftCard} aria-label="Pending draft approval">
                      <h3>Pending Draft Approval</h3>
                      <label className={`field ${styles.field}`}>
                        <span>Edit draft before approval</span>
                        <textarea value={draftText} onChange={(event) => setDraftText(event.target.value)} />
                      </label>
                      <label className={`field ${styles.field}`}>
                        <span>Send from connected session</span>
                        <select value={sendSessionId} onChange={(event) => setSendSessionId(event.target.value)} disabled={!connectedSessions.length}>
                          {connectedSessions.map((item) => <option key={item.session_id} value={item.session_id}>{item.session_id}</option>)}
                        </select>
                      </label>
                      <div className={styles.draftActions}>
                        <button className="button button-primary" type="button" disabled={!draftText.trim() || !sendSessionId || Boolean(working)} onClick={() => void approveDraft()}>
                          {working === "approve" ? "Approving…" : "Approve & Send"}
                        </button>
                        <button className="button button-danger" type="button" disabled={Boolean(working)} onClick={() => void discardDraft()}>
                          {working === "discard" ? "Discarding…" : "Discard"}
                        </button>
                      </div>
                    </section>
                  )}

                  <section className={styles.replyBox}>
                    <h3>Manual Reply</h3>
                    <form onSubmit={(event) => void sendReply(event)}>
                      <label className={`field ${styles.field}`}>
                        <span>Send from connected session</span>
                        <select value={sendSessionId} onChange={(event) => setSendSessionId(event.target.value)} disabled={!connectedSessions.length}>
                          {connectedSessions.map((item) => <option key={item.session_id} value={item.session_id}>{item.session_id}</option>)}
                        </select>
                      </label>
                      <label className={`field ${styles.field}`}>
                        <span>Message</span>
                        <textarea value={replyText} onChange={(event) => setReplyText(event.target.value)} />
                      </label>
                      <label className={`field ${styles.field}`}>
                        <span>Image or audio/voice note</span>
                        <input
                          ref={mediaFileInput}
                          type="file"
                          accept="image/*,audio/*"
                          onChange={(event) => {
                            const selectedFile = event.target.files?.[0] ?? null;
                            if (selectedFile && !/^(image|audio)\//.test(selectedFile.type)) {
                              setError("Choose an image or audio file.");
                              setMediaFile(null);
                              return;
                            }
                            setMediaFile(selectedFile);
                          }}
                        />
                      </label>
                      {mediaFile && <p className={styles.selectedFile}>{mediaFile.name}</p>}
                      <div>
                        <button className="button button-primary" type="submit" disabled={!replyText.trim() || !sendSessionId || Boolean(working)}>
                          {working === "send" ? "Sending…" : "Send"}
                        </button>
                        <button className="button button-secondary" type="button" disabled={!mediaFile || !sendSessionId || Boolean(working)} onClick={() => void sendMedia()}>
                          {working === "send-media" ? "Sending Media…" : "Send Media"}
                        </button>
                      </div>
                    </form>
                  </section>
                </>
              )}
            </>
          )}
        </Panel>
      </div>
    </>
  );
}
