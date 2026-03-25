// ============================================================
// Popup logic: drag & drop CSV -> parse -> send to content script
// ============================================================

const drop = document.getElementById("drop");
const fileInput = document.getElementById("file");
const pickBtn = document.getElementById("pick");
const runBtn = document.getElementById("run");
const statusEl = document.getElementById("status");
const autoPaginateEl = document.getElementById("autoPaginate");
const excludePhoneEl = document.getElementById("excludePhone");
const matchInfoEl = document.getElementById("matchInfo");

let parsedPayload = null; // { map, meta }
let lastParsedRows = null; // keep rows for re-building on toggle

function setStatus(msg, cls = "") {
  statusEl.className = "status " + cls;
  statusEl.textContent = msg;
}

function fileExtLower(name) {
  const n = (name || "").toString();
  const i = n.lastIndexOf(".");
  return i >= 0 ? n.slice(i + 1).toLowerCase() : "";
}

function normalizeHeader(h) {
  return (h || "")
    .toString()
    .trim()
    .replace(/\s+/g, "")
    .toLowerCase();
}

function digitsOnly(s) {
  return (s || "").toString().replace(/[^0-9]/g, "");
}

function normalizeName(s) {
  // Keep only Korean characters (가-힣) for robust matching
  // Handles Wing display artifacts like 유지은@@, 정다원* etc.
  return (s || "").toString().trim().replace(/[^가-힣]/g, "").normalize("NFC");
}

function detectColumns(headers) {
  const H = headers.map(normalizeHeader);

  const synonyms = {
    tracking: ["운송장번호", "송장번호", "tracking", "trackingno", "trackingnumber", "waybill", "invoice"],
    name: ["수령인", "수취인", "받는분", "받는사람", "recipient", "receiver", "name"],
    phone: ["연락처", "휴대폰", "전화번호", "수취인연락처", "수령인연락처", "phone", "tel", "mobile"]
  };

  function findIdx(keys) {
    const normKeys = keys.map(normalizeHeader);
    // exact contains
    for (let i = 0; i < H.length; i++) {
      for (const k of normKeys) {
        if (H[i] === k) return i;
        if (H[i].includes(k)) return i;
      }
    }
    return -1;
  }

  const trackingIdx = findIdx(synonyms.tracking);
  const nameIdx = findIdx(synonyms.name);
  const phoneIdx = findIdx(synonyms.phone);

  return { trackingIdx, nameIdx, phoneIdx };
}

/**
 * A small CSV parser that supports:
 * - comma or tab delimiter (auto-detect)
 * - quotes
 */
function parseCSV(text) {
  // Auto-detect delimiter: prefer comma, but if tabs appear more, use tab
  const commaCount = (text.match(/,/g) || []).length;
  const tabCount = (text.match(/\t/g) || []).length;
  const delim = tabCount > commaCount ? "\t" : ",";

  const rows = [];
  let row = [];
  let cur = "";
  let inQuotes = false;

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    const next = text[i + 1];

    if (ch === '"') {
      if (inQuotes && next === '"') {
        cur += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
      continue;
    }

    if (!inQuotes && ch === delim) {
      row.push(cur);
      cur = "";
      continue;
    }

    if (!inQuotes && (ch === "\n" || ch === "\r")) {
      if (ch === "\r" && next === "\n") i++;
      row.push(cur);
      rows.push(row);
      row = [];
      cur = "";
      continue;
    }

    cur += ch;
  }

  // last
  if (cur.length > 0 || row.length > 0) {
    row.push(cur);
    rows.push(row);
  }

  // remove empty trailing rows
  while (rows.length && rows[rows.length - 1].every(c => (c || "").trim() === "")) {
    rows.pop();
  }

  return rows;
}

async function readFileAsTextWithFallback(file) {
  const buf = await file.arrayBuffer();

  // Try UTF-8 first, then euc-kr
  const tryDecoders = ["utf-8", "euc-kr"];
  for (const enc of tryDecoders) {
    try {
      const dec = new TextDecoder(enc, { fatal: false });
      const text = dec.decode(buf);
      // quick sanity: if headers are all garbled, try next
      if (text && text.length > 0) return text;
    } catch (e) {
      // continue
    }
  }
  // fallback: FileReader (utf-8)
  return await new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = reject;
    r.readAsText(file);
  });
}

