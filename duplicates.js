const duplicateForm = document.getElementById("duplicate-form");
const duplicateFile = document.getElementById("duplicate-file");
const analyzeButton = document.getElementById("analyze-duplicates");
const removeButton = document.getElementById("remove-duplicates");
const statusMessage = document.getElementById("duplicate-status");
const errorMessage = document.getElementById("duplicate-error");
const resultsSection = document.getElementById("duplicate-results");
const cleanedSection = document.getElementById("deduplicated-section");
let datasetId = null;
let currentPage = 1;
let pageCount = 1;
let busy = false;
let canRemove = false;
let cleanedExists = false;
let currentStats = null;

duplicateFile.addEventListener("change", () => {
  const file = duplicateFile.files[0];
  document.getElementById("duplicate-filename").textContent = file
    ? `${file.name} · ${(file.size / (1024 * 1024)).toFixed(2)} MB`
    : "CSV, XLS, or XLSX · up to 25 MB";
  analyzeButton.disabled = !file || busy;
  errorMessage.hidden = true;
});

function setBusy(value, message = "") {
  busy = value;
  duplicateFile.disabled = value;
  analyzeButton.disabled = value || !duplicateFile.files[0];
  removeButton.disabled = value || !canRemove || cleanedExists;
  document.getElementById("duplicate-previous").disabled = value || currentPage <= 1;
  document.getElementById("duplicate-next").disabled = value || currentPage >= pageCount;
  statusMessage.textContent = message;
}

function showError(message) {
  errorMessage.textContent = message;
  errorMessage.hidden = !message;
}

async function responseJson(response) {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "The request could not be completed.");
  return payload;
}

async function deleteDataset(id) {
  if (!id) return;
  try {
    await fetch(`/duplicates/dataset/${encodeURIComponent(id)}`, { method: "DELETE" });
  } catch (error) {
    // Expired private workspaces are cleaned by the server.
  }
}

duplicateForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const file = duplicateFile.files[0];
  if (!file) {
    showError("Choose a CSV or Excel file first.");
    return;
  }
  const extension = file.name.split(".").pop().toLowerCase();
  if (!["csv", "xls", "xlsx"].includes(extension)) {
    showError("Choose a CSV, XLS, or XLSX file.");
    return;
  }
  if (file.size > 25 * 1024 * 1024) {
    showError("This file exceeds the 25 MB upload limit.");
    return;
  }

  showError("");
  resultsSection.hidden = true;
  cleanedSection.hidden = true;
  setBusy(true, "Uploading and checking for exact duplicate rows…");
  const formData = new FormData();
  formData.append("dataset_file", file);
  try {
    const response = await fetch("/duplicates/analyze", { method: "POST", body: formData });
    const payload = await responseJson(response);
    const previousId = datasetId;
    datasetId = payload.dataset_id;
    currentStats = payload.stats;
    canRemove = true;
    cleanedExists = false;
    renderAnalysis(payload);
    await deleteDataset(previousId);
    setBusy(false, "Dataset analyzed.");
  } catch (error) {
    setBusy(false);
    showError(error.message || "Could not analyze this dataset.");
  }
});

function formatCount(value) {
  return Number(value || 0).toLocaleString();
}

function renderStats(stats, prefix = "stat-") {
  document.getElementById(`${prefix}total-rows`).textContent = formatCount(stats.total_rows);
  document.getElementById(`${prefix}total-columns`).textContent = formatCount(stats.total_columns);
  document.getElementById(`${prefix}duplicate-rows`).textContent = formatCount(stats.duplicate_rows);
  document.getElementById(`${prefix}unique-rows`).textContent = formatCount(stats.unique_rows);
}

function renderAnalysis(payload) {
  resultsSection.hidden = false;
  document.getElementById("duplicate-source").textContent = `${payload.filename} · ${formatCount(payload.stats.total_rows)} rows · exact full-row matching`;
  renderStats(payload.stats);
  renderDuplicatePage(payload.duplicate_table);
  removeButton.hidden = false;
  removeButton.disabled = false;
  cleanedSection.hidden = true;
}

function renderDuplicatePage(data) {
  const noDuplicates = data.total_records === 0;
  const stats = currentStats;
  if (noDuplicates) {
    document.getElementById("duplicate-result-summary").textContent =
      "No duplicate records found in this dataset. Removable duplicate rows: 0 (0%).";
  } else if (stats) {
    document.getElementById("duplicate-result-summary").textContent =
      `${formatCount(data.total_records)} records belong to duplicate groups. `
      + `${formatCount(stats.removable_duplicates)} subsequent row(s) can be removed `
      + `(${stats.removable_percentage}% of all rows).`;
  }
  document.getElementById("no-duplicates").hidden = !noDuplicates;
  document.getElementById("duplicate-table-wrap").hidden = noDuplicates;
  document.getElementById("duplicate-pagination").hidden = noDuplicates || data.page_count < 2;
  document.getElementById("duplicate-previous").disabled = data.page <= 1 || busy;
  document.getElementById("duplicate-next").disabled = data.page >= data.page_count || busy;
  document.getElementById("duplicate-page-label").textContent = `Page ${data.page} of ${data.page_count}`;
  currentPage = data.page;
  pageCount = data.page_count;
  if (!noDuplicates) renderTable("duplicate-table-head", "duplicate-table-body", data.columns, data.rows);
}

function renderTable(headId, bodyId, columns, rows) {
  const head = document.getElementById(headId);
  const body = document.getElementById(bodyId);
  head.replaceChildren();
  body.replaceChildren();
  const headerRow = document.createElement("tr");
  columns.forEach((column) => {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = column;
    headerRow.appendChild(cell);
  });
  head.appendChild(headerRow);
  rows.forEach((row) => {
    const tableRow = document.createElement("tr");
    row.forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = value === null ? "" : String(value);
      tableRow.appendChild(cell);
    });
    body.appendChild(tableRow);
  });
}

async function loadDuplicatePage(page) {
  if (busy || !datasetId || page < 1 || page > pageCount) return;
  setBusy(true, "Loading duplicate records…");
  try {
    const response = await fetch(`/duplicates/records/${encodeURIComponent(datasetId)}?page=${page}`);
    renderDuplicatePage(await responseJson(response));
    setBusy(false, "Dataset analyzed.");
  } catch (error) {
    setBusy(false);
    showError(error.message || "Could not load duplicate records.");
  }
}

document.getElementById("duplicate-previous").addEventListener("click", () => loadDuplicatePage(currentPage - 1));
document.getElementById("duplicate-next").addEventListener("click", () => loadDuplicatePage(currentPage + 1));

removeButton.addEventListener("click", async () => {
  if (!datasetId || busy) return;
  showError("");
  setBusy(true, "Removing repeated rows…");
  try {
    const response = await fetch("/duplicates/remove", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: datasetId }),
    });
    const payload = await responseJson(response);
    renderStats(payload.stats, "clean-");
    renderTable("cleaned-preview-head", "cleaned-preview-body", payload.columns, payload.preview);
    document.getElementById("deduplicated-success").textContent =
      `${formatCount(payload.rows_removed)} duplicate row(s) removed. The first occurrence of each row was retained.`;
    cleanedSection.hidden = false;
    cleanedExists = true;
    setBusy(false, "Duplicate removal complete.");
  } catch (error) {
    setBusy(false);
    showError(error.message || "Could not remove duplicate rows.");
  }
});

document.getElementById("download-cleaned").addEventListener("click", () => {
  if (!datasetId) return;
  window.location.href = `/duplicates/download/${encodeURIComponent(datasetId)}`;
});
