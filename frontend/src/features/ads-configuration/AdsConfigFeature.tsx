"use client";

import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorMessage, PageHeading, Panel } from "@/components/ui";
import { providersApi } from "./api";
import type {
  Provider,
  ProviderAuthMethod,
  ProviderCategory,
  ProviderDraft,
  ProviderHistoryEntry,
  ProviderStatus,
  ProviderVariable,
  ProviderVariableDraft,
  ProviderVariableStatus,
  ProviderVariableType,
} from "./types";

const EMPTY_PROVIDER_DRAFT: ProviderDraft = {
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
};

const CATEGORIES: ProviderCategory[] = ["META", "AI", "MESSAGING", "ANALYTICS", "CUSTOM"];
const STATUSES: ProviderStatus[] = ["ACTIVE", "UNTESTED", "FAILED", "RATE_LIMITED", "DISABLED"];
const AUTH_METHODS: ProviderAuthMethod[] = [
  "BEARER_HEADER",
  "QUERY_PARAM",
  "CUSTOM_HEADER",
  "NONE",
];
const VARIABLE_TYPES: ProviderVariableType[] = ["TOKEN", "API_KEY", "PASSWORD", "ID", "CONFIG"];
const VARIABLE_STATUSES: ProviderVariableStatus[] = ["ACTIVE", "FAILED", "ROTATED"];

