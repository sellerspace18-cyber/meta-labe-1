"use client";

import Image from "next/image";
import { useState, type FormEvent, type KeyboardEvent } from "react";

import { CopyButton, EmptyState, Icon, LoadingSkeleton, Modal, Panel } from "@/components/ui";
import styles from "../WhatsAppWebFeature.module.css";
import type { WhatsAppSession } from "../types";

interface SessionManagerBarProps {
  sessions: WhatsAppSession[];
  activeSessionId: string;
  qrImages: Record<string, string>;
  unreadSessionIds: Set<string>;
  loading: boolean;
  working: string;
  onSelectSession: (sessionId: string) => void;
  onAddSession: (sessionId: string, displayName: string) => void;
  onRenameSession: (sessionId: string, displayName: string | null) => Promise<boolean>;
  onStart: (sessionId: string) => void;
  onRefresh: (sessionId: string) => void;
  onRefreshAll: () => void;
  onLogout: (sessionId: string) => void;
  onDeleteSession: (sessionId: string, deleteMessages: boolean) => Promise<boolean>;
}

function statusClass(status: string) {
  return status === "CONNECTED" ? "status-tag status-live" : "status-tag";
}

export function SessionManagerBar({
  sessions,
  activeSessionId,
  qrImages,
  unreadSessionIds,
  loading,
  working,
  onSelectSession,
  onAddSession,
  onRenameSession,
  onStart,
  onRefresh,
  onRefreshAll,
  onLogout,
  onDeleteSession,
}: SessionManagerBarProps) {
  const [newSessionId, setNewSessionId] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [editingSessionId, setEditingSessionId] = useState("");
  const [displayNameDraft, setDisplayNameDraft] = useState("");
  const [logoutConfirmation, setLogoutConfirmation] = useState("");
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [deleteSessionId, setDeleteSessionId] = useState("");
  const [deleteMessages, setDeleteMessages] = useState(false);

  function submitNewSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const sessionId = newSessionId.trim();
    if (!sessionId) return;
    onAddSession(sessionId, newDisplayName.trim());
    setNewSessionId("");
    setNewDisplayName("");
    setAddModalOpen(false);
  }

  function activateCard(event: KeyboardEvent<HTMLElement>, sessionId: string) {
    if (event.target !== event.currentTarget || (event.key !== "Enter" && event.key !== " ")) return;
    event.preventDefault();
    onSelectSession(sessionId);
  }

  async function saveDisplayName(sessionId: string) {
    if (await onRenameSession(sessionId, displayNameDraft.trim() || null)) {
      setEditingSessionId("");
    }
  }

  async function confirmDeleteSession() {
    if (await onDeleteSession(deleteSessionId, deleteMessages)) {
      setDeleteSessionId("");
      setDeleteMessages(false);
    }
  }

  return (
    <Panel
      title="WhatsApp Sessions"
      action={
        <div className="action-row">
          <button className="button button-secondary" type="button" disabled={Boolean(working)} onClick={onRefreshAll}>
            <Icon name="rotate" /> Refresh
          </button>
          <button className="button button-primary" type="button" onClick={() => setAddModalOpen(true)}>
            <Icon name="plus" /> Add Session
          </button>
        </div>
      }
    >
      {addModalOpen && <Modal
        title="Add a WhatsApp session"
        description="Create an isolated session and scan its QR code to connect."
        onClose={() => setAddModalOpen(false)}
      >
        <form className={styles.addSession} onSubmit={submitNewSession}>
          <label className="field">
            <span>Session ID</span>
            <input
              value={newSessionId}
              onChange={(event) => setNewSessionId(event.target.value)}
              placeholder="WhatsApp workspace"
              maxLength={40}
              required
            />
          </label>
          <label className="field">
            <span>Display name</span>
            <input
              value={newDisplayName}
              onChange={(event) => setNewDisplayName(event.target.value)}
              placeholder="Backup phone"
              maxLength={100}
            />
          </label>
          <button className="button button-primary" type="submit" disabled={!newSessionId.trim() || Boolean(working)}>
            {working.startsWith("start-") ? <><Icon name="spinner" className="fa-spin" /> Processing…</> : <><Icon name="plus" /> Create Session</>}
          </button>
        </form>
      </Modal>}

      {deleteSessionId && <Modal
        title="Delete WhatsApp session?"
        description={`This removes ${deleteSessionId} from your sessions.`}
        onClose={() => {
          setDeleteSessionId("");
          setDeleteMessages(false);
        }}
      >
        <div className={styles.deleteSessionDialog}>
          <label>
            <input
              type="checkbox"
              checked={deleteMessages}
              onChange={(event) => setDeleteMessages(event.target.checked)}
            />
            Also delete message history for this number
          </label>
          {deleteMessages && (
            <p className={styles.deleteWarning} role="alert">
              This permanently deletes this session’s messages and reply drafts.
            </p>
          )}
          <div className={styles.sessionActions}>
            <button
              className="button button-danger"
              type="button"
              disabled={Boolean(working)}
              onClick={() => void confirmDeleteSession()}
            >
              {working === `delete-${deleteSessionId}`
                ? <><Icon name="spinner" className="fa-spin" /> Deleting…</>
                : <><Icon name="trash" /> Delete Session</>}
            </button>
            <button
              className="button button-secondary"
              type="button"
              disabled={Boolean(working)}
              onClick={() => {
                setDeleteSessionId("");
                setDeleteMessages(false);
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      </Modal>}

      {sessions.length === 0 ? (
        loading
          ? <LoadingSkeleton rows={3} />
          : <EmptyState>No sessions yet. Add a session to connect WhatsApp Web.</EmptyState>
      ) : (
        <div className={styles.sessionsGrid}>
          {sessions.map((session) => (
            <article
              className={`${styles.sessionCard} ${activeSessionId === session.session_id ? styles.activeSession : ""}`}
              key={session.session_id}
              role="button"
              tabIndex={0}
              aria-pressed={activeSessionId === session.session_id}
              onClick={() => onSelectSession(session.session_id)}
              onKeyDown={(event) => activateCard(event, session.session_id)}
            >
              <div className={styles.sessionCardHeader}>
                <div className={styles.sessionIdentity}>
                  {editingSessionId === session.session_id ? (
                    <form
                      className={styles.renameForm}
                      onSubmit={(event) => {
                        event.preventDefault();
                        void saveDisplayName(session.session_id);
                      }}
                      onClick={(event) => event.stopPropagation()}
                    >
                      <input
                        aria-label={`Display name for ${session.session_id}`}
                        value={displayNameDraft}
                        onChange={(event) => setDisplayNameDraft(event.target.value)}
                        maxLength={100}
                      />
                      <button className="button button-primary" type="submit">Save</button>
                      <button
                        className="button button-secondary"
                        type="button"
                        onClick={() => setEditingSessionId("")}
                      >
                        Cancel
                      </button>
                    </form>
                  ) : (
                    <>
                      <strong>{session.display_name || "WhatsApp session"}</strong>
                      <button
                        className={styles.sessionIconButton}
                        type="button"
                        aria-label={`Rename ${session.session_id}`}
                        title="Rename session"
                        onClick={(event) => {
                          event.stopPropagation();
                          setDisplayNameDraft(session.display_name || "");
                          setEditingSessionId(session.session_id);
                        }}
                      ><Icon name="pen-to-square" /></button>
                    </>
                  )}
                  <details className={styles.sessionId}><summary><Icon name="circle-info" /> Session details</summary><span>{session.session_id} <CopyButton value={session.session_id} stopPropagation /></span></details>
                  <span>Phone: {session.phone_number || "—"}{session.phone_number && <CopyButton value={session.phone_number} label="Copy phone" stopPropagation />}</span>
                </div>
                <span className={statusClass(session.status)}><Icon name={session.status === "CONNECTED" ? "circle-check" : session.status === "ERROR" || session.status === "BANNED" ? "circle-exclamation" : session.status === "QR_READY" ? "qrcode" : "circle-dot"} /> {session.status}</span>
                {unreadSessionIds.has(session.session_id) && session.session_id !== activeSessionId && (
                  <span className={styles.unreadDot} title="Unread inbound message" aria-label="Unread inbound message" />
                )}
              </div>
              {session.last_error && <p className={styles.lastError} role="alert">{session.last_error}</p>}
              {session.status === "QR_READY" && qrImages[session.session_id] && (
                <Image
                  className={styles.qrImage}
                  src={qrImages[session.session_id]}
                  alt={`Scan QR code for ${session.session_id}`}
                  width={184}
                  height={184}
                  unoptimized
                />
              )}
              <div className={styles.sessionActions} onClick={(event) => event.stopPropagation()}>
                <button
                  className="button button-primary"
                  type="button"
                  disabled={Boolean(working)}
                  onClick={() => onStart(session.session_id)}
                >
                  {working === `start-${session.session_id}`
                    ? <><Icon name="spinner" className="fa-spin" /> Processing…</>
                    : session.status === "CONNECTED"
                      ? "Reconnect"
                      : "Start"}
                </button>
                <button
                  className={styles.sessionIconButton}
                  type="button"
                  disabled={Boolean(working)}
                  aria-label={`Refresh ${session.session_id} status`}
                  title="Refresh status"
                  onClick={() => onRefresh(session.session_id)}
                >
                  {working === `status-${session.session_id}` ? <Icon name="spinner" className="fa-spin" /> : <Icon name="rotate" />}
                </button>
                {logoutConfirmation === session.session_id ? (
                  <>
                    <button
                      className="button button-danger"
                      type="button"
                      disabled={Boolean(working)}
                      onClick={() => {
                        onLogout(session.session_id);
                        setLogoutConfirmation("");
                      }}
                    >
                      {working === `logout-${session.session_id}` ? <><Icon name="spinner" className="fa-spin" /> Processing…</> : <><Icon name="check" /> Confirm Logout</>}
                    </button>
                    <button
                      className="button button-secondary"
                      type="button"
                      disabled={Boolean(working)}
                      onClick={() => setLogoutConfirmation("")}
                    >
                      Cancel
                    </button>
                  </>
                ) : (
                  <button
                    className={styles.sessionIconButton}
                    type="button"
                    disabled={Boolean(working)}
                    aria-label={`Logout ${session.session_id}`}
                    title="Disconnect / logout"
                    onClick={() => setLogoutConfirmation(session.session_id)}
                  >
                    <Icon name="right-from-bracket" />
                  </button>
                )}
                <button
                  className={`${styles.sessionIconButton} ${styles.deleteIconButton}`}
                  type="button"
                  disabled={Boolean(working)}
                  aria-label={`Delete ${session.session_id}`}
                  title="Delete session"
                  onClick={() => {
                    setDeleteMessages(false);
                    setDeleteSessionId(session.session_id);
                  }}
                >
                  <Icon name="trash" />
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </Panel>
  );
}