function u16le(u8, off) {
  return u8[off] | (u8[off + 1] << 8);
}

function u32le(u8, off) {
  return (u8[off]) | (u8[off + 1] << 8) | (u8[off + 2] << 16) | (u8[off + 3] << 24);
}

async function inflateRaw(u8) {
  // ZIP deflate is "raw deflate" (no zlib header)
  // DecompressionStream is available in Chromium; if missing, we fail with a clear message.
  if (typeof DecompressionStream === "undefined") {
    throw new Error("이 브라우저에서는 XLSX(압축) 해제가 지원되지 않습니다. (DecompressionStream 미지원)");
  }
  const ds = new DecompressionStream("deflate-raw");
  const stream = new Response(u8).body.pipeThrough(ds);
  const ab = await new Response(stream).arrayBuffer();
  return new Uint8Array(ab);
}

/**
 * Minimal ZIP reader sufficient for XLSX:
 * - reads central directory
 * - supports compression method 0 (store) and 8 (deflate)
 * Returns: Map<string, Uint8Array> of file path -> bytes
 */
async function unzipToMap(arrayBuffer) {
  const u8 = new Uint8Array(arrayBuffer);
  // Find End of Central Directory record (EOCD) in last 64KB
  const sigEOCD = 0x06054b50;
  const maxBack = Math.max(0, u8.length - 65536);
  let eocd = -1;
  for (let i = u8.length - 22; i >= maxBack; i--) {
    if (u32le(u8, i) === sigEOCD) {
      eocd = i;
      break;
    }
  }
  if (eocd < 0) throw new Error("XLSX(zip) 구조를 찾지 못했습니다. 파일이 손상되었을 수 있어요.");

  const totalEntries = u16le(u8, eocd + 10);
  const cdSize = u32le(u8, eocd + 12);
  const cdOffset = u32le(u8, eocd + 16);
  if (cdOffset + cdSize > u8.length) throw new Error("XLSX(zip) 중앙 디렉터리가 손상되었습니다.");

  const files = new Map();
  const decName = new TextDecoder("utf-8");
  let p = cdOffset;
  const sigCDH = 0x02014b50;
  const sigLFH = 0x04034b50;

  for (let entry = 0; entry < totalEntries; entry++) {
    if (u32le(u8, p) !== sigCDH) throw new Error("XLSX(zip) 중앙 디렉터리 헤더가 올바르지 않습니다.");

    const compMethod = u16le(u8, p + 10);
    const compSize = u32le(u8, p + 20);
    const uncompSize = u32le(u8, p + 24);
    const nameLen = u16le(u8, p + 28);
    const extraLen = u16le(u8, p + 30);
    const commentLen = u16le(u8, p + 32);
    const localOffset = u32le(u8, p + 42);

    const nameStart = p + 46;
    const nameBytes = u8.slice(nameStart, nameStart + nameLen);
    const name = decName.decode(nameBytes);

    // advance to next CD entry
    p = nameStart + nameLen + extraLen + commentLen;

    if (!name || name.endsWith("/")) continue; // directory

    const lp = localOffset;
    if (u32le(u8, lp) !== sigLFH) throw new Error("XLSX(zip) 로컬 헤더가 올바르지 않습니다.");
    const lNameLen = u16le(u8, lp + 26);
    const lExtraLen = u16le(u8, lp + 28);
    const dataStart = lp + 30 + lNameLen + lExtraLen;
    const dataEnd = dataStart + compSize;
    if (dataEnd > u8.length) throw new Error("XLSX(zip) 파일 데이터가 범위를 벗어납니다.");

    const compData = u8.slice(dataStart, dataEnd);
    let out;
    if (compMethod === 0) {
      out = compData;
    } else if (compMethod === 8) {
      out = await inflateRaw(compData);
      // Sometimes streaming inflate yields exact bytes; we don't hard-check size (some writers omit correct size)
    } else {
      throw new Error(`XLSX(zip) 압축 방식이 지원되지 않습니다: ${compMethod}`);
    }
    files.set(name, out);
  }
  return files;
}

