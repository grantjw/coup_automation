import { useState, useCallback, useRef } from 'react';
import { sheetApi, SheetGridPreview, FieldRange, DiscoveredSheetItem } from './api';

interface SheetSelectorProps {
  sheetUrl: string;
  sheetIndex?: number;
  onItemsSelected: (items: SelectedSheetItem[]) => void;
}

export interface SelectedSheetItem {
  item_name: string;
  fields: { name: string; cell: string }[];
  expected_values: Record<string, string>;
  price: string;
}

const FIELD_COLORS: Record<string, string> = {
  item_name: '#3b82f6',  // blue
  price: '#22c55e',      // green
  size: '#f59e0b',       // amber
  specs: '#a855f7',      // purple
  weight: '#ec4899',     // pink
  grade: '#06b6d4',      // cyan
};

function colToIndex(col: string): number {
  let result = 0;
  for (const c of col.toUpperCase()) {
    result = result * 26 + (c.charCodeAt(0) - 64);
  }
  return result - 1;
}

function indexToCol(idx: number): string {
  let result = '';
  idx += 1;
  while (idx > 0) {
    const rem = (idx - 1) % 26;
    result = String.fromCharCode(65 + rem) + result;
    idx = Math.floor((idx - 1) / 26);
  }
  return result;
}

