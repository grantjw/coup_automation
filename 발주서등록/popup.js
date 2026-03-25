const sampleInput = document.getElementById("sampleFile");
const deliveryInput = document.getElementById("deliveryFile");
const sampleDropZone = document.getElementById("sampleDropZone");
const deliveryDropZone = document.getElementById("deliveryDropZone");
const sampleFileName = document.getElementById("sampleFileName");
const deliveryFileName = document.getElementById("deliveryFileName");
const runBtn = document.getElementById("runBtn");
const logEl = document.getElementById("log");

function log(msg) { logEl.textContent = msg; }
function bothSelected() { return sampleInput.files?.length && deliveryInput.files?.length; }

function updateUI() {
  runBtn.disabled = !bothSelected();
  log(bothSelected() ? "준비 완료. 버튼을 누르세요." : "파일 2개를 선택하세요.");
  
  if (sampleInput.files?.length) {
    sampleFileName.textContent = `✓ ${sampleInput.files[0].name}`;
    sampleDropZone.classList.add("has-file");
    sampleDropZone.textContent = "✅ 파일 선택됨";
  } else {
    sampleFileName.textContent = "";
    sampleDropZone.classList.remove("has-file");
    sampleDropZone.textContent = "📄 파일을 드래그하거나 클릭하여 선택";
  }
  
  if (deliveryInput.files?.length) {
    deliveryFileName.textContent = `✓ ${deliveryInput.files[0].name}`;
    deliveryDropZone.classList.add("has-file");
    deliveryDropZone.textContent = "✅ 파일 선택됨";
  } else {
    deliveryFileName.textContent = "";
    deliveryDropZone.classList.remove("has-file");
    deliveryDropZone.textContent = "📄 파일을 드래그하거나 클릭하여 선택";
  }
}

// File input change handlers
[sampleInput, deliveryInput].forEach(el => {
  el.addEventListener("change", updateUI);
});

// Drag and drop setup
function setupDropZone(dropZone, input) {
  // Click to open file dialog
  dropZone.addEventListener("click", () => input.click());
  
  // Prevent defaults
  ["dragenter", "dragover", "dragleave", "drop"].forEach(eventName => {
    dropZone.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
    });
  });
  
  // Visual feedback
  ["dragenter", "dragover"].forEach(eventName => {
    dropZone.addEventListener(eventName, () => {
      dropZone.classList.add("drag-over");
    });
  });
  
  ["dragleave", "drop"].forEach(eventName => {
    dropZone.addEventListener(eventName, () => {
      dropZone.classList.remove("drag-over");
    });
  });
  
  // Handle drop
  dropZone.addEventListener("drop", (e) => {
    const files = e.dataTransfer.files;
    if (files.length > 0) {
      const dt = new DataTransfer();
      dt.items.add(files[0]);
      input.files = dt.files;
      updateUI();
    }
  });
}

setupDropZone(sampleDropZone, sampleInput);
setupDropZone(deliveryDropZone, deliveryInput);

function readFile(file) {
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(r.result);
    r.onerror = rej;
    r.readAsArrayBuffer(file);
  });
}

function norm(s){ return String(s||"").replace(/\s+/g,""); }

