const uploadInput = document.getElementById("clean-file");
const browseButton = document.getElementById("browse-dataset");
const dropZone = document.getElementById("drop-zone");
const statusMessage = document.getElementById("clean-status");
const errorMessage = document.getElementById("clean-error");
const uploadedSummary = document.getElementById("uploaded-summary");
const qualitySection = document.getElementById("quality-section");
const cleanedSection = document.getElementById("cleaned-section");
const applyButton = document.getElementById("apply-cleaning");
const MAX_FILE_SIZE = 25 * 1024 * 1024;
let datasetId = null;
let originalStats = null;
let currentFilename = "";
let busy = false;

browseButton.addEventListener("click", (event) => {
  event.stopPropagation();
  uploadInput.click();
});

dropZone.addEventListener("click", (event) => {
  uploadInput.click();
});
dropZone.addEventListener("keydown", (event) => {
  if (event.target === dropZone && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    uploadInput.click();
  }
});

["dragenter", "dragover"].forEach((eventName) => dropZone.addEventListener(eventName, (event) => {
  event.preventDefault();
  dropZone.classList.add("is-dragging");
}));
["dragleave", "drop"].forEach((eventName) => dropZone.addEventListener(eventName, (event) => {
  event.preventDefault();
  dropZone.classList.remove("is-dragging");
}));
dropZone.addEventListener("drop", (event) => {
  const file = event.dataTransfer?.files?.[0];
  if (file) uploadDataset(file);
});
uploadInput.addEventListener("change", () => {
  if (uploadInput.files[0]) uploadDataset(uploadInput.files[0]);
});

function setError(message) {
  errorMessage.textContent = message;
  errorMessage.hidden = !message;
}

function setBusy(isBusy, message = "") {
  busy = isBusy;
  statusMessage.textContent = message;
  browseButton.disabled = isBusy;
  applyButton.disabled = isBusy || !datasetId;
  dropZone.setAttribute("aria-busy", String(isBusy));
}

async function removePreviousDataset(previousId) {
  if (!previousId) return;
  try {
    await fetch(`/clean/dataset/${encodeURIComponent(previousId)}`, { method: "DELETE" });
  } catch (error) {
    // The server removes inactive workspaces after the retention period.
  }
}

async function uploadDataset(file) {
  if (busy) return;
  setError("");
  const extension = file.name.split(".").pop().toLowerCase();
  if (!["csv", "xls", "xlsx"].includes(extension)) {
    setError("Choose a CSV, XLS, or XLSX file.");
    return;
  }
  if (file.size > MAX_FILE_SIZE) {
    setError("This file exceeds the 25 MB upload limit.");
    return;
  }

  setBusy(true, "Uploading and analyzing dataset…");
  const formData = new FormData();
  formData.append("dataset_file", file);
  try {
    const response = await fetch("/clean/upload", { method: "POST", body: formData });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "Could not read this dataset.");

    const oldId = datasetId;
    datasetId = payload.dataset_id;
    originalStats = payload.stats;
    currentFilename = payload.filename;
    renderUpload(payload);
    await removePreviousDataset(oldId);
    setBusy(false, "Dataset analyzed. Choose cleaning actions below.");
  } catch (error) {
    setBusy(false);
    setError(error.message || "Upload failed. Please try another file.");
  } finally {
    uploadInput.value = "";
  }
}

function renderUpload(data) {
  uploadedSummary.hidden = false;
  document.getElementById("uploaded-name").textContent = data.filename;
  document.getElementById("uploaded-dimensions").textContent = `${data.stats.rows.toLocaleString()} rows · ${data.stats.columns.toLocaleString()} columns`;
  qualitySection.hidden = false;
  cleanedSection.hidden = true;
  applyButton.disabled = false;
  renderQualitySummary(data.stats);
  renderColumnAnalysis(data.stats.column_analysis);
  document.getElementById("infinity-note").textContent = data.stats.infinite_values
    ? `${data.stats.infinite_values} infinite value(s) detected. They remain unchanged unless you select the replacement option.`
    : "No positive or negative infinite values were detected.";
  document.getElementById("replace-infinity").checked = false;
  document.getElementById("trim-whitespace").checked = false;
  document.getElementById("treat-blanks").checked = true;
  updateRowRemovalEstimate();
}

function renderQualitySummary(stats) {
  const container = document.getElementById("quality-summary");
  container.replaceChildren();
  const items = [
    ["Rows", stats.rows],
    ["Columns", stats.columns],
    ["Missing / blank cells", stats.total_missing_cells],
    ["Columns with missing values", stats.columns_with_missing],
    ["Infinite values", stats.infinite_values],
  ];
  items.forEach(([label, value]) => {
    const card = document.createElement("div");
    card.className = "quality-stat";
    const title = document.createElement("span");
    title.textContent = label;
    const number = document.createElement("strong");
    number.textContent = Number(value).toLocaleString();
    card.append(title, number);
    container.appendChild(card);
  });
}

function addTextCell(row, value, tag = "td") {
  const cell = document.createElement(tag);
  cell.textContent = value == null ? "—" : String(value);
  row.appendChild(cell);
  return cell;
}

