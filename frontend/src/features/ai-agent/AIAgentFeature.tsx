"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";

import { CopyButton, ErrorMessage, Icon } from "@/components/ui";
import {
  deleteAiMessage,
  fetchAiAccounts,
  fetchAiMessages,
  fetchAiProviders,
  sendAiChat,
  updateAiMessage,
} from "./api";
import styles from "./AIAgentFeature.module.css";
import type { AccountOption, AiChatMessage, AiProviderOption, ChatResponse } from "./types";

const starterPrompts = [
  "Analyze my ad performance this week",
  "Explain what changed in ad spend",
  "Draft a WhatsApp reply for a customer",
  "Summarize my active campaigns",
];

function messageFor(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function renderInline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    return part;
  });
}

function MarkdownContent({ content }: { content: string }) {
  const lines = content.split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }

    if (line.trimStart().startsWith("```")) {
      const language = line.trim().slice(3).trim();
      const codeLines: string[] = [];
      index += 1;
      while (index < lines.length && !lines[index].trimStart().startsWith("```")) {
        codeLines.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) index += 1;
      const code = codeLines.join("\n");
      blocks.push(
        <div className={styles.codeBlock} key={`code-${blocks.length}`}>
          <div className={styles.codeHeader}>
            <span>{language || "Code"}</span>
            <CopyButton value={code} className={styles.copyButton} />
          </div>
          <pre><code>{code}</code></pre>
        </div>,
      );
      continue;
    }

    const heading = /^(#{1,6})\s+(.+)$/.exec(line);
    if (heading) {
      const level = Math.min(heading[1].length, 4);
      const HeadingTag = `h${level}` as "h1" | "h2" | "h3" | "h4";
      blocks.push(<HeadingTag key={`heading-${blocks.length}`}>{renderInline(heading[2])}</HeadingTag>);
      index += 1;
      continue;
    }

    const listItem = /^(?:[-*+]|\d+\.)\s+(.+)$/.exec(line);
    if (listItem) {
      const ordered = /^\d+\./.test(line);
      const items: string[] = [];
      while (index < lines.length) {
        const nextItem = /^(?:[-*+]|\d+\.)\s+(.+)$/.exec(lines[index]);
        if (!nextItem || /^\d+\./.test(lines[index]) !== ordered) break;
        items.push(nextItem[1]);
        index += 1;
      }
      const ListTag = ordered ? "ol" : "ul";
      blocks.push(
        <ListTag key={`list-${blocks.length}`}>
          {items.map((item, itemIndex) => <li key={itemIndex}>{renderInline(item)}</li>)}
        </ListTag>,
      );
      continue;
    }

    const paragraph: string[] = [];
    while (
      index < lines.length
      && lines[index].trim()
      && !lines[index].trimStart().startsWith("```")
      && !/^(#{1,6})\s+/.test(lines[index])
      && !/^(?:[-*+]|\d+\.)\s+/.test(lines[index])
    ) {
      paragraph.push(lines[index]);
      index += 1;
    }
    blocks.push(
      <p key={`paragraph-${blocks.length}`}>
        {paragraph.map((paragraphLine, lineIndex) => (
          <span key={lineIndex}>{lineIndex > 0 && <br />}{renderInline(paragraphLine)}</span>
        ))}
      </p>,
    );
  }

  return <div className={styles.markdown}>{blocks}</div>;
}

