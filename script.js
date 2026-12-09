console.log("JS Loaded");

const form = document.getElementById("dataset-form");
const fileInput = document.getElementById("datasetFile") || document.getElementById("dataset-file");
const fileTrigger = document.getElementById("file-trigger");
const fileNameLabel = document.getElementById("selected-file-name");
const inputCountField = document.getElementById("input-count");
const dynamicInputsContainer = document.getElementById("dynamic-inputs");
const targetColumnField = document.getElementById("target-column");
const columnsSection = document.getElementById("available-columns-section");
const columnsList = document.getElementById("available-columns");
const copyColumnsButton = document.getElementById("copy-columns-btn");
const columnCopyStatus = document.getElementById("column-copy-status");
let latestColumns = [];
let copyStatusTimeout;
const problemTypeFields = document.querySelectorAll('input[name="problemType"]');

fileTrigger.addEventListener("click", () => {
  fileInput.click();
});

fileInput.addEventListener("change", () => {
  const selectedFile = fileInput.files[0];
  fileNameLabel.textContent = selectedFile ? selectedFile.name : "No file selected";

  if (!selectedFile) {
    clearColumns();
    return;
  }

  uploadAndReadColumns(selectedFile);
});

inputCountField.addEventListener("input", () => {
  generateDynamicInputs();
});

function generateDynamicInputs() {
  const count = Number.parseInt(inputCountField.value, 10);
  dynamicInputsContainer.innerHTML = "";

  if (!Number.isInteger(count) || count <= 0) {
    return;
  }

  for (let index = 0; index < count; index += 1) {
    const input = document.createElement("input");
    input.type = "text";
    input.className = "text-input dynamic-input";
    input.placeholder = "Enter column name";
    input.dataset.inputColumn = "true";
    dynamicInputsContainer.appendChild(input);
  }
}

function getProblemType() {
  return document.querySelector('input[name="problemType"]:checked');
}

function updateTargetColumnState() {
  const selectedProblemType = getProblemType();
  const problemTypeValue = selectedProblemType ? selectedProblemType.value.toLowerCase() : "";

  if (problemTypeValue === "clustering") {
    targetColumnField.value = "N/A";
    targetColumnField.disabled = true;
    return;
  }

  if (targetColumnField.value.trim() === "N/A") {
    targetColumnField.value = "";
  }
  targetColumnField.disabled = false;
}

function validatePositiveInteger() {
  const count = Number.parseInt(inputCountField.value, 10);
  return Number.isInteger(count) && count > 0;
}

function validateDynamicFields() {
  const dynamicFields = dynamicInputsContainer.querySelectorAll('input[data-input-column="true"]');

  if (dynamicFields.length === 0) {
    return false;
  }

  return Array.from(dynamicFields).every((field) => field.value.trim() !== "");
}

function clearColumns() {
  latestColumns = [];
  columnsList.innerHTML = "";
  columnCopyStatus.hidden = true;
  columnsSection.hidden = true;
}

async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (error) {
      // Continue to the fallback for browsers that deny clipboard access.
    }
  }

  const temporaryInput = document.createElement("textarea");
  temporaryInput.value = text;
  temporaryInput.setAttribute("readonly", "");
  temporaryInput.style.position = "fixed";
  temporaryInput.style.opacity = "0";
  document.body.appendChild(temporaryInput);
  temporaryInput.select();
  temporaryInput.setSelectionRange(0, temporaryInput.value.length);

  let copied = false;
  try {
    copied = document.execCommand("copy");
  } finally {
    temporaryInput.remove();
  }
  return copied;
}

function showCopyFeedback(message) {
  columnCopyStatus.textContent = message;
  columnCopyStatus.hidden = false;
  window.clearTimeout(copyStatusTimeout);
  copyStatusTimeout = window.setTimeout(() => {
    columnCopyStatus.hidden = true;
  }, 1600);
}

