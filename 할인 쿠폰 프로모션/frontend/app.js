// === State ===
let isRunning = false;
let currentTab = "scheduler";
let scheduleRefreshTimer = null;

// === DOM Elements ===
const $ = (id) => document.getElementById(id);

// === Init ===
document.addEventListener("DOMContentLoaded", () => {
    loadDefaults();
    loadSchedules();
    startScheduleAutoRefresh();

    // Manual tab listeners
    $("btn-run").addEventListener("click", runCoupon);
    $("btn-refresh-coupons").addEventListener("click", loadActiveCoupons);
    $("csv-upload").addEventListener("change", uploadCSV);
    $("duration_hours").addEventListener("change", onDurationChange);
    $("valid_from").addEventListener("change", updateSplitPreview);
    $("valid_to").addEventListener("change", updateSplitPreview);

    // Schedule form date listeners
    $("sched_start").addEventListener("change", updateSchedulePreview);
    $("sched_end").addEventListener("change", updateSchedulePreview);
});

// === Tab Navigation ===
function switchTab(tab) {
    currentTab = tab;
    $("tab-scheduler").className = tab === "scheduler" ? "tab-btn tab-active" : "tab-btn";
    $("tab-manual").className = tab === "manual" ? "tab-btn tab-active" : "tab-btn";
    $("panel-scheduler").className = tab === "scheduler" ? "" : "hidden";
    $("panel-manual").className = tab === "manual" ? "" : "hidden";

    if (tab === "manual") {
        loadNextTimes();
        loadOptionHistory();
        loadRunHistory();
        loadActiveCoupons();
    } else {
        loadSchedules();
    }
}

// === Settings Panel ===
function toggleSettings() {
    const panel = $("settings-panel");
    if (panel.classList.contains("hidden")) {
        panel.classList.remove("hidden");
        loadSettings();
    } else {
        panel.classList.add("hidden");
    }
}

async function loadSettings() {
    try {
        const res = await fetch("/api/settings");
        const data = await res.json();
        const v = data.values;
        $("env_access_key").value = v.COUPANG_ACCESS_KEY || "";
        $("env_secret_key").value = v.COUPANG_SECRET_KEY || "";
        $("env_vendor_id").value = v.COUPANG_VENDOR_ID || "";
        $("env_contract_id").value = v.COUPANG_CONTRACT_ID || "";
        $("env_user_id").value = v.COUPANG_USER_ID || "";
    } catch (e) {
        console.error("Failed to load settings:", e);
    }
}

async function saveSettings() {
    const btn = $("btn-save-settings");
    const status = $("settings-status");
    btn.disabled = true;
    btn.textContent = "저장 중...";
    try {
        const body = {
            COUPANG_ACCESS_KEY: $("env_access_key").value.trim(),
            COUPANG_SECRET_KEY: $("env_secret_key").value.trim(),
            COUPANG_VENDOR_ID: $("env_vendor_id").value.trim(),
            COUPANG_CONTRACT_ID: $("env_contract_id").value.trim(),
            COUPANG_USER_ID: $("env_user_id").value.trim(),
        };
        const res = await fetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        const data = await res.json();
        status.textContent = data.message || "저장 완료";
        status.className = "text-sm text-green-600 self-center";
        loadDefaults();
        const contractId = $("env_contract_id").value.trim();
        if (contractId) {
            $("contract_id").value = contractId;
            $("sched_contract_id").value = contractId;
        }
    } catch (e) {
        status.textContent = "저장 실패: " + e.message;
        status.className = "text-sm text-red-600 self-center";
    } finally {
        btn.disabled = false;
        btn.textContent = "저장";
    }
}

function toggleSecretVisibility() {
    const input = $("env_secret_key");
    const btn = $("btn-toggle-secret");
    if (input.type === "password") {
        input.type = "text";
        btn.textContent = "숨기기";
    } else {
        input.type = "password";
        btn.textContent = "보기";
    }
}