function pickFirstWorksheetPath(zipMap) {
  if (zipMap.has("xl/worksheets/sheet1.xml")) return "xl/worksheets/sheet1.xml";
  const sheets = Array.from(zipMap.keys())
    .filter(k => k.startsWith("xl/worksheets/") && /^xl\/worksheets\/sheet\d+\.xml$/.test(k))
    .sort((a, b) => {
      const na = parseInt(a.match(/sheet(\d+)\.xml$/)?.[1] || "9999", 10);
      const nb = parseInt(b.match(/sheet(\d+)\.xml$/)?.[1] || "9999", 10);
      return na - nb;
    });
  return sheets[0] || null;
}

function parseSharedStrings(xmlText) {
  const doc = new DOMParser().parseFromString(xmlText, "application/xml");
  if (doc.querySelector("parsererror")) throw new Error("XLSX(sharedStrings) XML 파싱 실패");
  const sis = Array.from(doc.getElementsByTagName("si"));
  return sis.map(si => {
    // shared string may be rich text with multiple <t>
    const ts = Array.from(si.getElementsByTagName("t"));
    return ts.map(t => t.textContent || "").join("");
  });
}

function colLettersToIndex(letters) {
  // A -> 0, B -> 1, Z -> 25, AA -> 26 ...
  let n = 0;
  const s = (letters || "").toUpperCase();
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c < 65 || c > 90) continue;
    n = n * 26 + (c - 64);
  }
  return n - 1;
}

function parseSheetToRows(xmlText, sharedStrings) {
  const doc = new DOMParser().parseFromString(xmlText, "application/xml");
  if (doc.querySelector("parsererror")) throw new Error("XLSX(sheet) XML 파싱 실패");

  const rowsByNum = new Map(); // rowNum -> array
  let maxRow = 0;
  let maxCol = 0;

  const rowEls = Array.from(doc.getElementsByTagName("row"));
  for (const rowEl of rowEls) {
    const rNum = parseInt(rowEl.getAttribute("r") || "0", 10);
    if (!rNum) continue;
    maxRow = Math.max(maxRow, rNum);

    const arr = rowsByNum.get(rNum) || [];
    const cells = Array.from(rowEl.getElementsByTagName("c"));
    for (const c of cells) {
      const ref = c.getAttribute("r") || "";
      const m = ref.match(/^([A-Za-z]+)(\d+)$/);
      if (!m) continue;
      const colIdx = colLettersToIndex(m[1]);
      maxCol = Math.max(maxCol, colIdx);

      const t = c.getAttribute("t") || "";
      let val = "";
      if (t === "s") {
        const v = c.getElementsByTagName("v")[0]?.textContent || "";
        const idx = parseInt(v, 10);
        val = Number.isFinite(idx) ? (sharedStrings[idx] ?? "") : "";
      } else if (t === "inlineStr") {
        const ts = Array.from(c.getElementsByTagName("t"));
        val = ts.map(x => x.textContent || "").join("");
      } else {
        // number / string / boolean etc (we keep as string)
        val = c.getElementsByTagName("v")[0]?.textContent ?? "";
      }
      arr[colIdx] = (val ?? "").toString();
    }
    rowsByNum.set(rNum, arr);
  }

  // Build dense 2D array from row 1..maxRow (Excel is 1-based)
  const rows = [];
  for (let r = 1; r <= maxRow; r++) {
    const arr = rowsByNum.get(r) || [];
    const dense = [];
    for (let c = 0; c <= maxCol; c++) dense[c] = (arr[c] ?? "");
    rows.push(dense);
  }

  // Trim completely empty trailing rows
  while (rows.length && rows[rows.length - 1].every(c => (c || "").trim() === "")) rows.pop();
  return rows;
}