export default function SheetSelector({ sheetUrl, sheetIndex, onItemsSelected }: SheetSelectorProps) {
  const [grid, setGrid] = useState<SheetGridPreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [rangeHint, setRangeHint] = useState('A1:Z100');

  // Field definitions
  const [fieldRanges, setFieldRanges] = useState<FieldRange[]>([
    { name: 'item_name', range: '' },
    { name: 'price', range: '' },
  ]);

  // Cell selection state
  const [selecting, setSelecting] = useState(false);
  const [selectStart, setSelectStart] = useState<[number, number] | null>(null);
  const [selectEnd, setSelectEnd] = useState<[number, number] | null>(null);
  const [activeFieldIdx, setActiveFieldIdx] = useState<number | null>(null);

  // Discovered items
  const [discovered, setDiscovered] = useState<DiscoveredSheetItem[]>([]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [discovering, setDiscovering] = useState(false);

  const tableRef = useRef<HTMLDivElement>(null);

  const fetchPreview = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await sheetApi.preview({
        sheet_url: sheetUrl,
        sheet_index: sheetIndex,
        range_hint: rangeHint,
      });
      setGrid(data);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  const getCellRef = useCallback((rowIdx: number, colIdx: number): string => {
    if (!grid) return '';
    const col = indexToCol(colToIndex(grid.start_col) + colIdx);
    const row = grid.start_row + rowIdx;
    return `${col}${row}`;
  }, [grid]);

  const getRangeRef = useCallback((start: [number, number], end: [number, number]): string => {
    const r1 = Math.min(start[0], end[0]);
    const r2 = Math.max(start[0], end[0]);
    const c1 = Math.min(start[1], end[1]);
    const c2 = Math.max(start[1], end[1]);
    const startRef = getCellRef(r1, c1);
    const endRef = getCellRef(r2, c2);
    return startRef === endRef ? startRef : `${startRef}:${endRef}`;
  }, [getCellRef]);

  const handleCellMouseDown = (rowIdx: number, colIdx: number) => {
    if (activeFieldIdx === null) return;
    setSelecting(true);
    setSelectStart([rowIdx, colIdx]);
    setSelectEnd([rowIdx, colIdx]);
  };

  const handleCellMouseEnter = (rowIdx: number, colIdx: number) => {
    if (selecting && selectStart) {
      setSelectEnd([rowIdx, colIdx]);
    }
  };

  const handleCellMouseUp = () => {
    if (selecting && selectStart && selectEnd && activeFieldIdx !== null) {
      const range = getRangeRef(selectStart, selectEnd);
      setFieldRanges(prev => prev.map((f, i) => i === activeFieldIdx ? { ...f, range } : f));
      setSelecting(false);
      setSelectStart(null);
      setSelectEnd(null);
      setActiveFieldIdx(null);
    }
  };

  const isCellInSelection = (rowIdx: number, colIdx: number): boolean => {
    if (!selecting || !selectStart || !selectEnd) return false;
    const r1 = Math.min(selectStart[0], selectEnd[0]);
    const r2 = Math.max(selectStart[0], selectEnd[0]);
    const c1 = Math.min(selectStart[1], selectEnd[1]);
    const c2 = Math.max(selectStart[1], selectEnd[1]);
    return rowIdx >= r1 && rowIdx <= r2 && colIdx >= c1 && colIdx <= c2;
  };

  const isCellInFieldRange = (rowIdx: number, colIdx: number): string | null => {
    if (!grid) return null;
    for (const field of fieldRanges) {
      if (!field.range) continue;
      try {
        const m = field.range.match(/([A-Z]+)(\d+):([A-Z]+)(\d+)/);
        if (!m) {
          const m2 = field.range.match(/([A-Z]+)(\d+)/);
          if (m2) {
            const fc = colToIndex(m2[1]) - colToIndex(grid.start_col);
            const fr = parseInt(m2[2]) - grid.start_row;
            if (rowIdx === fr && colIdx === fc) return field.name;
          }
          continue;
        }
        const c1 = colToIndex(m[1]) - colToIndex(grid.start_col);
        const r1 = parseInt(m[2]) - grid.start_row;
        const c2 = colToIndex(m[3]) - colToIndex(grid.start_col);
        const r2 = parseInt(m[4]) - grid.start_row;
        if (rowIdx >= r1 && rowIdx <= r2 && colIdx >= c1 && colIdx <= c2) {
          return field.name;
        }
      } catch { continue; }
    }
    return null;
  };

  const addField = () => {
    setFieldRanges(prev => [...prev, { name: '', range: '' }]);
  };

  const removeField = (idx: number) => {
    setFieldRanges(prev => prev.filter((_, i) => i !== idx));
  };

  const handleDiscover = async () => {
    const validFields = fieldRanges.filter(f => f.name && f.range);
    if (validFields.length === 0) return;

    setDiscovering(true);
    setError('');
    try {
      const items = await sheetApi.discover({
        sheet_url: sheetUrl,
        sheet_index: sheetIndex,
        field_ranges: validFields,
      });
      setDiscovered(items);
      setSelected(new Set());
    } catch (e: any) {
      setError(e.message);
    } finally {
      setDiscovering(false);
    }
  };

  const handleTrackSelected = () => {
    const items: SelectedSheetItem[] = [];
    for (const idx of [...selected].sort((a, b) => a - b)) {
      const item = discovered[idx];
      const expected: Record<string, string> = {};
      for (const f of item._fields) {
        if (f.name !== 'price') {
          expected[f.name] = (item as any)[f.name] || '';
        }
      }
      items.push({
        item_name: (item.item_name || '') + (item.size ? ` ${item.size}` : ''),
        fields: item._fields,
        expected_values: expected,
        price: item.price || '',
      });
    }
    onItemsSelected(items);
  };

  return (
    <div className="space-y-4">
      {/* Range hint + preview button */}
      <div className="flex gap-2 items-end">
        <div className="flex-1">
          <label className="block text-xs text-gray-400 mb-1">Preview Range</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={rangeHint}
            onChange={(e) => setRangeHint(e.target.value)}
            placeholder="A1:Z100"
          />
        </div>
        <button
          onClick={fetchPreview}
          disabled={loading || !sheetUrl}
          className="px-4 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-gray-700 rounded text-sm"
        >
          {loading ? 'Loading...' : 'Preview Sheet'}
        </button>
      </div>

      {error && <p className="text-red-400 text-sm">{error}</p>}

      {/* Field definitions */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold">Field Definitions</h3>
          <button onClick={addField} className="text-xs text-blue-400 hover:text-blue-300">+ Add Field</button>
        </div>
        {fieldRanges.map((field, idx) => (
          <div key={idx} className="flex gap-2 items-center">
            <input
              className="w-32 bg-gray-800 border border-gray-700 rounded px-2 py-1.5 text-sm"
              value={field.name}
              onChange={(e) => setFieldRanges(prev => prev.map((f, i) => i === idx ? { ...f, name: e.target.value } : f))}
              placeholder="field name"
            />
            <input
              className="flex-1 bg-gray-800 border border-gray-700 rounded px-2 py-1.5 text-sm font-mono"
              value={field.range}
              onChange={(e) => setFieldRanges(prev => prev.map((f, i) => i === idx ? { ...f, range: e.target.value } : f))}
              placeholder="e.g. J114:J141"
            />
            <button
              onClick={() => setActiveFieldIdx(activeFieldIdx === idx ? null : idx)}
              className={`px-2 py-1.5 text-xs rounded ${activeFieldIdx === idx ? 'bg-purple-700 text-white' : 'bg-gray-700 hover:bg-gray-600'}`}
              title="Click then drag on the sheet to select cells"
            >
              {activeFieldIdx === idx ? 'Selecting...' : 'Select'}
            </button>
            {idx >= 2 && (
              <button onClick={() => removeField(idx)} className="text-gray-500 hover:text-red-400 text-xs">x</button>
            )}
          </div>
        ))}
        {activeFieldIdx !== null && (
          <p className="text-xs text-purple-400">Click and drag on the sheet below to select cells for "{fieldRanges[activeFieldIdx]?.name || 'field'}"</p>
        )}
      </div>

      {/* Sheet grid preview */}
      {grid && (
        <div
          ref={tableRef}
          className="overflow-auto max-h-96 border border-gray-700 rounded-lg"
          onMouseUp={handleCellMouseUp}
          onMouseLeave={() => { if (selecting) handleCellMouseUp(); }}
        >
          <table className="text-xs border-collapse w-full" style={{ userSelect: 'none' }}>
            <thead className="sticky top-0 z-10">
              <tr className="bg-gray-800">
                <th className="px-1 py-1 border border-gray-700 text-gray-500 w-10">#</th>
                {grid.rows[0]?.map((_, colIdx) => (
                  <th key={colIdx} className="px-2 py-1 border border-gray-700 text-gray-500 min-w-[80px]">
                    {indexToCol(colToIndex(grid.start_col) + colIdx)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {grid.rows.map((row, rowIdx) => (
                <tr key={rowIdx} className="hover:bg-gray-800/50">
                  <td className="px-1 py-1 border border-gray-700 text-gray-500 text-center">
                    {grid.start_row + rowIdx}
                  </td>
                  {row.map((cell, colIdx) => {
                    const inSelection = isCellInSelection(rowIdx, colIdx);
                    const fieldName = isCellInFieldRange(rowIdx, colIdx);
                    const bgColor = inSelection
                      ? 'rgba(168, 85, 247, 0.3)'
                      : fieldName
                        ? (FIELD_COLORS[fieldName] || '#6366f1') + '33'
                        : undefined;
                    return (
                      <td
                        key={colIdx}
                        className={`px-2 py-1 border border-gray-700 cursor-crosshair truncate max-w-[150px] ${fieldName ? 'font-medium' : ''}`}
                        style={{ backgroundColor: bgColor }}
                        onMouseDown={() => handleCellMouseDown(rowIdx, colIdx)}
                        onMouseEnter={() => handleCellMouseEnter(rowIdx, colIdx)}
                        title={cell}
                      >
                        {cell}
                        {fieldName && (
                          <span className="ml-1 text-[9px] opacity-60">[{fieldName}]</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Discover button */}
      {fieldRanges.some(f => f.name && f.range) && (
        <button
          onClick={handleDiscover}
          disabled={discovering}
          className="px-4 py-2 bg-green-700 hover:bg-green-600 disabled:bg-gray-700 rounded text-sm"
        >
          {discovering ? 'Discovering...' : 'Discover Items from Ranges'}
        </button>
      )}

      {/* Discovered items */}
      {discovered.length > 0 && (
        <div>
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-sm font-semibold">Found {discovered.length} items:</h3>
            <div className="flex gap-2">
              <button
                onClick={() => setSelected(selected.size === discovered.length ? new Set() : new Set(discovered.map((_, i) => i)))}
                className="text-xs text-blue-400"
              >
                {selected.size === discovered.length ? 'Deselect All' : 'Select All'}
              </button>
            </div>
          </div>
          <div className="space-y-1 max-h-72 overflow-y-auto">
            {discovered.map((item, i) => (
              <div
                key={i}
                onClick={() => {
                  setSelected(prev => {
                    const next = new Set(prev);
                    if (next.has(i)) next.delete(i); else next.add(i);
                    return next;
                  });
                }}
                className={`flex items-center gap-3 p-2 bg-gray-800 border rounded cursor-pointer text-sm ${
                  selected.has(i) ? 'border-blue-500 bg-blue-900/20' : 'border-gray-700 hover:border-gray-600'
                }`}
              >
                <input type="checkbox" checked={selected.has(i)} readOnly className="accent-blue-500" />
                <div className="flex-1 min-w-0">
                  <span>{item.item_name || ''}</span>
                  {item.size && <span className="ml-2 text-xs text-gray-400">{item.size}</span>}
                  {Object.entries(item).filter(([k]) => !['item_name', 'size', 'price', '_row', '_fields'].includes(k)).map(([k, v]) => (
                    <span key={k} className="ml-2 text-xs text-gray-500">{k}: {String(v)}</span>
                  ))}
                </div>
                <span className="font-mono text-green-400">{item.price || '—'}</span>
              </div>
            ))}
          </div>
          {selected.size > 0 && (
            <button
              onClick={handleTrackSelected}
              className="mt-3 px-4 py-2 bg-green-700 hover:bg-green-600 rounded text-sm font-medium"
            >
              Track {selected.size} Item{selected.size > 1 ? 's' : ''}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
