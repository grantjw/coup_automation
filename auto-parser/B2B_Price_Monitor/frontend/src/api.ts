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

export interface DiscoveredItem {
  product_name: string;
  item_name: string;
  price: string;
}

export const api = {
  getItems: () => request<TrackedItem[]>('/items'),

  addWebsiteItem: (data: {
    item_name: string;
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
    product_name: string;
    initial_price?: string;
  }) => request<TrackedItem>('/items/website', { method: 'POST', body: JSON.stringify(data) }),

  addSheetItem: (data: {
    item_name: string;
    sheet_url: string;
    sheet_index: number;
    cell_range: string;
  }) => request<TrackedItem>('/items/sheet', { method: 'POST', body: JSON.stringify(data) }),

  deleteItem: (id: number) => request<{ ok: boolean }>(`/items/${id}`, { method: 'DELETE' }),

  toggleItem: (id: number) => request<{ ok: boolean; is_active: boolean }>(`/items/${id}/toggle`, { method: 'PATCH' }),

  getHistory: (id: number) => request<PriceHistory[]>(`/items/${id}/history`),

  getLogs: (id: number) => request<CheckLog[]>(`/items/${id}/logs`),

  triggerCheck: () => request<{ ok: boolean }>('/check', { method: 'POST' }),

  discover: (data: {
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
  }) => request<DiscoveredItem[]>('/discover', { method: 'POST', body: JSON.stringify(data) }),
};
