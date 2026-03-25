import React, { useEffect, useMemo, useState } from "react";
import { addVendor, bulkAddVendorsCsv, BulkCsvResult, deleteVendor, fetchVendors, keywordSearch, KeywordSearchHit, refreshVendor, search, SearchHit, updateCredentials, VendorSync } from "./api";

function fmtDt(s: string | null): string {
  if (!s) return "-";
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString();
}

function fmtPrice(v: number | null, raw: string | null): string {
  if (v == null) return raw ?? "-";
  return `${Math.round(v).toLocaleString()}원`;
}

export default function App() {
  const [vendors, setVendors] = useState<VendorSync[]>([]);
  const [loadingVendors, setLoadingVendors] = useState(false);

  const [query, setQuery] = useState("흑대추방울토마토");
  const [minScore, setMinScore] = useState(75);
  const [onlyWithPrice, setOnlyWithPrice] = useState(false);
  const [selectedVendorIds, setSelectedVendorIds] = useState<Record<string, boolean>>({});

  const [keywordMode, setKeywordMode] = useState(false);

  const [loading, setLoading] = useState(false);
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [keywordHits, setKeywordHits] = useState<KeywordSearchHit[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Vendor management panel state
  const [showVendorPanel, setShowVendorPanel] = useState(false);
  const [newUrl, setNewUrl] = useState("");
  const [newName, setNewName] = useState("");
  const [newLoginId, setNewLoginId] = useState("");
  const [newLoginPw, setNewLoginPw] = useState("");
  const [addingVendor, setAddingVendor] = useState(false);

  // Credential editing per vendor
  const [editingCreds, setEditingCreds] = useState<string | null>(null); // vendor_id being edited
  const [editLoginId, setEditLoginId] = useState("");
  const [editLoginPw, setEditLoginPw] = useState("");
  const [savingCreds, setSavingCreds] = useState(false);

  // CSV drag-and-drop
  const [dragging, setDragging] = useState(false);
  const [csvUploading, setCsvUploading] = useState(false);
  const [csvResult, setCsvResult] = useState<BulkCsvResult | null>(null);

  // Refresh progress
  const [refreshing, setRefreshing] = useState(false);
  const [refreshProgress, setRefreshProgress] = useState<{ current: number; total: number; vendor: string; results: string[] }>({ current: 0, total: 0, vendor: "", results: [] });

  const needsLogin = newUrl.trim() !== "" && !newUrl.includes("google.com/spreadsheets");

  const selectedIds = useMemo(
    () => Object.entries(selectedVendorIds).filter(([, v]) => v).map(([k]) => k),
    [selectedVendorIds]
  );

  async function loadVendors() {
    setLoadingVendors(true);
    try {
      const v = await fetchVendors();
      setVendors(v);
      setSelectedVendorIds((prev) => {
        const next = { ...prev };
        for (const x of v) {
          if (next[x.vendor_id] === undefined) next[x.vendor_id] = true;
        }
        return next;
      });
    } finally {
      setLoadingVendors(false);
    }
  }

  useEffect(() => {
    void loadVendors();
  }, []);

  async function onSearch() {
    setLoading(true);
    setError(null);
    try {
      if (keywordMode) {
        const res = await keywordSearch({
          query,
          min_score: minScore,
          vendor_ids: selectedIds.length ? selectedIds : undefined,
          only_with_price: onlyWithPrice,
          per_vendor_limit: 25,
        });
        setKeywordHits(res.hits);
        setHits([]);
      } else {
        const res = await search({
          query,
          min_score: minScore,
          vendor_ids: selectedIds.length ? selectedIds : undefined,
          only_with_price: onlyWithPrice,
          per_vendor_limit: 25,
        });
        setHits(res.hits);
        setKeywordHits([]);
      }
    } catch (e: any) {
      setError(e?.message ?? String(e));
      setHits([]);
      setKeywordHits([]);
    } finally {
      setLoading(false);
    }
  }

  async function onRefresh() {
    setRefreshing(true);
    setError(null);
    const total = vendors.length;
    const results: string[] = [];
    setRefreshProgress({ current: 0, total, vendor: "Starting...", results: [] });

    for (let i = 0; i < vendors.length; i++) {
      const v = vendors[i];
      setRefreshProgress({ current: i, total, vendor: v.vendor_name, results: [...results] });
      try {
        const r = await refreshVendor(v.vendor_id);
        const msg = `✅ ${v.vendor_name}: ${r.inserted ?? 0} rows`;
        results.push(msg);
      } catch (e: any) {
        const msg = `❌ ${v.vendor_name}: ${e?.message ?? "failed"}`;
        results.push(msg);
      }
      setRefreshProgress({ current: i + 1, total, vendor: i + 1 < vendors.length ? vendors[i + 1].vendor_name : "Done!", results: [...results] });
    }

    setRefreshing(false);
    await loadVendors();
  }

  async function onAddVendor() {
    if (!newUrl.trim()) return;
    if (needsLogin && (!newLoginId.trim() || !newLoginPw.trim())) {
      setError("Login ID and Password are required for this vendor site.");
      return;
    }
    setAddingVendor(true);
    setError(null);
    try {
      await addVendor({
        url: newUrl.trim(),
        vendor_name: newName.trim() || undefined,
        login_id: needsLogin ? newLoginId.trim() : undefined,
        login_pw: needsLogin ? newLoginPw.trim() : undefined,
      });
      setNewUrl("");
      setNewName("");
      setNewLoginId("");
      setNewLoginPw("");
      await loadVendors();
    } catch (e: any) {
      setError(e?.message ?? String(e));
    } finally {
      setAddingVendor(false);
    }
  }

  async function onDeleteVendor(vendorId: string, vendorName: string) {
    if (!window.confirm(`Delete vendor "${vendorName}" (${vendorId})? This removes all its data.`)) return;
    setError(null);
    try {
      await deleteVendor(vendorId);
      await loadVendors();
    } catch (e: any) {
      setError(e?.message ?? String(e));
    }
  }

  function startEditCreds(v: VendorSync) {
    setEditingCreds(v.vendor_id);
    setEditLoginId(v.login_id || "");
    setEditLoginPw("");
  }

  async function onSaveCreds(vendorId: string) {
    if (!editLoginId.trim() || !editLoginPw.trim()) {
      setError("Both Login ID and Password are required.");
      return;
    }
    setSavingCreds(true);
    setError(null);
    try {
      await updateCredentials(vendorId, editLoginId.trim(), editLoginPw.trim());
      setEditingCreds(null);
      setEditLoginId("");
      setEditLoginPw("");
      await loadVendors();
    } catch (e: any) {
      setError(e?.message ?? String(e));
    } finally {
      setSavingCreds(false);
    }
  }

  async function onCsvDrop(file: File) {
    setCsvUploading(true);
    setCsvResult(null);
    setError(null);
    try {
      const result = await bulkAddVendorsCsv(file);
      setCsvResult(result);
      if (result.added.length > 0) {
        await loadVendors();
      }
    } catch (e: any) {
      setError(e?.message ?? String(e));
    } finally {
      setCsvUploading(false);
    }
  }

  function handleDrop(e: React.DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file && (file.name.endsWith(".csv") || file.type === "text/csv")) {
      onCsvDrop(file);
    } else {
      setError("Please drop a .csv file.");
    }
  }

  const pct = refreshProgress.total > 0 ? Math.round((refreshProgress.current / refreshProgress.total) * 100) : 0;

  return (
    <div className="mx-auto max-w-6xl p-6">
      {/* Header */}
      <div className="flex items-start justify-between gap-6">
        <div>
          <h1 className="text-2xl font-semibold">B2B Price Finder</h1>
          <p className="mt-1 text-sm text-slate-600">
            Search across vendor price lists. Use Refresh to update data.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            className={`rounded-md px-3 py-2 text-sm font-medium transition ${
              showVendorPanel
                ? "bg-blue-100 text-blue-800 ring-1 ring-blue-300"
                : "bg-white text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
            }`}
            onClick={() => setShowVendorPanel(!showVendorPanel)}
          >
            {showVendorPanel ? "Hide Vendors" : "Manage Vendors"}
          </button>
          <button
            className="rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
            onClick={onRefresh}
            disabled={refreshing || loading}
          >
            {refreshing ? "Refreshing..." : "Refresh data"}
          </button>
        </div>
      </div>

      {/* Refresh Progress Bar */}
      {refreshing && (
        <div className="mt-4 rounded-xl border bg-white p-4">
          <div className="flex items-center justify-between text-sm">
            <span className="font-medium">Refreshing: {refreshProgress.vendor}</span>
            <span className="text-slate-500">{refreshProgress.current}/{refreshProgress.total} ({pct}%)</span>
          </div>
          <div className="mt-2 h-3 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className="h-full rounded-full bg-blue-600 transition-all duration-500"
              style={{ width: `${pct}%` }}
            />
          </div>
          {refreshProgress.results.length > 0 && (
            <div className="mt-3 max-h-32 overflow-auto text-xs text-slate-600">
              {refreshProgress.results.map((r, i) => (
                <div key={i}>{r}</div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Vendor Management Panel (toggle) */}
      {showVendorPanel && (
        <div className="mt-4 rounded-xl border bg-white p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Current Vendors</h2>
            <span className="text-xs text-slate-500">{vendors.length} vendor(s)</span>
          </div>

          {/* Vendor list */}
          <div className="mt-3 space-y-2">
            {vendors.map((v) => (
              <div key={v.vendor_id} className="rounded-lg border p-3">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-slate-400">{v.vendor_id}</span>
                      <span className="font-medium text-sm">{v.vendor_name}</span>
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        v.access_mode === "web_download"
                          ? "bg-amber-100 text-amber-700"
                          : "bg-slate-100 text-slate-600"
                      }`}>
                        {v.access_mode}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-3 text-xs text-slate-500">
                      <a href={v.source_url} target="_blank" rel="noreferrer" className="text-blue-600 underline truncate max-w-sm">
                        {v.source_url.length > 50 ? v.source_url.slice(0, 50) + "…" : v.source_url}
                      </a>
                      <span>{v.last_row_count ?? 0} rows</span>
                      <span>Synced: {fmtDt(v.last_success_at)}</span>
                    </div>
                    {v.last_error && (
                      <div className="mt-1 text-xs text-red-600">Error: {v.last_error}</div>
                    )}
                  </div>
                  <div className="flex items-center gap-1">
                    {v.access_mode === "web_download" && (
                      <button
                        className="rounded px-2 py-1 text-xs text-blue-600 hover:bg-blue-50"
                        onClick={() => editingCreds === v.vendor_id ? setEditingCreds(null) : startEditCreds(v)}
                      >
                        {editingCreds === v.vendor_id ? "Cancel" : v.has_credentials ? "🔑 Edit Login" : "🔑 Set Login"}
                      </button>
                    )}
                    <button
                      className="rounded px-2 py-1 text-xs text-red-600 hover:bg-red-50"
                      onClick={() => onDeleteVendor(v.vendor_id, v.vendor_name)}
                    >
                      Delete
                    </button>
                  </div>
                </div>

                {/* Inline credentials editor */}
                {editingCreds === v.vendor_id && (
                  <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
                    <div className="text-xs font-semibold text-amber-800 mb-2">🔑 Login Credentials</div>
                    <div className="flex flex-col gap-2 md:flex-row md:items-center">
                      <input
                        value={editLoginId}
                        onChange={(e) => setEditLoginId(e.target.value)}
                        className="rounded-md border px-3 py-1.5 text-sm md:w-40"
                        placeholder="Login ID"
                        autoComplete="off"
                      />
                      <input
                        value={editLoginPw}
                        onChange={(e) => setEditLoginPw(e.target.value)}
                        className="rounded-md border px-3 py-1.5 text-sm md:w-40"
                        placeholder="New password"
                        type="password"
                        autoComplete="off"
                      />
                      <button
                        className="rounded-md bg-amber-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                        onClick={() => onSaveCreds(v.vendor_id)}
                        disabled={savingCreds}
                      >
                        {savingCreds ? "Saving..." : "Save"}
                      </button>
                      <span className="text-xs text-slate-500">Stored locally only.</span>
                    </div>
                    {v.login_id && (
                      <div className="mt-2 text-xs text-slate-600">Current ID: <span className="font-mono">{v.login_id}</span></div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* CSV drag-and-drop zone */}
          <div className="mt-4 border-t pt-4">
            <h3 className="text-sm font-semibold">Bulk Import from CSV</h3>
            <p className="mt-1 text-xs text-slate-500">
              Drop a CSV file with "이름" and "상품리스트" columns to add multiple vendors at once.
            </p>
            <div
              className={`mt-3 flex items-center justify-center rounded-lg border-2 border-dashed p-6 transition ${
                dragging
                  ? "border-blue-400 bg-blue-50"
                  : "border-slate-300 bg-slate-50 hover:border-slate-400"
              }`}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
              onDragEnter={(e) => { e.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={handleDrop}
            >
              {csvUploading ? (
                <span className="text-sm text-slate-600">Uploading & processing...</span>
              ) : (
                <span className="text-sm text-slate-500">
                  {dragging ? "Drop CSV file here" : "Drag & drop CSV file here"}
                </span>
              )}
            </div>

            {/* CSV import results */}
            {csvResult && (
              <div className="mt-3 rounded-lg border p-3 text-xs">
                {csvResult.added.length > 0 && (
                  <div className="text-green-700">
                    <div className="font-semibold">Added {csvResult.added.length} vendor(s):</div>
                    {csvResult.added.map((a) => (
                      <div key={a.vendor_id} className="ml-2">{a.vendor_name} ({a.access_mode})</div>
                    ))}
                  </div>
                )}
                {csvResult.skipped.length > 0 && (
                  <div className="mt-2 text-slate-500">
                    <div className="font-semibold">Skipped {csvResult.skipped.length} row(s):</div>
                    {csvResult.skipped.map((s, i) => (
                      <div key={i} className="ml-2">Row {s.row}: {s.name || "(empty)"} — {s.reason}</div>
                    ))}
                  </div>
                )}
                {csvResult.errors.length > 0 && (
                  <div className="mt-2 text-red-600">
                    <div className="font-semibold">Errors ({csvResult.errors.length}):</div>
                    {csvResult.errors.map((e, i) => (
                      <div key={i} className="ml-2">Row {e.row}: {e.name} — {e.error}</div>
                    ))}
                  </div>
                )}
                <button
                  className="mt-2 text-xs text-slate-400 underline"
                  onClick={() => setCsvResult(null)}
                >
                  Dismiss
                </button>
              </div>
            )}
          </div>

          {/* Add vendor form */}
          <div className="mt-4 border-t pt-4">
            <h3 className="text-sm font-semibold">Add New Vendor</h3>
            <p className="mt-1 text-xs text-slate-500">
              Paste a Google Sheets URL or a vendor portal URL. Then hit "Refresh data" to ingest.
            </p>
            <div className="mt-3 flex flex-col gap-2 md:flex-row">
              <input
                value={newUrl}
                onChange={(e) => setNewUrl(e.target.value)}
                className="w-full rounded-md border px-3 py-2 text-sm md:flex-1"
                placeholder="https://docs.google.com/spreadsheets/d/... or vendor portal URL"
              />
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="rounded-md border px-3 py-2 text-sm md:w-48"
                placeholder="Vendor name (optional)"
              />
              <button
                className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
                onClick={onAddVendor}
                disabled={addingVendor || !newUrl.trim()}
              >
                {addingVendor ? "Adding…" : "Add"}
              </button>
            </div>
            {needsLogin && (
              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
                <div className="text-xs font-semibold text-amber-800">🔑 Login required for this site</div>
                <div className="mt-2 flex flex-col gap-2 md:flex-row">
                  <input
                    value={newLoginId}
                    onChange={(e) => setNewLoginId(e.target.value)}
                    className="rounded-md border px-3 py-2 text-sm md:w-48"
                    placeholder="Login ID"
                    autoComplete="off"
                  />
                  <input
                    value={newLoginPw}
                    onChange={(e) => setNewLoginPw(e.target.value)}
                    className="rounded-md border px-3 py-2 text-sm md:w-48"
                    placeholder="Password"
                    type="password"
                    autoComplete="off"
                  />
                  <span className="self-center text-xs text-slate-500">Credentials are stored locally only.</span>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Search + Filters */}
      <div className="mt-6 grid grid-cols-1 gap-4 rounded-xl border bg-white p-4 md:grid-cols-3">
        <div className="md:col-span-2">
          <label className="text-sm font-medium">Product search (Korean)</label>
          <div className="mt-2 flex gap-2">
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="w-full rounded-md border px-3 py-2 text-sm"
              placeholder="e.g., 흑대추방울토마토"
              onKeyDown={(e) => { if (e.key === "Enter") onSearch(); }}
            />
            <button
              className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
              onClick={onSearch}
              disabled={loading || !query.trim()}
            >
              Search
            </button>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="text-sm font-medium">Min match score: {minScore}</label>
              <input
                type="range"
                min={0}
                max={100}
                value={minScore}
                onChange={(e) => setMinScore(Number(e.target.value))}
                className="mt-2 w-full"
              />
            </div>
            <div className="flex flex-col justify-end gap-2">
              <label className="inline-flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={onlyWithPrice}
                  onChange={(e) => setOnlyWithPrice(e.target.checked)}
                />
                Only rows with parsed price
              </label>
              <label className="inline-flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={keywordMode}
                  onChange={(e) => setKeywordMode(e.target.checked)}
                />
                Keyword search (search all cells)
              </label>
            </div>
            <div className="flex items-end justify-end">
              <button
                className="text-sm text-slate-600 underline"
                onClick={() => {
                  const next: Record<string, boolean> = {};
                  for (const v of vendors) next[v.vendor_id] = true;
                  setSelectedVendorIds(next);
                }}
              >
                Select all vendors
              </button>
            </div>
          </div>
        </div>

        <div className="border-t pt-4 md:border-l md:border-t-0 md:pl-4 md:pt-0">
          <div className="flex items-center justify-between">
            <div className="text-sm font-medium">Vendors</div>
            <div className="text-xs text-slate-500">{loadingVendors ? "Loading…" : ""}</div>
          </div>
          <div className="mt-2 max-h-60 space-y-2 overflow-auto pr-1">
            {vendors.map((v) => (
              <div key={v.vendor_id} className="rounded-md border px-3 py-2">
                <label className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={selectedVendorIds[v.vendor_id] ?? true}
                    onChange={(e) =>
                      setSelectedVendorIds((prev) => ({ ...prev, [v.vendor_id]: e.target.checked }))
                    }
                  />
                  <div className="min-w-0">
                    <div className="flex items-center justify-between gap-2">
                      <div className="truncate text-sm font-medium">{v.vendor_name}</div>
                      <a
                        className="text-xs text-blue-700 underline"
                        href={`/api/debug/${v.vendor_id}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Debug
                      </a>
                    </div>
                    <div className="mt-1 text-xs text-slate-600">
                      Last updated: {fmtDt(v.last_success_at)}
                      {v.last_error ? (
                        <div className="mt-1 text-xs text-red-700">Error: {v.last_error}</div>
                      ) : null}
                    </div>
                  </div>
                </label>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Results */}
      <div className="mt-6">
        {error ? (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</div>
        ) : null}

        <div className="mt-3 rounded-xl border bg-white">
          <div className="flex items-center justify-between border-b px-4 py-3">
            <div className="text-sm font-medium">
              Results {keywordMode && <span className="ml-2 rounded bg-amber-100 px-2 py-0.5 text-xs font-normal text-amber-700">keyword mode</span>}
            </div>
            <div className="text-xs text-slate-600">
              {loading ? "Searching…" : `${(keywordMode ? keywordHits.length : hits.length).toLocaleString()} hits`}
            </div>
          </div>

          {(keywordMode ? keywordHits.length : hits.length) === 0 && !loading ? (
            <div className="p-6 text-sm text-slate-600">No results. Try Refresh, lowering min score, or widening vendors.</div>
          ) : null}

          {/* Normal search results */}
          {!keywordMode && hits.length ? (
            <div className="overflow-auto">
              <table className="min-w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs text-slate-600">
                  <tr>
                    <th className="px-4 py-2">Vendor</th>
                    <th className="px-4 py-2">Product</th>
                    <th className="px-4 py-2">Option/Spec</th>
                    <th className="px-4 py-2">Price</th>
                    <th className="px-4 py-2">Match</th>
                    <th className="px-4 py-2">Source (row)</th>
                  </tr>
                </thead>
                <tbody>
                  {hits.map((h, idx) => (
                    <tr key={`${h.vendor_id}-${idx}`} className="border-t">
                      <td className="px-4 py-2 align-top">
                        <div className="font-medium">{h.vendor_name}</div>
                        <div className="text-xs text-slate-500">updated {fmtDt(h.updated_at)}</div>
                      </td>
                      <td className="px-4 py-2 align-top">{h.product_name_raw}</td>
                      <td className="px-4 py-2 align-top text-slate-700">{h.option_raw ?? "-"}</td>
                      <td className="px-4 py-2 align-top">{fmtPrice(h.price_value, h.price_raw)}</td>
                      <td className="px-4 py-2 align-top">
                        <div className="font-medium">{h.match_score.toFixed(1)}</div>
                        <div className="text-xs text-slate-500">{h.match_method}</div>
                      </td>
                      <td className="px-4 py-2 align-top">
                        <a className="text-blue-700 underline" href={h.source_row_link} target="_blank" rel="noreferrer">
                          open
                        </a>
                        <div className="text-xs text-slate-500">
                          {h.gid ? `gid ${h.gid}` : ""}
                          {h.row_number ? ` · row ${h.row_number}` : ""}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {/* Keyword search results */}
          {keywordMode && keywordHits.length ? (
            <div className="overflow-auto">
              <table className="min-w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs text-slate-600">
                  <tr>
                    <th className="px-4 py-2">Vendor</th>
                    <th className="px-4 py-2">Product</th>
                    <th className="px-4 py-2">Matched Cells</th>
                    <th className="px-4 py-2">Price</th>
                    <th className="px-4 py-2">Match</th>
                    <th className="px-4 py-2">Source (row)</th>
                  </tr>
                </thead>
                <tbody>
                  {keywordHits.map((h, idx) => (
                    <tr key={`kw-${h.vendor_id}-${idx}`} className="border-t">
                      <td className="px-4 py-2 align-top">
                        <div className="font-medium">{h.vendor_name}</div>
                        <div className="text-xs text-slate-500">updated {fmtDt(h.updated_at)}</div>
                      </td>
                      <td className="px-4 py-2 align-top">
                        <div>{h.product_name_raw}</div>
                        {h.option_raw && <div className="text-xs text-slate-500">{h.option_raw}</div>}
                      </td>
                      <td className="px-4 py-2 align-top text-slate-700">
                        {h.matched_cells.length ? (
                          <ul className="space-y-1">
                            {h.matched_cells.map((c, i) => (
                              <li key={i} className="text-xs italic text-slate-600">{c}</li>
                            ))}
                          </ul>
                        ) : "-"}
                      </td>
                      <td className="px-4 py-2 align-top">{fmtPrice(h.price_value, h.price_raw)}</td>
                      <td className="px-4 py-2 align-top">
                        <div className="font-medium">{h.match_score.toFixed(1)}</div>
                        <div className="text-xs text-slate-500">{h.match_method}</div>
                        {h.source === "raw_grid" && (
                          <span className="mt-1 inline-block rounded bg-orange-100 px-1.5 py-0.5 text-[10px] text-orange-700">raw</span>
                        )}
                      </td>
                      <td className="px-4 py-2 align-top">
                        <a className="text-blue-700 underline" href={h.source_row_link} target="_blank" rel="noreferrer">
                          open
                        </a>
                        <div className="text-xs text-slate-500">
                          {h.gid ? `gid ${h.gid}` : ""}
                          {h.row_number ? ` · row ${h.row_number}` : ""}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
