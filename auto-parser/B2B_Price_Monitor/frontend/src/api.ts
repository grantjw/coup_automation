const BASE = '/api';

async function request<T>(path: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json();
}

export interface TrackedItem {
  id: number;
  item_name: string;
  source_type: 'website' | 'google_sheet';
  is_active: boolean;
  last_price: string | null;
  last_checked_at: string | null;
  created_at: string;
  vendor_name?: string | null;
  alert_status?: string | null;
  alert_detail?: string | null;
  url?: string;
  login_id?: string;
  search_keyword?: string;
  product_name?: string;
  sheet_url?: string;
  sheet_index?: number;
  cell_range?: string;
}

export interface PriceHistory {
  id: number;
  item_id: number;
  old_price: string | null;
  new_price: string;
  changed_at: string;
}

export interface CheckLog {
  id: number;
  item_id: number;
  status: string;
  price_found: string | null;
  error_message: string | null;
  checked_at: string;
}

export interface RecentChange {
  id: number;
  item_id: number;
  item_name: string;
  old_price: string | null;
  new_price: string;
  changed_at: string;
}

export interface DiscoveredItem {
  product_name: string;
  item_name: string;
  price: string;
}

export interface DailyPricePoint {
  date: string;
  price: string;
}

export const api = {
  getItems: () => request<TrackedItem[]>('/items'),

  getRecentChanges: () => request<RecentChange[]>('/recent-changes'),

  addWebsiteItem: (data: {
    item_name: string;
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
    product_name: string;
    initial_price?: string;
    vendor_name?: string;
  }) => request<TrackedItem>('/items/website', { method: 'POST', body: JSON.stringify(data) }),

  addSheetItem: (data: {
    item_name: string;
    sheet_url: string;
    sheet_index?: number;
    cell_range?: string;
    vendor_name?: string;
    sheet_fields?: string;
    sheet_expected_values?: string;
  }) => request<TrackedItem>('/items/sheet', { method: 'POST', body: JSON.stringify(data) }),

  updateItem: (id: number, data: Record<string, unknown>) =>
    request<TrackedItem>(`/items/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),

  deleteItem: (id: number) => request<{ ok: boolean }>(`/items/${id}`, { method: 'DELETE' }),

  bulkDeleteItems: (ids: number[]) =>
    request<{ ok: boolean; deleted: number }>('/items/bulk-delete', { method: 'POST', body: JSON.stringify({ ids }) }),

  toggleItem: (id: number) => request<{ ok: boolean; is_active: boolean }>(`/items/${id}/toggle`, { method: 'PATCH' }),

  getHistory: (id: number) => request<PriceHistory[]>(`/items/${id}/history`),

  getLogs: (id: number) => request<CheckLog[]>(`/items/${id}/logs`),

  getDailyPrices: (id: number) => request<DailyPricePoint[]>(`/items/${id}/daily-prices`),

  triggerCheck: () => request<{ ok: boolean }>('/check', { method: 'POST' }),

  discover: (data: {
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
  }) => request<DiscoveredItem[]>('/discover', { method: 'POST', body: JSON.stringify(data) }),
};


// --- Price Compare types ---

export interface CompareItem {
  id: number;
  item_name: string;
  vendor_name?: string | null;
  source_type: 'website' | 'google_sheet';
  is_active: boolean;
  last_price: string | null;
  last_checked_at: string | null;
  alert_status?: string | null;
  alert_detail?: string | null;
  created_at: string;
  url?: string;
  login_id?: string;
  search_keyword?: string;
  product_name?: string;
  sheet_url?: string;
  sheet_index?: number;
  cell_range?: string;
}

export interface PanelItem {
  id: number;
  item_name: string;
  vendor_name?: string | null;
  last_price: string | null;
  alert_status?: string | null;
  alert_detail?: string | null;
}

export interface ChartPanel {
  id: number;
  name: string;
  created_at: string;
  items: PanelItem[];
}

export const compareApi = {
  getItems: () => request<CompareItem[]>('/compare/items'),

  addWebsiteItem: (data: {
    item_name: string;
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
    product_name: string;
    initial_price?: string;
    vendor_name?: string;
  }) => request<CompareItem>('/compare/items/website', { method: 'POST', body: JSON.stringify(data) }),

  addSheetItem: (data: {
    item_name: string;
    sheet_url: string;
    sheet_index?: number;
    cell_range?: string;
    vendor_name?: string;
    sheet_fields?: string;
    sheet_expected_values?: string;
  }) => request<CompareItem>('/compare/items/sheet', { method: 'POST', body: JSON.stringify(data) }),

  updateItem: (id: number, data: Record<string, unknown>) =>
    request<CompareItem>(`/compare/items/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),

  deleteItem: (id: number) => request<{ ok: boolean }>(`/compare/items/${id}`, { method: 'DELETE' }),

  bulkDeleteItems: (ids: number[]) =>
    request<{ ok: boolean; deleted: number }>('/compare/items/bulk-delete', { method: 'POST', body: JSON.stringify({ ids }) }),

  toggleItem: (id: number) => request<{ ok: boolean; is_active: boolean }>(`/compare/items/${id}/toggle`, { method: 'PATCH' }),

  getDailyPrices: (id: number) => request<DailyPricePoint[]>(`/compare/items/${id}/daily-prices`),

  getLogs: (id: number) => request<CheckLog[]>(`/compare/items/${id}/logs`),

  triggerCheck: () => request<{ ok: boolean }>('/compare/check', { method: 'POST' }),

  discover: (data: {
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
  }) => request<DiscoveredItem[]>('/compare/discover', { method: 'POST', body: JSON.stringify(data) }),

  // Panels
  getPanels: () => request<ChartPanel[]>('/compare/panels'),

  createPanel: (name: string) => request<ChartPanel>('/compare/panels', { method: 'POST', body: JSON.stringify({ name }) }),

  updatePanel: (id: number, name: string) =>
    request<ChartPanel>(`/compare/panels/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) }),

  deletePanel: (id: number) => request<{ ok: boolean }>(`/compare/panels/${id}`, { method: 'DELETE' }),

  addItemsToPanel: (panelId: number, itemIds: number[]) =>
    request<{ ok: boolean }>(`/compare/panels/${panelId}/items`, { method: 'POST', body: JSON.stringify({ item_ids: itemIds }) }),

  removeItemFromPanel: (panelId: number, itemId: number) =>
    request<{ ok: boolean }>(`/compare/panels/${panelId}/items/${itemId}`, { method: 'DELETE' }),
};


// --- Sheet Preview/Discover API ---

export interface SheetGridPreview {
  rows: string[][];
  start_row: number;
  start_col: string;
}

export interface FieldRange {
  name: string;
  range: string;
}

export interface DiscoveredSheetItem {
  item_name?: string;
  size?: string;
  price?: string;
  _row: number;
  _fields: { name: string; cell: string }[];
  [key: string]: unknown;
}

export const sheetApi = {
  preview: (data: { sheet_url: string; sheet_index?: number; range_hint?: string }) =>
    request<SheetGridPreview>('/sheet/preview', { method: 'POST', body: JSON.stringify(data) }),

  discover: (data: { sheet_url: string; sheet_index?: number; field_ranges: FieldRange[] }) =>
    request<DiscoveredSheetItem[]>('/sheet/discover', { method: 'POST', body: JSON.stringify(data) }),
};


// --- Vendor Registry ---

export interface VendorRecord {
  id: number;
  name: string;
  url: string;
  login_id: string;
  login_pw: string;
  created_at: string;
}

export const vendorApi = {
  list: () => request<VendorRecord[]>('/vendors'),
  create: (data: { name: string; url: string; login_id: string; login_pw: string }) =>
    request<VendorRecord>('/vendors', { method: 'POST', body: JSON.stringify(data) }),
  update: (id: number, data: Record<string, string>) =>
    request<VendorRecord>(`/vendors/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  delete: (id: number) => request<{ ok: boolean }>(`/vendors/${id}`, { method: 'DELETE' }),
};


// --- Coupang API ---

export interface CoupangProduct {
  sellerProductId: number;
  productName: string;
  vendorItemId: string;
  itemName: string;
  salePrice: number;
  originalPrice: number;
}

export interface CoupangCoupon {
  couponId: number;
  title: string;
  discount: number;
  discountType: 'PRICE' | 'RATE';
  maxDiscount: number;
  minPrice: number;
  optionCount: number;
  startDate: string | null;
  endDate: string | null;
}

export const coupangApi = {
  status: () => request<{ configured: boolean; vendorId: string | null }>('/coupang/status'),

  getProducts: () => request<{ items: CoupangProduct[]; coupons: CoupangCoupon[] }>('/coupang/products'),
};