export function AIAgentFeature() {
  const [accounts, setAccounts] = useState<AccountOption[]>([]);
  const [providers, setProviders] = useState<AiProviderOption[]>([]);
  const [providerId, setProviderId] = useState("");
  const [accountId, setAccountId] = useState("ALL");
  const [message, setMessage] = useState("");
  const [response, setResponse] = useState<ChatResponse | null>(null);
  const [messages, setMessages] = useState<AiChatMessage[]>([]);
  const [messageFloorId, setMessageFloorId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [messagesError, setMessagesError] = useState("");
  const [providerIssue, setProviderIssue] = useState("");
  const [notice, setNotice] = useState("");
  const [loadingMessages, setLoadingMessages] = useState(true);
  const [providersLoaded, setProvidersLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draftContent, setDraftContent] = useState("");
  const [savingId, setSavingId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const endOfThreadRef = useRef<HTMLDivElement>(null);

  const activeProviders = providers.filter((provider) => provider.ready && !provider.legacy);
  const activeProvider = activeProviders.find((provider) => String(provider.provider_id) === providerId);
  const visibleMessages = messages.filter((storedMessage) => (
    messageFloorId === null || storedMessage.id > messageFloorId
  ));
  const canSend = Boolean(activeProvider && message.trim() && !loading);

  useEffect(() => {
    void fetchAiProviders()
      .then((result) => {
        setProviders(result.providers);
        const firstReady = result.providers.find((provider) => provider.ready && !provider.legacy);
        if (firstReady) setProviderId(String(firstReady.provider_id));
      })
      .catch((requestError: unknown) => {
        setError(messageFor(requestError, "AI providers could not be loaded."));
      })
      .finally(() => setProvidersLoaded(true));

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

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 180)}px`;
    }
  }, [message]);

  useEffect(() => {
    endOfThreadRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [visibleMessages.length, loading, response]);

  async function sendMessage(content: string) {
    if (!content.trim() || !activeProvider || loading) return;

    setLoading(true);
    setError("");
    setProviderIssue("");
    setNotice("");
    setResponse(null);
    try {
      const result = await sendAiChat({
        message: content.trim(),
        account_id: accountId === "ALL" ? null : accountId,
        provider_id: providerId ? Number(providerId) : null,
      });
      setResponse(result);
      setMessage("");
      try {
        const stored = await fetchAiMessages();
        setMessages(stored.messages);
        setMessagesError("");
      } catch (requestError) {
        setMessagesError(messageFor(requestError, "The reply was sent, but stored messages could not be refreshed."));
      }
    } catch (requestError) {
      const detail = messageFor(requestError, "The AI Agent could not respond.");
      setProviderIssue(detail);
      try {
        const latest = await fetchAiProviders();
        setProviders(latest.providers);
        const stillAvailable = latest.providers.some(
          (provider) => provider.ready && !provider.legacy && String(provider.provider_id) === providerId,
        );
        if (!stillAvailable) {
          const nextProvider = latest.providers.find((provider) => provider.ready && !provider.legacy);
          setProviderId(nextProvider ? String(nextProvider.provider_id) : "");
        }
      } catch (refreshError) {
        setError(messageFor(refreshError, "AI provider status could not be refreshed."));
      }
    } finally {
      setLoading(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sendMessage(message);
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (canSend) void sendMessage(message);
    }
  }

  function startNewChat() {
    const latestMessageId = messages.reduce((latest, item) => Math.max(latest, item.id), 0);
    setMessageFloorId(latestMessageId);
    setMessage("");
    setResponse(null);
    setProviderIssue("");
    setError("");
    setMessagesError("");
    setNotice("");
    setEditingId(null);
    setConfirmDeleteId(null);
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

  const showWelcome = providersLoaded && activeProviders.length > 0 && !visibleMessages.length && !response;
  const noActiveProvider = providersLoaded && activeProviders.length === 0;

  return (
    <section className={styles.app}>
      {activeProvider && (
        <header className={styles.topbar}>
          <label className={styles.providerPill}>
            <Icon name="sparkles" />
            <span className={styles.visuallyHidden}>AI provider</span>
            <select value={providerId} onChange={(event) => setProviderId(event.target.value)} aria-label="Select AI provider">
              {providers.map((provider) => (
                <option
                  key={`${provider.legacy ? "legacy" : "noyau"}-${provider.provider_id}`}
                  value={provider.provider_id}
                  disabled={!provider.ready || provider.legacy}
                >
                  {provider.name}{provider.model ? ` · ${provider.model}` : ""}
                  {!provider.ready ? " (credential needed)" : provider.legacy ? " (move to Noyau Connections)" : ""}
                </option>
              ))}
            </select>
            <Icon name="chevron-down" />
          </label>

          {accounts.length > 0 && (
            <details className={styles.accountDetails}>
              <summary className={styles.accountChip}>
                <Icon name="chart-simple" />
                <span>{accountId === "ALL" ? "All ad accounts" : accounts.find((account) => account.account_id === accountId)?.name || accountId}</span>
                <Icon name="chevron-down" />
              </summary>
              <div className={styles.accountPopover}>
                <label htmlFor="ai-chat-account">Ad account context</label>
                <select id="ai-chat-account" value={accountId} onChange={(event) => setAccountId(event.target.value)}>
                  <option value="ALL">All accounts</option>
                  {accounts.map((account) => (
                    <option key={account.account_id} value={account.account_id}>
                      {account.name || account.account_id}
                    </option>
                  ))}
                </select>
              </div>
            </details>
          )}

          <button className={styles.newChatButton} type="button" onClick={startNewChat} disabled={loadingMessages}>
            <Icon name="plus" />
            New Chat
          </button>
        </header>
      )}

      <div className={styles.thread} aria-live="polite">
        {!providersLoaded && (
          <div className={styles.loadingState}>Loading your AI assistant…</div>
        )}

        {noActiveProvider && (
          <div className={styles.noProviderState}>
            <div className={styles.welcomeMark}><Icon name="sparkles" /></div>
            <h1>Your AI assistant is almost ready</h1>
            <p>Connect an AI Chat provider in Noyau to start a conversation.</p>
            <Link className={styles.connectButton} href="/ads-configuration">Open Noyau Connections</Link>
          </div>
        )}

        {showWelcome && (
          <div className={styles.welcomeState}>
            <div className={styles.welcomeMark}><Icon name="sparkles" /></div>
            <p className={styles.welcomeEyebrow}>Your AI workspace</p>
            <h1>What can I help you with?</h1>
            <p className={styles.welcomeDescription}>Ask about your campaigns, performance, or customer conversations.</p>
            <div className={styles.starterPrompts}>
              {starterPrompts.map((prompt) => (
                <button key={prompt} type="button" onClick={() => void sendMessage(prompt)} disabled={loading}>
                  <span>{prompt}</span>
                  <Icon name="arrow-up-right-from-square" />
                </button>
              ))}
            </div>
          </div>
        )}

        {visibleMessages.length > 0 && (
          <div className={styles.messageColumn}>
            {visibleMessages.map((storedMessage) => {
              const isUser = storedMessage.role === "user";
              const isEditing = editingId === storedMessage.id;
              const isConfirmingDelete = confirmDeleteId === storedMessage.id;
              const hasActions = !isEditing && !isConfirmingDelete;
              return (
                <article className={`${styles.messageRow} ${isUser ? styles.userRow : ""}`} key={storedMessage.id}>
                  <div className={`${styles.messageContent} ${isUser ? styles.userMessage : styles.assistantMessage}`}>
                    {!isUser && (
                      <div className={styles.assistantHeading}>
                        <span className={styles.assistantAvatar}><Icon name="sparkles" /></span>
                        <span>{storedMessage.model || activeProvider?.name || "Assistant"}</span>
                        {storedMessage.is_edited && <span className={styles.editedBadge}>Edited</span>}
                      </div>
                    )}
                    {isEditing ? (
                      <div className={styles.messageEditor}>
                        <label htmlFor={`edit-message-${storedMessage.id}`}>Edit message</label>
                        <textarea
                          id={`edit-message-${storedMessage.id}`}
                          value={draftContent}
                          onChange={(event) => setDraftContent(event.target.value)}
                          maxLength={2000}
                        />
                        <div className={styles.messageActions}>
                          <button type="button" onClick={() => void saveEdit(storedMessage.id)} disabled={savingId === storedMessage.id || !draftContent.trim()}>
                            {savingId === storedMessage.id ? "Saving…" : "Save"}
                          </button>
                          <button type="button" onClick={cancelEdit} disabled={savingId === storedMessage.id}>Cancel</button>
                        </div>
                      </div>
                    ) : isConfirmingDelete ? (
                      <div className={styles.deleteConfirmation} role="group" aria-label="Confirm message deletion">
                        <span>Delete this message permanently?</span>
                        <div className={styles.messageActions}>
                          <button type="button" onClick={() => void confirmDelete(storedMessage.id)} disabled={deletingId === storedMessage.id}>
                            {deletingId === storedMessage.id ? "Deleting…" : "Confirm delete"}
                          </button>
                          <button type="button" onClick={() => setConfirmDeleteId(null)} disabled={deletingId === storedMessage.id}>Cancel</button>
                        </div>
                      </div>
                    ) : (
                      <MarkdownContent content={storedMessage.content || "No response content was stored."} />
                    )}
                    {hasActions && (
                      <div className={styles.messageToolbar}>
                        {storedMessage.content && <CopyButton value={storedMessage.content} className={styles.copyButton} />}
                        <time dateTime={storedMessage.created_at}>{new Date(storedMessage.created_at).toLocaleString()}</time>
                        <button type="button" onClick={() => beginEdit(storedMessage)} disabled={savingId !== null || deletingId !== null} aria-label="Edit message" title="Edit message">
                          <Icon name="pen" />
                        </button>
                        <button type="button" onClick={() => {
                          setConfirmDeleteId(storedMessage.id);
                          setEditingId(null);
                          setMessagesError("");
                          setNotice("");
                        }} disabled={savingId !== null || deletingId !== null} aria-label="Delete message" title="Delete message">
                          <Icon name="trash" />
                        </button>
                      </div>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}

        {response && !visibleMessages.some((storedMessage) => storedMessage.id === response.assistant_message_id) && (
          <article className={styles.messageRow}>
            <div className={`${styles.messageContent} ${styles.assistantMessage}`}>
              <div className={styles.assistantHeading}>
                <span className={styles.assistantAvatar}><Icon name="sparkles" /></span>
                <span>{response.model || activeProvider?.name || "Assistant"}</span>
              </div>
              <MarkdownContent content={response.reply} />
              <div className={styles.messageToolbar}><CopyButton value={response.reply} className={styles.copyButton} /></div>
            </div>
          </article>
        )}

        {messagesError && <div className={styles.inlineNotice}><ErrorMessage>{messagesError}</ErrorMessage></div>}
        {error && <div className={styles.inlineNotice}><ErrorMessage>{error}</ErrorMessage></div>}
        {providerIssue && <div className={styles.inlineNotice}><ErrorMessage>{providerIssue}</ErrorMessage></div>}
        {notice && <p className={styles.successNotice} role="status">{notice}</p>}

        {loading && (
          <div className={styles.thinking} role="status">
            <span className={styles.assistantAvatar}><Icon name="sparkles" /></span>
            <span className={styles.thinkingDots}><i /><i /><i /></span>
            <span>Thinking</span>
          </div>
        )}
        <div ref={endOfThreadRef} />
      </div>

      {activeProvider && (
        <footer className={styles.composerArea}>
          <form className={styles.composer} onSubmit={submit}>
            <textarea
              ref={textareaRef}
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              onKeyDown={handleComposerKeyDown}
              maxLength={2000}
              placeholder="Message your AI assistant…"
              rows={1}
              aria-label="Message your AI assistant"
            />
            <button type="submit" className={styles.sendButton} disabled={!canSend} aria-label="Send message" title="Send message">
              <Icon name={loading ? "spinner" : "arrow-up"} className={loading ? styles.spinning : ""} />
            </button>
          </form>
          <p className={styles.composerFootnote}>
            <span className={styles.activeDot} />
            {activeProvider.name} · Active
          </p>
        </footer>
      )}
    </section>
  );
}
