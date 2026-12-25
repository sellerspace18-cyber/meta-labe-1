"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { CollapsibleSection, CopyButton, DetailDrawer, EmptyState, ErrorMessage, Icon, InlineBarChart, LoadingSkeleton, NeumorphicModal, PageHeading, Panel, SubpageTabs, useToast } from "@/components/ui";
import { gatewayApi, providersApi } from "../api";
import { ConnectMetaCard } from "./ConnectMetaCard";
import type {
  NoyauEvent,
  NoyauSeverity,
  NoyauSummary,
  ConnectionPreset,
  ConnectionPresetField,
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
type ConnectionSaveStage = "" | "Saving connection and credentials...";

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

export function AdsConfigFeature({ section = "providers" }: { section?: "providers" | "variables" | "traffic" }) {
  const toast = useToast();
  const [providers, setProviders] = useState<Provider[]>([]);
  const [presets, setPresets] = useState<ProviderPreset[]>([]);
  const [connectionPresets, setConnectionPresets] = useState<ConnectionPreset[]>([]);
  const [summary, setSummary] = useState<NoyauSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [activeTab, setActiveTab] = useState<Tab>(section === "traffic" ? "traffic" : "providers");
  const [busyProviderId, setBusyProviderId] = useState<number | null>(null);
  const [busyVariableId, setBusyVariableId] = useState<number | null>(null);
  const [importing, setImporting] = useState(false);
  const [providerModalOpen, setProviderModalOpen] = useState(false);
  const [providerDraft, setProviderDraft] = useState<ProviderDraft>(EMPTY_PROVIDER_DRAFT);
  const [editingProviderId, setEditingProviderId] = useState<number | null>(null);
  const [customAuthVarKey, setCustomAuthVarKey] = useState(false);
  const [savingProvider, setSavingProvider] = useState(false);
  const [selectedConnectionPresetId, setSelectedConnectionPresetId] = useState<string | null>(null);
  const [connectionValues, setConnectionValues] = useState<Record<string, string>>({});
  const [revealedConnectionFields, setRevealedConnectionFields] = useState<Record<string, boolean>>({});
  const [connectionSaveStage, setConnectionSaveStage] = useState<ConnectionSaveStage>("");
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
  const [selectedTrafficLog, setSelectedTrafficLog] = useState<TrafficLogEntry | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([providersApi.list(), providersApi.presets(), providersApi.connectionPresets()])
      .then(([providerResult, presetResult, connectionPresetResult]) => {
        if (!active) return;
        setProviders(providerResult.providers);
        setPresets(presetResult.presets);
        setConnectionPresets(connectionPresetResult.presets);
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
    if (section === "traffic") void loadTraffic();
  }, [section]);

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
      toast.success(`Traffic rule updated for ${provider.provider_key}.`);
    } catch (requestError) {
      const message = messageFor(requestError, "The traffic rule could not be updated.");
      setError(message);
      toast.error(message);
    }
  }

  async function resetTrafficCircuit(providerKey: string) {
    if (!window.confirm(`Reset the open circuit for ${providerKey}?`)) return;
    setError("");
    try {
      await gatewayApi.resetCircuit(providerKey);
      await refreshTrafficSummary();
      setNotice(`Circuit reset for ${providerKey}.`);
      toast.success(`Circuit reset for ${providerKey}.`);
    } catch (requestError) {
      const message = messageFor(requestError, "The circuit could not be reset.");
      setError(message);
      toast.error(message);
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
    if (!window.confirm("Prune traffic logs older than 14 days?")) return;
    setError("");
    try {
      const result = await gatewayApi.pruneLogs(14);
      setNotice(`${result.deleted} traffic log rows pruned.`);
      toast.success(`${result.deleted} traffic log rows pruned.`);
      await confirmTrafficReload();
    } catch (requestError) {
      const message = messageFor(requestError, "Traffic logs could not be pruned.");
      setError(message);
      toast.error(message);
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
    setSelectedConnectionPresetId(null);
    setConnectionValues({});
    setRevealedConnectionFields({});
    setConnectionSaveStage("");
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
    setSelectedConnectionPresetId(null);
    setConnectionValues({});
    setRevealedConnectionFields({});
    setConnectionSaveStage("");
  }

  async function saveGuidedConnection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedConnectionPresetId) return;

    const values = Object.fromEntries(
      Object.entries(connectionValues).map(([key, value]) => [key, value.trim()]),
    );
    setSavingProvider(true);
    setConnectionSaveStage("Saving connection and credentials...");
    setError("");
    setNotice("");
    try {
      await providersApi.createGuided(selectedConnectionPresetId, values);
      closeProviderModal();
      setNotice("Connection saved and its credentials are stored securely.");
      toast.success("Connection saved. Its credentials are stored securely.");
      try {
        await refreshControlData();
      } catch (refreshError) {
        setError(`Connection saved, but the latest provider status could not be refreshed: ${messageFor(refreshError, "refresh failed.")}`);
      }
    } catch (requestError) {
      const message = messageFor(requestError, "The connection could not be saved.");
      setError(message);
      toast.error(message);
    } finally {
      setSavingProvider(false);
      setConnectionSaveStage("");
    }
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
      toast.success(editingProviderId === null ? "Provider saved." : "Provider updated.");
    } catch (requestError) {
      const message = messageFor(requestError, "The provider could not be saved.");
      setError(message);
      toast.error(message);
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
      toast.success("Provider configuration imported.");
    } catch (requestError) {
      const message = messageFor(requestError, "Providers could not be imported.");
      setError(message);
      toast.error(message);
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
      if (result.last_test_status === "PASS") {
        setNotice(`Connection test passed for ${provider.name}.`);
        toast.success(`Connection test passed for ${provider.name}.`);
      } else {
        const message = result.last_error || `Connection test failed for ${provider.name}.`;
        setError(message);
        toast.error(message);
      }
    } catch (requestError) {
      const requestMessage = messageFor(requestError, "The provider connection test failed.");
      setError(requestMessage);
      toast.error(requestMessage);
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
      toast.success("Provider deleted.");
    } catch (requestError) {
      const message = messageFor(requestError, "The provider could not be deleted.");
      setError(message);
      toast.error(message);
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
      toast.success(`Provider ${provider.enabled ? "disabled" : "enabled"}.`);
    } catch (requestError) {
      const message = messageFor(requestError, `The provider could not be ${action}d.`);
      setError(message);
      toast.error(message);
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
      toast.success(editingVariableId === null ? "Variable saved." : "Variable updated.");
    } catch (requestError) {
      const message = messageFor(requestError, "The provider variable could not be saved.");
      setError(message);
      toast.error(message);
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
      toast.success("Variable deleted.");
    } catch (requestError) {
      const message = messageFor(requestError, "The provider variable could not be deleted.");
      setError(message);
      toast.error(message);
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
      toast.success("Variable rotated.");
      closeRotateModal();
    } catch (requestError) {
      const message = messageFor(requestError, "The provider variable could not be rotated.");
      setError(message);
      toast.error(message);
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
  const selectedConnectionPreset = connectionPresets.find(
    (preset) => preset.id === selectedConnectionPresetId,
  ) ?? null;
  const renderConnectionField = (field: ConnectionPresetField) => (
    <label className="field guided-connection-field" key={field.key}>
      <span>{field.label}</span>
      <span className="guided-connection-input">
        {field.input_type === "select" ? (
          <select
            required={field.required}
            value={connectionValues[field.key] ?? field.default_value ?? ""}
            onChange={(event) => setConnectionValues((current) => ({ ...current, [field.key]: event.target.value }))}
          >
            {(field.options ?? []).map((option) => (
              <option value={option.value} key={option.value}>{option.label}</option>
            ))}
          </select>
        ) : (
          <input
            required={field.required}
            type={field.secret
              ? revealedConnectionFields[field.key] ? "text" : "password"
              : field.input_type ?? "text"}
            inputMode={field.var_type === "ID" && !field.key.includes("workspace") ? "numeric" : undefined}
            autoComplete={field.secret ? "new-password" : "off"}
            maxLength={8192}
            placeholder={field.placeholder}
            value={connectionValues[field.key] ?? field.default_value ?? ""}
            onChange={(event) => setConnectionValues((current) => ({ ...current, [field.key]: event.target.value }))}
          />
        )}
        {field.secret && (
          <button
            className="guided-connection-reveal"
            type="button"
            aria-label={revealedConnectionFields[field.key] ? `Hide ${field.label}` : `Show ${field.label}`}
            title={revealedConnectionFields[field.key] ? "Hide value" : "Show value"}
            onClick={() => setRevealedConnectionFields((current) => ({ ...current, [field.key]: !current[field.key] }))}
          >
            <Icon name={revealedConnectionFields[field.key] ? "eye-slash" : "eye"} />
          </button>
        )}
      </span>
      {(field.helper || field.description) && (
        <small className="guided-connection-help">{field.helper ?? field.description}</small>
      )}
    </label>
  );

  return (
    <>
      <PageHeading
        eyebrow="NOYAU CONTROL CENTER"
        title={section === "variables" ? "Variables & Keys" : section === "traffic" ? "Traffic & Shield" : "Providers"}
        description={section === "variables"
          ? "Review and update registered credentials with secret values masked by default."
          : section === "traffic"
            ? "Control provider limits and review real request activity."
            : "Manage provider connections, credentials, and access status."}
      />
      <SubpageTabs tabs={[
        { label: "Providers", href: "/ads-configuration", icon: "plug" },
        { label: "Variables & Keys", href: "/ads-configuration/variables", icon: "key" },
        { label: "Traffic & Shield", href: "/ads-configuration/traffic", icon: "shield-halved" },
        { label: "System Health", href: "/ads-configuration/health", icon: "heart-pulse" },
      ]} />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}

      {section === "providers" && <Panel
        title="Provider overview"
        description="A quick view of configured provider connections and current status."
        action={<button className="button button-secondary" type="button" onClick={() => void refreshHealth()}><Icon name="rotate" /> Refresh</button>}
      >
        <div className="noyau-kpi-grid">
          <Kpi label="Total Providers" value={summary?.total_providers} risk="neutral" />
          <Kpi label="Active" value={summary?.active_providers} risk="good" />
          <Kpi label="Failed" value={summary?.failed_providers} risk="critical" />
          <Kpi label="Rate-Limited" value={summary?.rate_limited_providers} risk="warning" />
        </div>
      </Panel>}

      {section === "providers" && <div className="noyau-tabs" role="tablist" aria-label="Noyau control center sections">
        <button className={`noyau-tab ${activeTab === "providers" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "providers"} onClick={() => openTab("providers")}>Providers &amp; Credentials</button>
        <button className={`noyau-tab ${activeTab === "events" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "events"} onClick={() => openTab("events")}><Icon name="triangle-exclamation" /> Error &amp; Risk Logs</button>
        <button className={`noyau-tab ${activeTab === "history" ? "active" : ""}`} type="button" role="tab" aria-selected={activeTab === "history"} onClick={() => openTab("history")}><Icon name="clock-rotate-left" /> Global History</button>
      </div>}

      {section === "providers" && activeTab === "providers" && (
        <Panel
          title="Providers & Credentials"
          action={(
            <div className="provider-top-actions">
              <ConnectMetaCard onSaved={refreshControlData} />
              <button className="button button-secondary" type="button" disabled={importing} onClick={() => void importFromEnv()}>
                {importing ? "Importing…" : "Import from .env"}
              </button>
              <button className="button button-primary" type="button" onClick={openCreateProvider}>+ Add Provider</button>
            </div>
          )}
        >
          {loading ? <LoadingSkeleton rows={5} /> : providers.length ? (
            <div className="provider-card-grid">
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
            </div>
          ) : <EmptyState>No providers are configured. Add a provider or import from the server environment.</EmptyState>}
        </Panel>
      )}

      {section === "variables" && (
        <Panel title="Variables & Keys" description="Select a provider to view masked values and manage its credentials.">
          <label className="field variable-provider-select">
            <span>Provider</span>
            <select
              value={expandedProviderId ?? ""}
              onChange={(event) => {
                const providerId = Number(event.target.value);
                if (!providerId) {
                  setExpandedProviderId(null);
                  return;
                }
                setExpandedProviderId(providerId);
                setVariablesLoading(true);
                setRevealedVariables({});
                void refreshVariables(providerId)
                  .catch((requestError: unknown) => setError(messageFor(requestError, "Provider variables could not be loaded.")))
                  .finally(() => setVariablesLoading(false));
              }}
            >
              <option value="">Choose a provider</option>
              {providers.map((provider) => <option value={provider.id} key={provider.id}>{provider.name}</option>)}
            </select>
          </label>
          {expandedProvider ? (
            <VariableDetails
              provider={expandedProvider}
              preset={presets.find((preset) => preset.slug === expandedProvider.slug)}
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
          ) : <EmptyState>Select a provider to inspect its registered variables.</EmptyState>}
        </Panel>
      )}

      {section === "providers" && activeTab === "events" && (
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
                      <td className="noyau-message-cell">{item.message} <CopyButton value={item.message} label="Copy log" /></td>
                      <td>{formatTime(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <EmptyState>{eventsLoaded ? "No events match the confirmed filters." : "No Noyau events are recorded."}</EmptyState>}
        </Panel>
      )}

      {section === "traffic" && activeTab === "traffic" && (
        <Panel
          title="Traffic & Shield"
          action={<button className="button button-secondary" type="button" onClick={() => void loadTraffic()} disabled={trafficLoading}>Refresh</button>}
        >
          {trafficLoading ? <LoadingSkeleton rows={4} /> : (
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

              {trafficLogs.length > 0 && <InlineBarChart
                title="Requests by provider"
                description="Counts grouped from the currently loaded traffic log records."
                items={Array.from(trafficLogs.reduce((counts, log) => counts.set(log.provider_key, (counts.get(log.provider_key) ?? 0) + 1), new Map<string, number>()),
                  ([label, value]) => ({ label, value }))}
              />}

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
                <button className="button button-primary" type="submit" disabled={trafficLogsLoading}>{trafficLogsLoading ? <><Icon name="spinner" className="fa-spin" /> Processing…</> : <><Icon name="filter" /> Confirm Filters</>}</button>
                <button className="button button-secondary" type="button" onClick={() => void pruneTrafficLogs()}><Icon name="trash-can" /> Prune 14d+ Logs</button>
              </form>

              <CollapsibleSection title="Traffic logs" description="Request details and errors" >
                {trafficLogsLoading ? <LoadingSkeleton rows={5} /> : trafficLogs.length ? (
                  <div className="table-wrap">
                    <table className="noyau-data-table">
                      <thead><tr><th>Provider</th><th>Account / Session</th><th>Direction</th><th>Operation</th><th>Status</th><th>HTTP</th><th>Latency</th><th>Error</th><th>Timestamp</th><th>Details</th></tr></thead>
                      <tbody>
                        {trafficLogs.map((log) => (
                          <tr key={log.id}>
                            <td>{log.provider_key} <CopyButton value={log.provider_key} label="Copy key" /></td>
                            <td>{log.account_or_session || "—"}{log.account_or_session && <CopyButton value={log.account_or_session} label="Copy ID" />}</td>
                            <td>{log.direction}</td>
                            <td>{log.operation}</td>
                            <td><span className={`status-tag ${log.success ? "status-active" : "status-failed"}`}>{log.success ? "SUCCESS" : "ERROR"}</span></td>
                            <td>{log.http_status ?? "—"}</td>
                            <td>{log.latency_ms ?? "—"} ms</td>
                            <td className="noyau-message-cell">{log.error_code || log.error_summary || "—"}{(log.error_code || log.error_summary) && <CopyButton value={log.error_summary || log.error_code || ""} label="Copy error" />}</td>
                            <td>{formatTime(log.created_at)}</td>
                            <td><button className="text-button" type="button" onClick={() => setSelectedTrafficLog(log)}><Icon name="arrow-up-right-from-square" /> Inspect</button></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : <EmptyState>{trafficLoaded ? "No traffic logs match the selected filters." : "No traffic logs are recorded."}</EmptyState>}
              </CollapsibleSection>
            </>
          )}
        </Panel>
      )}

      {section === "providers" && activeTab === "history" && (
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

      <DetailDrawer
        title="Traffic log details"
        open={Boolean(selectedTrafficLog)}
        onOpenChange={(open) => { if (!open) setSelectedTrafficLog(null); }}
      >
        {selectedTrafficLog && (
          <dl className="detail-list">
            <div><dt>Provider</dt><dd>{selectedTrafficLog.provider_key}</dd></div>
            <div><dt>Account / session</dt><dd>{selectedTrafficLog.account_or_session || "—"}</dd></div>
            <div><dt>Direction</dt><dd>{selectedTrafficLog.direction}</dd></div>
            <div><dt>Operation</dt><dd>{selectedTrafficLog.operation}</dd></div>
            <div><dt>Status</dt><dd>{selectedTrafficLog.success ? "Success" : "Error"}</dd></div>
            <div><dt>HTTP status</dt><dd>{selectedTrafficLog.http_status ?? "—"}</dd></div>
            <div><dt>Latency</dt><dd>{selectedTrafficLog.latency_ms == null ? "—" : `${selectedTrafficLog.latency_ms} ms`}</dd></div>
            <div><dt>Error code</dt><dd>{selectedTrafficLog.error_code || "—"}</dd></div>
            <div><dt>Error detail</dt><dd>{selectedTrafficLog.error_summary || "—"}</dd></div>
            <div><dt>Reported</dt><dd>{formatTime(selectedTrafficLog.created_at)}</dd></div>
          </dl>
        )}
      </DetailDrawer>

      {providerModalOpen && (
        <NeumorphicModal
          title={editingProviderId === null ? "Add Connection" : "Edit Provider"}
          description={editingProviderId === null
            ? "Follow a few simple steps to connect a service."
            : "Configure the provider connection and its authentication method."}
          onClose={() => { if (!savingProvider) closeProviderModal(); }}
          className={`provider-modal ${editingProviderId === null ? "guided-connection-modal" : ""}`}
        >
          {error && <ErrorMessage>{error}</ErrorMessage>}
          {editingProviderId === null ? (
            <div className="guided-connection">
              {!selectedConnectionPreset ? (
                <section aria-labelledby="guided-connection-heading">
                  <p className="guided-connection-step">Step 1 of 2</p>
                  <h3 id="guided-connection-heading">What do you want to connect?</h3>
                  <p className="guided-connection-intro">Choose a preset. Technical settings are filled in for you and can be reviewed under Advanced (Optional).</p>
                  {(["META", "AI", "CUSTOM"] as const).map((family) => {
                    const familyPresets = connectionPresets.filter((preset) => preset.family === family);
                    if (!familyPresets.length) return null;
                    return (
                      <section className="guided-connection-family" key={family} aria-label={`${family} connection presets`}>
                        <h4>{family === "META" ? "Meta connections" : family === "AI" ? "AI providers" : "Other services"}</h4>
                        {family === "META" && (
                          <p className="guided-connection-intro">Meta hierarchy: Profile → Business → Ad Account → Page → WhatsApp Cloud.</p>
                        )}
                        <div className="guided-connection-cards">
                          {familyPresets.map((preset) => (
                            <button
                              key={preset.id}
                              className="guided-connection-card"
                              type="button"
                              onClick={() => {
                                setSelectedConnectionPresetId(preset.id);
                                setConnectionValues(Object.fromEntries(
                                  preset.fields
                                    .filter((field) => field.default_value)
                                    .map((field) => [field.key, field.default_value ?? ""]),
                                ));
                                setRevealedConnectionFields({});
                                setError("");
                              }}
                            >
                              <Icon name={preset.icon} type={preset.icon_type} />
                              <span><strong>{preset.title}</strong><small>{preset.description}</small></span>
                              <Icon name="chevron-right" />
                            </button>
                          ))}
                        </div>
                      </section>
                    );
                  })}
                </section>
              ) : (
                <form className="guided-connection-form" onSubmit={(event) => void saveGuidedConnection(event)}>
                  <div className="guided-connection-step-heading">
                    <div>
                      <p className="guided-connection-step">Step 2 of 2</p>
                      <h3>Connect {selectedConnectionPreset.title}</h3>
                    </div>
                    <button className="text-button" type="button" disabled={savingProvider} onClick={() => { setSelectedConnectionPresetId(null); setError(""); }}>
                      <Icon name="arrow-left" /> Choose another
                    </button>
                  </div>

                  {selectedConnectionPreset.fields
                    .filter((field) => !field.advanced)
                    .map(renderConnectionField)}
                  <details className="guided-connection-advanced">
                    <summary>Advanced (Optional)</summary>
                    <div className="guided-connection-advanced-fields">
                      {selectedConnectionPreset.fields
                        .filter((field) => field.advanced)
                        .map(renderConnectionField)}
                      <dl className="guided-connection-settings">
                        <div><dt>Base URL</dt><dd><code>{connectionPresetBaseUrl(selectedConnectionPreset, connectionValues)}</code></dd></div>
                        <div><dt>Authentication</dt><dd>{connectionPresetAuth(selectedConnectionPreset, connectionValues)}</dd></div>
                        <div><dt>Headers</dt><dd><code>{connectionPresetHeaders(selectedConnectionPreset, connectionValues)}</code></dd></div>
                        <div><dt>Test Endpoint</dt><dd><code>{connectionPresetEndpoint(selectedConnectionPreset, connectionValues)}</code></dd></div>
                      </dl>
                    </div>
                  </details>

                  {connectionSaveStage && <p className="guided-connection-saving" role="status"><Icon name="spinner" className="fa-spin" /> {connectionSaveStage}</p>}
                  <div className="provider-form-actions">
                    <button className="button button-secondary" type="button" disabled={savingProvider} onClick={closeProviderModal}>Cancel</button>
                    <button className="button button-primary" type="submit" disabled={savingProvider}>
                      {savingProvider ? connectionSaveStage || "Saving..." : "Save Connection"}
                    </button>
                  </div>
                </form>
              )}
            </div>
          ) : (
            <form className="provider-form" onSubmit={(event) => void saveProvider(event)}>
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
          )}
        </NeumorphicModal>
      )}

      {variableModalOpen && expandedProvider && (
        <NeumorphicModal
          title={editingVariableId === null ? "Add Variable" : "Edit Variable"}
          description={`Manage a masked credential for ${expandedProvider.name}.`}
          onClose={closeVariableModal}
          className="provider-modal provider-variable-modal"
        >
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
        </NeumorphicModal>
      )}

      {rotationTarget && expandedProvider && (
        <NeumorphicModal
          title="Rotate Credential"
          description={`Replace a secret for ${expandedProvider.name}.`}
          onClose={closeRotateModal}
          className="provider-modal provider-variable-modal"
        >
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
        </NeumorphicModal>
      )}
    </>
  );
}

export function Kpi({ label, value, risk }: { label: string; value: number | undefined; risk: "neutral" | "good" | "critical" | "warning" | "muted" }) {
  const icon = label === "Total Providers" ? "server"
    : label === "Active" ? "circle-check"
      : label === "Failed" ? "circle-exclamation"
        : "gauge-high";
  return (
    <article className={`noyau-kpi noyau-risk-${risk}`}>
      <span><Icon name={icon} /> {label}</span>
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
  const capabilityLabels: Record<string, string> = {
    ai_chat: "AI Chat",
    meta_ads_read: "Meta Ads",
    meta_pages: "Meta Pages",
    whatsapp_cloud: "WhatsApp Cloud",
    custom_http: "Custom API",
  };
  const categoryIcon: Record<ProviderCategory, string> = {
    META: "bullhorn",
    AI: "brain",
    MESSAGING: "comments",
    ANALYTICS: "chart-line",
    CUSTOM: "plug",
  };
  const statusIcon = status === "ACTIVE" ? "circle-check"
    : status === "FAILED" ? "circle-exclamation"
      : status === "RATE_LIMITED" ? "gauge-high"
        : status === "DISABLED" ? "circle-minus"
          : "circle-question";
  return (
    <article className={`provider-card ${expanded ? "is-expanded" : ""}`}>
      <header className="provider-card-header">
        <span className="provider-brand-icon"><Icon name={categoryIcon[provider.category]} /></span>
        <div className="provider-card-title">
          <h3>{provider.name}</h3>
          <span>{provider.category.toLowerCase()} provider</span>
        </div>
        <span className={`status-tag ${providerStatusClass(status)}`}><Icon name={statusIcon} /> {status.replaceAll("_", " ")}</span>
      </header>
      <p className="provider-card-description">{provider.description || "No provider description has been added."}</p>
      {provider.capabilities?.length > 0 && (
        <div className="provider-capability-list" aria-label="Where this connection can be used">
          <span>Usable in</span>
          {provider.capabilities.map((capability) => (
            <span className="provider-capability-badge" key={capability}>
              {capabilityLabels[capability] ?? capability.replaceAll("_", " ")}
            </span>
          ))}
        </div>
      )}
      <dl className="provider-card-meta">
        <div><dt>Endpoint</dt><dd>{provider.base_url || "—"}</dd></div>
        <div><dt>Connection</dt><dd>{provider.last_tested_at ? formatTime(provider.last_tested_at) : "Not tested"}</dd></div>
      </dl>
      <details className="provider-technical-details">
        <summary><Icon name="circle-info" /> Technical details</summary>
        <p>Provider ID {provider.id} <CopyButton value={String(provider.id)} /></p>
        <p>Provider key {provider.slug} <CopyButton value={provider.slug} /></p>
      </details>
      <div className="provider-card-actions">
        <button className="button button-secondary" type="button" aria-expanded={expanded} onClick={onToggleVariables}><Icon name={expanded ? "eye-slash" : "key"} /> {expanded ? "Hide keys" : `Manage keys${provider.variables ? ` (${provider.variables.length})` : ""}`}</button>
        <button className="button button-secondary" type="button" disabled={busyProvider || !provider.enabled} onClick={onTest}>{busyProvider ? <><Icon name="spinner" className="fa-spin" /> Testing…</> : <><Icon name="plug" /> Test Connection</>}</button>
        <button className="button button-secondary" type="button" onClick={onHistory}><Icon name="clock-rotate-left" /> History</button>
        <button className="button button-secondary" type="button" onClick={onEdit}><Icon name="pen" /> Edit</button>
        <button className="button button-danger" type="button" disabled={busyProvider} onClick={onDelete}><Icon name="trash-can" /> Delete</button>
        <button className="button button-secondary" type="button" disabled={busyProvider} aria-pressed={provider.enabled} onClick={onToggle}><Icon name={provider.enabled ? "pause" : "play"} /> {provider.enabled ? "Disable" : "Enable"}</button>
      </div>
      {expanded && <div className="provider-card-variables">{children}</div>}
    </article>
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
      {loading ? <LoadingSkeleton rows={3} /> : additionalVariables.length ? (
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

function connectionPresetBaseUrl(
  preset: ConnectionPreset,
  values: Record<string, string>,
) {
  if (preset.id === "custom-api") return values.base_url?.trim() || "https://api.example.com";
  if (preset.id === "qwen-dashscope") {
    const region = preset.fields.find((field) => field.key === "region")
      ?.options?.find((option) => option.value === values.region);
    return values.custom_base_url?.trim() || region?.base_url || preset.base_url;
  }
  if (preset.id.startsWith("meta-") || preset.id === "whatsapp-cloud-api") {
    const version = values.api_version?.trim() || "v26.0";
    return `https://graph.facebook.com/${version.replace(/^\/+/, "")}`;
  }
  return preset.base_url;
}

function connectionPresetAuth(
  preset: ConnectionPreset,
  values: Record<string, string>,
) {
  if (preset.id === "custom-api") {
    return (values.auth_method || "BEARER_HEADER").replaceAll("_", " ");
  }
  return preset.auth_method.replaceAll("_", " ");
}

function connectionPresetHeaders(
  preset: ConnectionPreset,
  values: Record<string, string>,
) {
  const authMethod = preset.id === "custom-api"
    ? values.auth_method || "BEARER_HEADER"
    : preset.id === "anthropic-claude"
      ? values.anthropic_auth_method || preset.auth_method
    : preset.auth_method;
  const authName = preset.id === "custom-api"
    ? values.auth_param_name || "Authorization"
    : preset.id === "anthropic-claude" && authMethod === "BEARER_HEADER"
      ? "Authorization"
    : preset.auth_param_name;
  const authHeader = authMethod === "BEARER_HEADER"
    ? `${authName}: Bearer <API Key>`
    : authMethod === "CUSTOM_HEADER"
      ? `${authName}: <API Key>`
      : authMethod === "QUERY_PARAM"
        ? `Query parameter: ${authName}`
        : "None";
  if (preset.id !== "anthropic-claude") return authHeader;
  const version = values.anthropic_version || "2026-10-21";
  return `${authHeader}; anthropic-version: ${version}${values.anthropic_workspace_id ? "; anthropic-workspace-id: <Workspace ID>" : ""}`;
}

function connectionPresetEndpoint(
  preset: ConnectionPreset,
  values: Record<string, string>,
) {
  const endpoint = preset.id === "custom-api"
    ? values.test_endpoint?.trim() || ""
    : preset.test_endpoint;
  return endpoint.replace(/\{([^}]+)\}/g, (_match, key: string) => values[key] || `{${key}}`);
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