function createSelect(options, className) {
  const select = document.createElement("select");
  select.className = className;
  select.classList.add("clean-select");
  options.forEach(([value, label]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    select.appendChild(option);
  });
  return select;
}

function renderColumnAnalysis(columns) {
  const body = document.getElementById("column-analysis-body");
  body.replaceChildren();
  columns.forEach((column) => {
    const row = body.insertRow();
    row.dataset.column = column.name;
    addTextCell(row, column.name, "th").scope = "row";
    const typeLabel = column.inconsistent
      ? `${column.kind}; inconsistent values (${column.observed_types.join(", ") || "mixed"})`
      : column.kind;
    addTextCell(row, `${column.dtype} · ${typeLabel}`);
    addTextCell(row, column.missing_count);
    addTextCell(row, `${column.missing_percent}%`);
    addTextCell(row, column.blank_count);
    addTextCell(row, column.trim_candidate_count);
    addTextCell(row, column.infinite_count);
    addTextCell(row, column.suggestion);

    const actions = [["leave", "Leave unchanged"]];
    const canHaveMissing = column.missing_count > 0 || column.infinite_count > 0;
    if (column.kind === "Numerical" && canHaveMissing && column.finite_count > 0) {
      actions.push(["mean", "Fill with mean"], ["median", "Fill with median"]);
    }
    if (column.kind !== "Numerical" && column.missing_count > 0) {
      actions.push(["mode", "Fill with mode"]);
    }
    if (canHaveMissing) {
      actions.push(["custom", "Fill with custom value"], ["drop", "Remove rows with missing values"]);
    }
    const actionCell = row.insertCell();
    const actionSelect = createSelect(actions, "missing-action");
    actionSelect.setAttribute("aria-label", `Missing-value action for ${column.name}`);
    actionCell.appendChild(actionSelect);
    const customInput = document.createElement("input");
    customInput.type = "text";
    customInput.className = "text-input custom-fill-value";
    customInput.placeholder = column.kind === "Numerical" ? "Numeric value" : "Custom value";
    customInput.setAttribute("aria-label", `Custom missing-value replacement for ${column.name}`);
    customInput.hidden = true;
    actionCell.appendChild(customInput);
    const impact = document.createElement("small");
    impact.className = "column-impact";
    actionCell.appendChild(impact);
    actionSelect.addEventListener("change", () => {
      customInput.hidden = actionSelect.value !== "custom";
      updateRowRemovalEstimate();
    });
    customInput.addEventListener("input", updateRowRemovalEstimate);

    const conversionCell = row.insertCell();
    if (column.suggested_conversion === "numeric") {
      const convertSelect = createSelect([["", "Keep current type"], ["numeric", "Convert to numeric"]], "type-conversion");
      convertSelect.setAttribute("aria-label", `Type conversion for ${column.name}`);
      conversionCell.appendChild(convertSelect);
    } else {
      conversionCell.textContent = "No safe conversion suggested";
    }
  });
  document.querySelectorAll("#column-analysis-body .missing-action").forEach((select) => {
    select.addEventListener("change", updateRowRemovalEstimate);
  });
}

function updateRowRemovalEstimate() {
  const choices = Array.from(document.querySelectorAll("#column-analysis-body tr"));
  choices.forEach((row) => {
    const column = originalStats?.column_analysis.find((item) => item.name === row.dataset.column);
    const action = row.querySelector(".missing-action")?.value;
    const impact = row.querySelector(".column-impact");
    if (!column || !impact) return;
    let affected = document.getElementById("treat-blanks").checked ? column.missing_count : column.null_count;
    if (document.getElementById("replace-infinity").checked) affected += column.infinite_count;
    const notes = [];
    if (["mean", "median", "mode", "custom"].includes(action) && affected)
      notes.push(`${affected.toLocaleString()} cell(s) may be filled`);
    if (action === "drop" && affected)
      notes.push(`up to ${affected.toLocaleString()} row(s) may be removed`);
    if (document.getElementById("trim-whitespace").checked && column.trim_candidate_count)
      notes.push(`${column.trim_candidate_count.toLocaleString()} text cell(s) may be trimmed`);
    impact.textContent = notes.length ? `${notes.join("; ")}.` : "No cells currently estimated to change.";
  });
  const selectedRows = choices.filter((row) => row.querySelector(".missing-action")?.value === "drop");
  const estimate = selectedRows.reduce((sum, row) => {
    const column = originalStats?.column_analysis.find((item) => item.name === row.dataset.column);
    if (!column) return sum;
    let count = column.null_count;
    if (document.getElementById("treat-blanks").checked) count += column.blank_count;
    if (document.getElementById("replace-infinity").checked) count += column.infinite_count;
    return sum + count;
  }, 0);
  const estimateLabel = document.getElementById("row-removal-estimate");
  estimateLabel.textContent = selectedRows.length
    ? `Rows selected for removal: up to ${Math.min(originalStats.rows, estimate).toLocaleString()} (the selected columns may overlap). You will be asked to confirm before applying.`
    : "No rows are currently selected for removal.";
}

