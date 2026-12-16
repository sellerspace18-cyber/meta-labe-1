"use client";

import QRCode from "qrcode";
import Image from "next/image";
import { useEffect, useMemo, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { ApiError } from "@/services/api";
import {
  analyzeWhatsAppCustomer,
  approveWhatsAppDraft,
  discardWhatsAppDraft,
  fetchWhatsAppCustomers,
  fetchWhatsAppSessionStatus,
  fetchWhatsAppSessions,
  fetchWhatsAppThread,
  logoutWhatsAppSession,
  sendWhatsAppMessage,
  startWhatsAppSession,
} from "./api";
import styles from "./WhatsAppWebFeature.module.css";
import type {
  WhatsAppCustomer,
  WhatsAppMessage,
  WhatsAppSession,
  WhatsAppThreadResponse,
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
    ...(message.analysis_tags ?? []),
    message.last_product ? `Product: ${message.last_product}` : "",
    message.last_intent ? `Intent: ${message.last_intent}` : "",
    message.last_tone ? `Tone: ${message.last_tone}` : "",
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

  const selectedCustomer = useMemo(
    () => customers.find((customer) => customer.phone_number === selectedPhone) ?? null,
    [customers, selectedPhone],
  );

  useEffect(() => {
    let active = true;
    Promise.allSettled([fetchWhatsAppSessions(), fetchWhatsAppCustomers()])
      .then(([sessionResult, customerResult]) => {
        if (!active) return;
        if (sessionResult.status === "fulfilled") {
          const rows = sessionResult.value.sessions;
          setSessions(rows);
          setSession(rows.find((item) => item.session_id === "wa_main") ?? null);
        } else {
          setError(sessionResult.reason instanceof Error
            ? sessionResult.reason.message
            : "Stored WhatsApp sessions could not be loaded.");
        }

        if (customerResult.status === "fulfilled") {
          setCustomers(customerResult.value.customers);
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
    setError("");
    try {
      const value = await fetchWhatsAppThread(phoneNumber);
      setThread(value);
      setDraftText(value.pending_draft?.original_draft ?? "");
    } catch (requestError) {
      setError(requestError instanceof Error
        ? requestError.message
        : "The selected customer's conversation could not be loaded.");
    } finally {
      setThreadLoading(false);
    }
  }

  async function refreshStatus() {
    setWorking("status");
    setError("");
    try {
      const value = await fetchWhatsAppSessionStatus(sessionId.trim());
      setSession(value);
      setSessions((current) => [
        ...current.filter((item) => item.session_id !== value.session_id),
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
        ...current.filter((item) => item.session_id !== value.session_id),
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
        ...current.filter((item) => item.session_id !== value.session_id),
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
      setCustomers(value.customers);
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
      setDraftText(value.pending_draft?.original_draft ?? "");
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
    if (!thread?.pending_draft) return;
    setWorking("approve");
    setError("");
    setNotice("");
    try {
      await approveWhatsAppDraft(thread.pending_draft.id, { draft: draftText });
      setNotice("Draft approved and sent.");
      await Promise.all([refreshThread(), refreshCustomers()]);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The draft could not be approved and sent.");
    } finally {
      setWorking("");
    }
  }

  async function discardDraft() {
    if (!thread?.pending_draft) return;
    setWorking("discard");
    setError("");
    setNotice("");
    try {
      await discardWhatsAppDraft(thread.pending_draft.id);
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
      await sendWhatsAppMessage({ phone_number: selectedPhone, message: replyText.trim() });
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
                setSession(sessions.find((item) => item.session_id === event.target.value) ?? null);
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
          action={<button className="button button-secondary" type="button" disabled={working === "customers"} onClick={() => void refreshCustomers()}>
            {working === "customers" ? "Refreshing…" : "Refresh"}
          </button>}
        >
          {loading ? (
            <EmptyState>Loading stored customer profiles…</EmptyState>
          ) : customers.length === 0 ? (
            <EmptyState>No stored customer profiles.</EmptyState>
          ) : (
            <div className={styles.customerList}>
              {customers.map((customer) => (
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
                    {selectedCustomer.anomaly_flag && <span className={styles.anomalyBadge}>ANOMALY</span>}
                  </div>
                </div>
                <button className="button button-secondary" type="button" disabled={Boolean(working) || threadLoading} onClick={() => void analyzeCustomer()}>
                  {working === "analyze" ? "Analyzing…" : "Re-analyze with DeepSeek"}
                </button>
              </div>
              {error && <ErrorMessage>{error}</ErrorMessage>}
              {threadLoading ? (
                <EmptyState>Loading conversation…</EmptyState>
              ) : (
                <>
                  <div className={styles.messages} aria-live="polite">
                    {(thread?.messages ?? []).map((message) => (
                      <article
                        key={message.id}
                        className={`${styles.message} ${message.direction === "OUTBOUND" ? styles.outbound : ""}`}
                      >
                        <div className={styles.messageHeader}>
                          <strong>{message.direction}</strong>
                          <time dateTime={message.created_at}>{formatTime(message.created_at)}</time>
                        </div>
                        <p>{missingValue(message.body)}</p>
                        {analysisTags(message).length > 0 && (
                          <div className={styles.tags}>
                            {analysisTags(message).map((tag) => <span className={styles.tag} key={tag}>{tag}</span>)}
                          </div>
                        )}
                      </article>
                    ))}
                    {thread && thread.messages.length === 0 && <EmptyState>No stored messages in this conversation.</EmptyState>}
                  </div>

                  {thread?.pending_draft && (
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