async function parseXLSXToRows(file) {
  const buf = await file.arrayBuffer();
  const zipMap = await unzipToMap(buf);
  const sheetPath = pickFirstWorksheetPath(zipMap);
  if (!sheetPath) throw new Error("XLSX에서 시트(sheet*.xml)를 찾지 못했습니다.");

  const dec = new TextDecoder("utf-8");
  const shared = zipMap.has("xl/sharedStrings.xml")
    ? parseSharedStrings(dec.decode(zipMap.get("xl/sharedStrings.xml")))
    : [];
  const sheetXml = dec.decode(zipMap.get(sheetPath));
  return parseSheetToRows(sheetXml, shared);
}

function buildLookup(rows, excludePhone = false) {
  if (!rows || rows.length < 2) {
    throw new Error("파일이 비어있거나 행이 부족합니다.");
  }
  const headers = rows[0];
  const { trackingIdx, nameIdx, phoneIdx } = detectColumns(headers);

  // When excluding phone, phone column is optional
  if (trackingIdx === -1 || nameIdx === -1 || (!excludePhone && phoneIdx === -1)) {
    const missing = [];
    if (trackingIdx === -1) missing.push("운송장번호");
    if (nameIdx === -1) missing.push("수령인");
    if (!excludePhone && phoneIdx === -1) missing.push("연락처");
    throw new Error(`필수 컬럼을 찾지 못했습니다: ${missing.join(", ")}\n헤더: ${headers.join(" | ")}`);
  }

  const map = new Map();
  const duplicates = [];
  const invalid = [];

  for (let i = 1; i < rows.length; i++) {
    const r = rows[i];
    const tracking = (r[trackingIdx] || "").toString().trim();
    const name = normalizeName(r[nameIdx]);
    const phone = phoneIdx !== -1 ? digitsOnly(r[phoneIdx]) : "";

    if (!tracking || !name || (!excludePhone && !phone)) {
      invalid.push({ row: i + 1, tracking, name, phone });
      continue;
    }

    const key = excludePhone ? name : `${name}|${phone}`;
    if (map.has(key) && map.get(key) !== tracking) {
      duplicates.push({ key, prev: map.get(key), next: tracking, row: i + 1 });
      // keep the first; safer
      continue;
    }
    map.set(key, tracking);
  }

  return {
    map: Array.from(map.entries()), // serializable
    meta: {
      headers,
      trackingHeader: headers[trackingIdx],
      nameHeader: headers[nameIdx],
      phoneHeader: phoneIdx !== -1 ? headers[phoneIdx] : "(제외됨)",
      excludePhone,
      totalRows: rows.length - 1,
      validKeys: map.size,
      invalidRows: invalid.length,
      duplicateKeys: duplicates.length,
      duplicates,
      invalid
    }
  };
}

async function sendToActiveTab(message) {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) throw new Error("활성 탭을 찾지 못했습니다.");
  const tabId = tab.id;

  // Some pages don't allow content scripts (chrome://, chrome web store, etc.)
  const url = tab.url || "";
  const restricted =
    url.startsWith("chrome://") ||
    url.startsWith("edge://") ||
    url.startsWith("about:") ||
    url.startsWith("chrome-extension://") ||
    url.startsWith("https://chrome.google.com/webstore") ||
    url.startsWith("https://chromewebstore.google.com/");
  if (restricted) {
    throw new Error("이 페이지에서는 확장프로그램이 실행될 수 없습니다. (chrome://, 웹스토어, 확장프로그램 페이지 등)\nWing 페이지(https://wing.coupang.com ...)에서 다시 실행해주세요.");
  }

  // Prefer: content_scripts should already be running (manifest.json matches wing.coupang.com).
  // Ping first. If this fails, the browser did NOT load the content script on this page.
  try {
    const ping = await chrome.tabs.sendMessage(tabId, { type: "WING_PING" });
    if (ping?.ok) {
      return await chrome.tabs.sendMessage(tabId, message);
    }
  } catch (e) {
    // No receiving end.
  }

  // At this point, content.js is not running in the tab.
  // In enterprise/work profiles this can be blocked by policy; otherwise it's usually Site access.
  throw new Error(
    `현재 탭에서 콘텐츠 스크립트가 실행되지 않았습니다.\n` +
      `- 현재 탭 URL: ${url}\n\n` +
      `확인 방법:\n` +
      `1) Wing 탭 DevTools Console을 열고 '[WING] content script loaded' 로그가 있는지 확인\n` +
      `2) 없다면: edge://extensions → 이 확장프로그램 세부 정보 → Site access에서 wing.coupang.com 허용\n` +
      `3) 그래도 안 되면: 회사 정책(관리되는 프로필)에서 wing.coupang.com에 확장프로그램 실행이 차단된 상태일 수 있습니다.`
  );
}

