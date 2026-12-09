const analyzerForm = document.getElementById("analyzer-form");
const analyzerFile = document.getElementById("analyzer-file");
const analyzeButton = document.getElementById("analyze-dataset");
const analysisResults = document.getElementById("analysis-results");
const analyzerStatus = document.getElementById("analyzer-status");
const analyzerError = document.getElementById("analyzer-error");
let analysisData = null;
let datasetId = null;
let busy = false;
let duplicatePage = 1;
let duplicatePageCount = 1;

analyzerFile.addEventListener("change", () => {
  const file = analyzerFile.files[0];
  document.getElementById("analyzer-filename").textContent = file
    ? `${file.name} · ${(file.size / (1024 * 1024)).toFixed(2)} MB`
    : "CSV, XLS, or XLSX · up to 25 MB";
  analyzeButton.disabled = !file || busy;
  analyzerError.hidden = true;
});

function setBusy(value, message = "") {
  busy = value;
  analyzerFile.disabled = value;
  analyzeButton.disabled = value || !analyzerFile.files[0];
  analyzerStatus.textContent = message;
}

function showError(message) {
  analyzerError.textContent = message;
  analyzerError.hidden = !message;
}

async function responseJson(response) {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "The request could not be completed.");
  return payload;
}

async function deleteDataset(id) {
  if (!id) return;
  try {
    await fetch(`/analyzer/dataset/${encodeURIComponent(id)}`, { method: "DELETE" });
  } catch (error) {
    // The server expires inactive private workspaces.
  }
}

analyzerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const file = analyzerFile.files[0];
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
  analysisResults.hidden = true;
  setBusy(true, "Uploading and analyzing the dataset…");
  const formData = new FormData();
  formData.append("dataset_file", file);
  try {
    const response = await fetch("/analyzer/analyze", { method: "POST", body: formData });
    const payload = await responseJson(response);
    const previousId = datasetId;
    datasetId = payload.dataset_id;
    analysisData = payload.analysis;
    renderAnalysis(payload);
    await deleteDataset(previousId);
    setBusy(false, "Dataset analysis complete.");
  } catch (error) {
    setBusy(false);
    showError(error.message || "Could not analyze this dataset.");
  }
});

function count(value) {
  return Number(value || 0).toLocaleString();
}

