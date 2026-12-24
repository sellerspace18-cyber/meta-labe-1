"use client";

import QRCode from "qrcode";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";

import { ErrorMessage, Icon, PageHeader, SubpageTabs, useToast } from "@/components/ui";
import { API_BASE } from "@/services/api";
import {
  analyzeWhatsAppCustomer,
  approveWhatsAppDraft,
  deleteCustomerThread,
  deleteMessage,
  deleteWhatsAppSession,
  discardWhatsAppDraft,
  getCustomerThread,
  listCustomers,
  listSessions,
  fetchWhatsAppSessionStatus,
  logoutWhatsAppSession,
  pauseWhatsAppAI,
  resumeWhatsAppAI,
  sendWhatsAppMedia,
  sendWhatsAppMessage,
  startWhatsAppSession,
  updateCustomerProfile,
  updateWhatsAppSession,
} from "./api";
import { ConversationThreadPanel } from "./components/ConversationThreadPanel";
import { CustomerListPanel } from "./components/CustomerListPanel";
import { SessionManagerBar } from "./components/SessionManagerBar";
import styles from "./WhatsAppWebFeature.module.css";
import type {
  WhatsAppCustomer,
  WhatsAppSession,
  WhatsAppThreadResponse,
  WhatsAppUpdateCustomerProfileRequest,
} from "./types";

const sessionPalette = ["#6674b8", "#3f8f84", "#b07b50", "#8a6cab", "#4d83a7", "#ad6572", "#71894e", "#8b765d"];

async function fetchCustomerRows(sessionIds: string[]) {
  const rows = await Promise.all(sessionIds.map((sessionId) => listCustomers(sessionId)));
  return rows.flat();
}