// === Load defaults ===
async function loadDefaults() {
    try {
        const res = await fetch("/api/defaults");
        const data = await res.json();
        $("coupon_type").value = data.coupon_type;
        $("brand_name").value = data.brand_name;
        $("event_name").value = data.event_name;
        $("duration_hours").value = data.duration_hours;
        $("discount_type").value = data.discount_type;
        $("min_purchase").value = data.min_purchase;
        $("discount_percent").value = data.discount_percent;
        $("max_discount").value = data.max_discount;
        $("max_issue").value = data.max_issue_per_person;
        $("contract_id").value = data.contract_id || "";
        $("sched_contract_id").value = data.contract_id || "";

        const statusEl = $("api-status");
        if (data.api_configured) {
            statusEl.className = "mb-4 px-4 py-3 rounded-lg text-sm bg-green-50 border border-green-300 text-green-800 cursor-pointer";
            statusEl.innerHTML = '<span class="font-medium">API 연결됨</span> — 업체코드: ' + data.vendor_id + ' <span class="text-green-600 ml-2 underline">설정 변경</span>';
        } else {
            statusEl.className = "mb-4 px-4 py-3 rounded-lg text-sm bg-yellow-50 border border-yellow-300 text-yellow-800 cursor-pointer";
            statusEl.innerHTML = '<span class="font-medium">API 미설정</span> — 여기를 클릭하여 API Key를 설정하세요.';
        }
    } catch (e) {
        console.error("Failed to load defaults:", e);
    }
}

// =============================================
// SCHEDULER TAB
// =============================================

function startScheduleAutoRefresh() {
    if (scheduleRefreshTimer) clearInterval(scheduleRefreshTimer);
    scheduleRefreshTimer = setInterval(() => {
        if (currentTab === "scheduler") loadSchedules();
    }, 15000);
}

async function loadSchedules() {
    const container = $("schedule-cards");
    try {
        const res = await fetch("/api/schedules");
        const schedules = await res.json();

        const activeCount = schedules.filter(s => s.status === "active").length;
        $("active-count").textContent = activeCount > 0 ? `${activeCount} 활성` : "";

        if (!schedules.length) {
            container.innerHTML = '<div class="text-center py-12 text-gray-400"><p class="text-lg mb-2">스케줄이 없습니다</p><p class="text-sm">위의 "+ 새 스케줄" 버튼으로 시작하세요</p></div>';
            return;
        }

        container.innerHTML = schedules.map(s => renderScheduleCard(s)).join("");
    } catch (e) {
        container.innerHTML = '<p class="text-red-500 text-sm">스케줄 로딩 실패</p>';
        console.error(e);
    }
}

