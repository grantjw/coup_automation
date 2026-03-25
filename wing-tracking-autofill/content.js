// ============================================================
// Content script: Wing 배송관리 운송장번호 자동입력
// 
// DOM 구조 (2026.02 기준):
// - 테이블: table.search-table tbody tr
// - 수취인/연락처 td: <td style="width: 134px"><span>이름</span><br><span>0504-xxxx-xxxx</span></td>
// - 운송장번호 td: <td style="width: 170px" deliverytrackingmodal="...">
//     <div>
//       <span style="color: #cccccc">운송장번호 등록</span>
//       <i data-wuic-props="name:ico icon:edit size:xs" ...></i>
//     </div>
//   </td>
//   (클릭 후 → <input type="text" style="width: 160px;"> 나타남)
// ============================================================

console.log("[WING] content script loaded", location.href);

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function digitsOnly(s) {
  return (s || "").toString().replace(/[^0-9]/g, "");
}

function normalizeName(s) {
  // Keep only Korean characters (가-힣) for robust matching
  // Handles Wing display artifacts like 유지은@@, 정다원* etc.
  return (s || "").toString().trim().replace(/[^가-힣]/g, "").normalize("NFC");
}

function isVisible(el) {
  if (!el) return false;
  const style = window.getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") return false;
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function text(el) {
  return (el?.textContent || "").trim();
}

function findTableRows() {
  // Wing 배송관리: table.search-table tbody tr (each <tbody> = 1 order row)
  const tbodies = Array.from(document.querySelectorAll("table.search-table > tbody"));
  if (tbodies.length) {
    return tbodies.map(tb => tb.querySelector("tr")).filter(Boolean);
  }

  // Fallback: any table tbody tr
  const rows = Array.from(document.querySelectorAll("tbody tr"));
  return rows;
}

function extractRecipientFromRow(row) {
  // Wing DOM: <td style="width: 134px"><span>이름</span><br><span>0504-xxxx-xxxx</span></td>
  // Find td whose innerText contains Korean phone (0xx-xxxx-xxxx or 010-xxxx-xxxx)
  const tds = Array.from(row.querySelectorAll("td"));
  for (const td of tds) {
    const raw = (td.innerText || td.textContent || "").trim();
    if (!raw) continue;

    // Must contain a Korean phone pattern (starts with 0)
    const phoneMatch = raw.match(/(0\d{1,3}[- ]?\d{3,4}[- ]?\d{4})/);
    if (!phoneMatch) continue;

    const rawPhone = phoneMatch[1];
    const phoneDigits = digitsOnly(rawPhone);

    // Name: line before phone
    const lines = raw.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    let rawName = "";
    if (lines.length >= 2) {
      const phoneLineIdx = lines.findIndex(l => l.includes(rawPhone));
      if (phoneLineIdx > 0) {
        rawName = lines[phoneLineIdx - 1];
      } else {
        rawName = lines[0];
      }
    } else {
      // Single line: remove phone fragment
      rawName = raw.replace(rawPhone, "").trim();
    }

    const nameNorm = normalizeName(rawName);
    // Accept only if name contains Korean characters (가-힣) to avoid matching order/shipment numbers
    const hasKorean = /[가-힣]/.test(rawName);
    if (hasKorean && nameNorm && phoneDigits.length >= 10) {
      return { name: nameNorm, phoneDigits, rawName, rawPhone, td };
    }
  }

  return null;
}

function findTrackingTdInRow(row) {
  // Wing DOM: <td deliverytrackingmodal="..." style="width: 170px">
  //   Contains: <i data-wuic-props="name:ico icon:edit ..."></i>
  //   After click: <input type="text" style="width: 160px;">
  const tds = Array.from(row.querySelectorAll("td[deliverytrackingmodal]"));
  for (const td of tds) {
    const editIcon = td.querySelector('i[data-wuic-props*="icon:edit"]');
    if (editIcon) return { td, editIcon };
  }

  // Fallback: any td containing "운송장번호 등록" text + edit icon
  const allTds = Array.from(row.querySelectorAll("td"));
  for (const td of allTds) {
    if (!text(td).includes("운송장번호")) continue;
    const editIcon = td.querySelector('i[data-wuic-props*="icon:edit"]');
    if (editIcon) return { td, editIcon };
  }

  return null;
}

function setInputValue(input, value) {
  // Set value directly and fire events for Vue.js reactivity
  input.focus();
  const nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  nativeInputValueSetter.call(input, value.toString());
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
}

async function fillTrackingInline(trackingTd, editIcon, trackingNumber, row) {
  // Click edit icon → wait for <input> to appear inside the same td
  editIcon.click();

  let input = null;
  for (let i = 0; i < 20; i++) {
    await sleep(10);
    input = trackingTd.querySelector('input[type="text"]');
    if (input && isVisible(input)) break;
  }

  if (!input) {
    throw new Error("운송장번호 input을 찾지 못했습니다 (edit 클릭 후).");
  }

  // Set value directly (fast) and trigger Vue reactivity
  setInputValue(input, trackingNumber);

  // Trigger save by blurring
  await sleep(10);
  input.blur();
  const anyTd = row.querySelector("td");
  if (anyTd && anyTd !== trackingTd) {
    anyTd.click();
  }

  // Wait for save (input disappears)
  for (let i = 0; i < 15; i++) {
    await sleep(20);
    const stillEditing = trackingTd.querySelector('input[type="text"]');
    if (!stillEditing) return; // saved
  }

  // If input still visible after 300ms, log warning but continue
  console.warn("[WING] 운송장번호 input이 사라지지 않음 (저장 실패 가능)", { trackingNumber, tdHTML: trackingTd.innerHTML.slice(0, 300) });
}

async function processCurrentPage(lookupMap, diag, excludePhone) {
  const rows = findTableRows();
  diag.rowsFound += rows.length;

  let filled = 0;
  let unmatched = 0;
  let skipped = 0;
  let errors = 0;

  for (const row of rows) {
    const rec = extractRecipientFromRow(row);
    if (!rec) {
      skipped++;
      continue;
    }

    diag.recipientsExtracted++;
    const key = excludePhone ? rec.name : `${rec.name}|${rec.phoneDigits}`;

    // Store ALL extracted keys for diagnostics
    diag.extractedKeys.push(`${key} (${rec.rawName} / ${rec.rawPhone})`);

    let tracking = lookupMap.get(key);

    // Fallback: XLSX 전화번호 "0" 누락 (010... → 10...) — only when phone matching is active
    if (!tracking && !excludePhone && rec.phoneDigits.startsWith("0")) {
      const keyNoZero = `${rec.name}|${rec.phoneDigits.substring(1)}`;
      tracking = lookupMap.get(keyNoZero);
      if (tracking) {
        diag.zeroDropMatches++;
      }
    }

    if (!tracking) {
      unmatched++;
      diag.unmatchedKeys.push(`${key} (${rec.rawName} / ${rec.rawPhone})`);
      continue;
    }

    diag.matchHits++;

    const trackingInfo = findTrackingTdInRow(row);
    if (!trackingInfo) {
      diag.noTrackingTd++;
      errors++;
      console.warn("[WING] 운송장번호 td를 찾지 못함", { key });
      continue;
    }

    diag.trackingTdFound++;

    // Check if already filled (avoid overwrite)
    const tdText = text(trackingInfo.td);
    const hasExisting = /\b\d{10,14}\b/.test(tdText) && !tdText.includes("운송장번호 등록");
    if (hasExisting) {
      console.log("[WING] Skip (이미 운송장번호 있음)", { key, tdText: tdText.slice(0, 80) });
      skipped++;
      continue;
    }

    try {
      console.log("[WING] Filling tracking", { key, tracking, rawName: rec.rawName, rawPhone: rec.rawPhone });
      await fillTrackingInline(trackingInfo.td, trackingInfo.editIcon, tracking, row);
      diag.inlineFilled++;
      filled++;
    } catch (e) {
      console.error("[WING] Fill error", { key, tracking, error: e });
      diag.inlineErrors++;
      errors++;
    }

    // Brief delay between rows
    await sleep(30);
  }

  return { filled, unmatched, skipped, errors };
}

function findPaginationLinks() {
  // Wing: <a data-v-65f0e378 href="#">2</a>
  let links = Array.from(document.querySelectorAll("a[data-v-65f0e378]"))
    .filter(a => /^\d+$/.test((a.textContent || "").trim()));

  // Fallback: any anchor/button that is a number and looks like pagination
  if (links.length === 0) {
    links = Array.from(document.querySelectorAll("a,button"))
      .filter(el => /^\d+$/.test((el.textContent || "").trim()))
      .filter(isVisible);
  }

  // Unique by number
  const byNum = new Map();
  for (const a of links) {
    const n = parseInt((a.textContent || "").trim(), 10);
    if (!byNum.has(n)) byNum.set(n, a);
  }

  return Array.from(byNum.entries())
    .sort((x, y) => x[0] - y[0])
    .map(([n, el]) => ({ n, el }));
}

async function waitForRowsToRender(prevFirstRowKey = null, timeoutMs = 8000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const rows = findTableRows();
    if (rows.length > 0) {
      if (!prevFirstRowKey) return rows;
      const r0 = extractRecipientFromRow(rows[0]);
      const key = r0 ? `${r0.name}|${r0.phoneDigits}` : null;
      if (key && key !== prevFirstRowKey) return rows;
      // If DOM changed but key same, still okay after some time
      if (Date.now() - start > 1200) return rows;
    }
    await sleep(150);
  }
  return findTableRows();
}