function uniqStrings(arr) {
  const out = [];
  const seen = new Set();
  for (const v of arr) {
    const s = String(v ?? "").trim();
    if (!s) continue;
    if (seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out;
}

runBtn.onclick = async () => {
  try {
    runBtn.disabled = true;
    log("처리 중...");

    const [sBuf, dBuf] = await Promise.all([
      readFile(sampleInput.files[0]),
      readFile(deliveryInput.files[0])
    ]);

    const sWB = XLSX.read(sBuf,{type:"array"});
    const dWB = XLSX.read(dBuf,{type:"array"});

    if (!sWB.SheetNames || sWB.SheetNames.length === 0) {
      throw new Error("발주서 샘플 파일에 시트가 없습니다.");
    }
    if (!dWB.SheetNames || dWB.SheetNames.length === 0) {
      throw new Error("쿠팡 리스트 파일에 시트가 없습니다.");
    }

    const sWS = sWB.Sheets[sWB.SheetNames[0]];
    const dWS = dWB.Sheets[dWB.SheetNames[0]];

    // IMPORTANT: sample sheet can be "empty" (no data rows) but still has headers.
    // So we extract headers from the first row (AoA) instead of relying on sRows[0].
    const sAoA = XLSX.utils.sheet_to_json(sWS, { header: 1, defval: "" });
    const dAoA = XLSX.utils.sheet_to_json(dWS, { header: 1, defval: "" });

    const sampleHeaders = uniqStrings((sAoA && sAoA[0]) ? sAoA[0] : []);
    if (sampleHeaders.length === 0) {
      throw new Error("발주서 샘플에 헤더가 없습니다. (첫 번째 행에 컬럼명이 있어야 합니다)");
    }

    const dHeaders = uniqStrings((dAoA && dAoA[0]) ? dAoA[0] : []);
    if (dHeaders.length === 0) {
      throw new Error("쿠팡 리스트에 헤더가 없습니다. (첫 번째 행에 컬럼명이 있어야 합니다)");
    }

    const find = t => dHeaders.find(h => norm(h)===norm(t));

    // Parse delivery rows as objects (may be empty if file has only headers)
    const dRows = XLSX.utils.sheet_to_json(dWS, { defval: "" });

    const optCol = find("등록옵션명");
    if(!optCol) {
      throw new Error(`등록 옵션명 컬럼을 찾을 수 없습니다.\n사용 가능한 컬럼: ${dHeaders.join(", ")}`);
    }

    const unitCol = find("옵션판매가(판매단가)");
    const qtyCol = find("구매수(수량)");
    const prodCol = find("등록상품명");

    // Column mapping (matches Python version)
    const COLUMN_MAPPING = {
      "고객주문번호": "주문번호",
      "수량": "구매수(수량)",
      "주문자성명": "구매자",
      "주문자전화번호": "구매자전화번호",
      "받는분성명": "수취인이름",
      "받는분전화번호": "수취인전화번호",
      "받는분우편번호": "우편번호",
      "받는분주소(전체, 분할)": "수취인 주소",
      "배송메세지1": "배송메세지",
      "송장번호": "운송장번호",
      "코드": "업체상품코드"
    };

    // Output headers: keep template order, but ensure 등록상품명 is the last column (Python behavior)
    const outputHeaders = sampleHeaders.filter(h => h !== "등록상품명");
    outputHeaders.push("등록상품명");

    const hasHeader = (h) => outputHeaders.includes(h);

    const outObjects = dRows.map((r) => {
      const o = {};
      // Initialize with empty values from template headers
      outputHeaders.forEach(h => o[h] = "");

      // Apply standard column mappings (only if template contains the target column)
      for (const [zainCol, deliveryCol] of Object.entries(COLUMN_MAPPING)) {
        const actualCol = find(deliveryCol);
        if (hasHeader(zainCol) && actualCol) {
          o[zainCol] = r[actualCol] ?? "";
        }
      }

      // STRICT RULE: 품목명 ← 등록 옵션명 ONLY (only if template has 품목명)
      if (hasHeader("품목명")) {
        o["품목명"] = r[optCol] ?? "";
      }

      // 업체주문번호: force blank (only if template has it)
      if (hasHeader("업체주문번호")) {
        o["업체주문번호"] = "";
      }

      // 공급가 계산 (only if template has 공급가 and delivery has needed cols)
      if (hasHeader("공급가") && unitCol && qtyCol) {
        o["공급가"] = (Number(r[unitCol]) || 0) * (Number(r[qtyCol]) || 0);
      }

      // Append 등록상품명 as LAST column (always present in outputHeaders)
      o["등록상품명"] = prodCol ? (r[prodCol] ?? "") : "";

      return o;
    });

    // Build AoA so headers are written even when there are 0 data rows.
    const outAoA = [
      outputHeaders,
      ...outObjects.map(o => outputHeaders.map(h => o[h] ?? ""))
    ];

    const ws = XLSX.utils.aoa_to_sheet(outAoA);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb,ws,"Zain");

    const arr = XLSX.write(wb,{bookType:"xlsx",type:"array"});
    const blob = new Blob([arr],{type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"});
    const url = URL.createObjectURL(blob);

    chrome.downloads.download({
      url,
      filename:`발주서등록_${new Date().toISOString().slice(0,10)}.xlsx`,
      saveAs:true
    });

    log("완료! 다운로드가 시작됩니다.");
  } catch(e){
    console.error("Full error:", e);
    log("에러: "+e.message);
  } finally {
    runBtn.disabled = !bothSelected();
  }
};
