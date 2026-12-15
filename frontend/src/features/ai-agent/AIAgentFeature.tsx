"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { ApiError } from "@/services/api";
import {
  deleteAiMessage,
  fetchAiAccounts,
  fetchAiMessages,
  sendAiChat,
  updateAiMessage,
} from "./api";
import type { AccountOption, AiChatMessage, ChatResponse } from "./types";

function messageFor(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function isDeepSeekConfigurationError(error: unknown): boolean {
  return error instanceof ApiError
    && (error.error_code === "CONFIG_ERR" || error.error_code === "META_AUTH_200");
}

export function AIAgentFeature() {
  const [accounts, setAccounts] = useState<AccountOption[]>([]);
  const [accountId, setAccountId] = useState("ALL");
  const [message, setMessage] = useState("");
  const [response, setResponse] = useState<ChatResponse | null>(null);
  const [messages, setMessages] = useState<AiChatMessage[]>([]);
  const [error, setError] = useState("");
  const [messagesError, setMessagesError] = useState("");
  const [deepSeekIssue, setDeepSeekIssue] = useState("");
  const [notice, setNotice] = useState("");
  const [loadingMessages, setLoadingMessages] = useState(true);
  const [loading, setLoading] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draftContent, setDraftContent] = useState("");
  const [savingId, setSavingId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  useEffect(() => {
    void fetchAiAccounts()
      .then((result) => setAccounts(result.accounts))
      .catch((requestError: unknown) => {
        setError(messageFor(requestError, "Accounts could not be loaded."));
      });

    void fetchAiMessages()
      .then((result) => setMessages(result.messages))
      .catch((requestError: unknown) => {
        setMessagesError(messageFor(requestError, "Stored messages could not be loaded."));
      })
      .finally(() => setLoadingMessages(false));
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = message.trim();
    if (!content) return;

    setLoading(true);
    setError("");
    setDeepSeekIssue("");
    setNotice("");
    setResponse(null);
    try {
      const result = await sendAiChat({
        message: content,
        account_id: accountId === "ALL" ? null : accountId,
      });
      setResponse(result);
      setMessage("");
      if (result.mode === "deepseek") {
        try {
          const stored = await fetchAiMessages();
          setMessages(stored.messages);
          setMessagesError("");
        } catch (requestError) {
          setMessagesError(messageFor(requestError, "The reply was sent, but stored messages could not be refreshed."));
        }
      } else {
        setDeepSeekIssue("DeepSeek AI is not active or configured. Showing the MySQL analytics summary instead.");
      }
    } catch (requestError) {
      const detail = messageFor(requestError, "The AI Agent could not respond.");
      if (isDeepSeekConfigurationError(requestError)) {
        setDeepSeekIssue(detail);
      } else {
        setError(detail);
      }
    } finally {
      setLoading(false);
    }
  }

  function beginEdit(storedMessage: AiChatMessage) {
    setEditingId(storedMessage.id);
    setDraftContent(storedMessage.content);
    setConfirmDeleteId(null);
    setMessagesError("");
    setNotice("");
  }

  function cancelEdit() {
    setEditingId(null);
    setDraftContent("");
  }

  async function saveEdit(messageId: number) {
    const content = draftContent.trim();
    if (!content) return;

    setSavingId(messageId);
    setMessagesError("");
    setNotice("");
    try {
      const updatedMessage = await updateAiMessage(messageId, content);
      setMessages((current) => current.map((item) => item.id === messageId ? updatedMessage : item));
      cancelEdit();
      setNotice("Message updated.");
    } catch (requestError) {
      setMessagesError(messageFor(requestError, "The message could not be updated."));
    } finally {
      setSavingId(null);
    }
  }

  async function confirmDelete(messageId: number) {
    setDeletingId(messageId);
    setMessagesError("");
    setNotice("");
    try {
      await deleteAiMessage(messageId);
      setMessages((current) => current.filter((item) => item.id !== messageId));
      setConfirmDeleteId(null);
      if (editingId === messageId) cancelEdit();
      setNotice("Message deleted.");
    } catch (requestError) {
      setMessagesError(messageFor(requestError, "The message could not be deleted."));
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <>
      <PageHeading
        eyebrow="AI AGENT"
        title="DeepSeek AI chat"
        description="Send a message when you're ready, then review and manage the MySQL-stored conversation."
      />
      {deepSeekIssue && (
        <div className="notice-banner ai-agent-config-banner" role="alert">
          {deepSeekIssue} Configure the <code>deepseek-ai</code> provider in{" "}
          <Link href="/ads-configuration">Noyau / Connections</Link>.
        </div>
      )}
      <Panel title="Send a message">
        <form className="chat-form" onSubmit={submit}>
          <label className="field">
            <span>Account filter</span>
            <select value={accountId} onChange={(event) => setAccountId(event.target.value)}>
              <option value="ALL">All accounts</option>
              {accounts.map((account) => (
                <option key={account.account_id} value={account.account_id}>
                  {account.name || account.account_id}
                </option>
              ))}
            </select>
          </label>
          <label className="chat-input">
            <span>Message</span>
            <textarea
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              maxLength={2000}
              placeholder="Ask DeepSeek a question…"
            />
          </label>
          <button className="button button-primary" type="submit" disabled={loading || !message.trim()}>
            {loading ? "Thinking…" : "Send message"}
          </button>
        </form>
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </Panel>
      <Panel title="Stored conversation">
        {messagesError && <ErrorMessage>{messagesError}</ErrorMessage>}
        {notice && <p className="success-message" role="status">{notice}</p>}
        {loadingMessages ? (
          <EmptyState>Loading stored conversation…</EmptyState>
        ) : messages.length ? (
          <div className="ai-message-list">
            {messages.map((storedMessage) => (
              <article className="ai-message" key={storedMessage.id}>
                <div className="ai-message-header">
                  <div className="chat-meta">
                    <span className="mode-badge">{storedMessage.role}</span>
                    <span className="muted">{storedMessage.model}</span>
                    {storedMessage.is_edited && <span className="ai-edited-badge">Edited</span>}
                    <time className="muted" dateTime={storedMessage.created_at}>
                      {new Date(storedMessage.created_at).toLocaleString()}
                    </time>
                    {storedMessage.updated_at !== storedMessage.created_at && (
                      <time className="muted" dateTime={storedMessage.updated_at}>
                        Updated {new Date(storedMessage.updated_at).toLocaleString()}
                      </time>
                    )}
                  </div>
                  {editingId !== storedMessage.id && confirmDeleteId !== storedMessage.id && (
                    <div className="ai-message-actions">
                      <button
                        className="button button-secondary"
                        type="button"
                        onClick={() => beginEdit(storedMessage)}
                        disabled={savingId !== null || deletingId !== null}
                      >
                        Edit
                      </button>
                      <button
                        className="button button-danger"
                        type="button"
                        onClick={() => {
                          setConfirmDeleteId(storedMessage.id);
                          setEditingId(null);
                          setMessagesError("");
                          setNotice("");
                        }}
                        disabled={savingId !== null || deletingId !== null}
                      >
                        Delete
                      </button>
                    </div>
                  )}
                </div>
                {editingId === storedMessage.id ? (
                  <div className="ai-message-editor">
                    <label className="chat-input">
                      <span>Edit message</span>
                      <textarea
                        value={draftContent}
                        onChange={(event) => setDraftContent(event.target.value)}
                        maxLength={2000}
                      />
                    </label>
                    <div className="ai-message-actions">
                      <button
                        className="button button-primary"
                        type="button"
                        onClick={() => void saveEdit(storedMessage.id)}
                        disabled={savingId === storedMessage.id || !draftContent.trim()}
                      >
                        {savingId === storedMessage.id ? "Saving…" : "Save"}
                      </button>
                      <button
                        className="button button-secondary"
                        type="button"
                        onClick={cancelEdit}
                        disabled={savingId === storedMessage.id}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : confirmDeleteId === storedMessage.id ? (
                  <div className="ai-delete-confirmation" role="group" aria-label="Confirm message deletion">
                    <span>Delete this message permanently?</span>
                    <div className="ai-message-actions">
                      <button
                        className="button button-danger"
                        type="button"
                        onClick={() => void confirmDelete(storedMessage.id)}
                        disabled={deletingId === storedMessage.id}
                      >
                        {deletingId === storedMessage.id ? "Deleting…" : "Confirm Delete"}
                      </button>
                      <button
                        className="button button-secondary"
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        disabled={deletingId === storedMessage.id}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="ai-message-content">
                    {storedMessage.content || "No response content was stored."}
                  </div>
                )}
              </article>
            ))}
          </div>
        ) : (
          <EmptyState>No stored chat messages yet. Send a message to start a conversation.</EmptyState>
        )}
      </Panel>
      {response && response.mode !== "deepseek" && (
        <Panel title="MySQL analytics reply">
          <div className="chat-response">
            <div className="chat-meta">
              <span className="mode-badge">
                {response.mode === "mysql_summary" ? "MySQL Summary" : "External LLM"}
              </span>
              {response.account_id && <span className="muted">Account: {response.account_id}</span>}
              <time className="muted">{new Date(response.timestamp).toLocaleString()}</time>
            </div>
            <div className="chat-reply">
              {response.reply.split("\n").map((line, index) => <p key={index}>{line}</p>)}
            </div>
            <details className="metrics-details">
              <summary>metrics_used</summary>
              <pre>{JSON.stringify(response.metrics_used, null, 2)}</pre>
            </details>
          </div>
        </Panel>
      )}
    </>
  );
}