async function processAllPages(lookupMap, autoPaginate, diag, excludePhone) {
  let total = { filled: 0, unmatched: 0, skipped: 0, errors: 0 };

  // Always process current page first
  let rows = await waitForRowsToRender();
  const firstRec = rows.length ? extractRecipientFromRow(rows[0]) : null;
  let prevFirstKey = firstRec ? `${firstRec.name}|${firstRec.phoneDigits}` : null;

  let r1 = await processCurrentPage(lookupMap, diag, excludePhone);
  for (const k of Object.keys(total)) total[k] += r1[k];

  if (!autoPaginate) return total;

  const pages = findPaginationLinks();
  // If no pagination found, just return
  if (!pages || pages.length <= 1) return total;

  // We may already be on page 1; click pages 2..N
  for (const { n, el } of pages) {
    if (n === 1) continue;

    console.log("[WING] Going to page", n);
    el.click();

    // wait for re-render
    rows = await waitForRowsToRender(prevFirstKey);
    const newFirstRec = rows.length ? extractRecipientFromRow(rows[0]) : null;
    prevFirstKey = newFirstRec ? `${newFirstRec.name}|${newFirstRec.phoneDigits}` : prevFirstKey;

    const r = await processCurrentPage(lookupMap, diag, excludePhone);
    for (const k of Object.keys(total)) total[k] += r[k];

    // allow UI settle
    await sleep(150);
  }

  return total;
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  (async () => {
    if (message?.type === "WING_PING") {
      sendResponse({ ok: true });
      return;
    }

    if (!message || message.type !== "WING_AUTOFILL_START") return;

    try {
      const { payload, options } = message;
      const lookupMap = new Map(payload.map); // [ [key, tracking], ...]
      const autoPaginate = !!options?.autoPaginate;
      const excludePhone = !!options?.excludePhone;

      // Log sample file keys for debugging
      const fileKeysSample = Array.from(lookupMap.keys()).slice(0, 10);
      console.log("[WING] Start autofill", {
        keys: lookupMap.size,
        autoPaginate,
        excludePhone,
        matchMode: excludePhone ? "name-only" : "name+phone",
        fileKeysSample
      });

      const diag = {
        rowsFound: 0,
        recipientsExtracted: 0,
        matchHits: 0,
        noTrackingTd: 0,
        trackingTdFound: 0,
        inlineFilled: 0,
        inlineErrors: 0,
        zeroDropMatches: 0,
        fileKeyCount: lookupMap.size,
        fileKeysSample: Array.from(lookupMap.keys()).slice(0, 10),
        extractedKeys: [],
        unmatchedKeys: []
      };

      const summary = await processAllPages(lookupMap, autoPaginate, diag, excludePhone);

      console.log("[WING] Done", summary, diag);

      sendResponse({ ok: true, summary, diag });
    } catch (err) {
      console.error("[WING] Fatal error", err);
      sendResponse({ ok: false, error: err?.message || String(err) });
    }
  })();

  return true; // async
});
