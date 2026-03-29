import { useState, useEffect } from 'react';
import { vendorApi, VendorRecord, DiscoveredItem } from './api';

interface VendorDiscoverProps {
  /** Called with discovered items + vendor info when user picks items to track */
  onTrackItems: (items: DiscoveredItem[], vendor: VendorRecord, keyword: string) => Promise<void>;
  /** API function to call for discovery */
  discoverFn: (data: { url: string; login_id: string; login_pw: string; search_keyword: string }) => Promise<DiscoveredItem[]>;
}

export default function VendorDiscover({ onTrackItems, discoverFn }: VendorDiscoverProps) {
  const [vendors, setVendors] = useState<VendorRecord[]>([]);
  const [selectedVendorIds, setSelectedVendorIds] = useState<Set<number>>(new Set());
  const [keyword, setKeyword] = useState('');
  const [showManage, setShowManage] = useState(false);

  // Discovery state
  const [discovering, setDiscovering] = useState(false);
  const [discoveryResults, setDiscoveryResults] = useState<{ vendor: VendorRecord; items: DiscoveredItem[]; error?: string }[]>([]);
  const [selectedItems, setSelectedItems] = useState<Set<string>>(new Set()); // "vendorId:itemIdx"
  const [adding, setAdding] = useState(false);
  const [addProgress, setAddProgress] = useState('');
  const [error, setError] = useState('');

  const refreshVendors = () => vendorApi.list().then(setVendors);

  useEffect(() => { refreshVendors(); }, []);

  const toggleVendor = (id: number) => {
    setSelectedVendorIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const handleDiscover = async () => {
    const selected = vendors.filter(v => selectedVendorIds.has(v.id));
    if (selected.length === 0 || !keyword.trim()) return;

    setDiscovering(true);
    setDiscoveryResults([]);
    setSelectedItems(new Set());
    setError('');

    const results: typeof discoveryResults = [];

    for (const vendor of selected) {
      try {
        const items = await discoverFn({
          url: vendor.url,
          login_id: vendor.login_id,
          login_pw: vendor.login_pw,
          search_keyword: keyword.trim(),
        });
        results.push({ vendor, items });
      } catch (e: any) {
        results.push({ vendor, items: [], error: e.message });
      }
      // Update results progressively
      setDiscoveryResults([...results]);
    }

    setDiscovering(false);
  };

  const toggleItem = (key: string) => {
    setSelectedItems(prev => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  };

  const selectAllForVendor = (vendorId: number, items: DiscoveredItem[]) => {
    setSelectedItems(prev => {
      const next = new Set(prev);
      items.forEach((_, i) => next.add(`${vendorId}:${i}`));
      return next;
    });
  };

  const handleTrackSelected = async () => {
    setAdding(true);
    setError('');
    let totalAdded = 0;
    const totalSelected = selectedItems.size;

    try {
      // Group by vendor
      const byVendor = new Map<number, { vendor: VendorRecord; items: DiscoveredItem[] }>();
      for (const key of selectedItems) {
        const [vid, idx] = key.split(':').map(Number);
        const result = discoveryResults.find(r => r.vendor.id === vid);
        if (!result) continue;
        if (!byVendor.has(vid)) byVendor.set(vid, { vendor: result.vendor, items: [] });
        byVendor.get(vid)!.items.push(result.items[idx]);
      }

      for (const [, { vendor, items }] of byVendor) {
        setAddProgress(`Adding from ${vendor.name}... (${totalAdded}/${totalSelected})`);
        await onTrackItems(items, vendor, keyword.trim());
        totalAdded += items.length;
      }

      setAddProgress(`Done! Added ${totalAdded} items.`);
      setSelectedItems(new Set());
      setDiscoveryResults([]);
    } catch (e: any) {
      setError(`Added ${totalAdded}/${totalSelected}, then failed: ${e.message}`);
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">Add Website Items</h2>

      {/* Vendor selection */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <label className="text-sm text-gray-400">Select Vendors</label>
          <div className="flex gap-2">
            <button
              onClick={() => setSelectedVendorIds(selectedVendorIds.size === vendors.length ? new Set() : new Set(vendors.map(v => v.id)))}
              className="text-xs text-blue-400 hover:text-blue-300"
            >
              {selectedVendorIds.size === vendors.length ? 'Deselect All' : 'Select All'}
            </button>
            <button
              onClick={() => setShowManage(!showManage)}
              className="text-xs text-gray-400 hover:text-gray-300"
            >
              {showManage ? 'Close' : 'Manage Vendors'}
            </button>
          </div>
        </div>

        {showManage && <VendorManager vendors={vendors} onRefresh={refreshVendors} />}

        <div className="grid grid-cols-3 gap-2">
          {vendors.map(v => (
            <div
              key={v.id}
              onClick={() => toggleVendor(v.id)}
              className={`p-2 rounded border cursor-pointer text-sm ${
                selectedVendorIds.has(v.id)
                  ? 'border-blue-500 bg-blue-900/20'
                  : 'border-gray-700 bg-gray-800 hover:border-gray-600'
              }`}
            >
              <div className="font-medium">{v.name}</div>
              <div className="text-xs text-gray-500 truncate">{v.login_id}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Keyword + discover */}
      <div className="flex gap-2">
        <input
          className="flex-1 bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          placeholder="Search keyword (e.g. 천혜향)"
          onKeyDown={(e) => e.key === 'Enter' && handleDiscover()}
        />
        <button
          onClick={handleDiscover}
          disabled={discovering || selectedVendorIds.size === 0 || !keyword.trim()}
          className="px-4 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-gray-700 disabled:text-gray-500 rounded text-sm whitespace-nowrap"
        >
          {discovering ? 'Discovering...' : `Discover (${selectedVendorIds.size} vendors)`}
        </button>
      </div>

      {error && <p className="text-red-400 text-sm">{error}</p>}
      {addProgress && <p className="text-blue-400 text-sm">{addProgress}</p>}

      {/* Results grouped by vendor */}
      {discoveryResults.length > 0 && (
        <div className="space-y-3">
          {discoveryResults.map(({ vendor, items, error: vendorError }) => (
            <div key={vendor.id} className="bg-gray-800 border border-gray-700 rounded-lg overflow-hidden">
              <div className="px-4 py-2 bg-gray-750 flex items-center justify-between border-b border-gray-700">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-sm">{vendor.name}</span>
                  <span className="text-xs text-gray-500">{items.length} items</span>
                </div>
                {items.length > 0 && (
                  <button
                    onClick={() => selectAllForVendor(vendor.id, items)}
                    className="text-xs text-blue-400 hover:text-blue-300"
                  >
                    Select all
                  </button>
                )}
              </div>
              {vendorError ? (
                <p className="px-4 py-2 text-red-400 text-xs">{vendorError}</p>
              ) : items.length === 0 ? (
                <p className="px-4 py-2 text-gray-500 text-xs">No items found for "{keyword}"</p>
              ) : (
                <div className="max-h-48 overflow-y-auto">
                  {items.map((item, i) => {
                    const key = `${vendor.id}:${i}`;
                    return (
                      <div
                        key={i}
                        onClick={() => !adding && toggleItem(key)}
                        className={`flex items-center gap-2 px-4 py-1.5 cursor-pointer text-sm border-b border-gray-700/50 ${
                          selectedItems.has(key) ? 'bg-blue-900/20' : 'hover:bg-gray-750'
                        }`}
                      >
                        <input type="checkbox" checked={selectedItems.has(key)} readOnly className="accent-blue-500" />
                        <span className="flex-1 truncate">{item.item_name}</span>
                        <span className="font-mono text-green-400 text-xs">{item.price}</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          ))}

          {selectedItems.size > 0 && (
            <button
              onClick={handleTrackSelected}
              disabled={adding}
              className="px-4 py-2 bg-green-700 hover:bg-green-600 disabled:bg-gray-700 rounded text-sm font-medium"
            >
              {adding ? addProgress || 'Adding...' : `Track ${selectedItems.size} Item${selectedItems.size > 1 ? 's' : ''}`}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

// --- Vendor Manager (add/edit/delete) ---

function VendorManager({ vendors, onRefresh }: { vendors: VendorRecord[]; onRefresh: () => void }) {
  const [newName, setNewName] = useState('');
  const [newUrl, setNewUrl] = useState('');
  const [newLoginId, setNewLoginId] = useState('');
  const [newLoginPw, setNewLoginPw] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editFields, setEditFields] = useState<Record<string, string>>({});

  const handleAdd = async () => {
    if (!newName || !newUrl || !newLoginId || !newLoginPw) return;
    await vendorApi.create({ name: newName, url: newUrl, login_id: newLoginId, login_pw: newLoginPw });
    setNewName(''); setNewUrl(''); setNewLoginId(''); setNewLoginPw('');
    onRefresh();
  };

  const handleSaveEdit = async (id: number) => {
    await vendorApi.update(id, editFields);
    setEditingId(null);
    onRefresh();
  };

  const handleDelete = async (id: number) => {
    if (!confirm('Delete this vendor?')) return;
    await vendorApi.delete(id);
    onRefresh();
  };

  return (
    <div className="mb-4 p-3 bg-gray-900 border border-gray-700 rounded-lg space-y-3">
      <h3 className="text-sm font-semibold text-gray-300">Manage Vendors</h3>

      {/* Existing vendors */}
      <div className="space-y-1">
        {vendors.map(v => (
          <div key={v.id}>
            {editingId === v.id ? (
              <div className="grid grid-cols-4 gap-2 p-2 bg-gray-800 rounded">
                <input className="bg-gray-700 border border-gray-600 rounded px-2 py-1 text-xs" value={editFields.name ?? v.name} onChange={(e) => setEditFields(prev => ({ ...prev, name: e.target.value }))} placeholder="Name" />
                <input className="bg-gray-700 border border-gray-600 rounded px-2 py-1 text-xs" value={editFields.url ?? v.url} onChange={(e) => setEditFields(prev => ({ ...prev, url: e.target.value }))} placeholder="URL" />
                <input className="bg-gray-700 border border-gray-600 rounded px-2 py-1 text-xs" value={editFields.login_id ?? v.login_id} onChange={(e) => setEditFields(prev => ({ ...prev, login_id: e.target.value }))} placeholder="Login ID" />
                <div className="flex gap-1">
                  <input className="flex-1 bg-gray-700 border border-gray-600 rounded px-2 py-1 text-xs" value={editFields.login_pw ?? v.login_pw} onChange={(e) => setEditFields(prev => ({ ...prev, login_pw: e.target.value }))} placeholder="Password" />
                  <button onClick={() => handleSaveEdit(v.id)} className="px-2 py-1 text-xs bg-green-800 rounded">Save</button>
                  <button onClick={() => setEditingId(null)} className="px-2 py-1 text-xs bg-gray-700 rounded">X</button>
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-2 text-xs p-1.5 bg-gray-800 rounded">
                <span className="font-medium w-20">{v.name}</span>
                <span className="text-gray-500 flex-1 truncate">{v.url}</span>
                <span className="text-gray-400">{v.login_id}</span>
                <button onClick={() => { setEditingId(v.id); setEditFields({}); }} className="px-1.5 py-0.5 bg-blue-800 rounded hover:bg-blue-700">Edit</button>
                <button onClick={() => handleDelete(v.id)} className="px-1.5 py-0.5 bg-red-900 rounded hover:bg-red-800">Del</button>
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Add new vendor */}
      <div className="grid grid-cols-4 gap-2">
        <input className="bg-gray-800 border border-gray-700 rounded px-2 py-1.5 text-xs" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Vendor name" />
        <input className="bg-gray-800 border border-gray-700 rounded px-2 py-1.5 text-xs" value={newUrl} onChange={(e) => setNewUrl(e.target.value)} placeholder="URL" />
        <input className="bg-gray-800 border border-gray-700 rounded px-2 py-1.5 text-xs" value={newLoginId} onChange={(e) => setNewLoginId(e.target.value)} placeholder="Login ID" />
        <div className="flex gap-1">
          <input className="flex-1 bg-gray-800 border border-gray-700 rounded px-2 py-1.5 text-xs" value={newLoginPw} onChange={(e) => setNewLoginPw(e.target.value)} placeholder="Password" />
          <button onClick={handleAdd} disabled={!newName || !newUrl || !newLoginId || !newLoginPw} className="px-3 py-1.5 text-xs bg-green-700 hover:bg-green-600 disabled:bg-gray-700 rounded whitespace-nowrap">+ Add</button>
        </div>
      </div>
    </div>
  );
}
