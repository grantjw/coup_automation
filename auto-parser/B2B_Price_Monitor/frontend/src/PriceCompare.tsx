import { useState, useEffect, useCallback, useRef } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, Legend } from 'recharts';
import { compareApi, CompareItem, ChartPanel, DiscoveredItem, DailyPricePoint, CheckLog } from './api';
import SheetSelector, { SelectedSheetItem } from './SheetSelector';
import VendorDiscover from './VendorDiscover';

type CompareTab = 'price-table' | 'charts' | 'add-website' | 'add-sheet';

const POLL_INTERVAL = 30_000;

const CHART_COLORS = ['#8b5cf6', '#06b6d4', '#f59e0b', '#ef4444', '#10b981', '#ec4899', '#6366f1', '#14b8a6'];

// --- Margin Calculator ---

const MARGIN_DEFAULTS = {
  feeRate: 10.6,     // 쿠팡 수수료
  taxRate: 6.0,      // 소득세
  csRate: 3.0,       // CS/기타
};

const MARGIN_TARGETS = [10, 15, 20];

function calcSellPrice(
  supplyPrice: number,
  targetMarginPercent: number,
  feeRate = MARGIN_DEFAULTS.feeRate,
  taxRate = MARGIN_DEFAULTS.taxRate,
  csRate = MARGIN_DEFAULTS.csRate,
): number {
  const C = supplyPrice;
  const M = targetMarginPercent / 100;
  const F = feeRate / 100;
  const T = taxRate / 100;
  const CS = csRate / 100;
  const denom = 1 - F - CS;
  const taxMul = 1 - T;
  if (denom <= 0 || taxMul <= 0) return 0;
  return (C + (C * M) / taxMul) / denom;
}

function formatWon(v: number): string {
  return `${Math.round(v).toLocaleString()}원`;
}

function formatDate(s: string | null) {
  if (!s) return '—';
  return new Date(s).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' });
}

function parsePrice(s: string): number {
  return Number(s.replace(/[^0-9]/g, '')) || 0;
}

