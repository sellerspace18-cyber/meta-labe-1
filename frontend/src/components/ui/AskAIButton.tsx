"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { baseRequest, ApiError } from "@/services/api";
import { CopyButton } from "./CopyButton";
import { DetailDrawer } from "./DetailDrawer";
import { EmptyState } from "./EmptyState";
import { Icon } from "./Icon";
import styles from "./AskAIButton.module.css";

interface AIProviderOption {
  provider_id: number;
  name: string;
  ready: boolean;
  legacy?: boolean;
}

interface AIAnalysisResult {
  summary: string;
  whats_good: string[];
  whats_bad: string[];
  suggestions: string[];
}

interface AIAnalysisResponse {
  scope: string;
  provider_name: string;
  result: AIAnalysisResult;
  raw_text: string;
}

interface AskAIButtonProps {
  scope: string;
  title: string;
  data: unknown;
  buttonLabel?: string;
  questionPlaceholder?: string;
}

const PROVIDER_STORAGE_KEY = "ask-ai-provider-id";

function isProviderUnavailable(error: unknown): boolean {
  return error instanceof ApiError
    && ["capability_unavailable", "missing_secret", "provider_disabled"].includes(error.error_code);
}

export function AskAIButton({
  scope,
  title,
  data,
  buttonLabel = "Ask AI",
  questionPlaceholder = "Ask a follow-up question (optional)",
}: AskAIButtonProps) {
  const [open, setOpen] = useState(false);
  const [providers, setProviders] = useState<AIProviderOption[]>([]);
  const [providerId, setProviderId] = useState("");
  const [providerLoading, setProviderLoading] = useState(false);
  const [providerError, setProviderError] = useState("");
  const [question, setQuestion] = useState("");
  const [analysis, setAnalysis] = useState<AIAnalysisResponse | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState("");
  const copyValue = useMemo(
    () => analysis ? JSON.stringify(analysis.result, null, 2) : "",
    [analysis],
  );

  function openDrawer() {
    setOpen(true);
    setProviderLoading(true);
    setProviderError("");
    baseRequest<{ providers: AIProviderOption[] }>("/api/ai-connections/available")
      .then(({ providers: available }) => {
        const ready = available.filter((provider) => provider.ready && !provider.legacy);
        setProviders(ready);
        let remembered = "";
        try {
          remembered = window.localStorage.getItem(PROVIDER_STORAGE_KEY) ?? "";
        } catch {
          remembered = "";
        }
        setProviderId(
          ready.some((provider) => String(provider.provider_id) === remembered)
            ? remembered
            : String(ready[0]?.provider_id ?? ""),
        );
        if (ready.length === 0) setProviderError("No active Noyau AI chat provider is available.");
      })
      .catch(() => {
        setProviderError("AI providers could not be loaded right now.");
      })
      .finally(() => {
        setProviderLoading(false);
      });
  }

  function selectProvider(value: string) {
    setProviderId(value);
    try {
      window.localStorage.setItem(PROVIDER_STORAGE_KEY, value);
    } catch {
      // Provider selection still works for the current drawer session.
    }
  }

  async function runAnalysis() {
    setAnalysisLoading(true);
    setAnalysisError("");
    setAnalysis(null);
    try {
      const result = await baseRequest<AIAnalysisResponse>("/api/ai-agent/analyze", {
        method: "POST",
        body: JSON.stringify({
          scope,
          title,
          data,
          question: question.trim() || undefined,
          provider_id: providerId ? Number(providerId) : null,
        }),
      });
      setAnalysis(result);
    } catch (requestError) {
      if (isProviderUnavailable(requestError)) {
        setAnalysisError(
          requestError instanceof ApiError
            ? requestError.message
            : "No active AI chat provider is available for this workspace.",
        );
      } else if (requestError instanceof ApiError) {
        setAnalysisError(requestError.message);
      } else {
        setAnalysisError(
          requestError instanceof Error
            ? requestError.message
            : "AI analysis is temporarily unavailable.",
        );
      }
    } finally {
      setAnalysisLoading(false);
    }
  }

  const unavailable = Boolean(providerError || analysisError);

  return (
    <>
      <button className={styles.askButton} type="button" onClick={openDrawer}>
        <Icon name="sparkles" />
        {buttonLabel}
      </button>
      <DetailDrawer title={title} open={open} onOpenChange={setOpen}>
        <div className={styles.drawer}>
          <div className={styles.controls}>
            <label className={styles.providerPill}>
              <Icon name="robot" />
              <span>Provider</span>
              <select
                aria-label="AI provider"
                value={providerId}
                onChange={(event) => selectProvider(event.target.value)}
                disabled={providerLoading || providers.length === 0 || analysisLoading}
              >
                {providers.length === 0 && <option value="">Unavailable</option>}
                {providers.map((provider) => (
                  <option key={provider.provider_id} value={provider.provider_id}>{provider.name}</option>
                ))}
              </select>
            </label>
            {analysis && (
              <span className={styles.providerName}>
                <Icon name="circle-check" /> {analysis.provider_name}
              </span>
            )}
          </div>
          <label className={styles.question}>
            <span>Follow-up question</span>
            <textarea
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder={questionPlaceholder}
              rows={3}
              maxLength={1200}
            />
          </label>
          <button
            className={styles.analyzeButton}
            type="button"
            onClick={() => void runAnalysis()}
            disabled={providerLoading || providers.length === 0 || analysisLoading || !providerId}
          >
            <Icon name={analysisLoading ? "spinner" : "sparkles"} className={analysisLoading ? "fa-spin" : ""} />
            {analysisLoading ? "Analyzing…" : analysis ? "Re-analyze" : "Analyze"}
          </button>

          {providerLoading && <EmptyState>Checking Noyau AI providers…</EmptyState>}
          {unavailable && (
            <div className={styles.unavailable}>
              <EmptyState>
                <p>{providerError || analysisError}</p>
                <Link href="/ads-configuration"><Icon name="plug" /> Open Noyau Connections</Link>
              </EmptyState>
            </div>
          )}
          {analysisLoading && <EmptyState>Preparing a read-only analysis…</EmptyState>}
          {analysis && !analysisLoading && (
            <div className={styles.results}>
              <section className={styles.summary}>
                <div className={styles.sectionHeading}>
                  <h3>Summary</h3>
                  <CopyButton value={copyValue} className={styles.copyButton} />
                </div>
                <p>{analysis.result.summary || analysis.raw_text}</p>
              </section>
              <section className={`${styles.resultSection} ${styles.working}`}>
                <h3>What’s Working</h3>
                {analysis.result.whats_good.length
                  ? <ul>{analysis.result.whats_good.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>
                  : <p>No strengths were identified in the supplied snapshot.</p>}
              </section>
              <section className={`${styles.resultSection} ${styles.attention}`}>
                <h3>Needs Attention</h3>
                {analysis.result.whats_bad.length
                  ? <ul>{analysis.result.whats_bad.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul>
                  : <p>No immediate risks were identified in the supplied snapshot.</p>}
              </section>
              <section className={styles.resultSection}>
                <h3>Suggestions</h3>
                {analysis.result.suggestions.length
                  ? <ol>{analysis.result.suggestions.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ol>
                  : <p>No next steps were returned.</p>}
              </section>
            </div>
          )}
        </div>
      </DetailDrawer>
    </>
  );
}
