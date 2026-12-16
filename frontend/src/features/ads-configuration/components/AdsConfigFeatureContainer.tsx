"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { gatewayApi, providersApi } from "../api";
import type {
  NoyauEvent,
  NoyauSeverity,
  NoyauSummary,
  Provider,
  ProviderAuthMethod,
  ProviderCategory,
  ProviderDraft,
  ProviderHistoryEntry,
  ProviderPreset,
  ProviderPresetVariable,
  ProviderStatus,
  ProviderVariable,
  ProviderVariableDraft,
  ProviderVariableStatus,
  ProviderVariableType,
  RotationStatus,
  TrafficLogEntry,
  TrafficProviderSummary,
} from "../types";

type Tab = "providers" | "events" | "history" | "traffic";

const EMPTY_PROVIDER_DRAFT: ProviderDraft = {
  slug: "",
  name: "",
  category: "CUSTOM",
  description: "",
  job: "",
  base_url: "",
  test_endpoint: "",
  auth_method: "NONE",
  auth_param_name: "",
  auth_var_key: "",
  enabled: true,
};

const EMPTY_VARIABLE_DRAFT: ProviderVariableDraft = {
  var_key: "",
  var_type: "CONFIG",
  value: "",
  is_secret: true,
  description: "",
  var_name: "",
  placeholder: "",
};

const EMPTY_ROTATION_DRAFT = {
  new_value: "",
  reason: "",
  mark_old_status: "ROTATED" as RotationStatus,
  error_detail: "",
};

const CATEGORIES: ProviderCategory[] = ["META", "AI", "MESSAGING", "ANALYTICS", "CUSTOM"];
const AUTH_METHODS: ProviderAuthMethod[] = [
  "BEARER_HEADER",
  "QUERY_PARAM",
  "CUSTOM_HEADER",
  "NONE",
];
const VARIABLE_TYPES: ProviderVariableType[] = ["TOKEN", "API_KEY", "PASSWORD", "ID", "CONFIG"];
const VARIABLE_STATUSES: ProviderVariableStatus[] = ["ACTIVE", "FAILED", "ROTATED"];
const SEVERITIES: Array<NoyauSeverity | "ALL"> = ["ALL", "CRITICAL", "WARNING", "INFO"];