function renderScheduleCard(s) {
    const statusConfig = {
        active: { label: "실행중", bg: "bg-green-100", text: "text-green-700" },
        paused: { label: "일시정지", bg: "bg-yellow-100", text: "text-yellow-700" },
        completed: { label: "완료", bg: "bg-gray-100", text: "text-gray-600" },
        error: { label: "오류", bg: "bg-red-100", text: "text-red-700" },
    };
    const st = statusConfig[s.status] || statusConfig.paused;
    const isCompleted = s.status === "completed";
    const optionCount = s.option_ids ? s.option_ids.split(",").filter(Boolean).length : 0;

    // Timeline calculation
    const startDt = new Date(s.start_date.replace(" ", "T"));
    const endDt = new Date(s.end_date.replace(" ", "T"));
    const now = new Date();
    const totalMs = endDt - startDt;
    const elapsedMs = Math.max(0, Math.min(now - startDt, totalMs));
    const progressPct = totalMs > 0 ? Math.round((elapsedMs / totalMs) * 100) : 0;
    const totalDays = Math.ceil(totalMs / (24 * 3600000));
    const elapsedDays = Math.ceil(elapsedMs / (24 * 3600000));
    const remainDays = Math.max(0, totalDays - elapsedDays);

    const startStr = formatShortDate(startDt);
    const endStr = formatShortDate(endDt);

    // Buttons
    let buttons = "";
    if (s.status === "active") {
        buttons = `
            <button onclick="pauseSchedule(${s.id})" class="px-2.5 py-1 bg-gray-100 hover:bg-gray-200 border border-gray-300 rounded text-xs">일시정지</button>
            <button onclick="editSchedule(${s.id})" class="px-2.5 py-1 bg-gray-100 hover:bg-gray-200 border border-gray-300 rounded text-xs">설정</button>
        `;
    } else if (s.status === "paused" || s.status === "error") {
        buttons = `
            <button onclick="resumeSchedule(${s.id})" class="px-2.5 py-1 bg-green-50 hover:bg-green-100 border border-green-300 text-green-700 rounded text-xs">재개</button>
            <button onclick="editSchedule(${s.id})" class="px-2.5 py-1 bg-gray-100 hover:bg-gray-200 border border-gray-300 rounded text-xs">설정</button>
            <button onclick="deleteSchedule(${s.id})" class="px-2.5 py-1 bg-red-50 hover:bg-red-100 border border-red-200 text-red-600 rounded text-xs">삭제</button>
        `;
    }

    // Current coupon info
    let currentCouponHtml = "";
    if (s.latest_coupon && s.status === "active") {
        const lc = s.latest_coupon;
        const lcStart = formatShortDate(new Date(lc.period_start.replace(" ", "T")));
        const lcEnd = formatShortDate(new Date(lc.period_end.replace(" ", "T")));

        let nextInfo = "";
        if (s.next_in_seconds !== undefined && s.next_in_seconds > 0) {
            const hrs = Math.floor(s.next_in_seconds / 3600);
            const mins = Math.floor((s.next_in_seconds % 3600) / 60);
            nextInfo = `<span class="text-gray-500">다음 생성:</span> <span class="font-semibold">${hrs > 0 ? hrs + "시간 " : ""}${mins}분 후</span>`;
        } else {
            nextInfo = `<span class="text-blue-600 font-semibold">곧 생성 예정</span>`;
        }

        const lcStatusIcon = lc.status === "success" ? "text-green-500" : "text-red-500";
        currentCouponHtml = `
            <div class="bg-blue-50 rounded-lg px-3 py-2 mt-3 flex justify-between items-center text-xs">
                <div>
                    <span class="text-blue-600 font-semibold">현재 쿠폰 #${lc.coupon_id || "?"}</span>
                    <span class="text-gray-500 ml-2">${lcStart} ~ ${lcEnd}</span>
                </div>
                <div class="text-right">${nextInfo}</div>
            </div>
        `;
    }

    // History toggle
    let historyHtml = "";
    if (s.total_coupons > 0 || s.total_failed > 0) {
        historyHtml = `
            <details class="mt-2">
                <summary class="text-xs text-gray-500 cursor-pointer">이력 (성공 ${s.total_coupons}개${s.total_failed > 0 ? `, 실패 ${s.total_failed}개` : ""}${s.total_gaps > 0 ? `, 갭 ${s.total_gaps}개` : ""})</summary>
                <div id="schedule-history-${s.id}" class="mt-1">
                    <button onclick="loadScheduleHistory(${s.id})" class="text-xs text-blue-500 hover:underline">이력 보기</button>
                </div>
            </details>
        `;
    }

    return `
        <div class="bg-white rounded-lg border border-gray-200 p-4 ${isCompleted ? 'opacity-60' : ''}">
            <div class="flex justify-between items-center mb-2">
                <div class="flex items-center gap-2">
                    <span class="font-semibold text-gray-800">${s.name}</span>
                    <span class="px-2 py-0.5 rounded-full text-xs font-medium ${st.bg} ${st.text}">${st.label}</span>
                </div>
                <div class="flex gap-1.5">${buttons}</div>
            </div>

            <div class="flex gap-4 text-xs text-gray-500 flex-wrap mb-2">
                <span>${startStr} ~ ${endStr}</span>
                <span>${s.discount_type === "정률" ? s.discount_percent + "%" : s.max_discount + "원"} (최대 ${s.max_discount.toLocaleString()}원)</span>
                <span>옵션 ${optionCount}개</span>
                ${!isCompleted ? `<span>진행: ${elapsedDays}/${totalDays}일</span>` : `<span>쿠폰 ${s.total_coupons}개 생성</span>`}
            </div>

            ${!isCompleted ? `
            <div class="flex items-center gap-2 mb-1">
                <span class="text-xs text-gray-400 w-14">타임라인</span>
                <div class="flex-1 h-5 bg-gray-100 rounded overflow-hidden flex">
                    <div style="width:${progressPct}%" class="bg-green-500 flex items-center justify-center">
                        ${progressPct > 10 ? `<span class="text-white text-[9px]">${elapsedDays}일</span>` : ""}
                    </div>
                    ${s.status === "active" ? '<div style="width:2px" class="bg-blue-500 animate-pulse"></div>' : ""}
                    <div class="flex-1 flex items-center justify-center">
                        <span class="text-gray-400 text-[9px]">${remainDays}일 남음</span>
                    </div>
                </div>
            </div>
            ` : ""}

            ${currentCouponHtml}
            ${historyHtml}
        </div>
    `;
}

