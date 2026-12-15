"use client";

import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { aiAgentApi } from "./api";
import type { AccountOption, ChatResponse } from "./types";

export function AIAgentFeature() {
  const [accounts, setAccounts] = useState<AccountOption[]>([]);
  const [accountId, setAccountId] = useState("ALL");
  const [message, setMessage] = useState("");
  const [response, setResponse] = useState<ChatResponse | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    void aiAgentApi.accounts()
      .then((result) => setAccounts(result.accounts))
      .catch((requestError: unknown) => setError(requestError instanceof Error ? requestError.message : "Accounts could not be loaded."));
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!message.trim()) return;
    setLoading(true);
    setError("");
    try {
      setResponse(await aiAgentApi.chat(message, accountId));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The AI Agent could not respond.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <PageHeading eyebrow="AI AGENT" title="MySQL analytics chat" description="Ask about campaign data and account status using MySQL-backed summaries." />
      <Panel title="Conversation">
        <form className="chat-form" onSubmit={submit}>
          <label className="field"><span>Account filter</span><select value={accountId} onChange={(event) => setAccountId(event.target.value)}>
            <option value="ALL">All accounts</option>
            {accounts.map((account) => <option key={account.account_id} value={account.account_id}>{account.name || account.account_id}</option>)}
          </select></label>
          <label className="chat-input"><span>Message</span><textarea value={message} onChange={(event) => setMessage(event.target.value)} maxLength={2000} placeholder="Which campaign has the highest spend?" /></label>
          <button className="button button-primary" type="submit" disabled={loading || !message.trim()}>{loading ? "Thinking…" : "Send message"}</button>
        </form>
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </Panel>
      <Panel title="Reply">
        {response ? (
          <div className="chat-response">
            <div className="chat-meta">
              <span className="mode-badge">{response.mode === "mysql_summary" ? "MySQL Summary" : "External LLM"}</span>
              {response.account_id && <span className="muted">Account: {response.account_id}</span>}
              <time className="muted">{new Date(response.timestamp).toLocaleString()}</time>
            </div>
            <div className="chat-reply">{response.reply.split("\n").map((line, index) => <p key={index}>{line}</p>)}</div>
            <details className="metrics-details">
              <summary>metrics_used</summary>
              <pre>{JSON.stringify(response.metrics_used, null, 2)}</pre>
            </details>
          </div>
        ) : <EmptyState>Submit a message to view the response.</EmptyState>}
      </Panel>
    </>
  );
}
