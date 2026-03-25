import { useState, useEffect, useCallback } from 'react';
import { api, TrackedItem, PriceHistory, CheckLog, DiscoveredItem } from './api';

type Tab = 'items' | 'add-website' | 'add-sheet';

function formatDate(s: string | null) {
  if (!s) return '—';
  const d = new Date(s);
  return d.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' });
}

export default function App() {
  const [tab, setTab] = useState<Tab>('items');
  const [items, setItems] = useState<TrackedItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    try {
      setItems(await api.getItems());
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  return (
    <div className="min-h-screen bg-gray-900 text-gray-100">
      <header className="bg-gray-800 border-b border-gray-700 px-6 py-4">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <h1 className="text-xl font-bold">B2B Price Monitor</h1>
          <div className="flex gap-2">
            <button
              onClick={() => { api.triggerCheck(); setError('Check started'); setTimeout(() => setError(''), 2000); }}
              className="px-3 py-1.5 bg-green-700 hover:bg-green-600 rounded text-sm"
            >
              Check Now
            </button>
            <button onClick={refresh} className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 rounded text-sm">
              Refresh
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto p-6">
        {error && (
          <div className="mb-4 p-3 bg-yellow-900/50 border border-yellow-700 rounded text-yellow-200 text-sm">
            {error}
          </div>
        )}

        {/* Tab bar */}
        <div className="flex gap-1 mb-6 border-b border-gray-700 pb-2">
          {[
            ['items', 'Tracked Items'],
            ['add-website', '+ Website'],
            ['add-sheet', '+ Google Sheet'],
          ].map(([key, label]) => (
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

        {tab === 'items' && <ItemList items={items} onRefresh={refresh} />}
        {tab === 'add-website' && <AddWebsite onAdded={() => { setTab('items'); refresh(); }} />}
        {tab === 'add-sheet' && <AddSheet onAdded={() => { setTab('items'); refresh(); }} />}
      </main>
    </div>
  );
}

// --- Item List ---

function ItemList({ items, onRefresh }: { items: TrackedItem[]; onRefresh: () => void }) {
  const [expandedId, setExpandedId] = useState<number | null>(null);

  if (items.length === 0) {
    return <p className="text-gray-500 text-center py-12">No tracked items yet. Add one above.</p>;
  }

  return (
    <div className="space-y-3">
      {items.map((item) => (
        <div key={item.id} className="bg-gray-800 rounded-lg border border-gray-700">
          <div
            className="p-4 flex items-center justify-between cursor-pointer"
            onClick={() => setExpandedId(expandedId === item.id ? null : item.id)}
          >
            <div className="flex-1">
              <div className="flex items-center gap-2">
                <span className={`w-2 h-2 rounded-full ${item.is_active ? 'bg-green-500' : 'bg-gray-500'}`} />
                <span className="font-medium">{item.item_name}</span>
                <span className="text-xs text-gray-500 bg-gray-700 px-2 py-0.5 rounded">
                  {item.source_type === 'website' ? 'Website' : 'Sheet'}
                </span>
              </div>
              <div className="mt-1 text-sm text-gray-400">
                Price: <span className="text-white font-mono">{item.last_price || '—'}</span>
                <span className="mx-2">|</span>
                Last check: {formatDate(item.last_checked_at)}
              </div>
            </div>
            <div className="flex gap-2">
              <button
                onClick={(e) => { e.stopPropagation(); api.toggleItem(item.id).then(onRefresh); }}
                className={`px-2 py-1 text-xs rounded ${item.is_active ? 'bg-yellow-800 hover:bg-yellow-700' : 'bg-green-800 hover:bg-green-700'}`}
              >
                {item.is_active ? 'Pause' : 'Resume'}
              </button>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  if (confirm('Delete this item?')) api.deleteItem(item.id).then(onRefresh);
                }}
                className="px-2 py-1 text-xs rounded bg-red-900 hover:bg-red-800"
              >
                Delete
              </button>
            </div>
          </div>
          {expandedId === item.id && <ItemDetail item={item} />}
        </div>
      ))}
    </div>
  );
}

function ItemDetail({ item }: { item: TrackedItem }) {
  const [history, setHistory] = useState<PriceHistory[]>([]);
  const [logs, setLogs] = useState<CheckLog[]>([]);
  const [view, setView] = useState<'history' | 'logs'>('history');

  useEffect(() => {
    api.getHistory(item.id).then(setHistory);
    api.getLogs(item.id).then(setLogs);
  }, [item.id]);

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
      </div>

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
  const [url, setUrl] = useState('');
  const [loginId, setLoginId] = useState('');
  const [loginPw, setLoginPw] = useState('');
  const [keyword, setKeyword] = useState('');
  const [discovering, setDiscovering] = useState(false);
  const [discovered, setDiscovered] = useState<DiscoveredItem[]>([]);
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);

  const handleDiscover = async () => {
    setError('');
    setDiscovering(true);
    try {
      const items = await api.discover({ url, login_id: loginId, login_pw: loginPw, search_keyword: keyword });
      setDiscovered(items);
      if (items.length === 0) setError('No items found. Check your URL, credentials, and search keyword.');
    } catch (e: any) {
      setError(e.message);
    } finally {
      setDiscovering(false);
    }
  };

  const handleSelect = async (item: DiscoveredItem) => {
    setAdding(true);
    try {
      await api.addWebsiteItem({
        item_name: item.item_name,
        url,
        login_id: loginId,
        login_pw: loginPw,
        search_keyword: keyword,
        product_name: item.product_name,
        initial_price: item.price,
      });
      onAdded();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">Add Website Item</h2>
      <p className="text-sm text-gray-400">Enter login credentials and search keyword to discover items.</p>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="block text-xs text-gray-400 mb-1">URL</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={url} onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.adminplus.co.kr/partner/?mod=product&actpage=prt.list"
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Search Keyword</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={keyword} onChange={(e) => setKeyword(e.target.value)}
            placeholder="천혜향"
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Login ID</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={loginId} onChange={(e) => setLoginId(e.target.value)}
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Password</label>
          <input
            type="password"
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={loginPw} onChange={(e) => setLoginPw(e.target.value)}
          />
        </div>
      </div>

      <button
        onClick={handleDiscover}
        disabled={discovering || !url || !loginId || !loginPw || !keyword}
        className="px-4 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-gray-700 disabled:text-gray-500 rounded text-sm"
      >
        {discovering ? 'Discovering...' : 'Discover Items'}
      </button>

      {error && <p className="text-red-400 text-sm">{error}</p>}

      {discovered.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold mb-2">Found {discovered.length} items — click to track:</h3>
          <div className="space-y-1 max-h-96 overflow-y-auto">
            {discovered.map((item, i) => (
              <div
                key={i}
                onClick={() => !adding && handleSelect(item)}
                className="flex items-center justify-between p-3 bg-gray-800 border border-gray-700 rounded hover:border-blue-500 cursor-pointer"
              >
                <div>
                  <div className="text-sm">{item.item_name}</div>
                  <div className="text-xs text-gray-500">{item.product_name}</div>
                </div>
                <div className="text-sm font-mono text-green-400">{item.price}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// --- Add Google Sheet Item ---

function AddSheet({ onAdded }: { onAdded: () => void }) {
  const [itemName, setItemName] = useState('');
  const [sheetUrl, setSheetUrl] = useState('');
  const [sheetIndex, setSheetIndex] = useState(3);
  const [cellRange, setCellRange] = useState('E434:F434');
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);

  const handleAdd = async () => {
    setError('');
    setAdding(true);
    try {
      await api.addSheetItem({
        item_name: itemName,
        sheet_url: sheetUrl,
        sheet_index: sheetIndex,
        cell_range: cellRange,
      });
      onAdded();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">Add Google Sheet Item</h2>
      <p className="text-sm text-gray-400">Track a price from a public Google Sheet.</p>

      <div className="grid grid-cols-2 gap-4">
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Item Name</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={itemName} onChange={(e) => setItemName(e.target.value)}
            placeholder="Item display name"
          />
        </div>
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Google Sheet URL</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={sheetUrl} onChange={(e) => setSheetUrl(e.target.value)}
            placeholder="https://docs.google.com/spreadsheets/d/..."
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Sheet Tab (1-based)</label>
          <input
            type="number" min={1}
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={sheetIndex + 1}
            onChange={(e) => setSheetIndex(Math.max(0, parseInt(e.target.value || '1') - 1))}
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Cell Range (e.g. E434:F434)</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={cellRange} onChange={(e) => setCellRange(e.target.value)}
            placeholder="E434:F434"
          />
        </div>
      </div>

      <button
        onClick={handleAdd}
        disabled={adding || !itemName || !sheetUrl || !cellRange}
        className="px-4 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-gray-700 disabled:text-gray-500 rounded text-sm"
      >
        {adding ? 'Adding...' : 'Add Item'}
      </button>

      {error && <p className="text-red-400 text-sm">{error}</p>}
    </div>
  );
}