export default function PriceCompare() {
  const [tab, setTab] = useState<CompareTab>('price-table');
  const [items, setItems] = useState<CompareItem[]>([]);
  const [panels, setPanels] = useState<ChartPanel[]>([]);
  const [error, setError] = useState('');
  const pollRef = useRef<ReturnType<typeof setInterval>>();

  const refresh = useCallback(async () => {
    try {
      const [itemsData, panelsData] = await Promise.all([
        compareApi.getItems(),
        compareApi.getPanels(),
      ]);
      setItems(itemsData);
      setPanels(panelsData);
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
    <div>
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
              ALERT: {missingItems.length} compare item(s) no longer available
            </span>
          </div>
          <div className="text-red-300 text-xs space-y-0.5">
            {missingItems.map(i => (
              <div key={i.id}>{i.vendor_name ? `${i.vendor_name} — ` : ''}{i.item_name}</div>
            ))}
          </div>
        </div>
      )}

      <div className="flex items-center justify-between mb-4">
        <div className="flex gap-1 border-b border-gray-700 pb-2">
          {([
            ['price-table', 'Price Table'],
            ['charts', 'Chart Panels'],
            ['add-website', '+ Website'],
            ['add-sheet', '+ Sheet'],
          ] as const).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key as CompareTab)}
              className={`px-4 py-2 rounded-t text-sm ${
                tab === key ? 'bg-gray-700 text-white' : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => { compareApi.triggerCheck(); setError('Compare check started'); setTimeout(() => { setError(''); refresh(); }, 3000); }}
            className="px-3 py-1.5 bg-green-700 hover:bg-green-600 rounded text-sm"
          >
            Check Now
          </button>
          <button onClick={refresh} className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 rounded text-sm">
            Refresh
          </button>
        </div>
      </div>

      {tab === 'price-table' && <ComparePriceTable items={items} onRefresh={refresh} />}
      {tab === 'charts' && <ChartPanelsView panels={panels} items={items} onRefresh={refresh} />}
      {tab === 'add-website' && <CompareAddWebsite onAdded={() => { setTab('price-table'); refresh(); }} />}
      {tab === 'add-sheet' && <CompareAddSheet onAdded={() => { setTab('price-table'); refresh(); }} />}
    </div>
  );
}

// --- Price Table (sorted by lowest price) ---

function ComparePriceTable({ items, onRefresh }: { items: CompareItem[]; onRefresh: () => void }) {
  const [editingId, setEditingId] = useState<number | null>(null);
  const [expandedId, setExpandedId] = useState<number | null>(null);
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
      await compareApi.bulkDeleteItems([...selectedIds]);
      setSelectedIds(new Set());
      onRefresh();
    } finally {
      setDeleting(false);
    }
  };

  // Sort by price ascending (items without price go to bottom)
  const sorted = [...items].sort((a, b) => {
    const pa = a.last_price ? parsePrice(a.last_price) : Infinity;
    const pb = b.last_price ? parsePrice(b.last_price) : Infinity;
    return pa - pb;
  });

  if (items.length === 0) {
    return <p className="text-gray-500 text-center py-12">No compare items yet. Add items using the + tabs above.</p>;
  }

  return (
    <div className="space-y-2">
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
          <button onClick={() => setSelectedIds(new Set())} className="px-3 py-1 text-xs rounded bg-gray-700 hover:bg-gray-600">Clear</button>
          <button onClick={() => setSelectedIds(new Set(sorted.map(i => i.id)))} className="px-3 py-1 text-xs rounded bg-gray-700 hover:bg-gray-600">Select All</button>
        </div>
      )}
      {sorted.map((item, idx) => {
        const isMissing = item.alert_status === 'item_missing';
        return (
        <div key={item.id} className={`bg-gray-800 rounded-lg border-2 ${
          isMissing
            ? 'border-red-500 shadow-[0_0_15px_rgba(239,68,68,0.3)] animate-pulse'
            : idx === 0 && item.last_price ? 'border-green-500/60' : 'border-gray-700'
        }`}>
          <div
            className="p-3 flex items-center justify-between cursor-pointer"
            onClick={() => setExpandedId(expandedId === item.id ? null : item.id)}
          >
            <div className="flex items-center gap-3 flex-1">
              <div onClick={(e) => e.stopPropagation()}>
                <input
                  type="checkbox"
                  checked={selectedIds.has(item.id)}
                  onChange={() => toggleSelect(item.id)}
                  className="w-4 h-4 accent-blue-500"
                />
              </div>
              <span className="text-gray-500 text-xs w-6 text-right">#{idx + 1}</span>
              <span className={`w-2 h-2 rounded-full ${item.is_active ? 'bg-green-500' : 'bg-gray-500'}`} />
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-medium text-sm">{item.item_name}</span>
                  {item.vendor_name && <span className="text-xs text-gray-400">— {item.vendor_name}</span>}
                  <span className="text-xs text-gray-500 bg-gray-700 px-1.5 py-0.5 rounded">
                    {item.source_type === 'website' ? 'Web' : 'Sheet'}
                  </span>
                  {isMissing && (
                    <span className="text-xs bg-red-600 text-white px-2 py-0.5 rounded font-bold">
                      ITEM MISSING
                    </span>
                  )}
                </div>
                <div className="text-xs text-gray-500 mt-0.5">
                  Last check: {formatDate(item.last_checked_at)}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span className={`font-mono text-lg ${idx === 0 && item.last_price ? 'text-green-400' : 'text-white'}`}>
                {item.last_price || '—'}
              </span>
              <div className="flex gap-1" onClick={(e) => e.stopPropagation()}>
                <button
                  onClick={() => setEditingId(editingId === item.id ? null : item.id)}
                  className="px-2 py-1 text-xs rounded bg-blue-800 hover:bg-blue-700"
                >
                  Edit
                </button>
                <button
                  onClick={() => compareApi.toggleItem(item.id).then(onRefresh)}
                  className={`px-2 py-1 text-xs rounded ${item.is_active ? 'bg-yellow-800 hover:bg-yellow-700' : 'bg-green-800 hover:bg-green-700'}`}
                >
                  {item.is_active ? 'Pause' : 'Resume'}
                </button>
                <button
                  onClick={() => { if (confirm('Delete this item?')) compareApi.deleteItem(item.id).then(onRefresh); }}
                  className="px-2 py-1 text-xs rounded bg-red-900 hover:bg-red-800"
                >
                  Del
                </button>
              </div>
            </div>
          </div>

          {editingId === item.id && (
            <CompareEditForm item={item} onSaved={() => { setEditingId(null); onRefresh(); }} onCancel={() => setEditingId(null)} />
          )}

          {expandedId === item.id && <CompareItemDetail item={item} />}
        </div>
        );
      })}
    </div>
  );
}

// --- Edit Form ---

function CompareEditForm({ item, onSaved, onCancel }: { item: CompareItem; onSaved: () => void; onCancel: () => void }) {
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
      if (item.source_type === 'google_sheet' && data.sheet_index) {
        data.sheet_index = Math.max(0, parseInt(data.sheet_index as string) - 1);
      }
      await compareApi.updateItem(item.id, data);
      onSaved();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const labels: Record<string, string> = {
    item_name: 'Item Name', vendor_name: 'Vendor Name', url: 'URL', login_id: 'Login ID',
    search_keyword: 'Search Keyword', product_name: 'Product Name',
    sheet_url: 'Sheet URL', sheet_index: 'Sheet Tab (1-based)', cell_range: 'Cell Range',
  };

  return (
    <div className="border-t border-gray-700 p-4 bg-gray-800/50">
      <div className="grid grid-cols-2 gap-3">
        {Object.entries(fields).map(([key, val]) => (
          <div key={key} className={key === 'item_name' || key === 'url' || key === 'sheet_url' ? 'col-span-2' : ''}>
            <label className="block text-xs text-gray-400 mb-1">{labels[key] || key}</label>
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
        <button onClick={handleSave} disabled={saving} className="px-3 py-1.5 bg-green-700 hover:bg-green-600 disabled:bg-gray-700 rounded text-sm">
          {saving ? 'Saving...' : 'Save'}
        </button>
        <button onClick={onCancel} className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 rounded text-sm">Cancel</button>
      </div>
    </div>
  );
}

// --- Item Detail (logs + graph) ---

function CompareItemDetail({ item }: { item: CompareItem }) {
  const [logs, setLogs] = useState<CheckLog[]>([]);
  const [showGraph, setShowGraph] = useState(false);
  const [dailyPrices, setDailyPrices] = useState<DailyPricePoint[]>([]);

  useEffect(() => {
    compareApi.getLogs(item.id).then(setLogs);
  }, [item.id]);

  useEffect(() => {
    if (showGraph) compareApi.getDailyPrices(item.id).then(setDailyPrices);
  }, [showGraph, item.id]);

  const chartData = dailyPrices.map(p => ({ date: p.date, price: parsePrice(p.price), label: p.price }));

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
          onClick={() => setShowGraph(!showGraph)}
          className={`text-xs px-3 py-1 rounded ${showGraph ? 'bg-purple-800' : 'bg-gray-700'}`}
        >
          {showGraph ? 'Hide Graph' : 'Show Graph'}
        </button>
      </div>

      {showGraph && (
        <div className="mb-4 bg-gray-900 rounded-lg p-3 border border-gray-700">
          {chartData.length < 2 ? (
            <p className="text-gray-500 text-xs text-center py-4">Not enough data (need 2+ days).</p>
          ) : (
            <ResponsiveContainer width="100%" height={180}>
              <LineChart data={chartData}>
                <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#9ca3af' }} tickFormatter={(v: string) => v.slice(5)} />
                <YAxis tick={{ fontSize: 10, fill: '#9ca3af' }} tickFormatter={(v: number) => `${(v / 1000).toFixed(0)}k`} width={45} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151', borderRadius: '8px', fontSize: '12px' }}
                  labelStyle={{ color: '#9ca3af' }}
                  formatter={(_value, _name, props) => [props.payload?.label ?? _value, 'Price']}
                />
                <Line type="monotone" dataKey="price" stroke="#8b5cf6" strokeWidth={2} dot={{ fill: '#8b5cf6', r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      )}

      {logs.length === 0 ? (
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
            {logs.slice(0, 20).map((l) => (
              <tr key={l.id} className="border-b border-gray-800">
                <td className="py-1">{formatDate(l.checked_at)}</td>
                <td className={`py-1 ${l.status === 'success' ? 'text-green-400' : 'text-red-400'}`}>{l.status}</td>
                <td className="py-1 font-mono">{l.price_found || '—'}</td>
                <td className="py-1 text-red-400 truncate max-w-[200px]">{l.error_message || ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

// --- Chart Panels View ---

function ChartPanelsView({ panels, items, onRefresh }: { panels: ChartPanel[]; items: CompareItem[]; onRefresh: () => void }) {
  const [newPanelName, setNewPanelName] = useState('');
  const [creating, setCreating] = useState(false);

  const handleCreate = async () => {
    if (!newPanelName.trim()) return;
    setCreating(true);
    try {
      await compareApi.createPanel(newPanelName.trim());
      setNewPanelName('');
      onRefresh();
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Create panel */}
      <div className="flex gap-2">
        <input
          className="flex-1 bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
          value={newPanelName}
          onChange={(e) => setNewPanelName(e.target.value)}
          placeholder="New panel name (e.g. 천혜향 10kg Comparison)"
          onKeyDown={(e) => e.key === 'Enter' && handleCreate()}
        />
        <button
          onClick={handleCreate}
          disabled={creating || !newPanelName.trim()}
          className="px-4 py-2 bg-purple-700 hover:bg-purple-600 disabled:bg-gray-700 rounded text-sm"
        >
          Create Panel
        </button>
      </div>

      {panels.length === 0 && (
        <p className="text-gray-500 text-center py-8">No chart panels yet. Create one above.</p>
      )}

      {panels.map(panel => (
        <ChartPanelCard key={panel.id} panel={panel} allItems={items} onRefresh={onRefresh} />
      ))}
    </div>
  );
}

// --- Single Chart Panel Card ---

function ChartPanelCard({ panel, allItems, onRefresh }: { panel: ChartPanel; allItems: CompareItem[]; onRefresh: () => void }) {
  const [showPicker, setShowPicker] = useState(false);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(panel.name);
  const [dailyData, setDailyData] = useState<Record<number, DailyPricePoint[]>>({});

  // Fetch daily prices for all items in this panel
  useEffect(() => {
    if (panel.items.length === 0) return;
    Promise.all(
      panel.items.map(async (item) => {
        const data = await compareApi.getDailyPrices(item.id);
        return [item.id, data] as const;
      })
    ).then(results => {
      const map: Record<number, DailyPricePoint[]> = {};
      for (const [id, data] of results) map[id] = data;
      setDailyData(map);
    });
  }, [panel.items]);

  // Merge daily data into a single chart dataset
  const allDates = new Set<string>();
  for (const points of Object.values(dailyData)) {
    for (const p of points) allDates.add(p.date);
  }
  const sortedDates = [...allDates].sort();

  const chartData = sortedDates.map(date => {
    const row: Record<string, any> = { date };
    for (const item of panel.items) {
      const points = dailyData[item.id] || [];
      const match = points.find(p => p.date === date);
      if (match) row[`item_${item.id}`] = parsePrice(match.price);
    }
    return row;
  });

  const handleRename = async () => {
    if (name.trim() && name !== panel.name) {
      await compareApi.updatePanel(panel.id, name.trim());
      onRefresh();
    }
    setEditing(false);
  };

  const handleRemoveItem = async (itemId: number) => {
    await compareApi.removeItemFromPanel(panel.id, itemId);
    onRefresh();
  };

  const handleDelete = async () => {
    if (confirm('Delete this panel?')) {
      await compareApi.deletePanel(panel.id);
      onRefresh();
    }
  };

  return (
    <div className="bg-gray-800 rounded-lg border border-gray-700 overflow-hidden">
      {/* Panel header */}
      <div className="p-4 flex items-center justify-between border-b border-gray-700">
        <div className="flex items-center gap-2">
          {editing ? (
            <input
              className="bg-gray-700 border border-gray-600 rounded px-2 py-1 text-sm"
              value={name}
              onChange={(e) => setName(e.target.value)}
              onBlur={handleRename}
              onKeyDown={(e) => e.key === 'Enter' && handleRename()}
              autoFocus
            />
          ) : (
            <h3
              className="font-semibold text-sm cursor-pointer hover:text-purple-400"
              onClick={() => setEditing(true)}
              title="Click to rename"
            >
              {panel.name}
            </h3>
          )}
          <span className="text-xs text-gray-500">({panel.items.length} items)</span>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => setShowPicker(!showPicker)}
            className="px-2 py-1 text-xs rounded bg-purple-800 hover:bg-purple-700"
          >
            {showPicker ? 'Close' : 'Add Items'}
          </button>
          <button
            onClick={handleDelete}
            className="px-2 py-1 text-xs rounded bg-red-900 hover:bg-red-800"
          >
            Delete
          </button>
        </div>
      </div>

      {/* Item picker */}
      {showPicker && (
        <ItemPicker
          allItems={allItems}
          existingIds={new Set(panel.items.map(i => i.id))}
          onAdd={async (ids) => {
            await compareApi.addItemsToPanel(panel.id, ids);
            setShowPicker(false);
            onRefresh();
          }}
        />
      )}

      {/* Items list — vertical, sorted by lowest price */}
      {panel.items.length > 0 && (
        <div className="px-4 py-2 border-b border-gray-700 space-y-1">
          {[...panel.items]
            .sort((a, b) => {
              const pa = a.last_price ? parsePrice(a.last_price) : Infinity;
              const pb = b.last_price ? parsePrice(b.last_price) : Infinity;
              return pa - pb;
            })
            .map((item) => {
              const colorIdx = panel.items.findIndex(i => i.id === item.id);
              const isMissing = item.alert_status === 'item_missing';
              return (
                <div key={item.id} className={`flex items-center gap-2 text-xs ${isMissing ? 'bg-red-900/30 rounded px-1 py-0.5' : ''}`}>
                  <span className="w-2 h-2 rounded-full flex-shrink-0" style={{ backgroundColor: isMissing ? '#ef4444' : CHART_COLORS[colorIdx % CHART_COLORS.length] }} />
                  <span className="text-gray-400 w-16 flex-shrink-0">{item.vendor_name || '—'}</span>
                  <span className="flex-1 truncate">{item.item_name}</span>
                  {isMissing && (
                    <span className="text-xs bg-red-600 text-white px-1.5 py-0.5 rounded font-bold flex-shrink-0">MISSING</span>
                  )}
                  <span className={`font-mono flex-shrink-0 ${isMissing ? 'text-red-400 line-through' : 'text-green-400'}`}>{item.last_price || '—'}</span>
                  <button
                    onClick={() => handleRemoveItem(item.id)}
                    className="text-gray-500 hover:text-red-400 flex-shrink-0"
                  >
                    x
                  </button>
                </div>
              );
            })}
        </div>
      )}

      {/* Chart */}
      <div className="p-4">
        {panel.items.length === 0 ? (
          <p className="text-gray-500 text-xs text-center py-6">Add items to see the comparison chart.</p>
        ) : chartData.length < 2 ? (
          <p className="text-gray-500 text-xs text-center py-6">Not enough data for chart (need 2+ days).</p>
        ) : (
          <ResponsiveContainer width="100%" height={250}>
            <LineChart data={chartData}>
              <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#9ca3af' }} tickFormatter={(v: string) => v.slice(5)} />
              <YAxis tick={{ fontSize: 10, fill: '#9ca3af' }} tickFormatter={(v: number) => `${(v / 1000).toFixed(0)}k`} width={50} />
              <Tooltip
                contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151', borderRadius: '8px', fontSize: '12px' }}
                labelStyle={{ color: '#9ca3af' }}
              />
              <Legend
                wrapperStyle={{ fontSize: '11px' }}
                formatter={(value: string) => {
                  const id = parseInt(value.replace('item_', ''));
                  const item = panel.items.find(i => i.id === id);
                  return item ? `${item.vendor_name ? item.vendor_name + ': ' : ''}${item.item_name}` : value;
                }}
              />
              {panel.items.map((item, idx) => (
                <Line
                  key={item.id}
                  type="monotone"
                  dataKey={`item_${item.id}`}
                  stroke={CHART_COLORS[idx % CHART_COLORS.length]}
                  strokeWidth={2}
                  dot={{ fill: CHART_COLORS[idx % CHART_COLORS.length], r: 3 }}
                  connectNulls
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>

      {/* Margin Calculator */}
      {panel.items.length > 0 && (
        <MarginCalculator items={panel.items} />
      )}
    </div>
  );
}

// --- Item Picker for adding items to a panel ---

// --- Margin Calculator for Panel Items ---

function MarginCalculator({ items }: { items: { id: number; item_name: string; vendor_name?: string | null; last_price: string | null }[] }) {
  const [open, setOpen] = useState(false);
  const [feeRate, setFeeRate] = useState(MARGIN_DEFAULTS.feeRate);
  const [taxRate, setTaxRate] = useState(MARGIN_DEFAULTS.taxRate);
  const [csRate, setCsRate] = useState(MARGIN_DEFAULTS.csRate);

  const sorted = [...items]
    .filter(i => i.last_price)
    .sort((a, b) => parsePrice(a.last_price!) - parsePrice(b.last_price!));

  return (
    <div className="border-t border-gray-700">
      <button
        onClick={() => setOpen(!open)}
        className="w-full px-4 py-2 text-left text-sm flex items-center justify-between hover:bg-gray-800/50"
      >
        <span className="font-medium text-purple-400">판매가 계산기 (Sell Price Calculator)</span>
        <span className="text-xs text-gray-500">{open ? 'hide' : 'show'}</span>
      </button>

      {open && (
        <div className="px-4 pb-4">
          {/* Rate inputs */}
          <div className="flex gap-4 mb-3 text-xs">
            <label className="flex items-center gap-1">
              <span className="text-gray-400">수수료</span>
              <input
                type="number" step="0.1" className="w-16 bg-gray-700 border border-gray-600 rounded px-2 py-1 text-xs text-right"
                value={feeRate} onChange={(e) => setFeeRate(parseFloat(e.target.value) || 0)}
              />
              <span className="text-gray-500">%</span>
            </label>
            <label className="flex items-center gap-1">
              <span className="text-gray-400">소득세</span>
              <input
                type="number" step="0.1" className="w-16 bg-gray-700 border border-gray-600 rounded px-2 py-1 text-xs text-right"
                value={taxRate} onChange={(e) => setTaxRate(parseFloat(e.target.value) || 0)}
              />
              <span className="text-gray-500">%</span>
            </label>
            <label className="flex items-center gap-1">
              <span className="text-gray-400">CS/기타</span>
              <input
                type="number" step="0.1" className="w-16 bg-gray-700 border border-gray-600 rounded px-2 py-1 text-xs text-right"
                value={csRate} onChange={(e) => setCsRate(parseFloat(e.target.value) || 0)}
              />
              <span className="text-gray-500">%</span>
            </label>
          </div>

          {/* Table */}
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="text-gray-500 border-b border-gray-700">
                  <th className="text-left py-1.5 pr-2">Vendor</th>
                  <th className="text-left py-1.5 pr-2">Item</th>
                  <th className="text-right py-1.5 pr-3">공급가</th>
                  {MARGIN_TARGETS.map(m => (
                    <th key={m} className="text-right py-1.5 pr-3 text-purple-400">{m}% 판매가</th>
                  ))}
                  {MARGIN_TARGETS.map(m => (
                    <th key={`p-${m}`} className="text-right py-1.5 pr-3 text-green-400">{m}% 순이익</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sorted.map((item) => {
                  const supply = parsePrice(item.last_price!);
                  return (
                    <tr key={item.id} className="border-b border-gray-800 hover:bg-gray-800/30">
                      <td className="py-1.5 pr-2 text-gray-400">{item.vendor_name || '—'}</td>
                      <td className="py-1.5 pr-2 truncate max-w-[180px]">{item.item_name}</td>
                      <td className="py-1.5 pr-3 text-right font-mono">{formatWon(supply)}</td>
                      {MARGIN_TARGETS.map(m => {
                        const sell = calcSellPrice(supply, m, feeRate, taxRate, csRate);
                        return (
                          <td key={m} className="py-1.5 pr-3 text-right font-mono text-purple-300">
                            {formatWon(sell)}
                          </td>
                        );
                      })}
                      {MARGIN_TARGETS.map(m => {
                        const profit = supply * (m / 100);
                        return (
                          <td key={`p-${m}`} className="py-1.5 pr-3 text-right font-mono text-green-400">
                            {formatWon(profit)}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}


function fuzzyMatch(text: string, query: string): boolean {
  const t = text.toLowerCase();
  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  return terms.every(term => t.includes(term));
}

function ItemPicker({ allItems, existingIds, onAdd }: { allItems: CompareItem[]; existingIds: Set<number>; onAdd: (ids: number[]) => void }) {
  const available = allItems.filter(i => !existingIds.has(i.id));
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [filter, setFilter] = useState('');

  const filtered = (filter.trim()
    ? available.filter(item => {
        const searchable = `${item.item_name} ${item.vendor_name || ''} ${item.last_price || ''}`;
        return fuzzyMatch(searchable, filter);
      })
    : available
  ).sort((a, b) => {
    const pa = a.last_price ? parsePrice(a.last_price) : 0;
    const pb = b.last_price ? parsePrice(b.last_price) : 0;
    return pa - pb; // ascending (lowest first)
  });

  const toggle = (id: number) => {
    setSelected(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <div className="border-b border-gray-700 p-4 bg-gray-900/50">
      {available.length === 0 ? (
        <p className="text-gray-500 text-xs">All items already added to this panel.</p>
      ) : (
        <>
          <div className="flex gap-2 mb-3">
            <input
              className="flex-1 bg-gray-800 border border-gray-700 rounded px-3 py-1.5 text-sm"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Filter items... (e.g. 천혜향 3kg 소과)"
              autoFocus
            />
            <span className="text-xs text-gray-500 self-center whitespace-nowrap">
              {filtered.length}/{available.length}
            </span>
          </div>
          {filtered.length > 0 && (
            <div className="flex gap-2 mb-2">
              <button
                onClick={() => { const ids = new Set(selected); filtered.forEach(i => ids.add(i.id)); setSelected(ids); }}
                className="text-xs text-purple-400 hover:text-purple-300"
              >
                Select filtered ({filtered.length})
              </button>
              {selected.size > 0 && (
                <button onClick={() => setSelected(new Set())} className="text-xs text-gray-400 hover:text-gray-300">
                  Clear selection
                </button>
              )}
            </div>
          )}
          <div className="space-y-1 max-h-64 overflow-y-auto mb-3">
            {filtered.map(item => (
              <div
                key={item.id}
                onClick={() => toggle(item.id)}
                className={`flex items-center gap-2 p-2 rounded cursor-pointer text-sm ${
                  selected.has(item.id) ? 'bg-purple-900/30 border border-purple-500' : 'bg-gray-800 border border-gray-700 hover:border-gray-600'
                }`}
              >
                <input type="checkbox" checked={selected.has(item.id)} onChange={() => toggle(item.id)} className="accent-purple-500" />
                <span>{item.item_name}</span>
                {item.vendor_name && <span className="text-xs text-gray-400">— {item.vendor_name}</span>}
                <span className="ml-auto font-mono text-xs text-gray-400">{item.last_price || '—'}</span>
              </div>
            ))}
            {filtered.length === 0 && filter && (
              <p className="text-gray-500 text-xs text-center py-3">No items match "{filter}"</p>
            )}
          </div>
          {selected.size > 0 && (
            <button
              onClick={() => onAdd([...selected])}
              className="px-3 py-1.5 bg-purple-700 hover:bg-purple-600 rounded text-sm"
            >
              Add {selected.size} item(s) to panel
            </button>
          )}
        </>
      )}
    </div>
  );
}

// --- Add Website ---

function CompareAddWebsite({ onAdded }: { onAdded: () => void }) {
  return (
    <VendorDiscover
      discoverFn={compareApi.discover}
      onTrackItems={async (items, vendor, keyword) => {
        for (const item of items) {
          await compareApi.addWebsiteItem({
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

// --- Add Sheet ---

function CompareAddSheet({ onAdded }: { onAdded: () => void }) {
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
        await compareApi.addSheetItem({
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
      <h2 className="text-lg font-semibold">Add Google Sheet Items to Compare</h2>
      <div className="grid grid-cols-2 gap-4">
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Google Sheet URL</label>
          <input className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm" value={sheetUrl} onChange={(e) => setSheetUrl(e.target.value)} placeholder="https://docs.google.com/spreadsheets/d/..." />
        </div>
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Vendor Name (optional)</label>
          <input className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm" value={vendorName} onChange={(e) => setVendorName(e.target.value)} placeholder="e.g. 제주농장" />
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