function rebuildAndDisplay(fileType) {
  const excludePhone = !!excludePhoneEl.checked;
  const payload = buildLookup(lastParsedRows, excludePhone);
  parsedPayload = payload;

  const m = payload.meta;
  const matchMode = excludePhone ? "이름만" : "이름+전화번호";
  let msg = `✅ ${fileType} 파싱 완료 [매칭: ${matchMode}]\n` +
    `- 총 데이터 행: ${m.totalRows}\n` +
    `- 유효 매칭 키: ${m.validKeys}\n` +
    `- 무효 행(빈값): ${m.invalidRows}\n` +
    `- 중복 키: ${m.duplicateKeys}\n` +
    `- 감지된 헤더: 운송장번호="${m.trackingHeader}", 수령인="${m.nameHeader}", 연락처="${m.phoneHeader}"`;

  if (m.duplicateKeys > 0) {
    const dupWarnMsg = excludePhone
      ? `\n\n⚠️ 동일 이름에 다른 운송장번호가 있습니다. 안전을 위해 첫 값만 사용합니다.`
      : `\n\n⚠️ 중복 키가 있습니다(동일 이름+번호에 다른 운송장번호). 안전을 위해 첫 값만 사용합니다.`;
    msg += dupWarnMsg;
  }

  // Show sample keys from the file so user can verify
  const sampleKeys = payload.map.slice(0, 5).map(([k, v]) => `  ${k} → ${v}`);
  if (sampleKeys.length > 0) {
    msg += `\n\n파일 키 예시(1~5):\n` + sampleKeys.join("\n");
  }

  setStatus(msg, "ok");
  runBtn.disabled = false;
}

let lastFileType = "XLSX";

async function handleFile(file) {
  const ext = fileExtLower(file?.name);
  const isXlsx = ext === "xlsx" || (file?.type || "").includes("spreadsheetml");
  lastFileType = isXlsx ? "XLSX" : "CSV";

  setStatus(isXlsx ? "XLSX 읽는 중…" : "CSV 읽는 중…");

  let rows;
  if (isXlsx) {
    rows = await parseXLSXToRows(file);
  } else {
    const text = await readFileAsTextWithFallback(file);
    rows = parseCSV(text);
  }

  lastParsedRows = rows;
  rebuildAndDisplay(lastFileType);
}

// Update match info text and re-build lookup when toggle changes
function updateMatchInfo() {
  const excludePhone = !!excludePhoneEl.checked;
  if (excludePhone) {
    matchInfoEl.innerHTML =
      `매칭 키: <b>수령인 이름만</b><br/>` +
      `웹의 "수취인"에서 이름만 추출해 운송장번호를 등록합니다.<br/>` +
      `<span class="warn">⚠️ 동명이인이 있으면 잘못 매칭될 수 있으니 주의하세요.</span>`;
  } else {
    matchInfoEl.innerHTML =
      `매칭 키: <b>수령인 + 연락처(숫자만)</b><br/>` +
      `웹의 "수취인/연락처"에서 이름+전화번호를 추출해 운송장번호를 등록합니다.` +
      `<br/><br/>` +
      `<b>주의</b>: XLSX에서 "연락처"가 숫자 서식이면 010 등 앞자리가 사라질 수 있어요. 가능하면 <b>텍스트</b>로 저장/입력하세요.`;
  }
}

excludePhoneEl.addEventListener("change", () => {
  updateMatchInfo();
  // Re-build lookup if file already loaded
  if (lastParsedRows) {
    try {
      rebuildAndDisplay(lastFileType);
    } catch (err) {
      setStatus(`❌ 재처리 실패\n${err.message || err}`, "warn");
      runBtn.disabled = true;
    }
  }
});