async function loadScheduleHistory(scheduleId) {
    const container = $(`schedule-history-${scheduleId}`);
    try {
        const res = await fetch(`/api/schedules/${scheduleId}/coupons`);
        const coupons = await res.json();

        if (!coupons.length) {
            container.innerHTML = '<span class="text-xs text-gray-400">이력 없음</span>';
            return;
        }

        container.innerHTML = coupons.map(c => {
            const icon = c.status === "success" ? '<span class="text-green-500">&#10003;</span>'
                : c.status === "failed" ? '<span class="text-red-500">&#10007;</span>'
                : '<span class="text-yellow-500">&#9888;</span>';
            const start = formatShortDate(new Date(c.period_start.replace(" ", "T")));
            const end = formatShortDate(new Date(c.period_end.replace(" ", "T")));
            const detail = c.status === "success" ? `#${c.coupon_id}`
                : c.status === "gap" ? (c.error_message || "갭")
                : (c.error_message || "실패");
            return `
                <div class="flex items-center gap-2 text-xs py-0.5 border-b border-gray-50">
                    ${icon}
                    <span class="text-gray-600 flex-1">${start} ~ ${end}</span>
                    <span class="text-gray-400">${detail}</span>
                </div>
            `;
        }).join("");
    } catch (e) {
        container.innerHTML = '<span class="text-xs text-red-500">로딩 실패</span>';
    }
}

// === Schedule Form ===
function showNewScheduleForm() {
    $("edit-schedule-id").value = "";
    $("schedule-form-title").textContent = "새 스케줄 만들기";
    $("btn-submit-schedule").textContent = "스케줄 생성";
    $("sched_name").value = "";
    $("sched_start").value = "";
    $("sched_end").value = "";
    $("sched_title").value = "행사기념 할인 쿠폰";
    $("sched_brand").value = "10번째 완판";
    $("sched_discount_type").value = "정률";
    $("sched_discount_percent").value = "30";
    $("sched_max_discount").value = "3000";
    $("sched_min_purchase").value = "5000";
    $("sched_max_issue").value = "100";
    $("sched_option_ids").value = "";
    $("sched-preview").innerHTML = "";
    $("new-schedule-form").classList.remove("hidden");
}

function hideScheduleForm() {
    $("new-schedule-form").classList.add("hidden");
}

async function editSchedule(id) {
    try {
        const res = await fetch(`/api/schedules/${id}`);
        const s = await res.json();
        $("edit-schedule-id").value = id;
        $("schedule-form-title").textContent = "스케줄 수정";
        $("btn-submit-schedule").textContent = "저장";
        $("sched_name").value = s.name;
        $("sched_start").value = s.start_date.replace(" ", "T").slice(0, 16);
        $("sched_end").value = s.end_date.replace(" ", "T").slice(0, 16);
        $("sched_title").value = s.title;
        $("sched_brand").value = s.brand_name;
        $("sched_discount_type").value = s.discount_type;
        $("sched_discount_percent").value = s.discount_percent;
        $("sched_max_discount").value = s.max_discount;
        $("sched_min_purchase").value = s.min_purchase;
        $("sched_max_issue").value = s.max_issue;
        $("sched_option_ids").value = s.option_ids;
        $("sched_contract_id").value = s.contract_id;
        updateSchedulePreview();
        $("new-schedule-form").classList.remove("hidden");
    } catch (e) {
        alert("스케줄 로딩 실패: " + e.message);
    }
}

