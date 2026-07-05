// ── FoodPal Frontend ────────────────────────────────────────────

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

let selectedFile = null;
let timerInterval = null;
let currentItems = [];
let sessionTotalKcal = 0;
let sessionMeals = 0;
let sessionItems = 0;
let sessionProteinG = null;
let sessionCarbsG = null;
let sessionFatG = null;
let sessionMacroPartial = true;

// ── Tab Navigation ──────────────────────────────────────────────
$$(".nav-link").forEach((link) => {
    link.addEventListener("click", (e) => {
        e.preventDefault();
        const tab = link.dataset.tab;
        $$(".nav-link").forEach((l) => l.classList.remove("active"));
        link.classList.add("active");
        $$(".section").forEach((s) => s.classList.remove("active-section"));
        if (tab === "upload") {
            $("#upload-section").classList.add("active-section");
        } else {
            $("#history-section").classList.add("active-section");
            loadHistory();
        }
    });
});

// ── File Upload ─────────────────────────────────────────────────
const dropZone = $("#drop-zone");
const fileInput = $("#file-input");
const previewContainer = $("#preview-container");
const previewImage = $("#preview-image");
const uploadPrompt = $("#upload-prompt");
const analyzeBtn = $("#analyze-btn");

dropZone.addEventListener("click", () => fileInput.click());
dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.classList.add("dragover"); });
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    if (e.dataTransfer.files.length > 0) setFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => { if (fileInput.files.length > 0) setFile(fileInput.files[0]); });
$("#remove-image").addEventListener("click", (e) => { e.stopPropagation(); clearFile(); });

function setFile(file) {
    if (!file.type.startsWith("image/")) { showError("Please select an image file."); return; }
    if (file.size > 16 * 1024 * 1024) { showError("File too large. Maximum 16 MB."); return; }
    selectedFile = file;
    const reader = new FileReader();
    reader.onload = (e) => {
        previewImage.src = e.target.result;
        uploadPrompt.style.display = "none";
        previewContainer.style.display = "";
        analyzeBtn.disabled = false;
    };
    reader.readAsDataURL(file);
}

function clearFile() {
    selectedFile = null;
    fileInput.value = "";
    previewImage.src = "";
    uploadPrompt.style.display = "";
    previewContainer.style.display = "none";
    analyzeBtn.disabled = true;
}

// ── Analysis ────────────────────────────────────────────────────
analyzeBtn.addEventListener("click", analyze);

async function analyze() {
    if (!selectedFile) return;
    const mode = document.querySelector('input[name="mode"]:checked').value;
    analyzeBtn.disabled = true;
    $(".btn-text").style.display = "none";
    $(".btn-loading").style.display = "";
    hideError();
    $("#results-section").style.display = "none";

    const loadingSpan = $(".btn-loading");
    const t0 = performance.now();
    if (timerInterval) clearInterval(timerInterval);
    timerInterval = setInterval(() => {
        const elapsed = ((performance.now() - t0) / 1000).toFixed(1);
        loadingSpan.innerHTML = `<span class="spinner"></span> Analyzing... ${elapsed}s`;
    }, 100);

    const formData = new FormData();
    formData.append("image", selectedFile);
    formData.append("mode", mode);

    try {
        const resp = await fetch("/analyze", { method: "POST", body: formData });
        const data = await resp.json();
        if (!resp.ok) { showError(data.error || "Analysis failed."); return; }
        currentItems = data.items || [];
        renderResults(data);
        updateDailySummary(data);
    } catch (err) {
        showError("Network error. Is the server running?");
    } finally {
        if (timerInterval) { clearInterval(timerInterval); timerInterval = null; }
        analyzeBtn.disabled = false;
        $(".btn-text").style.display = "";
        $(".btn-loading").style.display = "none";
    }
}