drop.addEventListener("click", () => fileInput.click());
pickBtn.addEventListener("click", () => fileInput.click());

fileInput.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  try {
    await handleFile(file);
  } catch (err) {
    setStatus(`❌ 파일 처리 실패\n${err.message || err}`, "warn");
    runBtn.disabled = true;
  }
});

drop.addEventListener("dragover", (e) => {
  e.preventDefault();
  drop.classList.add("dragover");
});
drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));
drop.addEventListener("drop", async (e) => {
  e.preventDefault();
  drop.classList.remove("dragover");
  const file = e.dataTransfer.files?.[0];
  if (!file) return;
  try {
    await handleFile(file);
  } catch (err) {
    setStatus(`❌ 파일 처리 실패\n${err.message || err}`, "warn");
    runBtn.disabled = true;
  }
});

runBtn.addEventListener("click", async () => {
  if (!lastParsedRows && !parsedPayload) return;

  // Always rebuild with current checkbox state to guarantee correctness
  if (lastParsedRows) {
    try {
      rebuildAndDisplay(lastFileType);
    } catch (err) {
      setStatus(`❌ 파일 재처리 실패\n${err.message || err}`, "warn");
      return;
    }
  }

  setStatus("웹페이지에 자동입력 요청 중…");

  try {
    const res = await sendToActiveTab({
      type: "WING_AUTOFILL_START",
      payload: parsedPayload,
      options: {
        autoPaginate: !!autoPaginateEl.checked,
        excludePhone: !!excludePhoneEl.checked
      }
    });

    if (!res?.ok) {
      setStatus(`❌ 실행 실패\n${res?.error || "Unknown error"}`, "warn");
      return;
    }

    const dbg = res.diag;
    const matchMode = excludePhoneEl.checked ? "이름만" : "이름+전화번호";

    // Show ALL file keys for comparison
    const allFileKeys = parsedPayload.map.map(([k]) => `  ${k}`).join("\n");

    const debugText = dbg
      ? `\n\n[진단] (매칭모드: ${matchMode})\n` +
        `- 화면에서 찾은 row 수: ${dbg.rowsFound}\n` +
        `- 수취인 추출 성공: ${dbg.recipientsExtracted}\n` +
        `- 파일 키 수: ${dbg.fileKeyCount || parsedPayload.map.length}\n` +
        `- 파일 매칭 성공(hit): ${dbg.matchHits}\n` +
        (dbg.zeroDropMatches ? `- (보정) 0 누락 매칭(hit): ${dbg.zeroDropMatches}\n` : "") +
        `- 운송장번호 td 발견: ${dbg.trackingTdFound}\n` +
        `- 운송장번호 td 미발견: ${dbg.noTrackingTd}\n` +
        `- 인라인 입력 성공: ${dbg.inlineFilled}\n` +
        (dbg.inlineErrors ? `- 인라인 입력 오류: ${dbg.inlineErrors}\n` : "") +
        (allFileKeys ? `\n[파일 키 전체 (${parsedPayload.map.length}개)]:\n` + allFileKeys : "") +
        (dbg.extractedKeys?.length ? `\n\n[Wing 페이지 키 전체 (${dbg.extractedKeys.length}개)]:\n` + dbg.extractedKeys.map(x => `  ${x}`).join("\n") : "")
      : "";

    setStatus(
      `✅ 실행 완료 [매칭: ${matchMode}]\n` +
      `- 입력 성공: ${res.summary.filled}\n` +
      `- 매칭 실패: ${res.summary.unmatched}\n` +
      `- 스킵(이미 입력됨/빈값 등): ${res.summary.skipped}\n` +
      `- 오류: ${res.summary.errors}\n\n` +
      `상세 로그는 해당 탭의 DevTools Console을 확인하세요.`,
      "ok"
    );

    if (debugText) {
      statusEl.textContent += debugText;
    }
  } catch (err) {
    setStatus(`❌ 실행 실패\n${err.message || err}`, "warn");
  }
});