["treat-blanks", "replace-infinity", "trim-whitespace"].forEach((id) => {
  document.getElementById(id).addEventListener("change", updateRowRemovalEstimate);
});

function renderPreview(title, columns, rows, id = "cleaned-preview") {
  const container = document.getElementById(id);
  if (!container) return;
  container.replaceChildren();
  const heading = document.getElementById("preview-heading");
  if (heading && id === "cleaned-preview") heading.textContent = title;
  if (!rows?.length || !columns?.length) {
    const message = document.createElement("p");
    message.textContent = "No rows are available in the preview.";
    container.appendChild(message);
    return;
  }
  const table = document.createElement("table");
  table.className = "clean-table preview-table";
  const head = table.createTHead().insertRow();
  columns.forEach((column) => addTextCell(head, column, "th"));
  const body = table.createTBody();
  rows.forEach((values) => {
    const row = body.insertRow();
    values.forEach((value) => addTextCell(row, value));
  });
  container.appendChild(table);
}

applyButton.addEventListener("click", async () => {
  if (!datasetId) return;
  setError("");
  const rows = Array.from(document.querySelectorAll("#column-analysis-body tr"));
  const missingActions = {};
  const conversions = {};
  rows.forEach((row) => {
    const name = row.dataset.column;
    const action = row.querySelector(".missing-action").value;
    const selection = { action };
    if (action === "custom") {
      const input = row.querySelector(".custom-fill-value");
      if (!input.value.trim()) {
        setError(`Enter a custom value for ${name}.`);
        input.focus();
        return;
      }
      selection.value = input.value;
    }
    missingActions[name] = selection;
    const conversion = row.querySelector(".type-conversion")?.value;
    if (conversion) conversions[name] = conversion;
  });
  if (errorMessage.textContent) return;

  const dropping = rows.some((row) => {
    const column = originalStats.column_analysis.find((item) => item.name === row.dataset.column);
    const availableMissing = (column?.null_count || 0)
      + (document.getElementById("treat-blanks").checked ? (column?.blank_count || 0) : 0)
      + (document.getElementById("replace-infinity").checked ? (column?.infinite_count || 0) : 0);
    return row.querySelector(".missing-action").value === "drop" && availableMissing > 0;
  });
  if (dropping && !window.confirm("This will remove rows that have missing values in the selected columns. Continue?")) return;

  setBusy(true, "Applying cleaning options…");
  try {
    const response = await fetch("/clean/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset_id: datasetId,
        options: {
          missing_actions: missingActions,
          conversions,
          trim_whitespace: document.getElementById("trim-whitespace").checked,
          treat_blanks_as_missing: document.getElementById("treat-blanks").checked,
          replace_infinity: document.getElementById("replace-infinity").checked,
        },
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "Cleaning could not be applied.");
    renderCleaned(payload);
    setBusy(false, "Cleaning applied successfully.");
  } catch (error) {
    setBusy(false);
    setError(error.message || "Cleaning failed. Review your selections and try again.");
  }
});

function renderCleaned(data) {
  cleanedSection.hidden = false;
  const before = data.before;
  const after = data.after;
  const rows = [
    ["Rows", before.rows, after.rows],
    ["Columns", before.columns, after.columns],
    ["Missing / blank cells", before.total_missing_cells, after.total_missing_cells],
    ["Columns with missing values", before.columns_with_missing, after.columns_with_missing],
    ["Blank cells", before.blank_cells, after.blank_cells],
    ["Infinite values", before.infinite_values, after.infinite_values],
    ["Cells modified", "—", data.changes.cells_modified],
    ["Rows removed", "—", data.changes.rows_removed],
  ];
  const body = document.getElementById("comparison-body");
  body.replaceChildren();
  rows.forEach(([label, original, cleaned]) => {
    const row = body.insertRow();
    addTextCell(row, label, "th").scope = "row";
    addTextCell(row, Number.isFinite(original) ? Number(original).toLocaleString() : original);
    addTextCell(row, Number.isFinite(cleaned) ? Number(cleaned).toLocaleString() : cleaned);
  });
  const operations = document.getElementById("operations-list");
  operations.replaceChildren();
  data.changes.operations.forEach((operation) => {
    const item = document.createElement("li");
    item.textContent = operation;
    operations.appendChild(item);
  });
  document.getElementById("clean-success").textContent =
    `Cleaned ${currentFilename}: ${data.changes.cells_modified.toLocaleString()} cell(s) modified; ${data.changes.rows_removed.toLocaleString()} row(s) removed.`;
  renderPreview("Cleaned preview (first 50 rows)", data.after.column_analysis.map((item) => item.name), data.preview);
  cleanedSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

document.getElementById("download-csv").addEventListener("click", () => downloadCleaned("csv"));
document.getElementById("download-xlsx").addEventListener("click", () => downloadCleaned("xlsx"));
function downloadCleaned(format) {
  if (!datasetId) return;
  window.location.href = `/clean/download/${encodeURIComponent(datasetId)}/${format}`;
}