export function WhatsAppWebFeature({ view = "inbox" }: { view?: "inbox" | "sessions" }) {
  const toast = useToast();
  const [sessions, setSessions] = useState<WhatsAppSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState("");
  const [sessionFilterId, setSessionFilterId] = useState<string | null>(null);
  const [customers, setCustomers] = useState<WhatsAppCustomer[]>([]);
  const [selectedPhone, setSelectedPhone] = useState("");
  const [thread, setThread] = useState<WhatsAppThreadResponse | null>(null);
  const [qrImages, setQrImages] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [customersLoading, setCustomersLoading] = useState(false);
  const [threadLoading, setThreadLoading] = useState(false);
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [liveStream, setLiveStream] = useState(true);
  const [liveNotice, setLiveNotice] = useState("");
  const [unreadSessionIds, setUnreadSessionIds] = useState<Set<string>>(new Set());
  const activeSessionRef = useRef(activeSessionId);
  const selectedPhoneRef = useRef(selectedPhone);
  activeSessionRef.current = activeSessionId;
  selectedPhoneRef.current = selectedPhone;

  const safeSessions = useMemo(() => (Array.isArray(sessions) ? sessions : []), [sessions]);
  const activeSession = safeSessions.find((item) => item.session_id === activeSessionId) ?? null;
  const sessionColors = useMemo(() => {
    const ordered = [...safeSessions].sort((left, right) =>
      left.session_id.localeCompare(right.session_id),
    );
    return Object.fromEntries(ordered.map((session, index) => [
      session.session_id,
      sessionPalette[index % sessionPalette.length],
    ]));
  }, [safeSessions]);
  const activeCustomers = useMemo(
    () => sessionFilterId === null
      ? customers
      : customers.filter((customer) => customer.session_id === sessionFilterId),
    [customers, sessionFilterId],
  );
  const selectedCustomer = customers.find((item) =>
    item.session_id === activeSessionId && item.phone_number === selectedPhone,
  ) ?? null;
  const activeSessionLabel = activeSession?.display_name || activeSession?.phone_number || activeSessionId;

  useEffect(() => {
    let active = true;
    listSessions()
      .then((rows) => {
        if (!active) return;
        const values = Array.isArray(rows) ? rows : [];
        setSessions(values);
        setActiveSessionId((current) => current || values[0]?.session_id || "");
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(requestError instanceof Error
            ? requestError.message
            : "WhatsApp sessions could not be loaded.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const sessionIds = safeSessions.map((session) => session.session_id);
    void Promise.resolve()
      .then(async () => {
        if (!active) return;
        if (!sessionIds.length) {
          setCustomers([]);
          setCustomersLoading(false);
          return;
        }
        setCustomersLoading(true);
        const rows = await fetchCustomerRows(sessionIds);
        if (active) setCustomers(rows);
      })
      .catch((requestError: unknown) => {
        if (active) {
          setCustomers([]);
          setError(requestError instanceof Error
            ? requestError.message
            : "Customer profiles could not be loaded.");
        }
      })
      .finally(() => {
        if (active) setCustomersLoading(false);
      });
    return () => {
      active = false;
    };
  }, [safeSessions]);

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
        if (active) {
          setError(qrError instanceof Error ? qrError.message : "A session QR code could not be rendered.");
        }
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
        return;
      }
      const eventSessionId = typeof data.session_id === "string" ? data.session_id : "";
      if (type === "inbound_message") {
        const phone = typeof data.phone_number === "string" ? data.phone_number : "a customer";
        const message = typeof data.text === "string" ? data.text : "New message";
        setLiveNotice(`${phone}: ${message}`);
        if (eventSessionId && eventSessionId !== activeSessionRef.current) {
          setUnreadSessionIds((current) => new Set(current).add(eventSessionId));
        }
      }
      if (type === "ai_error" || type === "send_failed") {
        const reason = typeof data.reason === "string" ? data.reason : "Unknown error";
        setError(type === "send_failed" ? `Send failed: ${reason}` : `AI error: ${reason}`);
      }
      if (type === "ai_handoff" || type === "ai_reply_sent") {
        const phone = typeof data.phone_number === "string" ? data.phone_number : "";
        if (phone) setLiveNotice(type === "ai_reply_sent" ? "AI reply sent." : "AI paused for this conversation.");
      }
      const currentSessionId = activeSessionRef.current;
      const currentPhone = selectedPhoneRef.current;
      const refreshSessionId = eventSessionId || currentSessionId;
      const refresh = [
        listSessions(),
        view === "inbox" && refreshSessionId
          ? listCustomers(refreshSessionId)
          : Promise.resolve([]),
        view === "inbox"
          && currentSessionId
          && currentPhone
          && (!eventSessionId || eventSessionId === currentSessionId)
          ? getCustomerThread(currentSessionId, currentPhone)
          : Promise.resolve(null),
      ] as const;
      void Promise.allSettled(refresh).then(([sessionResult, customerResult, threadResult]) => {
        if (!active) return;
        if (sessionResult.status === "fulfilled") setSessions(sessionResult.value);
        if (
          customerResult.status === "fulfilled"
          && refreshSessionId
        ) {
          setCustomers((current) => [
            ...current.filter((customer) => customer.session_id !== refreshSessionId),
            ...customerResult.value,
          ]);
        }
        if (
          threadResult.status === "fulfilled"
          && threadResult.value
          && activeSessionRef.current === currentSessionId
          && selectedPhoneRef.current === currentPhone
        ) {
          setThread(threadResult.value);
        }
      });
    };
    const onStatus = (event: Event) => handleEvent(event as MessageEvent<string>, "session_status");
    const onInbound = (event: Event) => handleEvent(event as MessageEvent<string>, "inbound_message");
    const onDraft = (event: Event) => handleEvent(event as MessageEvent<string>, "draft_update");
    const onAIError = (event: Event) => handleEvent(event as MessageEvent<string>, "ai_error");
    const onSendFailed = (event: Event) => handleEvent(event as MessageEvent<string>, "send_failed");
    const onAIHandoff = (event: Event) => handleEvent(event as MessageEvent<string>, "ai_handoff");
    const onAIReplySent = (event: Event) => handleEvent(event as MessageEvent<string>, "ai_reply_sent");
    source.addEventListener("session_status", onStatus);
    source.addEventListener("inbound_message", onInbound);
    source.addEventListener("draft_update", onDraft);
    source.addEventListener("ai_error", onAIError);
    source.addEventListener("send_failed", onSendFailed);
    source.addEventListener("ai_handoff", onAIHandoff);
    source.addEventListener("ai_reply_sent", onAIReplySent);
    source.onerror = () => {
      if (active) setError("Live WhatsApp stream disconnected; reconnecting automatically.");
    };
    return () => {
      active = false;
      source.close();
    };
  }, [liveStream, view]);

  function upsertSession(value: WhatsAppSession) {
    setSessions((current) => {
      const existing = current.find((item) => item.session_id === value.session_id);
      const updated: WhatsAppSession = {
        ...existing,
        ...value,
        phone_number: value.phone_number ?? existing?.phone_number ?? null,
        display_name: value.display_name ?? existing?.display_name ?? null,
      };
      return [...current.filter((item) => item.session_id !== value.session_id), updated];
    });
  }

  function selectSession(sessionId: string) {
    activeSessionRef.current = sessionId;
    selectedPhoneRef.current = "";
    setActiveSessionId(sessionId);
    setSessionFilterId(sessionId || null);
    setCustomersLoading(Boolean(sessionId));
    setUnreadSessionIds((current) => {
      const unread = new Set(current);
      unread.delete(sessionId);
      return unread;
    });
    setCustomers([]);
    setSelectedPhone("");
    setThread(null);
    setError("");
  }

  function filterConversations(sessionId: string | null) {
    setSessionFilterId(sessionId);
    if (sessionId !== null && sessionId !== activeSessionId) {
      activeSessionRef.current = "";
      selectedPhoneRef.current = "";
      setActiveSessionId("");
      setSelectedPhone("");
      setThread(null);
      setThreadLoading(false);
    }
  }

  async function loadThread(sessionId: string, phoneNumber: string) {
    activeSessionRef.current = sessionId;
    selectedPhoneRef.current = phoneNumber;
    setActiveSessionId(sessionId);
    setSelectedPhone(phoneNumber);
    setThreadLoading(true);
    setThread(null);
    setError("");
    try {
      const value = await getCustomerThread(sessionId, phoneNumber);
      if (activeSessionRef.current === sessionId && selectedPhoneRef.current === phoneNumber) {
        setThread(value);
      }
    } catch (requestError) {
      if (activeSessionRef.current === sessionId && selectedPhoneRef.current === phoneNumber) {
        setError(requestError instanceof Error
          ? requestError.message
          : "The selected customer's conversation could not be loaded.");
      }
    } finally {
      if (activeSessionRef.current === sessionId && selectedPhoneRef.current === phoneNumber) {
        setThreadLoading(false);
      }
    }
  }

  async function refreshCustomers() {
    const sessionIds = sessionFilterId === null
      ? safeSessions.map((session) => session.session_id)
      : [sessionFilterId];
    if (!sessionIds.length) return;
    setWorking("customers");
    setError("");
    try {
      const rows = await fetchCustomerRows(sessionIds);
      setCustomers((current) => [
        ...current.filter((customer) => !sessionIds.includes(customer.session_id)),
        ...rows,
      ]);
      setNotice("Customer profiles refreshed.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Customer profiles could not be refreshed.");
    } finally {
      setWorking("");
    }
  }

  async function refreshThread() {
    if (!activeSessionId || !selectedPhone) return;
    const sessionId = activeSessionId;
    const phoneNumber = selectedPhone;
    setThreadLoading(true);
    try {
      const value = await getCustomerThread(sessionId, phoneNumber);
      if (activeSessionRef.current === sessionId && selectedPhoneRef.current === phoneNumber) {
        setThread(value);
      }
    } catch (requestError) {
      if (activeSessionRef.current === sessionId && selectedPhoneRef.current === phoneNumber) {
        setError(requestError instanceof Error ? requestError.message : "The conversation could not be refreshed.");
      }
    } finally {
      if (activeSessionRef.current === sessionId && selectedPhoneRef.current === phoneNumber) {
        setThreadLoading(false);
      }
    }
  }

  async function refreshAll() {
    setWorking("refresh-all");
    setError("");
    try {
      const sessionRows = await listSessions();
      const refreshSessionId = activeSessionId;
      const refreshPhone = selectedPhone;
      const [customerRows, threadValue] = await Promise.all([
        fetchCustomerRows(sessionRows.map((session) => session.session_id)),
        refreshSessionId && refreshPhone
          ? getCustomerThread(refreshSessionId, refreshPhone)
          : Promise.resolve(null),
      ]);
      setSessions(sessionRows);
      setCustomers(customerRows);
      if (
        threadValue
        && activeSessionRef.current === refreshSessionId
        && selectedPhoneRef.current === refreshPhone
      ) setThread(threadValue);
      setNotice("WhatsApp data refreshed.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "WhatsApp data could not be refreshed.");
    } finally {
      setWorking("");
    }
  }

  async function startSession(sessionId: string) {
    setWorking(`start-${sessionId}`);
    setError("");
    setNotice("");
    try {
      upsertSession(await startWhatsAppSession({ session_id: sessionId }));
      setNotice(`${sessionId} is starting.`);
      toast.success(`${sessionId} is starting.`);
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The WhatsApp session could not be started.";
      setError(message);
      toast.error(message);
    } finally {
      setWorking("");
    }
  }

  async function addSession(sessionId: string, displayName: string) {
    setWorking(`start-${sessionId}`);
    setError("");
    setNotice("");
    try {
      const session = await startWhatsAppSession({ session_id: sessionId });
      upsertSession(session);
      if (displayName) upsertSession(await updateWhatsAppSession(sessionId, displayName));
      selectSession(sessionId);
      setNotice(`${sessionId} is starting.`);
      toast.success(`${sessionId} is starting.`);
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The WhatsApp session could not be added.";
      setError(message);
      toast.error(message);
    } finally {
      setWorking("");
    }
  }

  async function renameSession(sessionId: string, displayName: string | null): Promise<boolean> {
    setWorking(`rename-${sessionId}`);
    setError("");
    try {
      upsertSession(await updateWhatsAppSession(sessionId, displayName));
      setNotice("Session display name updated.");
      toast.success("Session display name updated.");
      return true;
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The session display name could not be updated.";
      setError(message);
      toast.error(message);
      return false;
    } finally {
      setWorking("");
    }
  }

  async function refreshSessionStatus(sessionId: string) {
    setWorking(`status-${sessionId}`);
    setError("");
    try {
      upsertSession(await fetchWhatsAppSessionStatus(sessionId));
      setNotice(`${sessionId} status refreshed.`);
      toast.success("Session status refreshed.");
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "Session status could not be refreshed.";
      setError(message);
      toast.error(message);
    } finally {
      setWorking("");
    }
  }

  async function logoutSession(sessionId: string) {
    setWorking(`logout-${sessionId}`);
    setError("");
    try {
      upsertSession(await logoutWhatsAppSession({ session_id: sessionId }));
      setNotice(`${sessionId} logged out.`);
      toast.success("Session logged out.");
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The WhatsApp session could not be logged out.";
      setError(message);
      toast.error(message);
    } finally {
      setWorking("");
    }
  }

  async function removeSession(sessionId: string, deleteMessages: boolean): Promise<boolean> {
    setWorking(`delete-${sessionId}`);
    setError("");
    setNotice("");
    try {
      const result = await deleteWhatsAppSession(sessionId, deleteMessages);
      setSessions((current) => current.filter((session) => session.session_id !== sessionId));
      setCustomers((current) => current.filter((customer) => customer.session_id !== sessionId));
      setQrImages((current) => {
        const next = { ...current };
        delete next[sessionId];
        return next;
      });
      setUnreadSessionIds((current) => {
        const next = new Set(current);
        next.delete(sessionId);
        return next;
      });
      if (activeSessionRef.current === sessionId) {
        activeSessionRef.current = "";
        selectedPhoneRef.current = "";
        setActiveSessionId("");
        setSelectedPhone("");
        setThread(null);
        setThreadLoading(false);
      }
      setSessionFilterId((current) => current === sessionId ? null : current);
      setNotice(deleteMessages
        ? `Session deleted with ${result.deleted_messages} messages and ${result.deleted_drafts} drafts.`
        : "Session deleted. Message history was kept.");
      toast.success("WhatsApp session deleted.");
      return true;
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The WhatsApp session could not be deleted.";
      setError(message);
      toast.error(message);
      return false;
    } finally {
      setWorking("");
    }
  }

  async function performConversationAction(
    action: () => Promise<unknown>,
    successNotice: string,
    refresh = true,
    workingName?: string,
  ): Promise<boolean> {
    if (!activeSessionId) return false;
    if (workingName) setWorking(workingName);
    setError("");
    setNotice("");
    try {
      await action();
      setNotice(successNotice);
      toast.success(successNotice);
      if (refresh) {
        try {
          await Promise.all([refreshThread(), refreshCustomersFor(activeSessionId)]);
        } catch (requestError) {
          setError(requestError instanceof Error
            ? `Action completed, but the latest conversation could not be refreshed: ${requestError.message}`
            : "Action completed, but the latest conversation could not be refreshed.");
        }
      }
      return true;
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "The WhatsApp action could not be completed.";
      setError(message);
      toast.error(message);
      return false;
    } finally {
      if (workingName) setWorking("");
    }
  }

  async function refreshCustomersFor(sessionId: string) {
    const rows = await listCustomers(sessionId);
    setCustomers((current) => [
      ...current.filter((customer) => customer.session_id !== sessionId),
      ...rows,
    ]);
  }

  async function saveProfile(fields: WhatsAppUpdateCustomerProfileRequest) {
    if (!selectedPhone || !activeSessionId) return false;
    return performConversationAction(
      () => updateCustomerProfile(activeSessionId, selectedPhone, fields),
      "Customer profile updated.",
      true,
      "profile",
    );
  }

  async function removeThread() {
    if (!selectedPhone || !activeSessionId) return false;
    const deleted = await performConversationAction(
      () => deleteCustomerThread(activeSessionId, selectedPhone),
      "Customer thread deleted.",
      false,
      "delete-thread",
    );
    if (deleted) {
      setSelectedPhone("");
      setThread(null);
      try {
        await refreshCustomersFor(activeSessionId);
      } catch (requestError) {
        setError(requestError instanceof Error
          ? `Thread deleted, but customer profiles could not be refreshed: ${requestError.message}`
          : "Thread deleted, but customer profiles could not be refreshed.");
      }
    }
    return deleted;
  }

  async function removeMessage(messageId: number | string) {
    if (!activeSessionId) return false;
    return performConversationAction(
      () => deleteMessage(activeSessionId, messageId),
      "Message deleted.",
      true,
      `delete-message-${messageId}`,
    );
  }

  async function analyzeCustomer() {
    if (!selectedPhone || !activeSessionId) return false;
    return performConversationAction(
      () => analyzeWhatsAppCustomer({ session_id: activeSessionId, phone_number: selectedPhone }),
      "Conversation analysis completed.",
      true,
      "analyze",
    );
  }

  async function approveDraft(draftId: number | string, text: string) {
    if (!activeSessionId) return false;
    return performConversationAction(
      () => approveWhatsAppDraft(draftId, { draft: text }, activeSessionId),
      "Draft approved and sent.",
      true,
      "approve",
    );
  }

  async function discardDraft(draftId: number | string) {
    if (!activeSessionId) return false;
    return performConversationAction(
      () => discardWhatsAppDraft(draftId, activeSessionId),
      "Draft discarded.",
      true,
      "discard",
    );
  }

  async function sendText(text: string) {
    if (!activeSessionId || !selectedPhone) return false;
    return performConversationAction(
      () => sendWhatsAppMessage(activeSessionId, { phone_number: selectedPhone, message: text }),
      "Reply sent.",
      true,
      "send",
    );
  }

  async function sendMedia(file: File, caption: string) {
    if (!activeSessionId || !selectedPhone) return false;
    return performConversationAction(
      () => sendWhatsAppMedia(activeSessionId, selectedPhone, file, caption),
      "Media sent.",
      true,
      "send-media",
    );
  }

  async function setAIStatus(paused: boolean) {
    if (!activeSessionId) return false;
    return performConversationAction(
      () => paused
        ? pauseWhatsAppAI(activeSessionId, "")
        : resumeWhatsAppAI(activeSessionId, ""),
      paused ? "AI auto-reply paused." : "AI auto-reply resumed.",
      true,
      paused ? "pause-ai" : "resume-ai",
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="WHATSAPP WEB"
        title={view === "sessions" ? "Sessions & QR codes" : "Inbox & chat"}
        subtitle={view === "sessions"
          ? "Connect and manage isolated WhatsApp sessions; scan a QR code to link a device."
          : "Review customer conversations and send replies only after explicit human approval."}
        action={view === "inbox" ? <Link className="button button-primary" href="/whatsapp-web/sessions"><Icon name="mobile-screen-button" /> Manage Sessions</Link> : undefined}
      />
      <SubpageTabs tabs={[
        { label: "Inbox & Chat", href: "/whatsapp-web", icon: "inbox" },
        { label: "Sessions & QR", href: "/whatsapp-web/sessions", icon: "qrcode" },
      ]} />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}
      {liveNotice && (
        <div className={styles.liveNotice} role="status">
          <span>{liveNotice}</span>
          <button type="button" onClick={() => setLiveNotice("")} aria-label="Dismiss notification">×</button>
        </div>
      )}
      {view === "sessions" && <SessionManagerBar
        sessions={safeSessions}
        activeSessionId={activeSessionId}
        qrImages={qrImages}
        unreadSessionIds={unreadSessionIds}
        loading={loading}
        working={working}
        onSelectSession={selectSession}
        onAddSession={(sessionId, displayName) => void addSession(sessionId, displayName)}
        onRenameSession={renameSession}
        onStart={(sessionId) => void startSession(sessionId)}
        onRefresh={(sessionId) => void refreshSessionStatus(sessionId)}
        onRefreshAll={() => void refreshAll()}
        onLogout={(sessionId) => void logoutSession(sessionId)}
        onDeleteSession={removeSession}
      />}
      {view === "inbox" && <div className={styles.inbox}>
        <div>
          <CustomerListPanel
            sessions={safeSessions}
            sessionFilterId={sessionFilterId}
            sessionColors={sessionColors}
            customers={activeCustomers}
            selectedPhone={selectedPhone}
            selectedSessionId={activeSessionId}
            loading={customersLoading}
            working={working}
            onSelectCustomer={(sessionId, phoneNumber) => void loadThread(sessionId, phoneNumber)}
            onFilterSession={filterConversations}
            onRefresh={() => void refreshCustomers()}
          />
          <div className={styles.liveActions}>
            <button
              className={`button ${liveStream ? "button-primary" : "button-secondary"}`}
              type="button"
              aria-pressed={liveStream}
              onClick={() => setLiveStream((current) => !current)}
            >
              {liveStream ? "Pause Live Stream" : "Resume Live Stream"}
            </button>
          </div>
        </div>
        <ConversationThreadPanel
          key={`${activeSessionId}:${selectedPhone}`}
          sessionId={activeSessionId}
          sessionLabel={activeSessionLabel}
          sessionColor={activeSession ? sessionColors[activeSession.session_id] : "#6674b8"}
          customer={selectedCustomer ?? null}
          thread={thread}
          canSend={activeSession?.status === "CONNECTED"}
          loading={threadLoading}
          working={working}
          onAnalyze={analyzeCustomer}
          onSaveProfile={saveProfile}
          onDeleteThread={removeThread}
          onDeleteMessage={removeMessage}
          onApproveDraft={approveDraft}
          onDiscardDraft={discardDraft}
          onSendText={sendText}
          onSendMedia={sendMedia}
          onPauseAI={() => setAIStatus(true)}
          onResumeAI={() => setAIStatus(false)}
        />
      </div>}
    </>
  );
}