export function AdsConfigFeature() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyProviderId, setBusyProviderId] = useState<number | null>(null);
  const [busyVariableId, setBusyVariableId] = useState<number | null>(null);
  const [importing, setImporting] = useState(false);
  const [providerModalOpen, setProviderModalOpen] = useState(false);
  const [providerDraft, setProviderDraft] = useState<ProviderDraft>(EMPTY_PROVIDER_DRAFT);
  const [editingProviderId, setEditingProviderId] = useState<number | null>(null);
  const [savingProvider, setSavingProvider] = useState(false);
  const [selectedProviderId, setSelectedProviderId] = useState<number | null>(null);
  const [variablesLoading, setVariablesLoading] = useState(false);
  const [variableModalOpen, setVariableModalOpen] = useState(false);
  const [variableDraft, setVariableDraft] = useState<ProviderVariableDraft>(EMPTY_VARIABLE_DRAFT);
  const [editingVariableId, setEditingVariableId] = useState<number | null>(null);
  const [savingVariable, setSavingVariable] = useState(false);
  const [revealedVariables, setRevealedVariables] = useState<Record<number, string>>({});
  const [historyTarget, setHistoryTarget] = useState<{ id: number; name: string } | null>(null);
  const [history, setHistory] = useState<ProviderHistoryEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState<ProviderCategory | "">("");
  const [statusFilter, setStatusFilter] = useState<ProviderStatus | "">("");
  const [appliedCategory, setAppliedCategory] = useState<ProviderCategory | "">("");
  const [appliedStatus, setAppliedStatus] = useState<ProviderStatus | "">("");

  useEffect(() => {
    let active = true;
    providersApi.list()
      .then((result) => {
        if (active) setProviders(result.providers);
      })
      .catch((requestError: unknown) => {
        if (active) setError(messageFor(requestError, "Providers could not be loaded."));
      })
      .finally(() => {
        if (active) setLoading(false);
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

  const selectedProvider = providers.find((provider) => provider.id === selectedProviderId) ?? null;
  const visibleProviders = providers.filter((provider) => (
    (!appliedCategory || provider.category === appliedCategory)
    && (!appliedStatus || effectiveStatus(provider) === appliedStatus)
  ));

  async function refreshProviders() {
    const result = await providersApi.list();
    setProviders(result.providers);
  }

  async function refreshVariables(providerId: number) {
    const result = await providersApi.variables(providerId);
    setProviders((current) => current.map((provider) => (
      provider.id === providerId ? { ...provider, variables: result.variables } : provider
    )));
  }

  function openCreateProvider() {
    setProviderDraft(EMPTY_PROVIDER_DRAFT);
    setEditingProviderId(null);
    setProviderModalOpen(true);
    setError("");
  }

  function openEditProvider(provider: Provider) {
    setProviderDraft({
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
    setEditingProviderId(provider.id);
    setProviderModalOpen(true);
    setError("");
  }

  function closeProviderModal() {
    setProviderModalOpen(false);
    setEditingProviderId(null);
    setProviderDraft(EMPTY_PROVIDER_DRAFT);
  }

  async function saveProvider(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const slug = slugFrom(providerDraft.name);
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
      await refreshProviders();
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
      setNotice(`Connection test completed for ${provider.name}.`);
    } catch (requestError) {
      const requestMessage = messageFor(requestError, "The provider connection test failed.");
      setError(requestMessage);
      try {
        await refreshProviders();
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
      if (selectedProviderId === provider.id) setSelectedProviderId(null);
      setNotice("Provider deleted.");
    } catch (requestError) {
      setError(messageFor(requestError, "The provider could not be deleted."));
    } finally {
      setBusyProviderId(null);
    }
  }

  async function toggleVariables(provider: Provider) {
    if (selectedProviderId === provider.id) {
      setSelectedProviderId(null);
      setRevealedVariables({});
      return;
    }
    setSelectedProviderId(provider.id);
    setVariablesLoading(true);
    setError("");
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
    if (!selectedProvider) return;
    setSavingVariable(true);
    setError("");
    setNotice("");
    const { value, status, ...details } = variableDraft;
    const values = { ...details, description: details.description.trim() };
    try {
      if (editingVariableId === null) {
        await providersApi.createVariable(selectedProvider.id, { ...values, value });
        setNotice("Variable saved.");
      } else {
        await providersApi.updateVariable(
          selectedProvider.id,
          editingVariableId,
          { ...values, ...(value ? { value } : {}), ...(status ? { status } : {}) },
        );
        setNotice("Variable updated.");
      }
      await refreshVariables(selectedProvider.id);
      setRevealedVariables({});
      closeVariableModal();
    } catch (requestError) {
      setError(messageFor(requestError, "The provider variable could not be saved."));
    } finally {
      setSavingVariable(false);
    }
  }

  async function toggleVariableReveal(variable: ProviderVariable) {
    if (!selectedProvider) return;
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
      const result = await providersApi.revealVariable(selectedProvider.id, variable.id);
      setRevealedVariables((current) => ({ ...current, [variable.id]: result.value }));
    } catch (requestError) {
      setError(messageFor(requestError, "The provider variable could not be revealed."));
    } finally {
      setBusyVariableId(null);
    }
  }

  async function deleteVariable(variable: ProviderVariable) {
    if (!selectedProvider || !window.confirm(`Delete variable "${variable.var_key}"?`)) return;
    setBusyVariableId(variable.id);
    setError("");
    setNotice("");
    try {
      await providersApi.removeVariable(selectedProvider.id, variable.id);
      await refreshVariables(selectedProvider.id);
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

  async function copyRevealedValue(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice("Revealed value copied.");
    } catch {
      setError("The value could not be copied to the clipboard.");
    }
  }

  async function openHistory(provider: Provider) {
    setHistoryTarget({ id: provider.id, name: provider.name });
    setHistory([]);
    setHistoryLoading(true);
    setError("");
    try {
      const result = await providersApi.history(provider.id);
      setHistory(result.history);
    } catch (requestError) {
      setHistoryTarget(null);
      setError(messageFor(requestError, "Provider history could not be loaded."));
    } finally {
      setHistoryLoading(false);
    }
  }

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAppliedCategory(categoryFilter);
    setAppliedStatus(statusFilter);
  }

  return (
    <>
      <PageHeading
        eyebrow="EXTERNAL PROVIDERS"
        title="Providers Control Center"
        description="Manage external integrations, credentials, connection status, and provider change history."
      />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {notice && <p className="success-message" role="status">{notice}</p>}

      <Panel
        title="External Providers"
        action={(
          <div className="provider-top-actions">
            <button className="button button-secondary" type="button" disabled={importing} onClick={() => void importFromEnv()}>
              {importing ? "Importing…" : "Import from .env"}
            </button>
            <button className="button button-primary" type="button" onClick={openCreateProvider}>+ Add Provider</button>
          </div>
        )}
      >
        <form className="provider-filter-form" onSubmit={applyFilters}>
          <label className="field">
            <span>Category</span>
            <select value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value as ProviderCategory | "")}>
              <option value="">All categories</option>
              {CATEGORIES.map((category) => <option key={category} value={category}>{category}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Status</span>
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as ProviderStatus | "")}>
              <option value="">All statuses</option>
              {STATUSES.map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}
            </select>
          </label>
          <button className="button button-secondary" type="submit">Confirm filters</button>
        </form>

        {loading ? <EmptyState>Loading providers…</EmptyState> : visibleProviders.length ? (
          <div className="table-wrap provider-table-wrap">
            <table className="provider-table">
              <thead>
                <tr>
                  <th>Provider</th>
                  <th>Description &amp; Job</th>
                  <th>Base URL / Test Endpoint</th>
                  <th>Status</th>
                  <th>Variables</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {visibleProviders.map((provider) => (
                  <tr key={provider.id}>
                    <td>
                      <strong>{provider.name}</strong>
                      <span className="provider-category-badge">{provider.category}</span>
                    </td>
                    <td>
                      <span>{provider.description || "—"}</span>
                      <small>{provider.job || "No job specified"}</small>
                    </td>
                    <td>
                      <span className="provider-url">{provider.base_url || "—"}</span>
                      <small>{provider.test_endpoint || "No test endpoint"}</small>
                    </td>
                    <td>
                      <span className={`status-tag ${providerStatusClass(effectiveStatus(provider))}`}>
                        {effectiveStatus(provider).replaceAll("_", " ")}
                      </span>
                      <small>Tested: {formatTime(provider.last_tested_at)}</small>
                      {provider.last_error && <small className="provider-error-note">Last error: {safeLastError(provider.last_error)}</small>}
                    </td>
                    <td>{provider.variables?.length ?? 0}</td>
                    <td>
                      <div className="provider-row-actions">
                        <button className="text-button" type="button" disabled={busyProviderId === provider.id || !provider.enabled} onClick={() => void testProvider(provider)}>
                          {busyProviderId === provider.id ? "Testing…" : "Test Connection"}
                        </button>
                        <button className="text-button" type="button" aria-expanded={selectedProviderId === provider.id} onClick={() => void toggleVariables(provider)}>
                          Variables
                        </button>
                        <button className="text-button" type="button" onClick={() => void openHistory(provider)}>History</button>
                        <button className="text-button" type="button" onClick={() => openEditProvider(provider)}>Edit</button>
                        <button className="text-button text-danger" type="button" disabled={busyProviderId === provider.id} onClick={() => void deleteProvider(provider)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState>{providers.length ? "No providers match the confirmed filters." : "No external providers are configured. Add one or import from the server environment."}</EmptyState>}
      </Panel>

      {selectedProvider && (
        <Panel
          title={`${selectedProvider.name} · Variables`}
          action={<button className="button button-secondary" type="button" onClick={openCreateVariable}>+ Add Variable</button>}
        >
          {variablesLoading ? <EmptyState>Loading provider variables…</EmptyState> : selectedProvider.variables.length ? (
            <div className="table-wrap provider-table-wrap">
              <table className="provider-table provider-variable-table">
                <thead>
                  <tr><th>Variable</th><th>Type</th><th>Description</th><th>Value</th><th>Status</th><th>Actions</th></tr>
                </thead>
                <tbody>
                  {selectedProvider.variables.map((variable) => {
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
                            <button className="text-button" type="button" disabled={busyVariableId === variable.id} aria-pressed={revealed !== undefined} onClick={() => void toggleVariableReveal(variable)}>
                              {busyVariableId === variable.id ? "Loading…" : revealed !== undefined ? "Mask" : "Show"}
                            </button>
                            {revealed !== undefined && <button className="text-button" type="button" onClick={() => void copyRevealedValue(revealed)}>Copy</button>}
                            <button className="text-button" type="button" onClick={() => openEditVariable(variable)}>Edit</button>
                            <button className="text-button text-danger" type="button" disabled={busyVariableId === variable.id} onClick={() => void deleteVariable(variable)}>Delete</button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : <EmptyState>No variables are configured for this provider.</EmptyState>}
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
              <label className="field"><span>Provider name</span><input required maxLength={255} value={providerDraft.name} onChange={(event) => setProviderDraft((current) => ({ ...current, name: event.target.value }))} /></label>
              <label className="field"><span>Category</span><select value={providerDraft.category} onChange={(event) => setProviderDraft((current) => ({ ...current, category: event.target.value as ProviderCategory }))}>{CATEGORIES.map((category) => <option key={category} value={category}>{category}</option>)}</select></label>
              <label className="field"><span>Description</span><input value={providerDraft.description} onChange={(event) => setProviderDraft((current) => ({ ...current, description: event.target.value }))} /></label>
              <label className="field"><span>Job</span><input maxLength={255} value={providerDraft.job} onChange={(event) => setProviderDraft((current) => ({ ...current, job: event.target.value }))} /></label>
              <label className="field"><span>Base URL</span><input maxLength={2000} type="url" value={providerDraft.base_url} onChange={(event) => setProviderDraft((current) => ({ ...current, base_url: event.target.value }))} /></label>
              <label className="field"><span>Test endpoint</span><input maxLength={255} value={providerDraft.test_endpoint} onChange={(event) => setProviderDraft((current) => ({ ...current, test_endpoint: event.target.value }))} /></label>
              <label className="field"><span>Auth method</span><select value={providerDraft.auth_method} onChange={(event) => setProviderDraft((current) => ({ ...current, auth_method: event.target.value as ProviderAuthMethod }))}>{AUTH_METHODS.map((method) => <option key={method} value={method}>{method.replaceAll("_", " ")}</option>)}</select></label>
              <label className="field"><span>Auth parameter name</span><input maxLength={128} value={providerDraft.auth_param_name} onChange={(event) => setProviderDraft((current) => ({ ...current, auth_param_name: event.target.value }))} /></label>
              <label className="field"><span>Auth variable key</span><input maxLength={128} value={providerDraft.auth_var_key} onChange={(event) => setProviderDraft((current) => ({ ...current, auth_var_key: event.target.value }))} /></label>
              <label className="toggle-control provider-enabled-toggle"><span>{providerDraft.enabled ? "Enabled" : "Disabled"}</span><input type="checkbox" checked={providerDraft.enabled} onChange={(event) => setProviderDraft((current) => ({ ...current, enabled: event.target.checked }))} /></label>
              <div className="provider-form-actions">
                <button className="button button-secondary" type="button" onClick={closeProviderModal}>Cancel</button>
                <button className="button button-primary" type="submit" disabled={savingProvider}>{savingProvider ? "Saving…" : "Confirm & Save"}</button>
              </div>
            </form>
          </section>
        </div>
      )}

      {variableModalOpen && selectedProvider && (
        <div className="provider-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) closeVariableModal();
        }}>
          <section className="provider-modal provider-variable-modal" role="dialog" aria-modal="true" aria-labelledby="variable-form-title">
            <div className="provider-modal-heading">
              <div><p className="panel-kicker">{selectedProvider.name}</p><h2 id="variable-form-title">{editingVariableId === null ? "Add Variable" : "Edit Variable"}</h2></div>
              <button className="button button-secondary" type="button" onClick={closeVariableModal}>Close</button>
            </div>
            {error && <ErrorMessage>{error}</ErrorMessage>}
            <form className="provider-form" onSubmit={(event) => void saveVariable(event)}>
              <label className="field"><span>Variable key</span><input required maxLength={128} value={variableDraft.var_key} onChange={(event) => setVariableDraft((current) => ({ ...current, var_key: event.target.value }))} /></label>
              <label className="field"><span>Variable type</span><select value={variableDraft.var_type} onChange={(event) => setVariableDraft((current) => ({ ...current, var_type: event.target.value as ProviderVariableType }))}>{VARIABLE_TYPES.map((type) => <option key={type} value={type}>{type}</option>)}</select></label>
              <label className="field"><span>Value{editingVariableId !== null ? " (optional replacement)" : ""}</span><input required={editingVariableId === null} type="password" autoComplete="new-password" maxLength={8192} value={variableDraft.value} onChange={(event) => setVariableDraft((current) => ({ ...current, value: event.target.value }))} /></label>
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

      {historyTarget && (
        <div className="provider-modal-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setHistoryTarget(null);
        }}>
          <section className="provider-modal provider-history-modal" role="dialog" aria-modal="true" aria-labelledby="provider-history-title">
            <div className="provider-modal-heading">
              <div><p className="panel-kicker">CHANGE &amp; TEST HISTORY</p><h2 id="provider-history-title">{historyTarget.name}</h2></div>
              <button className="button button-secondary" type="button" onClick={() => setHistoryTarget(null)}>Close</button>
            </div>
            {historyLoading ? <EmptyState>Loading provider history…</EmptyState> : history.length ? (
              <div className="provider-history-list">
                {history.map((entry) => (
                  <article className="provider-history-item" key={entry.id}>
                    <div className="provider-history-item-heading">
                      <strong>{historyAction(entry.action)}</strong>
                      {entry.status && <span className={`status-tag ${historyStatusClass(entry)}`}>{entry.status.replaceAll("_", " ")}</span>}
                      <time>{formatTime(entry.created_at)}</time>
                    </div>
                    {entry.var_key && <p>Variable: <code>{entry.var_key}</code></p>}
                    {entry.summary && <p>{entry.summary}</p>}
                    {entry.action === "TEST_FAIL" && entry.error_detail && <p className="provider-error-note">Test failed. Error details are retained in the registry.</p>}
                    {entry.changed_by && <p>Changed by: {entry.changed_by}</p>}
                  </article>
                ))}
              </div>
            ) : <EmptyState>No provider or variable changes are recorded.</EmptyState>}
          </section>
        </div>
      )}
    </>
  );
}

function effectiveStatus(provider: Provider): ProviderStatus {
  return provider.enabled ? provider.status : "DISABLED";
}

function providerStatusClass(status: ProviderStatus) {
  if (status === "ACTIVE") return "status-live";
  if (status === "FAILED") return "status-critical";
  if (status === "DISABLED") return "status-paused";
  return "status-warning";
}

function variableStatusClass(status: ProviderVariableStatus) {
  if (status === "ACTIVE") return "status-live";
  if (status === "FAILED") return "status-critical";
  return "status-paused";
}

function historyStatusClass(entry: ProviderHistoryEntry) {
  if (entry.action === "TEST_PASS") return "status-live";
  if (entry.action === "TEST_FAIL") return "status-critical";
  return entry.status === "FAILED" ? "status-critical" : "status-paused";
}

function historyAction(action: ProviderHistoryEntry["action"]) {
  if (action === "TEST_PASS") return "Connection test passed";
  if (action === "TEST_FAIL") return "Connection test failed";
  if (action === "ENV_IMPORT") return "Environment import";
  return `Provider or variable ${action.toLowerCase()}`;
}

function slugFrom(value: string) {
  return value.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 128);
}

function formatTime(value: string | null) {
  if (!value) return "Never";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function safeLastError(value: string) {
  if (/^HTTP \d{3}$/.test(value)) return value;
  if (value === "Provider is disabled." || value === "Provider base URL is not configured.") return value;
  if (/^Auth variable [A-Za-z0-9_]+ is not configured\.$/.test(value)) return value;
  return "Connection request failed.";
}

function messageFor(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