function textCell(value) {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.map(String).join(", ") || "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function appendTableRows(bodyId, rows, emptyMessage, columns = 2) {
  const body = document.getElementById(bodyId);
  body.replaceChildren();
  if (!rows.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = columns;
    cell.textContent = emptyMessage;
    row.appendChild(cell);
    body.appendChild(row);
    return;
  }
  rows.forEach((values) => {
    const row = document.createElement("tr");
    values.forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = textCell(value);
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function renderAnalysis(payload) {
  const data = payload.analysis;
  analysisResults.hidden = false;
  document.getElementById("analyzer-source").textContent = `${payload.filename} · ${data.overview.total_rows.toLocaleString()} rows · analysis only; original data unchanged`;
  renderOverview(data.overview);
  renderColumns(data.columns);
  renderStatisticsOptions(data.columns);
  renderMissing(data);
  renderDuplicates(data);
  renderTaskAndSuggestions(data);
  renderCharts(data);
  renderQuality(data.quality_summary);
  renderColumnStatistics();
}

function renderOverview(overview) {
  const values = {
    "overview-rows": count(overview.total_rows),
    "overview-columns": count(overview.total_columns),
    "overview-file-size": overview.file_size,
    "overview-numerical": count(overview.numerical_columns),
    "overview-categorical": count(overview.categorical_columns),
    "overview-missing": count(overview.total_missing),
    "overview-completeness": `${overview.completeness_percent}%`,
  };
  Object.entries(values).forEach(([id, value]) => { document.getElementById(id).textContent = value; });
}

function renderColumns(columns) {
  appendTableRows("column-info-body", columns.map((column) => [
    column.name,
    `${column.kind[0].toUpperCase()}${column.kind.slice(1)} · ${column.dtype}`,
    count(column.non_null),
    count(column.missing),
    `${column.missing_percent}%`,
    count(column.unique),
    column.sample_values,
  ]), "No columns found.", 7);
}

function renderStatisticsOptions(columns) {
  const select = document.getElementById("statistics-column");
  select.replaceChildren();
  columns.forEach((column) => {
    const option = document.createElement("option");
    option.value = String(column.index);
    option.textContent = `${column.name} · ${column.kind}`;
    select.appendChild(option);
  });
  select.disabled = columns.length === 0;
}

function renderColumnStatistics() {
  if (!analysisData) return;
  const column = analysisData.columns[Number(document.getElementById("statistics-column").value)];
  if (!column) {
    appendTableRows("statistics-body", [], "No statistics are available.");
    return;
  }
  const stats = column.statistics || {};
  const rows = Object.entries(stats).map(([key, value]) => {
    const label = key === "category_distribution" ? "Category Distribution" : key.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
    if (key === "category_distribution") {
      return [label, value.map((item) => `${item.value}: ${count(item.count)}`).join(" · ") || "No categories"];
    }
    return [label, Array.isArray(value) ? value : textCell(value)];
  });
  appendTableRows("statistics-body", rows, "No statistics are available.");
}

document.getElementById("statistics-column").addEventListener("change", renderColumnStatistics);

function renderMissing(data) {
  const total = data.overview.total_missing;
  document.getElementById("missing-summary").textContent = total
    ? `${count(total)} missing or whitespace-only cells across ${count(data.overview.columns_with_missing)} column(s). No values were filled or removed.`
    : "No missing or whitespace-only cells were detected.";
  appendTableRows("missing-info-body", data.missing_columns.map((column) => [column.name, count(column.missing), `${column.missing_percent}%`]), "No columns contain missing values.", 3);
  const image = document.getElementById("missing-chart");
  const message = document.getElementById("missing-chart-message");
  if (data.visuals.missing) {
    image.src = `data:image/png;base64,${data.visuals.missing}`;
    image.hidden = false;
    message.hidden = true;
  } else {
    image.hidden = true;
    message.textContent = "No missing values are available to chart.";
    message.hidden = false;
  }
}

function renderDuplicates(data) {
  const stats = data.overview;
  document.getElementById("duplicate-total-rows").textContent = count(stats.total_rows);
  document.getElementById("duplicate-unique-rows").textContent = count(stats.unique_rows);
  document.getElementById("duplicate-removable-rows").textContent = count(stats.removable_duplicates);
  document.getElementById("duplicate-percentage").textContent = `${stats.duplicate_percent}%`;
  const table = data.duplicate_records;
  const empty = table.total_records === 0;
  document.getElementById("analyzer-no-duplicates").hidden = !empty;
  document.getElementById("analyzer-duplicate-table-wrap").hidden = empty;
  document.getElementById("analyzer-duplicate-pagination").hidden = empty || table.page_count < 2;
  document.getElementById("analyzer-duplicate-page").textContent = `Page ${table.page} of ${table.page_count}`;
  duplicatePage = table.page;
  duplicatePageCount = table.page_count;
  if (!empty) renderGrid("analyzer-duplicate-head", "analyzer-duplicate-body", table.columns, table.rows);
  updateDuplicatePagination();
}

function renderGrid(headId, bodyId, columns, rows) {
  const head = document.getElementById(headId);
  const body = document.getElementById(bodyId);
  head.replaceChildren();
  body.replaceChildren();
  const heading = document.createElement("tr");
  columns.forEach((name) => {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = name;
    heading.appendChild(cell);
  });
  head.appendChild(heading);
  rows.forEach((values) => {
    const row = document.createElement("tr");
    values.forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = value === null ? "" : String(value);
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function updateDuplicatePagination() {
  document.getElementById("analyzer-duplicate-previous").disabled = busy || duplicatePage <= 1;
  document.getElementById("analyzer-duplicate-next").disabled = busy || duplicatePage >= duplicatePageCount;
}

async function loadDuplicatePage(page) {
  if (!datasetId || busy || page < 1 || page > duplicatePageCount) return;
  setBusy(true, "Loading duplicate records…");
  updateDuplicatePagination();
  try {
    const response = await fetch(`/duplicates/records/${encodeURIComponent(datasetId)}?page=${page}`);
    const table = await responseJson(response);
    duplicatePage = table.page;
    duplicatePageCount = table.page_count;
    renderGrid("analyzer-duplicate-head", "analyzer-duplicate-body", table.columns, table.rows);
    document.getElementById("analyzer-duplicate-page").textContent = `Page ${table.page} of ${table.page_count}`;
    setBusy(false, "Dataset analysis complete.");
  } catch (error) {
    setBusy(false);
    showError(error.message || "Could not load duplicate records.");
  }
  updateDuplicatePagination();
}

document.getElementById("analyzer-duplicate-previous").addEventListener("click", () => loadDuplicatePage(duplicatePage - 1));
document.getElementById("analyzer-duplicate-next").addEventListener("click", () => loadDuplicatePage(duplicatePage + 1));

function renderTaskAndSuggestions(data) {
  const task = data.task;
  const taskLabel = task.task_type[0].toUpperCase() + task.task_type.slice(1);
  document.getElementById("suggested-task").textContent = taskLabel;
  document.getElementById("task-reason").textContent = task.reason;
  const alternatives = task.alternatives || [];
  document.getElementById("task-alternatives").textContent = alternatives.length
    ? `Alternative possibilities: ${alternatives.map((item) => `${item.task_type} using “${item.target_name}”`).join("; ")}. Review the data before choosing.`
    : "No other strong target candidates were identified.";
  const taskSelect = document.getElementById("task-select");
  taskSelect.value = task.task_type;

  const targetSelect = document.getElementById("target-select");
  targetSelect.replaceChildren();
  const none = document.createElement("option");
  none.value = "";
  none.textContent = "No target column (clustering)";
  targetSelect.appendChild(none);
  data.columns.forEach((column) => {
    const option = document.createElement("option");
    option.value = String(column.index);
    option.textContent = `${column.name} · ${column.kind}${column.identifier_like ? " · possible identifier" : ""}`;
    targetSelect.appendChild(option);
  });
  targetSelect.value = task.target_index === null ? "" : String(task.target_index);

  const featureSelect = document.getElementById("feature-select");
  featureSelect.replaceChildren();
  data.feature_suggestions.options.forEach((column) => {
    const option = document.createElement("option");
    option.value = String(column.index);
    option.textContent = `${column.name}${column.identifier_like ? " · possible identifier" : ""}`;
    option.disabled = targetSelect.value === option.value;
    option.selected = data.feature_suggestions.suggested.some((item) => item.index === column.index);
    featureSelect.appendChild(option);
  });
  document.getElementById("feature-guidance").textContent = data.feature_suggestions.message;
  updateTargetControls();
  renderRecommendations();
  renderExample();
}

function updateTargetControls() {
  const clustering = document.getElementById("task-select").value === "clustering";
  const targetSelect = document.getElementById("target-select");
  targetSelect.disabled = clustering;
  if (clustering) targetSelect.value = "";
  const selectedTarget = targetSelect.value;
  Array.from(document.getElementById("feature-select").options).forEach((option) => {
    option.disabled = option.value === selectedTarget;
    if (option.disabled) option.selected = false;
  });
  document.getElementById("target-guidance").textContent = clustering
    ? "Clustering has no predefined target. The output group ID would be generated by a model later; no model is run here."
    : (selectedTarget !== "" && analysisData.columns[Number(selectedTarget)]
      && document.getElementById("task-select").value === "regression"
      && analysisData.columns[Number(selectedTarget)].kind !== "numerical"
      ? "Regression expects a numerical target. The selected column is not numerical; choose another target or task type."
      : "Choose the column a future model should learn to predict. This analyzer does not train a model.");
  renderExample();
}

function renderRecommendations() {
  const task = document.getElementById("task-select").value;
  const list = document.getElementById("model-recommendations");
  list.replaceChildren();
  (analysisData.recommendations_by_task[task] || []).forEach((recommendation) => {
    const item = document.createElement("li");
    const name = document.createElement("strong");
    name.textContent = recommendation.name;
    const purpose = document.createElement("span");
    purpose.textContent = ` — ${recommendation.purpose}`;
    item.append(name, purpose);
    list.appendChild(item);
  });
}

function renderExample() {
  if (!analysisData) return;
  const featureSelect = document.getElementById("feature-select");
  const selectedFeatures = Array.from(featureSelect.selectedOptions).map((option) => Number(option.value));
  const task = document.getElementById("task-select").value;
  const targetValue = task === "clustering" ? "" : document.getElementById("target-select").value;
  const targetIndex = targetValue === "" ? null : Number(targetValue);
  const inputs = document.getElementById("example-inputs");
  inputs.replaceChildren();
  selectedFeatures.filter((index) => index !== targetIndex).forEach((index) => {
    const item = document.createElement("div");
    item.className = "analyzer-example-item";
    const label = document.createElement("strong");
    label.textContent = analysisData.columns[index].name;
    const value = document.createElement("span");
    const recordValue = analysisData.example.record[index];
    value.textContent = recordValue === null || recordValue === undefined ? "Not available in this example row" : String(recordValue);
    item.append(label, value);
    inputs.appendChild(item);
  });
  if (!inputs.children.length) {
    const empty = document.createElement("p");
    empty.className = "columns-note";
    empty.textContent = "Select input features to see an example row.";
    inputs.appendChild(empty);
  }

  const output = document.getElementById("example-output");
  output.replaceChildren();
  const outputLabel = document.createElement("strong");
  const outputValue = document.createElement("span");
  if (task === "clustering") {
    outputLabel.textContent = "Output: Generated cluster/group ID";
    outputValue.textContent = "No cluster is assigned here; this page does not train a model.";
  } else if (targetIndex === null) {
    outputLabel.textContent = "Output: Choose a target column";
    outputValue.textContent = "Select the column a future model should predict to complete this illustration.";
  } else {
    const column = analysisData.columns[targetIndex];
    const actual = analysisData.example.record[targetIndex];
    outputLabel.textContent = `Output: ${column.name}`;
    if (task === "classification") {
      const classes = column.possible_values || [];
      outputValue.textContent = `Observed example value: ${actual ?? "not available in this row"}. Possible observed classes: ${classes.join(", ") || "not available"}.`;
    } else {
      outputValue.textContent = `Numerical output. Observed example value: ${actual ?? "not available in this row"}.`;
    }
  }
  output.append(outputLabel, outputValue);
  document.getElementById("example-note").textContent = analysisData.example.note;
}

document.getElementById("task-select").addEventListener("change", () => {
  if (document.getElementById("task-select").value === "clustering") {
    document.getElementById("target-select").value = "";
  }
  updateTargetControls();
  renderRecommendations();
});
document.getElementById("target-select").addEventListener("change", updateTargetControls);
document.getElementById("feature-select").addEventListener("change", renderExample);

function renderQuality(observations) {
  const list = document.getElementById("quality-observations");
  list.replaceChildren();
  observations.forEach((observation) => {
    const item = document.createElement("li");
    item.textContent = observation;
    list.appendChild(item);
  });
}

function renderCharts(data) {
  const columns = data.columns;
  const selectedImage = document.getElementById("column-chart");
  selectedImage.hidden = true;
  selectedImage.removeAttribute("src");
  document.getElementById("column-chart-message").textContent = "Choose a column and chart type, then select Show Chart.";
  const chartColumn = document.getElementById("chart-column");
  chartColumn.replaceChildren();
  columns.filter((column) => column.non_null > 0 && ["numerical", "categorical", "date", "other"].includes(column.kind)).forEach((column) => {
    const option = document.createElement("option");
    option.value = String(column.index);
    option.textContent = `${column.name} · ${column.kind}`;
    chartColumn.appendChild(option);
  });
  chartColumn.disabled = chartColumn.options.length === 0;
  updateChartTypes();

  const correlation = document.getElementById("correlation-chart");
  if (data.visuals.correlation) {
    correlation.src = `data:image/png;base64,${data.visuals.correlation}`;
    correlation.hidden = false;
    document.getElementById("correlation-chart-message").textContent = "Correlation uses up to the first 10,000 rows and first 20 varying numerical columns.";
  } else {
    correlation.hidden = true;
    document.getElementById("correlation-chart-message").textContent = "A correlation heatmap needs at least two varying numerical columns.";
  }
}

function updateChartTypes() {
  const selected = document.getElementById("chart-column").value;
  const column = selected === "" ? null : analysisData?.columns[Number(selected)];
  const select = document.getElementById("chart-kind");
  select.replaceChildren();
  const kinds = column?.kind === "numerical"
    ? [["histogram", "Histogram"], ["boxplot", "Box plot"], ["distribution", "Distribution"]]
    : [["bar", "Bar chart"], ["distribution", "Category distribution"]];
  kinds.forEach(([value, label]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    select.appendChild(option);
  });
  select.disabled = !column;
  document.getElementById("show-column-chart").disabled = !column;
}

document.getElementById("chart-column").addEventListener("change", updateChartTypes);
document.getElementById("show-column-chart").addEventListener("click", async () => {
  if (!datasetId) return;
  const column = document.getElementById("chart-column").value;
  const kind = document.getElementById("chart-kind").value;
  const image = document.getElementById("column-chart");
  const message = document.getElementById("column-chart-message");
  image.hidden = true;
  message.textContent = "Generating chart…";
  const button = document.getElementById("show-column-chart");
  button.disabled = true;
  try {
    const response = await fetch(`/analyzer/chart/${encodeURIComponent(datasetId)}?column=${encodeURIComponent(column)}&kind=${encodeURIComponent(kind)}`);
    const payload = await responseJson(response);
    image.src = `data:image/png;base64,${payload.chart}`;
    image.hidden = false;
    message.textContent = "";
  } catch (error) {
    message.textContent = error.message || "Could not create a chart for this column.";
  } finally {
    button.disabled = !document.getElementById("chart-column").options.length;
  }
});