// ── Render Results ──────────────────────────────────────────────
function renderResults(data) {
    const section = $("#results-section");
    section.style.display = "";

    const imageRow = $("#results-image-row");
    const resultsImage = $("#results-image");
    if (data.image_url) { resultsImage.src = data.image_url; imageRow.style.display = ""; }
    else { imageRow.style.display = "none"; }

    renderItemsTable(data.items, data.total_kcal, data.latency_seconds);
    section.scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderItemsTable(items, totalKcal, latency) {
    const container = $("#results-table-container");

    let rows = "";
    items.forEach((item, i) => {
        const lowConfidence = item.confidence != null && item.confidence < 0.5 && !item.corrected;
        const sourceBadge = item.source
            ? `<span class="source-badge source-${item.source === 'USDA' ? 'usda' : 'off'}">${esc(item.source)}</span>`
            : `<span class="source-badge source-none">No data</span>`;

        const kcalDisplay = item.kcal != null ? item.kcal : "--";
        const kcalPer100 = item.kcal_per_100g != null ? item.kcal_per_100g : "--";

        rows += `
            <tr class="item-row${lowConfidence ? ' low-confidence' : ''}" data-index="${i}">
                <td class="col-name">
                    <input type="text" class="label-input" value="${esc(item.name || '')}" data-index="${i}">
                    <div class="food-db-name">${item.db_name ? esc(item.db_name) : ''}</div>
                    ${lowConfidence ? '<div class="food-db-name">Low confidence - please confirm</div>' : ''}
                </td>
                <td class="col-kcal100">${kcalPer100}</td>
                <td class="col-source">${sourceBadge}</td>
                <td class="col-weight">
                    <input type="number" class="weight-input" value="${item.grams || 100}"
                           min="1" max="9999" data-index="${i}">
                    <span class="weight-unit">g</span>
                </td>
                <td class="col-kcal">
                    <strong>${kcalDisplay}</strong>
                    <button class="btn btn-outline btn-sm" onclick="correctItem(${i})">Correct</button>
                </td>
            </tr>`;
    });

    container.innerHTML = `
        <div class="results-card">
            <div class="results-card-header">
                <h3>Detected Ingredients</h3>
                ${latency != null ? `<span class="latency-tag">${latency}s</span>` : ''}
            </div>
            <table class="items-table">
                <thead>
                    <tr>
                        <th>Food Item</th>
                        <th>kcal/100g</th>
                        <th>Source</th>
                        <th>Weight</th>
                        <th>Calories</th>
                    </tr>
                </thead>
                <tbody>${rows}</tbody>
            </table>
            <div class="results-footer">
                <button class="btn btn-primary btn-sm" id="recalc-btn" onclick="recalculate()">Update Calories</button>
                <div class="total-display">
                    <span class="total-label">Total</span>
                    <span class="total-value" id="total-kcal-display">${totalKcal || 0} kcal</span>
                </div>
            </div>
        </div>
    `;
}

async function recalculate() {
    const inputs = $$(".weight-input");
    inputs.forEach((input) => {
        const idx = parseInt(input.dataset.index);
        if (currentItems[idx]) {
            currentItems[idx].grams = parseInt(input.value) || 0;
        }
    });

    try {
        const resp = await fetch("/recalculate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ items: currentItems }),
        });
        const data = await resp.json();
        currentItems = data.items;
        renderItemsTable(data.items, data.total_kcal, null);
        updateDailySummaryFromItems(data.total_kcal, data.items.length, data.totals);
    } catch (err) {
        showError("Failed to recalculate.");
    }
}

async function correctItem(index) {
    const item = currentItems[index];
    const labelInput = $(`.label-input[data-index="${index}"]`);
    const weightInput = $(`.weight-input[data-index="${index}"]`);
    if (!item || !labelInput || !weightInput) return;

    const label = labelInput.value.trim();
    const grams = parseInt(weightInput.value) || 0;
    if (!label) {
        showError("Please enter a food label.");
        return;
    }

    try {
        const resp = await fetch("/correct-item", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                item_id: item.item_id,
                label,
                grams,
                items: currentItems,
            }),
        });
        const data = await resp.json();
        if (!resp.ok) {
            showError("Failed to apply correction.");
            return;
        }
        currentItems = data.items;
        renderItemsTable(data.items, data.total_kcal, null);
        updateDailySummaryFromItems(data.total_kcal, data.items.length, data.totals);
        if (data.warning) {
            showError(data.warning);
        }
    } catch (err) {
        showError("Failed to apply correction.");
    }
}

