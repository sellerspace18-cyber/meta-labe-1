"use client";

import QRCode from "qrcode";
import Image from "next/image";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { ApiError } from "@/services/api";
import {
  analyzeWhatsAppCustomer,
  approveWhatsAppDraft,
  deleteCustomerThread,
  deleteMessage,
  discardWhatsAppDraft,
  fetchWhatsAppCustomers,
  fetchWhatsAppSessionStatus,
  fetchWhatsAppSessions,
  fetchWhatsAppThread,
  logoutWhatsAppSession,
  sendWhatsAppMessage,
  startWhatsAppSession,
  updateCustomerProfile,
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

export function WhatsAppWebFeature() {
  const [sessions, setSessions] = useState<WhatsAppSession[]>([]);
  const [sessionId, setSessionId] = useState("wa_main");
  const [session, setSession] = useState<WhatsAppSession | null>(null);
  const [customers, setCustomers] = useState<WhatsAppCustomer[]>([]);
  const [selectedPhone, setSelectedPhone] = useState("");
  const [thread, setThread] = useState<WhatsAppThreadResponse | null>(null);
  const [draftText, setDraftText] = useState("");
  const [replyText, setReplyText] = useState("");
  const [qrImage, setQrImage] = useState<{ qr: string; dataUrl: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [threadLoading, setThreadLoading] = useState(false);
  const [working, setWorking] = useState("");
  const [logoutConfirmation, setLogoutConfirmation] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [livePolling, setLivePolling] = useState(true);
  const [liveNotice, setLiveNotice] = useState("");
  const [editingProfile, setEditingProfile] = useState(false);
  const [profileDraft, setProfileDraft] = useState<WhatsAppUpdateCustomerProfileRequest>({});
  const [deleteThreadConfirmation, setDeleteThreadConfirmation] = useState(false);
  const [deleteMessageConfirmation, setDeleteMessageConfirmation] = useState<number | string | null>(null);
  const previousMessageCounts = useRef<Map<string, number>>(new Map());

  const safeSessions = Array.isArray(sessions) ? sessions : [];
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
    Promise.allSettled([fetchWhatsAppSessions(), fetchWhatsAppCustomers()])
      .then(([sessionResult, customerResult]) => {
        if (!active) return;
        if (sessionResult.status === "fulfilled") {
          const rows = Array.isArray(sessionResult.value) ? sessionResult.value : [];
          setSessions(rows);
          setSession(rows.find((item) => item.session_id === "wa_main") ?? null);
        } else {
          setError(sessionResult.reason instanceof Error
            ? sessionResult.reason.message
            : "Stored WhatsApp sessions could not be loaded.");
        }

        if (customerResult.status === "fulfilled") {
          const rows = Array.isArray(customerResult.value) ? customerResult.value : [];
          setCustomers(rows);
          previousMessageCounts.current = new Map(
            rows.map((customer) => [customer.phone_number, customer.total_messages]),
          );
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
    if (!livePolling) return;
    let active = true;

    const poll = async () => {
      const customerResult = await Promise.allSettled([
        fetchWhatsAppCustomers(),
        selectedPhone ? fetchWhatsAppThread(selectedPhone) : Promise.resolve(null),
      ]);

      if (!active) return;

      if (customerResult[0].status === "fulfilled") {
        const rows = Array.isArray(customerResult[0].value) ? customerResult[0].value : [];
        const nextCounts = new Map(rows.map((customer) => [
          customer.phone_number,
          customer.total_messages,
        ]));

        for (const customer of rows) {
          const previousCount = previousMessageCounts.current.get(customer.phone_number);
          if (previousCount !== undefined && customer.total_messages > previousCount) {
            setLiveNotice(
              `New message from ${missingValue(customer.extracted_name) === "—"
                ? customer.phone_number
                : customer.extracted_name}`,
            );
          }
        }

        previousMessageCounts.current = nextCounts;
        setCustomers(rows);
      }

      if (selectedPhone && customerResult[1].status === "fulfilled" && customerResult[1].value) {
        setThread(customerResult[1].value);
      }
    };

    const intervalId = window.setInterval(() => {
      void poll();
    }, 5000);

    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [livePolling, selectedPhone]);

  useEffect(() => {
    const qr = session?.status === "QR_READY" ? session.qr : null;
    if (!qr) {
      return;
    }
    let active = true;
    QRCode.toDataURL(qr, { width: 320, margin: 2 })
      .then((dataUrl) => {
        if (active) setQrImage({ qr, dataUrl });
      })
      .catch((qrError: unknown) => {
        if (active) {
          setError(qrError instanceof Error ? qrError.message : "The session QR code could not be rendered.");
        }
      });
    return () => {
      active = false;
    };
  }, [session]);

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
      const value = await fetchWhatsAppThread(phoneNumber);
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

  async function refreshStatus() {
    setWorking("status");
    setError("");
    try {
      const value = await fetchWhatsAppSessionStatus(sessionId.trim());
      setSession(value);
      setSessions((current) => [
        ...(Array.isArray(current) ? current : []).filter((item) => item.session_id !== value.session_id),
        value,
      ]);
      setNotice("Session status refreshed.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Session status could not be refreshed.");
    } finally {
      setWorking("");
    }
  }

  async function startSession() {
    setWorking("start");
    setError("");
    setNotice("");
    try {
      const value = await startWhatsAppSession({ session_id: sessionId.trim() });
      setSession(value);
      setSessions((current) => [
        ...(Array.isArray(current) ? current : []).filter((item) => item.session_id !== value.session_id),
        value,
      ]);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The WhatsApp session could not be started.");
    } finally {
      setWorking("");
    }
  }

  async function logoutSession() {
    if (!logoutConfirmation) {
      setLogoutConfirmation(true);
      return;
    }
    setWorking("logout");
    setLogoutConfirmation(false);
    setError("");
    setNotice("");
    try {
      const value = await logoutWhatsAppSession({ session_id: sessionId.trim() });
      setSession(value);
      setSessions((current) => [
        ...(Array.isArray(current) ? current : []).filter((item) => item.session_id !== value.session_id),
        value,
      ]);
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
      const value = await fetchWhatsAppCustomers();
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
      const value = await fetchWhatsAppThread(selectedPhone);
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
    if (!pendingDraft) return;
    setWorking("approve");
    setError("");
    setNotice("");
    try {
      await approveWhatsAppDraft(pendingDraft.id, { draft: draftText });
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
    if (!selectedPhone || !replyText.trim()) return;
    setWorking("send");
    setError("");
    setNotice("");
    try {
      await sendWhatsAppMessage(sessionId.trim(), {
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

      <Panel title="Session & backup bar" action={<span className="panel-kicker">BAILEYS SESSION</span>}>
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {notice && <p className="success-message" role="status">{notice}</p>}
        <div className={styles.sessionBar}>
          <label className="field">
            <span>Session ID</span>
            <input
              value={sessionId}
              onChange={(event) => {
                setSessionId(event.target.value);
                setLogoutConfirmation(false);
                setSession(safeSessions.find((item) => item.session_id === event.target.value) ?? null);
              }}
              placeholder="wa_main"
            />
          </label>
          <button className="button button-primary" type="button" disabled={!sessionId.trim() || Boolean(working)} onClick={() => void startSession()}>
            {working === "start" ? "Starting…" : "Start Session"}
          </button>
          <button className="button button-secondary" type="button" disabled={!sessionId.trim() || Boolean(working)} onClick={() => void refreshStatus()}>
            {working === "status" ? "Refreshing…" : "Refresh Status"}
          </button>
          <button className="button button-danger" type="button" disabled={!sessionId.trim() || Boolean(working)} onClick={() => void logoutSession()}>
            {working === "logout" ? "Logging out…" : logoutConfirmation ? "Confirm Logout" : "Logout Session"}
          </button>
          {logoutConfirmation && (
            <button className="button button-secondary" type="button" disabled={Boolean(working)} onClick={() => setLogoutConfirmation(false)}>
              Cancel
            </button>
          )}
        </div>
        <div className={styles.sessionStatus}>
          <span className={sessionStatusClass(session?.status ?? "")}>
            {session?.status ?? "—"}
          </span>
          {session?.last_error && <p className={styles.lastError} role="alert">{session.last_error}</p>}
        </div>
        {session?.status === "QR_READY" && session.qr && qrImage?.qr === session.qr && (
          <Image
            className={styles.qrImage}
            src={qrImage.dataUrl}
            alt="Scan this QR code to connect the WhatsApp Web session"
            width={184}
            height={184}
            unoptimized
          />
        )}
      </Panel>

      <div className={styles.inbox}>
        <Panel
          title="Customer profiles"
          action={
            <div className={styles.liveActions}>
              <button
                className={`button ${livePolling ? "button-primary" : "button-secondary"}`}
                type="button"
                aria-pressed={livePolling}
                onClick={() => setLivePolling((current) => !current)}
              >
                Live Monitor (5s): {livePolling ? "ON" : "PAUSED"}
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
                        <p>{missingValue(message.text)}</p>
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
                      <div className={styles.draftActions}>
                        <button className="button button-primary" type="button" disabled={!draftText.trim() || Boolean(working)} onClick={() => void approveDraft()}>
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
                        <span>Message</span>
                        <textarea value={replyText} onChange={(event) => setReplyText(event.target.value)} />
                      </label>
                      <div>
                        <button className="button button-primary" type="submit" disabled={!replyText.trim() || Boolean(working)}>
                          {working === "send" ? "Sending…" : "Send"}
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
