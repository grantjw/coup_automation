import { useState, useEffect, useCallback, useRef } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import { api, TrackedItem, PriceHistory, CheckLog, DiscoveredItem, RecentChange, DailyPricePoint, VendorRecord } from './api';
import PriceCompare from './PriceCompare';
import SheetSelector, { SelectedSheetItem } from './SheetSelector';
import VendorDiscover from './VendorDiscover';

type TopTab = 'monitor' | 'compare';
type Tab = 'items' | 'add-website' | 'add-sheet';

const POLL_INTERVAL = 30_000;

function formatDate(s: string | null) {
  if (!s) return '—';
  const d = new Date(s);
  return d.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' });
}

function timeAgo(s: string): string {
  const diff = Date.now() - new Date(s).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function parsePrice(s: string): number {
  return Number(s.replace(/[^0-9]/g, '')) || 0;
}

export default function App() {
  const [topTab, setTopTab] = useState<TopTab>('monitor');

  return (
    <div className="min-h-screen bg-gray-900 text-gray-100">
      <header className="bg-gray-800 border-b border-gray-700 px-6 py-4">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <h1 className="text-xl font-bold">B2B Price Tools</h1>
            <div className="flex gap-1 bg-gray-900 rounded-lg p-0.5">
              <button
                onClick={() => setTopTab('monitor')}
                className={`px-4 py-1.5 rounded-md text-sm font-medium transition-colors ${
                  topTab === 'monitor' ? 'bg-gray-700 text-white' : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                Price Monitor
              </button>
              <button
                onClick={() => setTopTab('compare')}
                className={`px-4 py-1.5 rounded-md text-sm font-medium transition-colors ${
                  topTab === 'compare' ? 'bg-purple-700 text-white' : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                Price Compare
              </button>
            </div>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto p-6">
        {topTab === 'monitor' && <MonitorView />}
        {topTab === 'compare' && <PriceCompare />}
      </main>
    </div>
  );
}

// --- Monitor View (original functionality) ---

function MonitorView() {
  const [tab, setTab] = useState<Tab>('items');
  const [items, setItems] = useState<TrackedItem[]>([]);
  const [recentChanges, setRecentChanges] = useState<RecentChange[]>([]);
  const [error, setError] = useState('');
  const pollRef = useRef<ReturnType<typeof setInterval>>();

  const refresh = useCallback(async () => {
    try {
      const [itemsData, changesData] = await Promise.all([
        api.getItems(),
        api.getRecentChanges(),
      ]);
      setItems(itemsData);
      setRecentChanges(changesData);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
    pollRef.current = setInterval(refresh, POLL_INTERVAL);
    return () => clearInterval(pollRef.current);
  }, [refresh]);

  const missingItems = items.filter(i => i.alert_status === 'item_missing');

  return (
    <>
      <div className="flex items-center justify-end mb-4 gap-2">
        <button
          onClick={() => { api.triggerCheck(); setError('Check started — results will appear shortly'); setTimeout(() => { setError(''); refresh(); }, 3000); }}
          className="px-3 py-1.5 bg-green-700 hover:bg-green-600 rounded text-sm"
        >
          Check Now
        </button>
        <button onClick={refresh} className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 rounded text-sm">
          Refresh
        </button>
      </div>

      {error && (
        <div className="mb-4 p-3 bg-yellow-900/50 border border-yellow-700 rounded text-yellow-200 text-sm">
          {error}
        </div>
      )}

      {/* Item-missing alert banner */}
      {missingItems.length > 0 && (
        <div className="mb-4 p-4 bg-red-900/40 border-2 border-red-500 rounded-lg animate-pulse">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-red-400 font-bold text-sm">
              ALERT: {missingItems.length} item(s) disappeared from vendor listings
            </span>
          </div>
          <div className="text-red-300 text-xs space-y-0.5">
            {missingItems.map(i => (
              <div key={i.id}>{i.vendor_name ? `${i.vendor_name} — ` : ''}{i.item_name}</div>
            ))}
          </div>
        </div>
      )}

      {/* Recent changes banner */}
      {recentChanges.length > 0 && tab === 'items' && (
        <RecentChangesBanner changes={recentChanges} />
      )}

      {/* Tab bar */}
      <div className="flex gap-1 mb-6 border-b border-gray-700 pb-2">
        {([
          ['items', 'Tracked Items'],
          ['add-website', '+ Website'],
          ['add-sheet', '+ Google Sheet'],
        ] as const).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key as Tab)}
            className={`px-4 py-2 rounded-t text-sm ${
              tab === key ? 'bg-gray-700 text-white' : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'items' && <ItemList items={items} recentChanges={recentChanges} onRefresh={refresh} />}
      {tab === 'add-website' && <AddWebsite onAdded={() => { setTab('items'); refresh(); }} />}
      {tab === 'add-sheet' && <AddSheet onAdded={() => { setTab('items'); refresh(); }} />}
    </>
  );
}

// --- Recent Changes Banner ---

function RecentChangesBanner({ changes }: { changes: RecentChange[] }) {
  const [collapsed, setCollapsed] = useState(false);
  const recent = changes.filter(c => Date.now() - new Date(c.changed_at).getTime() < 86400000);
  if (recent.length === 0) return null;

  return (
    <div className="mb-4 bg-blue-900/30 border border-blue-700/50 rounded-lg overflow-hidden">
      <div
        className="flex items-center justify-between px-4 py-2 cursor-pointer hover:bg-blue-900/40"
        onClick={() => setCollapsed(!collapsed)}
      >
        <div className="flex items-center gap-2">
          <span className="text-blue-400 text-sm font-semibold">
            Price Changes ({recent.length})
          </span>
          <span className="text-xs text-gray-500">last 24h</span>
        </div>
        <span className="text-gray-500 text-xs">{collapsed ? 'show' : 'hide'}</span>
      </div>
      {!collapsed && (
        <div className="px-4 pb-3 space-y-1">
          {recent.map((c) => (
            <div key={c.id} className="flex items-center gap-3 text-sm">
              <span className="text-gray-500 text-xs w-16 flex-shrink-0">{timeAgo(c.changed_at)}</span>
              <span className="flex-1 truncate">{c.item_name}</span>
              <span className="font-mono text-red-400 line-through text-xs">{c.old_price}</span>
              <span className="text-gray-500">→</span>
              <span className="font-mono text-green-400">{c.new_price}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// --- Item List ---

function ItemList({ items, recentChanges, onRefresh }: { items: TrackedItem[]; recentChanges: RecentChange[]; onRefresh: () => void }) {
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [deleting, setDeleting] = useState(false);

  const toggleSelect = (id: number) => {
    setSelectedIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const handleBulkDelete = async () => {
    if (selectedIds.size === 0) return;
    if (!confirm(`Delete ${selectedIds.size} item(s)?`)) return;
    setDeleting(true);
    try {
      await api.bulkDeleteItems([...selectedIds]);
      setSelectedIds(new Set());
      onRefresh();
    } finally {
      setDeleting(false);
    }
  };

  const changeMap = new Map<number, RecentChange>();
  for (const c of recentChanges) {
    if (Date.now() - new Date(c.changed_at).getTime() < 86400000) {
      if (!changeMap.has(c.item_id)) changeMap.set(c.item_id, c);
    }
  }

  if (items.length === 0) {
    return <p className="text-gray-500 text-center py-12">No tracked items yet. Add one above.</p>;
  }

  // Sort: missing items first, then by created_at
  const sorted = [...items].sort((a, b) => {
    if (a.alert_status === 'item_missing' && b.alert_status !== 'item_missing') return -1;
    if (b.alert_status === 'item_missing' && a.alert_status !== 'item_missing') return 1;
    return 0;
  });

  return (
    <div className="space-y-3">
      {/* Bulk actions bar */}
      {selectedIds.size > 0 && (
        <div className="flex items-center gap-3 p-3 bg-gray-800 border border-gray-600 rounded-lg sticky top-0 z-10">
          <span className="text-sm text-gray-300">{selectedIds.size} selected</span>
          <button
            onClick={handleBulkDelete}
            disabled={deleting}
            className="px-3 py-1 text-xs rounded bg-red-700 hover:bg-red-600 disabled:bg-gray-700"
          >
            {deleting ? 'Deleting...' : `Delete ${selectedIds.size}`}
          </button>
          <button
            onClick={() => setSelectedIds(new Set())}
            className="px-3 py-1 text-xs rounded bg-gray-700 hover:bg-gray-600"
          >
            Clear
          </button>
          <button
            onClick={() => setSelectedIds(new Set(sorted.map(i => i.id)))}
            className="px-3 py-1 text-xs rounded bg-gray-700 hover:bg-gray-600"
          >
            Select All
          </button>
        </div>
      )}
      {sorted.map((item) => {
        const change = changeMap.get(item.id);
        const isMissing = item.alert_status === 'item_missing';
        return (
          <div
            key={item.id}
            className={`bg-gray-800 rounded-lg border-2 ${
              isMissing
                ? 'border-red-500 shadow-[0_0_15px_rgba(239,68,68,0.3)] animate-pulse'
                : change
                  ? 'border-yellow-600/60'
                  : 'border-gray-700'
            }`}
          >
            <div
              className="p-4 flex items-center justify-between cursor-pointer"
              onClick={() => setExpandedId(expandedId === item.id ? null : item.id)}
            >
              <div className="flex items-center gap-3 mr-2" onClick={(e) => e.stopPropagation()}>
                <input
                  type="checkbox"
                  checked={selectedIds.has(item.id)}
                  onChange={() => toggleSelect(item.id)}
                  className="w-4 h-4 accent-blue-500 flex-shrink-0"
                />
              </div>
              <div className="flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className={`w-2 h-2 rounded-full ${item.is_active ? 'bg-green-500' : 'bg-gray-500'}`} />
                  <span className="font-medium">{item.item_name}</span>
                  {item.vendor_name && (
                    <span className="text-xs text-gray-400">— {item.vendor_name}</span>
                  )}
                  <span className="text-xs text-gray-500 bg-gray-700 px-2 py-0.5 rounded">
                    {item.source_type === 'website' ? 'Website' : 'Sheet'}
                  </span>
                  {isMissing && (
                    <span className="text-xs bg-red-600 text-white px-2 py-0.5 rounded font-bold">
                      ITEM MISSING
                    </span>
                  )}
                  {change && !isMissing && (
                    <span className="text-xs bg-yellow-800/80 text-yellow-200 px-2 py-0.5 rounded font-medium animate-pulse">
                      CHANGED {timeAgo(change.changed_at)}
                    </span>
                  )}
                </div>
                <div className="mt-1 text-sm text-gray-400">
                  Price: <span className="text-white font-mono">{item.last_price || '—'}</span>
                  {change && (
                    <span className="ml-2 text-xs">
                      <span className="text-red-400 line-through font-mono">{change.old_price}</span>
                      <span className="text-gray-500 mx-1">→</span>
                      <span className="text-green-400 font-mono">{change.new_price}</span>
                    </span>
                  )}
                  <span className="mx-2">|</span>
                  Last check: {formatDate(item.last_checked_at)}
                </div>
              </div>
              <div className="flex gap-2" onClick={(e) => e.stopPropagation()}>
                <button
                  onClick={() => setEditingId(editingId === item.id ? null : item.id)}
                  className="px-2 py-1 text-xs rounded bg-blue-800 hover:bg-blue-700"
                >
                  Edit
                </button>
                <button
                  onClick={() => api.toggleItem(item.id).then(onRefresh)}
                  className={`px-2 py-1 text-xs rounded ${item.is_active ? 'bg-yellow-800 hover:bg-yellow-700' : 'bg-green-800 hover:bg-green-700'}`}
                >
                  {item.is_active ? 'Pause' : 'Resume'}
                </button>
                <button
                  onClick={() => { if (confirm('Delete this item?')) api.deleteItem(item.id).then(onRefresh); }}
                  className="px-2 py-1 text-xs rounded bg-red-900 hover:bg-red-800"
                >
                  Delete
                </button>
              </div>
            </div>

            {/* Edit form */}
            {editingId === item.id && (
              <EditItemForm item={item} onSaved={() => { setEditingId(null); onRefresh(); }} onCancel={() => setEditingId(null)} />
            )}

            {/* Missing items detail */}
            {isMissing && item.alert_detail && (
              <MissingItemDetail detail={item.alert_detail} />
            )}

            {expandedId === item.id && <ItemDetail item={item} />}
          </div>
        );
      })}
    </div>
  );
}

// --- Missing Item Detail ---

function MissingItemDetail({ detail }: { detail: string }) {
  const [show, setShow] = useState(false);

  // Parse available items from the error message
  let availableItems: string[] = [];
  const match = detail.match(/Available:\s*\[([^\]]+)\]/);
  if (match) {
    availableItems = match[1].split("', '").map(s => s.replace(/^'|'$/g, ''));
  }

  return (
    <div className="border-t border-red-800/50 px-4 py-3 bg-red-900/20">
      <button
        onClick={() => setShow(!show)}
        className="text-xs text-red-300 hover:text-red-200"
      >
        {show ? 'Hide' : 'Show'} available items from vendor ({availableItems.length})
      </button>
      {show && availableItems.length > 0 && (
        <div className="mt-2 space-y-1">
          {availableItems.map((item, i) => (
            <div key={i} className="text-xs text-red-200/80 font-mono">{item}</div>
          ))}
        </div>
      )}
    </div>
  );
}

// --- Edit Item Form ---

function EditItemForm({ item, onSaved, onCancel }: { item: TrackedItem; onSaved: () => void; onCancel: () => void }) {
  const [fields, setFields] = useState<Record<string, string>>({
    item_name: item.item_name || '',
    vendor_name: item.vendor_name || '',
    ...(item.source_type === 'website'
      ? {
          url: item.url || '',
          login_id: item.login_id || '',
          search_keyword: item.search_keyword || '',
          product_name: item.product_name || '',
        }
      : {
          sheet_url: item.sheet_url || '',
          sheet_index: String((item.sheet_index ?? 0) + 1),
          cell_range: item.cell_range || '',
        }),
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const handleSave = async () => {
    setSaving(true);
    setError('');
    try {
      const data: Record<string, unknown> = { ...fields };
      // Convert sheet_index back to 0-based
      if (item.source_type === 'google_sheet' && data.sheet_index) {
        data.sheet_index = Math.max(0, parseInt(data.sheet_index as string) - 1);
      }
      await api.updateItem(item.id, data);
      onSaved();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const fieldLabels: Record<string, string> = {
    item_name: 'Item Name',
    vendor_name: 'Vendor Name',
    url: 'URL',
    login_id: 'Login ID',
    search_keyword: 'Search Keyword',
    product_name: 'Product Name',
    sheet_url: 'Sheet URL',
    sheet_index: 'Sheet Tab (1-based)',
    cell_range: 'Cell Range',
  };

  return (
    <div className="border-t border-gray-700 p-4 bg-gray-800/50">
      <div className="grid grid-cols-2 gap-3">
        {Object.entries(fields).map(([key, val]) => (
          <div key={key} className={key === 'item_name' || key === 'url' || key === 'sheet_url' ? 'col-span-2' : ''}>
            <label className="block text-xs text-gray-400 mb-1">{fieldLabels[key] || key}</label>
            <input
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-1.5 text-sm"
              value={val}
              onChange={(e) => setFields(prev => ({ ...prev, [key]: e.target.value }))}
            />
          </div>
        ))}
      </div>
      {error && <p className="text-red-400 text-xs mt-2">{error}</p>}
      <div className="flex gap-2 mt-3">
        <button
          onClick={handleSave}
          disabled={saving}
          className="px-3 py-1.5 bg-green-700 hover:bg-green-600 disabled:bg-gray-700 rounded text-sm"
        >
          {saving ? 'Saving...' : 'Save'}
        </button>
        <button onClick={onCancel} className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 rounded text-sm">
          Cancel
        </button>
      </div>
    </div>
  );
}

// --- Item Detail (expanded) ---

function ItemDetail({ item }: { item: TrackedItem }) {
  const [history, setHistory] = useState<PriceHistory[]>([]);
  const [logs, setLogs] = useState<CheckLog[]>([]);
  const [view, setView] = useState<'history' | 'logs'>('history');
  const [showGraph, setShowGraph] = useState(false);
  const [dailyPrices, setDailyPrices] = useState<DailyPricePoint[]>([]);

  useEffect(() => {
    api.getHistory(item.id).then(setHistory);
    api.getLogs(item.id).then(setLogs);
  }, [item.id]);

  useEffect(() => {
    if (showGraph) {
      api.getDailyPrices(item.id).then(setDailyPrices);
    }
  }, [showGraph, item.id]);

  const chartData = dailyPrices.map(p => ({
    date: p.date,
    price: parsePrice(p.price),
    label: p.price,
  }));

  return (
    <div className="border-t border-gray-700 p-4">
      <div className="text-xs text-gray-500 mb-3">
        {item.source_type === 'website' ? (
          <>URL: {item.url} | Search: {item.search_keyword} | Product: {item.product_name}</>
        ) : (
          <>Sheet: {item.sheet_url} | Tab: {(item.sheet_index ?? 0) + 1} | Range: {item.cell_range}</>
        )}
      </div>

      <div className="flex gap-2 mb-3">
        <button
          onClick={() => setView('history')}
          className={`text-xs px-3 py-1 rounded ${view === 'history' ? 'bg-blue-800' : 'bg-gray-700'}`}
        >
          Price History ({history.length})
        </button>
        <button
          onClick={() => setView('logs')}
          className={`text-xs px-3 py-1 rounded ${view === 'logs' ? 'bg-blue-800' : 'bg-gray-700'}`}
        >
          Check Logs ({logs.length})
        </button>
        <button
          onClick={() => setShowGraph(!showGraph)}
          className={`text-xs px-3 py-1 rounded ${showGraph ? 'bg-purple-800' : 'bg-gray-700'}`}
        >
          {showGraph ? 'Hide Graph' : 'Show Graph'}
        </button>
      </div>

      {/* Daily Price Graph */}
      {showGraph && (
        <div className="mb-4 bg-gray-900 rounded-lg p-3 border border-gray-700">
          {chartData.length < 2 ? (
            <p className="text-gray-500 text-xs text-center py-4">Not enough data for graph (need at least 2 days).</p>
          ) : (
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={chartData}>
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 10, fill: '#9ca3af' }}
                  tickFormatter={(v: string) => v.slice(5)}
                />
                <YAxis
                  tick={{ fontSize: 10, fill: '#9ca3af' }}
                  tickFormatter={(v: number) => `${(v / 1000).toFixed(0)}k`}
                  width={45}
                />
                <Tooltip
                  contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151', borderRadius: '8px', fontSize: '12px' }}
                  labelStyle={{ color: '#9ca3af' }}
                  formatter={(_value, _name, props) => [props.payload?.label ?? _value, 'Price']}
                />
                <Line
                  type="monotone"
                  dataKey="price"
                  stroke="#8b5cf6"
                  strokeWidth={2}
                  dot={{ fill: '#8b5cf6', r: 3 }}
                  activeDot={{ r: 5 }}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      )}

      {view === 'history' && (
        history.length === 0 ? (
          <p className="text-gray-500 text-xs">No price changes recorded yet.</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-700">
                <th className="text-left py-1">Date</th>
                <th className="text-left py-1">Old Price</th>
                <th className="text-left py-1">New Price</th>
              </tr>
            </thead>
            <tbody>
              {history.map((h) => (
                <tr key={h.id} className="border-b border-gray-800">
                  <td className="py-1">{formatDate(h.changed_at)}</td>
                  <td className="py-1 font-mono text-red-400">{h.old_price}</td>
                  <td className="py-1 font-mono text-green-400">{h.new_price}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}

      {view === 'logs' && (
        logs.length === 0 ? (
          <p className="text-gray-500 text-xs">No check logs yet.</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-700">
                <th className="text-left py-1">Date</th>
                <th className="text-left py-1">Status</th>
                <th className="text-left py-1">Price</th>
                <th className="text-left py-1">Error</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((l) => (
                <tr key={l.id} className="border-b border-gray-800">
                  <td className="py-1">{formatDate(l.checked_at)}</td>
                  <td className={`py-1 ${l.status === 'success' ? 'text-green-400' : 'text-red-400'}`}>{l.status}</td>
                  <td className="py-1 font-mono">{l.price_found || '—'}</td>
                  <td className="py-1 text-red-400 truncate max-w-[200px]">{l.error_message || ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}
    </div>
  );
}

// --- Add Website Item ---

function AddWebsite({ onAdded }: { onAdded: () => void }) {
  return (
    <VendorDiscover
      discoverFn={api.discover}
      onTrackItems={async (items, vendor, keyword) => {
        for (const item of items) {
          await api.addWebsiteItem({
            item_name: item.item_name,
            url: vendor.url,
            login_id: vendor.login_id,
            login_pw: vendor.login_pw,
            search_keyword: keyword,
            product_name: item.product_name,
            initial_price: item.price,
            vendor_name: vendor.name,
          });
        }
        onAdded();
      }}
    />
  );
}

// --- Add Google Sheet Item ---

function AddSheet({ onAdded }: { onAdded: () => void }) {
  const [sheetUrl, setSheetUrl] = useState('');
  const [vendorName, setVendorName] = useState('');
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);
  const [addProgress, setAddProgress] = useState('');

  const handleItemsSelected = async (items: SelectedSheetItem[]) => {
    setAdding(true);
    setError('');
    let added = 0;
    try {
      for (const item of items) {
        setAddProgress(`Adding ${added + 1}/${items.length}: ${item.item_name}`);
        await api.addSheetItem({
          item_name: item.item_name,
          sheet_url: sheetUrl,
          vendor_name: vendorName || undefined,
          sheet_fields: JSON.stringify(item.fields),
          sheet_expected_values: JSON.stringify(item.expected_values),
        });
        added++;
      }
      onAdded();
    } catch (e: any) {
      setError(`Added ${added}/${items.length}, then failed: ${e.message}`);
      if (added > 0) onAdded();
    } finally {
      setAdding(false);
      setAddProgress('');
    }
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">Add Google Sheet Items</h2>
      <p className="text-sm text-gray-400">Preview a sheet, select cell ranges for each field, then pick items to track.</p>

      <div className="grid grid-cols-2 gap-4">
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Google Sheet URL</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={sheetUrl} onChange={(e) => setSheetUrl(e.target.value)}
            placeholder="https://docs.google.com/spreadsheets/d/..."
          />
        </div>
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Vendor Name (optional)</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={vendorName} onChange={(e) => setVendorName(e.target.value)}
            placeholder="e.g. 농산물 도매 시장"
          />
        </div>
      </div>

      {adding && <p className="text-blue-400 text-sm">{addProgress}</p>}
      {error && <p className="text-red-400 text-sm">{error}</p>}

      {sheetUrl && (
        <SheetSelector
          sheetUrl={sheetUrl}
          onItemsSelected={handleItemsSelected}
        />
      )}
    </div>
  );
}