export function AdsConfigFeature() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [presets, setPresets] = useState<ProviderPreset[]>([]);
  const [summary, setSummary] = useState<NoyauSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [activeTab, setActiveTab] = useState<Tab>("providers");
  const [busyProviderId, setBusyProviderId] = useState<number | null>(null);
  const [busyVariableId, setBusyVariableId] = useState<number | null>(null);
  const [importing, setImporting] = useState(false);
  const [providerModalOpen, setProviderModalOpen] = useState(false);
  const [providerDraft, setProviderDraft] = useState<ProviderDraft>(EMPTY_PROVIDER_DRAFT);
  const [editingProviderId, setEditingProviderId] = useState<number | null>(null);
  const [customAuthVarKey, setCustomAuthVarKey] = useState(false);
  const [savingProvider, setSavingProvider] = useState(false);
  const [expandedProviderId, setExpandedProviderId] = useState<number | null>(null);
  const [variablesLoading, setVariablesLoading] = useState(false);
  const [variableModalOpen, setVariableModalOpen] = useState(false);
  const [variableDraft, setVariableDraft] = useState<ProviderVariableDraft>(EMPTY_VARIABLE_DRAFT);
  const [editingVariableId, setEditingVariableId] = useState<number | null>(null);
  const [savingVariable, setSavingVariable] = useState(false);
  const [rotationTarget, setRotationTarget] = useState<ProviderVariable | null>(null);
  const [rotationDraft, setRotationDraft] = useState(EMPTY_ROTATION_DRAFT);
  const [savingRotation, setSavingRotation] = useState(false);
  const [revealedVariables, setRevealedVariables] = useState<Record<number, string>>({});
  const [events, setEvents] = useState<NoyauEvent[]>([]);
  const [eventsLoaded, setEventsLoaded] = useState(false);
  const [eventsLoading, setEventsLoading] = useState(false);
  const [eventProviderFilter, setEventProviderFilter] = useState("");
  const [eventSeverityFilter, setEventSeverityFilter] = useState<NoyauSeverity | "ALL">("ALL");
  const [history, setHistory] = useState<ProviderHistoryEntry[]>([]);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyProviderFilter, setHistoryProviderFilter] = useState("");
  const [trafficProviders, setTrafficProviders] = useState<TrafficProviderSummary[]>([]);
  const [trafficLogs, setTrafficLogs] = useState<TrafficLogEntry[]>([]);
  const [trafficLoading, setTrafficLoading] = useState(false);
  const [trafficLogsLoading, setTrafficLogsLoading] = useState(false);
  const [trafficLoaded, setTrafficLoaded] = useState(false);
  const [trafficProviderFilter, setTrafficProviderFilter] = useState("");
  const [trafficDirectionFilter, setTrafficDirectionFilter] = useState<"" | "OUTBOUND" | "INBOUND">("");
  const [trafficStatusFilter, setTrafficStatusFilter] = useState<"all" | "errors">("all");

  useEffect(() => {
    let active = true;
    Promise.all([providersApi.list(), providersApi.presets()])
      .then(([providerResult, presetResult]) => {
        if (!active) return;
        setProviders(providerResult.providers);
        setPresets(presetResult.presets);
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Providers and presets could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    providersApi.summary()
      .then((result) => {
        if (active) setSummary(result);
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Noyau health summary could not be loaded."));
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!Object.keys(revealedVariables).length) return;
    const timeout = window.setTimeout(() => setRevealedVariables({}), 30_000);
    return () => window.clearTimeout(timeout);
  }, [revealedVariables]);

  const expandedProvider = providers.find((provider) => provider.id === expandedProviderId) ?? null;

  async function refreshProviders() {
    const result = await providersApi.list();
    setProviders(result.providers);
  }

  async function refreshSummary() {
    setSummary(await providersApi.summary());
  }

  async function refreshControlData() {
    await Promise.all([refreshProviders(), refreshSummary()]);
  }

  async function refreshVariables(providerId: number) {
    const result = await providersApi.variables(providerId);
    setProviders((current) => current.map((provider) => (
      provider.id === providerId ? { ...provider, variables: result.variables } : provider
    )));
  }

  function openTab(tab: Tab) {
    setActiveTab(tab);
    setError("");
    if (tab === "events" && !eventsLoaded) void loadEvents();
    if (tab === "history" && !historyLoaded) void loadHistory();
    if (tab === "traffic" && !trafficLoaded) void loadTraffic();
  }

  async function loadEvents(providerId?: number, severity?: NoyauSeverity) {
    setEventsLoading(true);
    setError("");
    try {
      const result = await providersApi.events({ providerId, severity, limit: 500 });
      setEvents(result.events);
      setEventsLoaded(true);
    } catch (requestError) {
      setError(messageFor(requestError, "Noyau events could not be loaded."));
    } finally {
      setEventsLoading(false);
    }
  }

  async function loadHistory(providerId?: number) {
    setHistoryLoading(true);
    setError("");
    try {
      const result = await providersApi.globalHistory({ providerId, limit: 500 });
      setHistory(result.history);
      setHistoryLoaded(true);
    } catch (requestError) {
      setError(messageFor(requestError, "Global Noyau history could not be loaded."));
    } finally {
      setHistoryLoading(false);
    }
  }

  async function loadTraffic() {
    setTrafficLoading(true);
    setError("");
    try {
      const [summary, logs] = await Promise.all([
        gatewayApi.summary(),
        gatewayApi.logs({ limit: 300 }),
      ]);
      setTrafficProviders(summary.providers);
      setTrafficLogs(logs.logs);
      setTrafficLoaded(true);
    } catch (requestError) {
      setError(messageFor(requestError, "Traffic and Shield data could not be loaded."));
    } finally {
      setTrafficLoading(false);
    }
  }

  async function refreshTrafficSummary() {
    const result = await gatewayApi.summary();
    setTrafficProviders(result.providers);
  }

  async function saveTrafficRule(provider: TrafficProviderSummary) {
    setError("");
    setNotice("");
    try {
      await gatewayApi.updateRule(provider.provider_key, {
        enabled: provider.enabled,
        max_per_minute: provider.max_per_minute,
        max_per_hour: provider.max_per_hour,
      });
      await refreshTrafficSummary();
      setNotice(`Traffic rule updated for ${provider.provider_key}.`);
    } catch (requestError) {
      setError(messageFor(requestError, "The traffic rule could not be updated."));
    }
  }

  async function resetTrafficCircuit(providerKey: string) {
    setError("");
    try {
      await gatewayApi.resetCircuit(providerKey);
      await refreshTrafficSummary();
      setNotice(`Circuit reset for ${providerKey}.`);
    } catch (requestError) {
      setError(messageFor(requestError, "The circuit could not be reset."));
    }
  }

  function confirmTrafficFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTrafficLogsLoading(true);
    setError("");
    gatewayApi.logs({
      providerKey: trafficProviderFilter || undefined,
      direction: trafficDirectionFilter || undefined,
      success: trafficStatusFilter === "errors" ? false : undefined,
      limit: 300,
    }).then((result) => setTrafficLogs(result.logs))
      .catch((requestError) => setError(messageFor(requestError, "Traffic logs could not be filtered.")))
      .finally(() => setTrafficLogsLoading(false));
  }

  async function pruneTrafficLogs() {
    setError("");
    try {
      const result = await gatewayApi.pruneLogs(14);
      setNotice(`${result.deleted} traffic log rows pruned.`);
      await confirmTrafficReload();
    } catch (requestError) {
      setError(messageFor(requestError, "Traffic logs could not be pruned."));
    }
  }

  async function confirmTrafficReload() {
    await confirmTrafficFilterState();
  }

  async function confirmTrafficFilterState() {
    const result = await gatewayApi.logs({
      providerKey: trafficProviderFilter || undefined,
      direction: trafficDirectionFilter || undefined,
      success: trafficStatusFilter === "errors" ? false : undefined,
      limit: 300,
    });
    setTrafficLogs(result.logs);
  }

  function openHistoryFor(provider: Provider) {
    setHistoryProviderFilter(String(provider.id));
    openTab("history");
  }

  function confirmEventFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const providerId = eventProviderFilter ? Number(eventProviderFilter) : undefined;
    const severity = eventSeverityFilter === "ALL" ? undefined : eventSeverityFilter;
    void loadEvents(providerId, severity);
  }

  function confirmHistoryFilter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void loadHistory(historyProviderFilter ? Number(historyProviderFilter) : undefined);
  }

  async function refreshHealth() {
    setError("");
    setNotice("");
    try {
      await refreshSummary();
      setNotice("Noyau health summary refreshed.");
    } catch (requestError) {
      setError(messageFor(requestError, "Noyau health summary could not be refreshed."));
    }
  }

  function openCreateProvider() {
    setProviderDraft(EMPTY_PROVIDER_DRAFT);
    setEditingProviderId(null);
    setCustomAuthVarKey(false);
    setProviderModalOpen(true);
    setError("");
  }

  function openEditProvider(provider: Provider) {
    setProviderDraft({
      slug: provider.slug,
      name: provider.name,
      category: provider.category,
      description: provider.description ?? "",
      job: provider.job ?? "",
      base_url: provider.base_url ?? "",
      test_endpoint: provider.test_endpoint ?? "",
      auth_method: provider.auth_method,
      auth_param_name: provider.auth_param_name ?? "",
      auth_var_key: provider.auth_var_key ?? "",
      enabled: provider.enabled,
    });
    const presetKeys = presets.find((preset) => preset.slug === provider.slug)?.variables.map((item) => item.key) ?? [];
    const knownKeys = new Set([...provider.variables.map((item) => item.var_key), ...presetKeys]);
    setCustomAuthVarKey(Boolean(provider.auth_var_key && !knownKeys.has(provider.auth_var_key)));
    setEditingProviderId(provider.id);
    setProviderModalOpen(true);
    setError("");
  }

  function closeProviderModal() {
    setProviderModalOpen(false);
    setEditingProviderId(null);
    setProviderDraft(EMPTY_PROVIDER_DRAFT);
    setCustomAuthVarKey(false);
  }

  async function saveProvider(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const slug = providerDraft.slug.trim() || slugFrom(providerDraft.name);
    if (!slug) {
      setError("Provider name must include at least one letter or number.");
      return;
    }
    setSavingProvider(true);
    setError("");
    setNotice("");
    const values = {
      ...providerDraft,
      slug,
      description: providerDraft.description.trim(),
      job: providerDraft.job.trim(),
      base_url: providerDraft.base_url.trim(),
      test_endpoint: providerDraft.test_endpoint.trim(),
      auth_param_name: providerDraft.auth_param_name.trim(),
      auth_var_key: providerDraft.auth_var_key.trim(),
    };
    try {
      if (editingProviderId === null) {
        await providersApi.create(values);
        setNotice("Provider saved.");
      } else {
        await providersApi.update(editingProviderId, values);
        setNotice("Provider updated.");
      }
      await refreshControlData();
      closeProviderModal();
    } catch (requestError) {
      setError(messageFor(requestError, "The provider could not be saved."));
    } finally {
      setSavingProvider(false);
    }
  }

  async function importFromEnv() {
    setImporting(true);
    setError("");
    setNotice("");
    try {
      const result = await providersApi.importEnv();
      setProviders(result.providers);
      await refreshSummary();
      setNotice("Provider configuration imported from the server environment.");
    } catch (requestError) {
      setError(messageFor(requestError, "Providers could not be imported."));
    } finally {
      setImporting(false);
    }
  }

  async function testProvider(provider: Provider) {
    setBusyProviderId(provider.id);
    setError("");
    setNotice("");
    try {
      const result = await providersApi.test(provider.id);
      setProviders((current) => current.map((item) => (
        item.id === result.id ? { ...result, variables: item.variables } : item
      )));
      await refreshSummary();
      setNotice(`Connection test completed for ${provider.name}.`);
    } catch (requestError) {
      const requestMessage = messageFor(requestError, "The provider connection test failed.");
      setError(requestMessage);
      try {
        await refreshControlData();
      } catch (refreshError) {
        setError(`${requestMessage} Status refresh failed: ${messageFor(refreshError, "the latest status could not be loaded.")}`);
      }
    } finally {
      setBusyProviderId(null);
    }
  }

  async function deleteProvider(provider: Provider) {
    if (!window.confirm(`Delete "${provider.name}" and its registered variables?`)) return;
    setBusyProviderId(provider.id);
    setError("");
    setNotice("");
    try {
      await providersApi.remove(provider.id);
      setProviders((current) => current.filter((item) => item.id !== provider.id));
      if (expandedProviderId === provider.id) setExpandedProviderId(null);
      await refreshSummary();
      setNotice("Provider deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "The provider could not be deleted."));
    } finally {
      setBusyProviderId(null);
    }
  }

  async function toggleProvider(provider: Provider) {
    const action = provider.enabled ? "disable" : "enable";
    if (!window.confirm(`${action[0].toUpperCase()}${action.slice(1)} "${provider.name}"?`)) return;
    setBusyProviderId(provider.id);
    setError("");
    setNotice("");
    try {
      await providersApi.update(provider.id, { enabled: !provider.enabled });
      await refreshControlData();
      setNotice(`Provider ${provider.enabled ? "disabled" : "enabled"}.`);
    } catch (requestError) {
      setError(messageFor(requestError, `The provider could not be ${action}d.`));
    } finally {
      setBusyProviderId(null);
    }
  }

  async function toggleVariables(provider: Provider) {
    if (expandedProviderId === provider.id) {
      setExpandedProviderId(null);
      setRevealedVariables({});
      return;
    }
    setExpandedProviderId(provider.id);
    setVariablesLoading(true);
    setError("");
    setRevealedVariables({});
    try {
      await refreshVariables(provider.id);
    } catch (requestError) {
      setError(messageFor(requestError, "Provider variables could not be loaded."));
    } finally {
      setVariablesLoading(false);
    }
  }

  function openCreateVariable() {
    setVariableDraft(EMPTY_VARIABLE_DRAFT);
    setEditingVariableId(null);
    setVariableModalOpen(true);
    setError("");
  }

  function openCreatePresetVariable(schema: ProviderPresetVariable) {
    setVariableDraft({
      var_key: schema.key,
      var_type: variableTypeForPreset(schema),
      value: schema.default_value ?? "",
      is_secret: schema.is_secret,
      description: schema.description,
      var_name: schema.label,
      placeholder: schema.placeholder,
    });
    setEditingVariableId(null);
    setVariableModalOpen(true);
    setError("");
  }

  function openEditVariable(variable: ProviderVariable) {
    setVariableDraft({
      var_key: variable.var_key,
      var_type: variable.var_type,
      value: "",
      is_secret: variable.is_secret,
      description: variable.description ?? "",
      status: variable.status,
    });
    setEditingVariableId(variable.id);
    setVariableModalOpen(true);
    setError("");
  }

  function closeVariableModal() {
    setVariableModalOpen(false);
    setEditingVariableId(null);
    setVariableDraft(EMPTY_VARIABLE_DRAFT);
  }

  async function saveVariable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!expandedProvider) return;
    setSavingVariable(true);
    setError("");
    setNotice("");
    const { value, status } = variableDraft;
    const values = {
      var_key: variableDraft.var_key,
      var_type: variableDraft.var_type,
      is_secret: variableDraft.is_secret,
      description: variableDraft.description.trim(),
    };
    try {
      if (editingVariableId === null) {
        await providersApi.createVariable(expandedProvider.id, { ...values, value });
        setNotice("Variable saved.");
      } else {
        await providersApi.updateVariable(
          expandedProvider.id,
          editingVariableId,
          { ...values, ...(value ? { value } : {}), ...(status ? { status } : {}) },
        );
        setNotice("Variable updated.");
      }
      await refreshVariables(expandedProvider.id);
      await refreshSummary();
      setRevealedVariables({});
      closeVariableModal();
    } catch (requestError) {
      setError(messageFor(requestError, "The provider variable could not be saved."));
    } finally {
      setSavingVariable(false);
    }
  }

  async function toggleVariableReveal(variable: ProviderVariable) {
    if (!expandedProvider) return;
    if (revealedVariables[variable.id] !== undefined) {
      setRevealedVariables((current) => {
        const next = { ...current };
        delete next[variable.id];
        return next;
      });
      return;
    }
    setBusyVariableId(variable.id);
    setError("");
    try {
      const result = await providersApi.revealVariable(expandedProvider.id, variable.id);
      setRevealedVariables((current) => ({ ...current, [variable.id]: result.value }));
    } catch (requestError) {
      setError(messageFor(requestError, "The provider variable could not be revealed."));
    } finally {
      setBusyVariableId(null);
    }
  }

  async function deleteVariable(variable: ProviderVariable) {
    if (!expandedProvider || !window.confirm(`Delete variable "${variable.var_key}"?`)) return;
    setBusyVariableId(variable.id);
    setError("");
    setNotice("");
    try {
      await providersApi.removeVariable(expandedProvider.id, variable.id);
      await refreshVariables(expandedProvider.id);
      await refreshSummary();
      setRevealedVariables((current) => {
        const next = { ...current };
        delete next[variable.id];
        return next;
      });
      setNotice("Variable deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "The provider variable could not be deleted."));
    } finally {
      setBusyVariableId(null);
    }
  }

  function openRotateVariable(variable: ProviderVariable) {
    setRotationTarget(variable);
    setRotationDraft(EMPTY_ROTATION_DRAFT);
    setError("");
  }

  function closeRotateModal() {
    setRotationTarget(null);
    setRotationDraft(EMPTY_ROTATION_DRAFT);
  }

  async function rotateVariable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!expandedProvider || !rotationTarget) return;
    setSavingRotation(true);
    setError("");
    setNotice("");
    try {
      await providersApi.rotateVariable(expandedProvider.id, rotationTarget.id, {
        new_value: rotationDraft.new_value,
        reason: rotationDraft.reason.trim(),
        mark_old_status: rotationDraft.mark_old_status,
        ...(rotationDraft.error_detail.trim() ? { error_detail: rotationDraft.error_detail.trim() } : {}),
      });
      await refreshVariables(expandedProvider.id);
      await refreshSummary();
      setRevealedVariables({});
      setNotice(`Variable "${rotationTarget.var_key}" rotated.`);
      closeRotateModal();
    } catch (requestError) {
      setError(messageFor(requestError, "The provider variable could not be rotated."));
    } finally {
      setSavingRotation(false);
    }
  }

  async function copyVariableValue(variable: ProviderVariable) {
    if (!expandedProvider) return;
    setBusyVariableId(variable.id);
    setError("");
    try {
      const value = revealedVariables[variable.id]
        ?? (await providersApi.revealVariable(expandedProvider.id, variable.id)).value;
      await navigator.clipboard.writeText(value);
      setNotice("Variable value copied.");
    } catch (requestError) {
      setError(messageFor(requestError, "The value could not be copied to the clipboard."));
    } finally {
      setBusyVariableId(null);
    }
  }

  const providerName = (providerId: number | null, fallback: string) => (
    providers.find((provider) => provider.id === providerId)?.name ?? fallback
  );
  const editingProvider = providers.find((provider) => provider.id === editingProviderId);
  const activePreset = presets.find((preset) => preset.slug === providerDraft.slug);
  const authVariableKeys = Array.from(new Set([
    ...(activePreset?.variables.map((item) => item.key) ?? []),
    ...(editingProvider?.variables.map((item) => item.var_key) ?? []),
  ]));

  return (
    <>
      <PageHeading
        eyebrow="NOYAU CONTROL CENTER"
        title="Noyau / Connections"
        description="Monitor provider health, manage credentials, and review the Noyau risk and change trail."
      />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}

      <Panel
        title="Noyau Health & Risk"
        action={<button className="button button-secondary" type="button" onClick={() => void refreshHealth()}>Refresh</button>}
      >
        <div className="noyau-kpi-grid">
          <Kpi label="Total Providers" value={summary?.total_providers} risk="neutral" />
          <Kpi label="Active" value={summary?.active_providers} risk="good" />
          <Kpi label="Failed" value={summary?.failed_providers} risk="critical" />
          <Kpi label="Rate-Limited" value={summary?.rate_limited_providers} risk="warning" />
          <Kpi label="Disabled" value={summary?.disabled_providers} risk="muted" />
          <Kpi label="Critical Events" value={summary?.critical_events} risk="critical" />
          <Kpi label="Warning Events" value={summary?.warning_events} risk="warning" />
        </div>
      </Panel>

      <div className="noyau-tabs" role="tablist" aria-label="Noyau control center sections">
        <button className={`noyau-tab ${activeTab === "providers" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "providers"} onClick={() => openTab("providers")}>Providers &amp; Credentials</button>
        <button className={`noyau-tab ${activeTab === "events" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "events"} onClick={() => openTab("events")}>Error &amp; Risk Logs</button>
        <button className={`noyau-tab ${activeTab === "history" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "history"} onClick={() => openTab("history")}>Global History</button>
        <button className={`noyau-tab ${activeTab === "traffic" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "traffic"} onClick={() => openTab("traffic")}>Traffic &amp; Shield</button>
      </div>

      {activeTab === "providers" && (
        <Panel
          title="Providers & Credentials"
          action={(
            <div className="provider-top-actions">
              <button className="button button-secondary" type="button" disabled={importing} onClick={() => void importFromEnv()}>
                {importing ? "Importing…" : "Import from .env"}
              </button>
              <button className="button button-primary" type="button" onClick={openCreateProvider}>+ Add Provider</button>
            </div>
          )}
        >
          {loading ? <EmptyState>Loading providers…</EmptyState> : providers.length ? (
            <div className="table-wrap provider-table-wrap">
              <table className="provider-table noyau-provider-table">
                <thead>
                  <tr>
                    <th>Name</th><th>Category</th><th>Description</th><th>Job</th><th>Endpoint</th><th>Status</th>
                    <th>Variables</th><th>Test Connection</th><th>History</th><th>Edit</th><th>Delete</th><th>Enable / Disable</th>
                  </tr>
                </thead>
                <tbody>
                  {providers.map((provider) => {
                    const status = effectiveStatus(provider);
                    return (
                      <ProviderRows
                        key={provider.id}
                        provider={provider}
                        expanded={expandedProviderId === provider.id}
                        status={status}
                        busyProvider={busyProviderId === provider.id}
                        onToggleVariables={() => void toggleVariables(provider)}
                        onTest={() => void testProvider(provider)}
                        onHistory={() => openHistoryFor(provider)}
                        onEdit={() => openEditProvider(provider)}
                        onDelete={() => void deleteProvider(provider)}
                        onToggle={() => void toggleProvider(provider)}
                      >
                        {expandedProviderId === provider.id && (
                          <VariableDetails
                            provider={provider}
                            preset={presets.find((preset) => preset.slug === provider.slug)}
                            loading={variablesLoading}
                            revealedVariables={revealedVariables}
                            busyVariableId={busyVariableId}
                            onAdd={openCreateVariable}
                            onAddPresetVariable={openCreatePresetVariable}
                            onReveal={(variable) => void toggleVariableReveal(variable)}
                            onCopy={(variable) => void copyVariableValue(variable)}
                            onEdit={openEditVariable}
                            onDelete={(variable) => void deleteVariable(variable)}
                            onRotate={openRotateVariable}
                          />
                        )}
                      </ProviderRows>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : <EmptyState>No providers are configured. Add a provider or import from the server environment.</EmptyState>}
        </Panel>
      )}

      {activeTab === "events" && (
        <Panel title="Error & Risk Logs">
          <form className="noyau-filter-form" onSubmit={confirmEventFilters}>
            <label className="field">
              <span>Provider</span>
              <select value={eventProviderFilter} onChange={(event) => setEventProviderFilter(event.target.value)}>
                <option value="">All providers</option>
                {providers.map((provider) => <option key={provider.id} value={provider.id}>{provider.name}</option>)}
              </select>
            </label>
            <label className="field">
              <span>Severity</span>
              <select value={eventSeverityFilter} onChange={(event) => setEventSeverityFilter(event.target.value as NoyauSeverity | "ALL")}>
                {SEVERITIES.map((severity) => <option key={severity} value={severity}>{severity}</option>)}
              </select>
            </label>
            <button className="button button-primary" type="submit" disabled={eventsLoading}>Confirm</button>
          </form>
          {eventsLoading ? <EmptyState>Loading Noyau events…</EmptyState> : events.length ? (
            <div className="table-wrap">
              <table className="noyau-data-table">
                <thead><tr><th>Severity</th><th>Event Type</th><th>Provider</th><th>Variable</th><th>Source Layer</th><th>Error Code</th><th>Message</th><th>Timestamp</th></tr></thead>
                <tbody>
                  {events.map((item) => (
                    <tr key={item.id}>
                      <td><span className={`status-tag ${severityClass(item.severity)}`}>{item.severity}</span></td>
                      <td>{item.event_type}</td>
                      <td>{providerName(item.provider_id, item.provider_slug)}</td>
                      <td>{item.var_key || "—"}</td>
                      <td>{item.source_layer}</td>
                      <td>{item.error_code || "—"}</td>
                      <td className="noyau-message-cell">{item.message}</td>
                      <td>{formatTime(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <EmptyState>{eventsLoaded ? "No events match the confirmed filters." : "No Noyau events are recorded."}</EmptyState>}
        </Panel>
      )}

      {activeTab === "traffic" && (
        <Panel
          title="Traffic & Shield"
          action={<button className="button button-secondary" type="button" onClick={() => void loadTraffic()} disabled={trafficLoading}>Refresh</button>}
        >
          {trafficLoading ? <EmptyState>Loading traffic controls…</EmptyState> : (
            <>
              <div className="noyau-kpi-grid">
                {trafficProviders.map((provider) => (
                  <div className="noyau-kpi-card" key={provider.provider_key}>
                    <strong>{provider.provider_key}</strong>
                    <div>Outbound Today: {provider.outbound_today}</div>
                    <div>Inbound Today: {provider.inbound_today}</div>
                    <div>Errors Today: {provider.errors_today}</div>
                    <div>Avg Latency (ms): {provider.avg_latency_ms}</div>
                    <div>Hourly Usage / Max: {provider.last_hour_outbound} / {provider.max_per_hour}</div>
                    <div>Circuit Status: {provider.circuit_open ? "CIRCUIT OPEN" : "HEALTHY"}</div>
                    <label className="field">
                      <span>Enabled</span>
                      <input
                        type="checkbox"
                        checked={provider.enabled}
                        onChange={(event) => setTrafficProviders((current) => current.map((item) => item.provider_key === provider.provider_key ? { ...item, enabled: event.target.checked } : item))}
                      />
                    </label>
                    <label className="field">
                      <span>Max / Minute</span>
                      <input type="number" min={1} value={provider.max_per_minute} onChange={(event) => setTrafficProviders((current) => current.map((item) => item.provider_key === provider.provider_key ? { ...item, max_per_minute: Number(event.target.value) } : item))} />
                    </label>
                    <label className="field">
                      <span>Max / Hour</span>
                      <input type="number" min={1} value={provider.max_per_hour} onChange={(event) => setTrafficProviders((current) => current.map((item) => item.provider_key === provider.provider_key ? { ...item, max_per_hour: Number(event.target.value) } : item))} />
                    </label>
                    <div className="provider-top-actions">
                      <button className="button button-primary" type="button" onClick={() => void saveTrafficRule(provider)}>Save</button>
                      <button className="button button-secondary" type="button" onClick={() => void resetTrafficCircuit(provider.provider_key)}>Reset Circuit</button>
                    </div>
                  </div>
                ))}
              </div>

              <form className="noyau-filter-form" onSubmit={confirmTrafficFilters}>
                <label className="field">
                  <span>Provider</span>
                  <select value={trafficProviderFilter} onChange={(event) => setTrafficProviderFilter(event.target.value)}>
                    <option value="">All providers</option>
                    {trafficProviders.map((provider) => <option key={provider.provider_key} value={provider.provider_key}>{provider.provider_key}</option>)}
                  </select>
                </label>
                <label className="field">
                  <span>Direction</span>
                  <select value={trafficDirectionFilter} onChange={(event) => setTrafficDirectionFilter(event.target.value as "" | "OUTBOUND" | "INBOUND")}>
                    <option value="">All directions</option>
                    <option value="OUTBOUND">Outbound</option>
                    <option value="INBOUND">Inbound</option>
                  </select>
                </label>
                <label className="field">
                  <span>Status</span>
                  <select value={trafficStatusFilter} onChange={(event) => setTrafficStatusFilter(event.target.value as "all" | "errors")}>
                    <option value="all">All</option>
                    <option value="errors">Errors Only</option>
                  </select>
                </label>
                <button className="button button-primary" type="submit" disabled={trafficLogsLoading}>Apply Filters</button>
                <button className="button button-secondary" type="button" onClick={() => void pruneTrafficLogs()}>Prune 14d+ Logs</button>
              </form>

              {trafficLogsLoading ? <EmptyState>Loading traffic logs…</EmptyState> : trafficLogs.length ? (
                <div className="table-wrap">
                  <table className="noyau-data-table">
                    <thead><tr><th>Provider</th><th>Account / Session</th><th>Direction</th><th>Operation</th><th>Status</th><th>HTTP</th><th>Latency</th><th>Error</th><th>Timestamp</th></tr></thead>
                    <tbody>
                      {trafficLogs.map((log) => (
                        <tr key={log.id}>
                          <td>{log.provider_key}</td>
                          <td>{log.account_or_session || "—"}</td>
                          <td>{log.direction}</td>
                          <td>{log.operation}</td>
                          <td><span className={`status-tag ${log.success ? "status-active" : "status-failed"}`}>{log.success ? "SUCCESS" : "ERROR"}</span></td>
                          <td>{log.http_status ?? "—"}</td>
                          <td>{log.latency_ms ?? "—"} ms</td>
                          <td className="noyau-message-cell">{log.error_code || log.error_summary || "—"}</td>
                          <td>{formatTime(log.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <EmptyState>{trafficLoaded ? "No traffic logs match the selected filters." : "No traffic logs are recorded."}</EmptyState>}
            </>
          )}
        </Panel>
      )}

      {activeTab === "history" && (
        <Panel title="Global History">
          <form className="noyau-filter-form" onSubmit={confirmHistoryFilter}>
            <label className="field">
              <span>Provider</span>
              <select value={historyProviderFilter} onChange={(event) => setHistoryProviderFilter(event.target.value)}>
                <option value="">All providers</option>
                {providers.map((provider) => <option key={provider.id} value={provider.id}>{provider.name}</option>)}
              </select>
            </label>
            <button className="button button-primary" type="submit" disabled={historyLoading}>Confirm</button>
          </form>
          {historyLoading ? <EmptyState>Loading global history…</EmptyState> : history.length ? (
            <div className="table-wrap">
              <table className="noyau-data-table">
                <thead><tr><th>Action</th><th>Provider</th><th>Variable</th><th>Details</th><th>Status</th><th>Changed By</th><th>Timestamp</th></tr></thead>
                <tbody>
                  {history.map((entry) => (
                    <tr key={entry.id}>
                      <td><strong>{historyAction(entry)}</strong></td>
                      <td>{providerName(entry.provider_id, `Provider #${entry.provider_id}`)}</td>
                      <td>{entry.var_key || "—"}</td>
                      <td className="noyau-message-cell">{entry.summary || "—"}</td>
                      <td>
                        {entry.action === "ROTATED" && entry.previous_status && (
                          <span className="noyau-history-old-status">Old: {entry.previous_status}</span>
                        )}
                        {entry.status && <span className={`status-tag ${historyStatusClass(entry)}`}>{entry.status}</span>}
                      </td>
                      <td>{entry.changed_by || "—"}</td>
                      <td>{formatTime(entry.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <EmptyState>{historyLoaded ? "No history entries match the confirmed filter." : "No provider history is recorded."}</EmptyState>}
        </Panel>
      )}

      {providerModalOpen && (
        <div className="provider-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) closeProviderModal();
        }}>
          <section className="provider-modal" role="dialog" aria-modal="true" aria-labelledby="provider-form-title">
            <div className="provider-modal-heading">
              <div><p className="panel-kicker">PROVIDER SETTINGS</p><h2 id="provider-form-title">{editingProviderId === null ? "Add Provider" : "Edit Provider"}</h2></div>
              <button className="button button-secondary" type="button" onClick={closeProviderModal}>Close</button>
            </div>
            {error && <ErrorMessage>{error}</ErrorMessage>}
            <form className="provider-form" onSubmit={(event) => void saveProvider(event)}>
              {editingProviderId === null && (
                <label className="field">
                  <span>Quick Preset</span>
                  <select
                    value={presets.some((preset) => preset.slug === providerDraft.slug) ? providerDraft.slug : ""}
                    onChange={(event) => {
                      const preset = presets.find((item) => item.slug === event.target.value);
                      setCustomAuthVarKey(false);
                      if (!preset) {
                        setProviderDraft(EMPTY_PROVIDER_DRAFT);
                        return;
                      }
                      setProviderDraft((current) => ({
                        ...current,
                        slug: preset.slug,
                        name: preset.name,
                        category: preset.category,
                        base_url: preset.base_url,
                        test_endpoint: preset.test_endpoint,
                        auth_method: preset.auth_method,
                        auth_param_name: preset.auth_param_name,
                        auth_var_key: preset.auth_var_key,
                      }));
                    }}
                  >
                    <option value="">Start from scratch</option>
                    {presets.map((preset) => <option key={preset.slug} value={preset.slug}>{preset.name}</option>)}
                  </select>
                </label>
              )}
              <label className="field"><span>Provider slug</span><input required maxLength={128} value={providerDraft.slug} onChange={(event) => setProviderDraft((current) => ({ ...current, slug: event.target.value }))} /></label>
              <label className="field"><span>Provider name</span><input required maxLength={255} value={providerDraft.name} onChange={(event) => setProviderDraft((current) => ({ ...current, name: event.target.value, slug: !current.slug || current.slug === slugFrom(current.name) ? slugFrom(event.target.value) : current.slug }))} /></label>
              <label className="field"><span>Category</span><select value={providerDraft.category} onChange={(event) => setProviderDraft((current) => ({ ...current, category: event.target.value as ProviderCategory }))}>{CATEGORIES.map((category) => <option key={category} value={category}>{category}</option>)}</select></label>
              <label className="field"><span>Description</span><input value={providerDraft.description} onChange={(event) => setProviderDraft((current) => ({ ...current, description: event.target.value }))} /></label>
              <label className="field"><span>Job</span><input maxLength={255} value={providerDraft.job} onChange={(event) => setProviderDraft((current) => ({ ...current, job: event.target.value }))} /></label>
              <label className="field"><span>Base URL</span><input maxLength={2000} type="url" value={providerDraft.base_url} onChange={(event) => setProviderDraft((current) => ({ ...current, base_url: event.target.value }))} /></label>
              <label className="field"><span>Test endpoint</span><input maxLength={255} value={providerDraft.test_endpoint} onChange={(event) => setProviderDraft((current) => ({ ...current, test_endpoint: event.target.value }))} /></label>
              <label className="field"><span>Auth method</span><select value={providerDraft.auth_method} onChange={(event) => setProviderDraft((current) => ({ ...current, auth_method: event.target.value as ProviderAuthMethod }))}>{AUTH_METHODS.map((method) => <option key={method} value={method}>{method.replaceAll("_", " ")}</option>)}</select></label>
              <label className="field"><span>Auth parameter name</span><input maxLength={128} value={providerDraft.auth_param_name} onChange={(event) => setProviderDraft((current) => ({ ...current, auth_param_name: event.target.value }))} /></label>
              <label className="field">
                <span>Variable Key Reference (not the secret token)</span>
                <select
                  value={customAuthVarKey ? "__custom__" : providerDraft.auth_var_key}
                  onChange={(event) => {
                    if (event.target.value === "__custom__") {
                      setCustomAuthVarKey(true);
                      setProviderDraft((current) => ({ ...current, auth_var_key: "" }));
                    } else {
                      setCustomAuthVarKey(false);
                      setProviderDraft((current) => ({ ...current, auth_var_key: event.target.value }));
                    }
                  }}
                >
                  <option value="">Select a configured variable</option>
                  {authVariableKeys.map((key) => <option key={key} value={key}>{key}</option>)}
                  <option value="__custom__">Custom key name…</option>
                </select>
                {customAuthVarKey && (
                  <input
                    aria-label="Custom variable key name"
                    maxLength={64}
                    placeholder="e.g. DEEPSEEK_API_KEY"
                    value={providerDraft.auth_var_key}
                    onChange={(event) => setProviderDraft((current) => ({ ...current, auth_var_key: event.target.value }))}
                  />
                )}
              </label>
              <label className="toggle-control provider-enabled-toggle"><span>{providerDraft.enabled ? "Enabled" : "Disabled"}</span><input type="checkbox" checked={providerDraft.enabled} onChange={(event) => setProviderDraft((current) => ({ ...current, enabled: event.target.checked }))} /></label>
              <div className="provider-form-actions">
                <button className="button button-secondary" type="button" onClick={closeProviderModal}>Cancel</button>
                <button className="button button-primary" type="submit" disabled={savingProvider}>{savingProvider ? "Saving…" : "Confirm & Save"}</button>
              </div>
            </form>
          </section>
        </div>
      )}

      {variableModalOpen && expandedProvider && (
        <div className="provider-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) closeVariableModal();
        }}>
          <section className="provider-modal provider-variable-modal" role="dialog" aria-modal="true" aria-labelledby="variable-form-title">
            <div className="provider-modal-heading">
              <div><p className="panel-kicker">{expandedProvider.name}</p><h2 id="variable-form-title">{editingVariableId === null ? "Add Variable" : "Edit Variable"}</h2></div>
              <button className="button button-secondary" type="button" onClick={closeVariableModal}>Close</button>
            </div>
            {error && <ErrorMessage>{error}</ErrorMessage>}
            <form className="provider-form" onSubmit={(event) => void saveVariable(event)}>
              <label className="field"><span>Variable key{variableDraft.var_name ? ` — ${variableDraft.var_name}` : ""}</span><input required maxLength={128} value={variableDraft.var_key} onChange={(event) => setVariableDraft((current) => ({ ...current, var_key: event.target.value }))} /></label>
              <label className="field"><span>Variable type</span><select value={variableDraft.var_type} onChange={(event) => setVariableDraft((current) => ({ ...current, var_type: event.target.value as ProviderVariableType }))}>{VARIABLE_TYPES.map((type) => <option key={type} value={type}>{type}</option>)}</select></label>
              <label className="field"><span>Value{editingVariableId !== null ? " (optional replacement)" : ""}</span><input required={editingVariableId === null} type={variableDraft.is_secret ? "password" : "text"} autoComplete={variableDraft.is_secret ? "new-password" : "off"} maxLength={8192} placeholder={variableDraft.placeholder} value={variableDraft.value} onChange={(event) => setVariableDraft((current) => ({ ...current, value: event.target.value }))} /></label>
              {variableDraft.description && <small className="provider-variable-help">{variableDraft.description}</small>}
              <label className="field"><span>Description</span><input value={variableDraft.description} onChange={(event) => setVariableDraft((current) => ({ ...current, description: event.target.value }))} /></label>
              <label className="toggle-control provider-enabled-toggle"><span>Secret value</span><input type="checkbox" checked={variableDraft.is_secret} onChange={(event) => setVariableDraft((current) => ({ ...current, is_secret: event.target.checked }))} /></label>
              {editingVariableId !== null && (
                <label className="field"><span>Status</span><select value={variableDraft.status ?? "ACTIVE"} onChange={(event) => setVariableDraft((current) => ({ ...current, status: event.target.value as ProviderVariableStatus }))}>{VARIABLE_STATUSES.map((status) => <option key={status} value={status}>{status}</option>)}</select></label>
              )}
              <div className="provider-form-actions">
                <button className="button button-secondary" type="button" onClick={closeVariableModal}>Cancel</button>
                <button className="button button-primary" type="submit" disabled={savingVariable}>{savingVariable ? "Saving…" : "Confirm & Save"}</button>
              </div>
            </form>
          </section>
        </div>
      )}

      {rotationTarget && expandedProvider && (
        <div className="provider-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) closeRotateModal();
        }}>
          <section className="provider-modal provider-variable-modal" role="dialog" aria-modal="true" aria-labelledby="rotate-form-title">
            <div className="provider-modal-heading">
              <div><p className="panel-kicker">{expandedProvider.name} · {rotationTarget.var_key}</p><h2 id="rotate-form-title">Rotate Credential</h2></div>
              <button className="button button-secondary" type="button" onClick={closeRotateModal}>Close</button>
            </div>
            {error && <ErrorMessage>{error}</ErrorMessage>}
            <form className="provider-form" onSubmit={(event) => void rotateVariable(event)}>
              <label className="field"><span>New value</span><input required type="password" autoComplete="new-password" maxLength={8192} value={rotationDraft.new_value} onChange={(event) => setRotationDraft((current) => ({ ...current, new_value: event.target.value }))} /></label>
              <label className="field"><span>Reason</span><textarea required maxLength={4000} value={rotationDraft.reason} onChange={(event) => setRotationDraft((current) => ({ ...current, reason: event.target.value }))} /></label>
              <label className="field"><span>Mark old status</span><select value={rotationDraft.mark_old_status} onChange={(event) => setRotationDraft((current) => ({ ...current, mark_old_status: event.target.value as RotationStatus }))}><option value="ROTATED">ROTATED</option><option value="FAILED">FAILED</option></select></label>
              <label className="field"><span>Error detail (optional)</span><textarea maxLength={4000} value={rotationDraft.error_detail} onChange={(event) => setRotationDraft((current) => ({ ...current, error_detail: event.target.value }))} /></label>
              <div className="provider-form-actions">
                <button className="button button-secondary" type="button" onClick={closeRotateModal}>Cancel</button>
                <button className="button button-primary" type="submit" disabled={savingRotation}>{savingRotation ? "Rotating…" : "Confirm Rotation"}</button>
              </div>
            </form>
          </section>
        </div>
      )}
    </>
  );
}

export function Kpi({ label, value, risk }: { label: string; value: number | undefined; risk: "neutral" | "good" | "critical" | "warning" | "muted" }) {
  return (
    <article className={`noyau-kpi noyau-risk-${risk}`}>
      <span>{label}</span>
      <strong>{value ?? "—"}</strong>
    </article>
  );
}

export function ProviderRows({
  provider,
  expanded,
  status,
  busyProvider,
  onToggleVariables,
  onTest,
  onHistory,
  onEdit,
  onDelete,
  onToggle,
  children,
}: {
  provider: Provider;
  expanded: boolean;
  status: ProviderStatus;
  busyProvider: boolean;
  onToggleVariables: () => void;
  onTest: () => void;
  onHistory: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <>
      <tr>
        <td><strong>{provider.name}</strong><small>{provider.slug}</small></td>
        <td>{provider.category}</td>
        <td className="noyau-message-cell">{provider.description || "—"}</td>
        <td>{provider.job || "—"}</td>
        <td className="noyau-endpoint-cell"><span>{provider.base_url || "—"}</span><small>{provider.test_endpoint || "No test endpoint"}</small></td>
        <td><span className={`status-tag ${providerStatusClass(status)}`}>{status.replaceAll("_", " ")}</span></td>
        <td><button className="text-button" type="button" aria-expanded={expanded} onClick={onToggleVariables}>{expanded ? "Hide" : "Show"} ({provider.variables?.length ?? 0})</button></td>
        <td><button className="text-button" type="button" disabled={busyProvider || !provider.enabled} onClick={onTest}>{busyProvider ? "Testing…" : "Test Connection"}</button></td>
        <td><button className="text-button" type="button" onClick={onHistory}>History</button></td>
        <td><button className="text-button" type="button" onClick={onEdit}>Edit</button></td>
        <td><button className="text-button text-danger" type="button" disabled={busyProvider} onClick={onDelete}>Delete</button></td>
        <td><button className="text-button" type="button" disabled={busyProvider} aria-pressed={provider.enabled} onClick={onToggle}>{provider.enabled ? "Disable" : "Enable"}</button></td>
      </tr>
      {expanded && <tr className="noyau-variable-row"><td colSpan={12}>{children}</td></tr>}
    </>
  );
}

export function VariableDetails({
  provider,
  preset,
  loading,
  revealedVariables,
  busyVariableId,
  onAdd,
  onAddPresetVariable,
  onReveal,
  onCopy,
  onEdit,
  onDelete,
  onRotate,
}: {
  provider: Provider;
  preset?: ProviderPreset;
  loading: boolean;
  revealedVariables: Record<number, string>;
  busyVariableId: number | null;
  onAdd: () => void;
  onAddPresetVariable: (schema: ProviderPresetVariable) => void;
  onReveal: (variable: ProviderVariable) => void;
  onCopy: (variable: ProviderVariable) => void;
  onEdit: (variable: ProviderVariable) => void;
  onDelete: (variable: ProviderVariable) => void;
  onRotate: (variable: ProviderVariable) => void;
}) {
  const configuredByKey = new Map(provider.variables.map((variable) => [variable.var_key, variable]));
  const presetKeys = new Set(preset?.variables.map((item) => item.key) ?? []);
  const additionalVariables = provider.variables.filter((variable) => !presetKeys.has(variable.var_key));

  return (
    <section className="noyau-variable-panel" aria-label={`${provider.name} variables`}>
      {preset && (
        <div className="credentials-checklist">
          <div className="noyau-variable-heading">
            <strong>Credentials &amp; Variables Checklist</strong>
            <span className="muted">{preset.name} setup requirements</span>
          </div>
          <div className="credentials-checklist-list">
            {preset.variables.map((schema) => {
              const variable = configuredByKey.get(schema.key);
              const revealed = variable ? revealedVariables[variable.id] : undefined;
              return (
                <article className="credentials-checklist-item" key={schema.key}>
                  <div className="credentials-checklist-copy">
                    <strong>{schema.label}</strong>
                    <code>{schema.key}</code>
                    <small>{schema.description}</small>
                  </div>
                  <div className="credentials-checklist-value">
                    {variable ? (
                      <>
                        <span className="status-tag status-live">Configured</span>
                        <code className="provider-masked-value">{revealed ?? variable.masked_value}</code>
                      </>
                    ) : (
                      <span className={`status-tag ${schema.required ? "status-critical" : "status-warning"}`}>
                        {schema.required ? "Missing Required" : "Optional"}
                      </span>
                    )}
                  </div>
                  <div className="provider-row-actions credentials-checklist-actions">
                    {variable ? (
                      <>
                        <button className="text-button" type="button" disabled={busyVariableId === variable.id} aria-pressed={revealed !== undefined} onClick={() => onReveal(variable)}>{busyVariableId === variable.id ? "Loading…" : revealed !== undefined ? "Mask" : "Reveal"}</button>
                        <button className="text-button" type="button" disabled={busyVariableId === variable.id} onClick={() => onCopy(variable)}>Copy</button>
                        <button className="text-button" type="button" onClick={() => onRotate(variable)}>Rotate Token</button>
                        <button className="text-button" type="button" onClick={() => onEdit(variable)}>Edit</button>
                        <button className="text-button text-danger" type="button" disabled={busyVariableId === variable.id} onClick={() => onDelete(variable)}>Delete</button>
                      </>
                    ) : (
                      <button className="button button-secondary" type="button" onClick={() => onAddPresetVariable(schema)}>+ Add {schema.key}</button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      )}
      <div className="noyau-variable-heading">
        <strong>{preset ? "Additional Registered Variables" : "Registered Variables"}</strong>
        <button className="button button-secondary" type="button" onClick={onAdd}>+ Add Variable</button>
      </div>
      {loading ? <EmptyState>Loading provider variables…</EmptyState> : additionalVariables.length ? (
        <div className="table-wrap">
          <table className="provider-table provider-variable-table">
            <thead><tr><th>Variable</th><th>Type</th><th>Description</th><th>Value</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              {additionalVariables.map((variable) => {
                const revealed = revealedVariables[variable.id];
                return (
                  <tr key={variable.id}>
                    <td><strong>{variable.var_key}</strong></td>
                    <td>{variable.var_type}</td>
                    <td>{variable.description || "—"}</td>
                    <td><code className="provider-masked-value">{revealed ?? variable.masked_value}</code></td>
                    <td><span className={`status-tag ${variableStatusClass(variable.status)}`}>{variable.status}</span></td>
                    <td>
                      <div className="provider-row-actions">
                        <button className="text-button" type="button" disabled={busyVariableId === variable.id} aria-pressed={revealed !== undefined} onClick={() => onReveal(variable)}>{busyVariableId === variable.id ? "Loading…" : revealed !== undefined ? "Mask" : "Show"}</button>
                        <button className="text-button" type="button" disabled={busyVariableId === variable.id} onClick={() => onCopy(variable)}>Copy</button>
                        <button className="text-button" type="button" onClick={() => onRotate(variable)}>Rotate</button>
                        <button className="text-button" type="button" onClick={() => onEdit(variable)}>Edit</button>
                        <button className="text-button text-danger" type="button" disabled={busyVariableId === variable.id} onClick={() => onDelete(variable)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : <EmptyState>{preset ? "All configured variables are covered by the checklist." : "No variables are configured for this provider."}</EmptyState>}
    </section>
  );
}

function effectiveStatus(provider: Provider): ProviderStatus {
  return provider.enabled ? provider.status : "DISABLED";
}

function variableTypeForPreset(schema: ProviderPresetVariable): ProviderVariableType {
  if (schema.is_secret && schema.key.endsWith("_TOKEN")) return "TOKEN";
  if (schema.key.endsWith("_API_KEY")) return "API_KEY";
  if (schema.key.endsWith("_SECRET")) return "PASSWORD";
  if (schema.key.endsWith("_ID") || schema.key.includes("_ID_")) return "ID";
  return "CONFIG";
}

function providerStatusClass(status: ProviderStatus) {
  if (status === "ACTIVE") return "status-live";
  if (status === "FAILED") return "status-critical";
  if (status === "DISABLED") return "status-paused";
  if (status === "RATE_LIMITED") return "status-warning";
  return "status-paused";
}

function variableStatusClass(status: ProviderVariableStatus) {
  if (status === "ACTIVE") return "status-live";
  if (status === "FAILED") return "status-critical";
  return "status-paused";
}

function severityClass(severity: NoyauSeverity) {
  if (severity === "CRITICAL") return "status-critical";
  if (severity === "WARNING") return "status-warning";
  return "status-paused";
}

function historyStatusClass(entry: ProviderHistoryEntry) {
  if (entry.action === "TEST_PASS") return "status-live";
  if (entry.action === "TEST_FAIL" || entry.status === "FAILED") return "status-critical";
  if (entry.status === "ROTATED") return "status-warning";
  return "status-paused";
}

function historyAction(entry: ProviderHistoryEntry) {
  if (entry.action === "TEST_PASS") return "Connection test passed";
  if (entry.action === "TEST_FAIL") return "Connection test failed";
  if (entry.action === "ENV_IMPORT") return "Environment import";
  return `${entry.var_key ? "Credential" : "Provider"} ${entry.action.toLowerCase()}`;
}

function slugFrom(value: string) {
  return value.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 128);
}

function formatTime(value: string | null) {
  if (!value) return "Never";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