async function submitSchedule() {
    const editId = $("edit-schedule-id").value;
    const optionIdsRaw = $("sched_option_ids").value.trim();
    const optionIds = optionIdsRaw.split(",").map(s => s.trim()).filter(Boolean);

    if (!$("sched_name").value.trim()) { alert("스케줄 이름을 입력해주세요."); return; }
    if (!$("sched_start").value || !$("sched_end").value) { alert("시작일과 종료일을 입력해주세요."); return; }
    if (!optionIds.length) { alert("옵션 ID를 입력해주세요."); return; }

    const body = {
        name: $("sched_name").value.trim(),
        start_date: $("sched_start").value.replace("T", " ") + ":00",
        end_date: $("sched_end").value.replace("T", " ") + ":00",
        title: $("sched_title").value.trim(),
        brand_name: $("sched_brand").value.trim(),
        discount_type: $("sched_discount_type").value,
        discount_percent: parseInt($("sched_discount_percent").value) || 30,
        min_purchase: parseInt($("sched_min_purchase").value) || 5000,
        max_discount: parseInt($("sched_max_discount").value) || 3000,
        max_issue: parseInt($("sched_max_issue").value) || 100,
        option_ids: optionIds,
        contract_id: $("sched_contract_id").value.trim(),
    };

    const btn = $("btn-submit-schedule");
    btn.disabled = true;

    try {
        let res;
        if (editId) {
            res = await fetch(`/api/schedules/${editId}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
        } else {
            res = await fetch("/api/schedules", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
        }

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || "실패");
        }

        hideScheduleForm();
        loadSchedules();
    } catch (e) {
        alert("오류: " + e.message);
    } finally {
        btn.disabled = false;
    }
}

function updateSchedulePreview() {
    const preview = $("sched-preview");
    const startVal = $("sched_start").value;
    const endVal = $("sched_end").value;
    if (!startVal || !endVal) { preview.innerHTML = ""; return; }

    const start = new Date(startVal);
    const end = new Date(endVal);
    const diffMs = end - start;
    if (diffMs <= 0) { preview.innerHTML = '<span class="text-red-500">종료일이 시작일보다 뒤여야 합니다</span>'; return; }

    const days = Math.ceil(diffMs / (24 * 3600000));
    preview.innerHTML = `총 <strong>${days}일</strong> &middot; 쿠폰 약 <strong>${days}개</strong> 자동 생성 예정 (각 최대 24시간)`;
}

async function pauseSchedule(id) {
    if (!confirm("스케줄을 일시정지하시겠습니까?")) return;
    try {
        await fetch(`/api/schedules/${id}/pause`, { method: "POST" });
        loadSchedules();
    } catch (e) { alert("실패: " + e.message); }
}

async function resumeSchedule(id) {
    try {
        await fetch(`/api/schedules/${id}/resume`, { method: "POST" });
        loadSchedules();
    } catch (e) { alert("실패: " + e.message); }
}

async function deleteSchedule(id) {
    if (!confirm("정말 삭제하시겠습니까? 이 작업은 되돌릴 수 없습니다.")) return;
    try {
        const res = await fetch(`/api/schedules/${id}`, { method: "DELETE" });
        if (!res.ok) {
            const err = await res.json();
            alert(err.detail || "삭제 실패");
            return;
        }
        loadSchedules();
    } catch (e) { alert("실패: " + e.message); }
}

// =============================================
// MANUAL TAB (existing functionality)
// =============================================

async function loadNextTimes() {
    try {
        const res = await fetch("/api/next-times");
        const data = await res.json();
        $("valid_from").value = data.valid_from.slice(0, 16);
        $("valid_to").value = data.valid_to.slice(0, 16);
        if (data.last_coupon_end) {
            const dt = new Date(data.last_coupon_end);
            $("last-coupon-info").textContent = `이전 쿠폰 만료: ${formatDateTime(dt)}`;
        } else {
            $("last-coupon-info").textContent = "이전 쿠폰 기록 없음 (첫 실행)";
        }
        if (data.has_gap && data.gap_message) {
            $("gap-warning").classList.remove("hidden");
            $("gap-warning-text").textContent = data.gap_message;
        } else {
            $("gap-warning").classList.add("hidden");
        }
        updateSplitPreview();
    } catch (e) {
        console.error("Failed to load times:", e);
    }
}

function onDurationChange() {
    const fromVal = $("valid_from").value;
    if (!fromVal) return;
    const hours = parseInt($("duration_hours").value) || 24;
    const fromDate = new Date(fromVal);
    fromDate.setHours(fromDate.getHours() + hours);
    $("valid_to").value = toLocalISOString(fromDate).slice(0, 16);
    updateSplitPreview();
}

async function updateSplitPreview() {
    const container = $("split-preview");
    if (!container) return;
    const fromVal = $("valid_from").value;
    const toVal = $("valid_to").value;
    if (!fromVal || !toVal) { container.innerHTML = ""; return; }

    try {
        const res = await fetch(`/api/preview-split?valid_from=${encodeURIComponent(fromVal)}&valid_to=${encodeURIComponent(toVal)}`);
        if (!res.ok) { container.innerHTML = ""; return; }
        const data = await res.json();
        if (data.total <= 1) {
            container.innerHTML = '<span class="text-gray-400">쿠폰 1개 생성</span>';
            return;
        }
        const rows = data.periods.map((p, i) => {
            const s = new Date(p.start);
            const e = new Date(p.end);
            return `<span class="text-gray-500">${i + 1}.</span> ${formatShortDate(s)} ~ ${formatShortDate(e)}`;
        }).join("<br>");
        container.innerHTML = `
            <div class="text-sm">
                <span class="font-medium text-blue-700">쿠폰 ${data.total}개 자동 생성</span>
                <span class="text-gray-400 ml-1">(각 최대 24시간)</span>
                <div class="mt-1 text-xs text-gray-500 leading-relaxed">${rows}</div>
            </div>
        `;
    } catch (e) { container.innerHTML = ""; }
}

async function loadOptionHistory() {
    try {
        const res = await fetch("/api/option-ids");
        const data = await res.json();
        const container = $("option-history");
        if (!data.length) {
            container.innerHTML = '<p class="text-sm text-gray-400">기록 없음</p>';
            return;
        }
        container.innerHTML = data.map((item) => {
            const name = item.product_name || "";
            const dt = new Date(item.last_used_at);
            const dateStr = `${dt.getMonth() + 1}/${dt.getDate()}`;
            return `
                <div class="option-history-item">
                    <div>
                        <span class="font-mono font-medium">${item.option_id}</span>
                        ${name ? `<span class="text-gray-400 ml-2">(${name})</span>` : ""}
                        <span class="text-gray-400 ml-2">- 사용 ${item.use_count}회, 마지막 ${dateStr}</span>
                    </div>
                    <button class="use-btn" onclick="useOptionId('${item.option_id}')">사용</button>
                </div>
            `;
        }).join("");
    } catch (e) { console.error("Failed to load option history:", e); }
}

function useOptionId(id) {
    const textarea = $("option_ids");
    const current = textarea.value.trim();
    if (current) {
        const existing = current.split(",").map(s => s.trim());
        if (!existing.includes(id)) textarea.value = current + ", " + id;
    } else {
        textarea.value = id;
    }
}

async function loadRunHistory() {
    try {
        const res = await fetch("/api/history");
        const data = await res.json();
        const tbody = $("history-table");
        if (!data.length) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-gray-400 py-4">이력 없음</td></tr>';
            return;
        }
        tbody.innerHTML = data.map(run => {
            const statusClass = `status-${run.status}`;
            const statusText = run.status === "success" ? "성공" :
                               run.status === "failed" ? "실패" :
                               run.status === "running" ? "실행중" : run.status;
            const runDt = new Date(run.run_at);
            const vfDt = run.valid_from ? new Date(run.valid_from) : null;
            const vtDt = run.valid_to ? new Date(run.valid_to) : null;
            const period = vfDt && vtDt ? `${formatShortDate(vfDt)} ~ ${formatShortDate(vtDt)}` : "-";
            const ids = run.option_ids || "";
            const shortIds = ids.length > 30 ? ids.slice(0, 30) + "..." : ids;
            return `
                <tr class="border-b border-gray-50">
                    <td class="py-2 pr-3 text-gray-400">${run.id}</td>
                    <td class="py-2 pr-3">${formatDateTime(runDt)}</td>
                    <td class="py-2 pr-3 ${statusClass}">${statusText}</td>
                    <td class="py-2 pr-3">${period}</td>
                    <td class="py-2 font-mono text-xs">${shortIds}</td>
                </tr>
            `;
        }).join("");
    } catch (e) { console.error("Failed to load history:", e); }
}

async function loadActiveCoupons() {
    const container = $("active-coupons");
    try {
        const res = await fetch("/api/coupons");
        if (!res.ok) {
            const err = await res.json();
            container.innerHTML = `<p class="text-red-500">${err.detail || "조회 실패"}</p>`;
            return;
        }
        const data = await res.json();
        const coupons = Array.isArray(data) ? data : (data.data || data.content || []);
        if (!coupons.length) {
            container.innerHTML = '<p class="text-gray-400">활성 쿠폰 없음</p>';
            return;
        }
        container.innerHTML = `
            <div class="space-y-2">
                ${coupons.map(c => {
                    const startDate = c.startDate || c.start_date || "";
                    const endDate = c.endDate || c.end_date || "";
                    const title = c.title || c.couponTitle || "";
                    const status = c.status || c.couponStatus || "";
                    const couponId = c.couponId || c.id || "";
                    const statusClass = status === 'ACTIVE' ? 'bg-green-100 text-green-700'
                        : status === 'STANDBY' ? 'bg-yellow-100 text-yellow-700'
                        : 'bg-gray-100 text-gray-600';
                    return `
                        <div class="p-3 bg-gray-50 rounded border border-gray-100">
                            <div class="flex justify-between items-center">
                                <div>
                                    <span class="font-medium">${title}</span>
                                    <span class="text-gray-400 ml-2">#${couponId}</span>
                                </div>
                                <div class="text-right text-xs flex items-center gap-2">
                                    <span class="px-1.5 py-0.5 rounded ${statusClass}">${status}</span>
                                    <button onclick="toggleCouponItems(this, ${couponId})" class="px-2 py-0.5 bg-blue-50 hover:bg-blue-100 text-blue-600 rounded text-xs">아이템 보기</button>
                                </div>
                            </div>
                            <div class="text-xs text-gray-500 mt-1">기간: ${startDate} ~ ${endDate}</div>
                            <div id="coupon-items-${couponId}" class="hidden mt-2 text-xs"></div>
                        </div>
                    `;
                }).join("")}
            </div>
        `;
    } catch (e) {
        container.innerHTML = '<p class="text-gray-400">쿠폰 목록을 불러올 수 없습니다.</p>';
    }
}

async function toggleCouponItems(btn, couponId) {
    const itemsDiv = $(`coupon-items-${couponId}`);
    if (!itemsDiv.classList.contains("hidden")) {
        itemsDiv.classList.add("hidden");
        btn.textContent = "아이템 보기";
        return;
    }
    btn.textContent = "로딩...";
    btn.disabled = true;
    try {
        const res = await fetch(`/api/coupons/${couponId}/items`);
        if (!res.ok) {
            const err = await res.json();
            itemsDiv.innerHTML = `<span class="text-red-500">${err.detail || "조회 실패"}</span>`;
        } else {
            const data = await res.json();
            const items = Array.isArray(data) ? data
                : data.data?.content?.vendorItems || data.data?.content || data.vendorItems || data.content || [];
            if (Array.isArray(items) && items.length) {
                const itemIds = items.map(i => i.vendorItemId || i.vendor_item_id || i.id || i).filter(Boolean);
                itemsDiv.innerHTML = `
                    <div class="bg-white p-2 rounded border border-gray-200">
                        <span class="text-gray-600 font-medium">옵션 ID (${itemIds.length}개):</span>
                        <span class="font-mono ml-1">${itemIds.join(", ")}</span>
                    </div>
                `;
            } else {
                itemsDiv.innerHTML = '<span class="text-gray-400">아이템 없음</span>';
            }
        }
    } catch (e) {
        itemsDiv.innerHTML = `<span class="text-red-500">조회 실패: ${e.message}</span>`;
    }
    itemsDiv.classList.remove("hidden");
    btn.textContent = "아이템 숨기기";
    btn.disabled = false;
}

async function runCoupon() {
    if (isRunning) return;
    const optionIdsRaw = $("option_ids").value.trim();
    if (!optionIdsRaw) { alert("옵션 ID를 입력해주세요."); return; }
    const optionIds = optionIdsRaw.split(",").map(s => s.trim()).filter(Boolean);
    if (!optionIds.length) { alert("유효한 옵션 ID를 입력해주세요."); return; }

    isRunning = true;
    const btn = $("btn-run");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span>실행 중...';
    const logContainer = $("log-container");
    logContainer.classList.remove("hidden");
    const logOutput = $("log-output");
    logOutput.innerHTML = "";

    try {
        const body = {
            coupon_type: $("coupon_type").value,
            brand_name: $("brand_name").value,
            event_name: $("event_name").value,
            contract_id: $("contract_id").value,
            validity_mode: "날짜지정",
            valid_from: $("valid_from").value || null,
            valid_to: $("valid_to").value || null,
            duration_hours: parseInt($("duration_hours").value) || 24,
            discount_type: $("discount_type").value,
            min_purchase: parseInt($("min_purchase").value) || 5000,
            discount_percent: parseInt($("discount_percent").value) || 30,
            max_discount: parseInt($("max_discount").value) || 3000,
            max_issue_per_person: parseInt($("max_issue").value) || 100,
            product_add_mode: "옵션ID",
            option_ids: optionIds,
        };
        const res = await fetch("/api/run-coupon", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        if (!res.ok) {
            let errMsg = "실행 실패";
            try { const err = await res.json(); errMsg = err.detail || errMsg; } catch {}
            throw new Error(errMsg);
        }
        const data = await res.json();
        appendLog(`실행 ID: ${data.run_id} | 시작: ${data.valid_from} | 종료: ${data.valid_to}`);
        const evtSource = new EventSource(`/api/stream/${data.run_id}`);
        evtSource.addEventListener("log", e => appendLog(e.data));
        evtSource.addEventListener("done", e => { appendLog("--- 완료 ---"); evtSource.close(); finishRun(); });
        evtSource.onerror = () => { appendLog("--- 연결 종료 ---"); evtSource.close(); finishRun(); };
    } catch (e) {
        appendLog(`오류: ${e.message}`);
        finishRun();
    }
}

function finishRun() {
    isRunning = false;
    const btn = $("btn-run");
    btn.disabled = false;
    btn.innerHTML = "쿠폰 갱신 실행";
    loadRunHistory();
    loadNextTimes();
    loadOptionHistory();
    loadActiveCoupons();
}

function appendLog(text) {
    const logOutput = $("log-output");
    const line = document.createElement("p");
    line.className = "log-line";
    line.textContent = text;
    logOutput.appendChild(line);
    logOutput.scrollTop = logOutput.scrollHeight;
}

async function uploadCSV(e) {
    const file = e.target.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);
    try {
        const res = await fetch("/api/import-csv", { method: "POST", body: formData });
        const data = await res.json();
        alert(data.message);
        loadOptionHistory();
    } catch (err) { alert("CSV 가져오기 실패: " + err.message); }
    e.target.value = "";
}

// === Utility ===
function formatDateTime(dt) {
    const m = dt.getMonth() + 1;
    const d = dt.getDate();
    const h = String(dt.getHours()).padStart(2, "0");
    const min = String(dt.getMinutes()).padStart(2, "0");
    return `${m}/${d} ${h}:${min}`;
}

function formatShortDate(dt) {
    const m = dt.getMonth() + 1;
    const d = dt.getDate();
    const h = String(dt.getHours()).padStart(2, "0");
    const min = String(dt.getMinutes()).padStart(2, "0");
    return `${m}/${d} ${h}:${min}`;
}

function toLocalISOString(dt) {
    const off = dt.getTimezoneOffset();
    const local = new Date(dt.getTime() - off * 60000);
    return local.toISOString();
}
