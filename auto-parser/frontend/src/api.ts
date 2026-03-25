export type VendorSync = {
  vendor_id: string;
  vendor_name: string;
  source_url: string;
  access_mode: string;
  has_credentials: boolean;
  login_id: string | null;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  last_row_count: number | null;
};

export type SearchHit = {
  vendor_id: string;
  vendor_name: string;
  product_name_raw: string;
  option_raw: string | null;
  price_value: number | null;
  price_raw: string | null;
  currency: string;
  match_score: number;
  match_method: string;
  matched_tokens: string[];
  source_url: string;
  sheet_id: string | null;
  gid: string | null;
  tab_name: string | null;
  row_number: number | null;
  source_row_link: string;
  updated_at: string;
};

export async function fetchVendors(): Promise<VendorSync[]> {
  const r = await fetch("/api/vendors");
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function refreshAll(): Promise<any> {
  const r = await fetch("/api/refresh", { method: "POST" });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function search(params: {
  query: string;
  min_score?: number;
  vendor_ids?: string[];
  only_with_price?: boolean;
  per_vendor_limit?: number;
}): Promise<{ query_norm: string; total_hits: number; hits: SearchHit[] }> {
  const r = await fetch("/api/search", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(params)
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function addVendor(params: {
  url: string;
  vendor_name?: string;
  access_mode?: string;
  login_id?: string;
  login_pw?: string;
}): Promise<VendorSync> {
  const r = await fetch("/api/vendors", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(params)
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function deleteVendor(vendorId: string): Promise<void> {
  const r = await fetch(`/api/vendors/${vendorId}`, { method: "DELETE" });
  if (!r.ok) throw new Error(await r.text());
}

export async function updateCredentials(vendorId: string, loginId: string, loginPw: string): Promise<void> {
  const r = await fetch(`/api/vendors/${vendorId}/credentials`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ login_id: loginId, login_pw: loginPw })
  });
  if (!r.ok) throw new Error(await r.text());
}

export type BulkCsvResult = {
  added: { vendor_id: string; vendor_name: string; url: string; access_mode: string }[];
  skipped: { row: string; name: string; reason: string }[];
  errors: { row: string; name: string; error: string }[];
};

export async function bulkAddVendorsCsv(file: File): Promise<BulkCsvResult> {
  const form = new FormData();
  form.append("file", file);
  const r = await fetch("/api/vendors/bulk-csv", { method: "POST", body: form });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export type KeywordSearchHit = SearchHit & {
  matched_cells: string[];
  source: "parsed" | "raw_grid";
};

export async function keywordSearch(params: {
  query: string;
  min_score?: number;
  vendor_ids?: string[];
  only_with_price?: boolean;
  per_vendor_limit?: number;
}): Promise<{ query_norm: string; total_hits: number; hits: KeywordSearchHit[] }> {
  const r = await fetch("/api/keyword-search", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(params),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function refreshVendor(vendorId: string): Promise<any> {
  const r = await fetch(`/api/refresh/${vendorId}`, { method: "POST" });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}