// ── Daily Summary Ring ──────────────────────────────────────────
function updateDailySummary(data) {
    const totalKcal = data.total_kcal || 0;
    const itemCount = (data.items || []).length;
    sessionTotalKcal += totalKcal;
    sessionMeals += 1;
    sessionItems += itemCount;
    mergeMacroTotals(data.totals);
    renderSummaryRing();
}

function updateDailySummaryFromItems(totalKcal, itemCount, totals) {
    sessionTotalKcal = totalKcal;
    sessionProteinG = null;
    sessionCarbsG = null;
    sessionFatG = null;
    sessionMacroPartial = true;
    mergeMacroTotals(totals);
    renderSummaryRing();
}

function mergeMacroTotals(totals) {
    if (!totals || totals.partial) {
        sessionMacroPartial = true;
        return;
    }
    sessionMacroPartial = false;
    sessionProteinG = (sessionProteinG || 0) + (totals.protein_g || 0);
    sessionCarbsG = (sessionCarbsG || 0) + (totals.carbs_g || 0);
    sessionFatG = (sessionFatG || 0) + (totals.fat_g || 0);
}

function macroText(value) {
    return value == null || sessionMacroPartial ? "N/A" : Math.round(value) + "g";
}

function macroPct(value, target) {
    return value == null || sessionMacroPartial ? "0%" : Math.min(value / target * 100, 100) + "%";
}

function renderSummaryRing() {
    const summary = $("#daily-summary");
    summary.style.display = "";

    const target = 2000;
    const pct = Math.min(sessionTotalKcal / target, 1);
    const circumference = 2 * Math.PI * 68;
    const offset = circumference * (1 - pct);
    const ringFill = $("#calorie-ring-fill");
    ringFill.style.strokeDasharray = circumference;
    ringFill.style.strokeDashoffset = offset;
    if (sessionTotalKcal > target) ringFill.classList.add("over");
    else ringFill.classList.remove("over");

    $("#total-kcal").textContent = sessionTotalKcal.toLocaleString();
    $("#meals-count").textContent = sessionMeals;
    $("#items-count").textContent = sessionItems;

    $("#macro-protein").textContent = macroText(sessionProteinG);
    $("#macro-carbs").textContent = macroText(sessionCarbsG);
    $("#macro-fat").textContent = macroText(sessionFatG);
    $("#protein-bar").style.width = macroPct(sessionProteinG, 150);
    $("#carbs-bar").style.width = macroPct(sessionCarbsG, 250);
    $("#fat-bar").style.width = macroPct(sessionFatG, 65);
}

// ── History ─────────────────────────────────────────────────────
async function loadHistory() {
    try {
        const resp = await fetch("/history");
        const entries = await resp.json();
        const grid = $("#history-grid");

        if (entries.length === 0) {
            grid.innerHTML = '<p class="history-empty">No meals logged yet. Upload a food photo to get started!</p>';
            return;
        }

        grid.innerHTML = "";
        entries.forEach((entry) => {
            const card = document.createElement("div");
            card.className = "history-card";

            const dateStr = entry.analyzed_at ? new Date(entry.analyzed_at).toLocaleString() : "";
            const items = entry.items || [];
            const totalKcal = items.reduce((sum, it) => sum + (it.kcal || 0), 0);
            const itemNames = items.map(it => esc(it.name)).join(", ");

            card.innerHTML = `
                ${entry.image_url ? `<img class="history-thumb" src="${entry.image_url}" alt="Food">` : '<div class="history-thumb"></div>'}
                <div class="history-info">
                    <div class="history-date">${dateStr}</div>
                    <div class="history-total">${totalKcal} kcal</div>
                    <div class="history-items">${itemNames}</div>
                </div>
            `;
            grid.appendChild(card);
        });
    } catch (err) {
        console.error("Failed to load history:", err);
    }
}

// ── Error Handling ──────────────────────────────────────────────
function showError(msg) { $("#error-text").textContent = msg; $("#error-banner").style.display = ""; }
function hideError() { $("#error-banner").style.display = "none"; }
$("#error-close").addEventListener("click", hideError);

// ── Utility ─────────────────────────────────────────────────────
function esc(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
}