function renderColumns(columns) {
  columnsList.innerHTML = "";

  if (!Array.isArray(columns) || columns.length === 0) {
    clearColumns();
    return;
  }

  latestColumns = columns.slice();

  columns.forEach((columnName) => {
    const tag = document.createElement("span");
    tag.className = "column-tag";
    tag.textContent = columnName;
    tag.tabIndex = 0;
    tag.setAttribute("role", "button");
    tag.setAttribute("aria-label", `Copy column name ${columnName}`);
    tag.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      const copied = await copyText(String(columnName));
      showCopyFeedback(copied ? `Copied: ${columnName}` : "Could not copy column name.");
    });
    tag.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        event.stopPropagation();
        tag.click();
      }
    });
    columnsList.appendChild(tag);
  });

  columnsSection.hidden = false;
}

async function uploadAndReadColumns(file) {
  const formData = new FormData();
  formData.append("dataset_file", file);

  try {
    const response = await fetch("http://127.0.0.1:5000/upload-columns", {
      method: "POST",
      body: formData
    });

    const payload = await response.json().catch(() => ({}));
    console.log("Upload response:", payload);

    if (!response.ok) {
      clearColumns();
      alert(payload.error || "Unable to read columns from the uploaded file.");
      return;
    }

    if (!Array.isArray(payload.columns)) {
      clearColumns();
      alert("Invalid server response. Column list was not returned.");
      return;
    }

    renderColumns(payload.columns);
  } catch (error) {
    console.error("Upload failed:", error);
    clearColumns();
    alert("Could not connect to backend. Start Flask server and try again.");
  }
}

async function trainModel() {
  const selectedFile = fileInput.files[0];
  const selectedProblemType = getProblemType();
  const problemTypeValue = selectedProblemType.value.toLowerCase();
  const inputFields = dynamicInputsContainer.querySelectorAll('input[data-input-column="true"]');
  const inputColumns = Array.from(inputFields).map((field) => field.value.trim()).filter(Boolean);

  const formData = new FormData();
  formData.append("dataset_file", selectedFile);
  formData.append("problem_type", problemTypeValue);
  const selectedExplanationMode = document.querySelector('input[name="explanation_mode"]:checked');
  formData.append("explanation_mode", selectedExplanationMode ? selectedExplanationMode.value : "");
  formData.append("target_col", problemTypeValue === "clustering" ? "" : targetColumnField.value.trim());
  formData.append("input_cols", inputColumns.join(","));

  const response = await fetch("http://127.0.0.1:5000/train", {
    method: "POST",
    body: formData
  });

  const payload = await response.json().catch(() => ({}));
  console.log("Train response:", payload);

  if (!response.ok) {
    throw new Error(payload.error || "Training failed.");
  }

  return payload;
}

copyColumnsButton.addEventListener("click", async () => {
  if (latestColumns.length === 0) {
    alert("No columns available to copy.");
    return;
  }

  const allColumnsText = latestColumns.map(String).join("\n");
  const copied = await copyText(allColumnsText);
  showCopyFeedback(copied ? "Copied all column names." : "Could not copy column names.");
});

problemTypeFields.forEach((field) => {
  field.addEventListener("change", updateTargetColumnState);
});

updateTargetColumnState();

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (!fileInput.files[0]) {
    alert("Please upload a CSV or Excel file.");
    return;
  }

  if (!getProblemType()) {
    alert("Please select a problem type.");
    return;
  }

  if (!document.querySelector('input[name="explanation_mode"]:checked')) {
    alert("Please select a result explanation mode.");
    return;
  }

  const selectedProblemType = getProblemType();
  const problemTypeValue = selectedProblemType.value.toLowerCase();
  const targetColumn = targetColumnField.value.trim();

  if (problemTypeValue !== "clustering" && !targetColumn) {
    alert("Please enter the target column.");
    return;
  }

  if (!validatePositiveInteger()) {
    alert("Number of Inputs must be a positive integer.");
    return;
  }

  if (!validateDynamicFields()) {
    alert("Please fill in all dynamic input field names.");
    return;
  }

  const shouldSubmit = confirm("Make sure input names match dataset columns exactly.");
  if (!shouldSubmit) {
    return;
  }

  try {
    const trainResult = await trainModel();
    sessionStorage.setItem("resultData", JSON.stringify(trainResult));
    window.location.href = "result.html";
  } catch (error) {
    console.error("Train error:", error);
    alert(error.message || "Training request failed.");
  }
});
