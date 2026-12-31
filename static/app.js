const SPEC_LABELS = {
  col1: "Drive System",
  col3: "Ride Control",
  col4: "Stick Type",
  col5: "Turbocharged Engine",
  col6: "Blade Extension",
  col7: "Blade Width",
  col8: "Cab Profile",
  col9: "Variable Horsepower",
  col10: "Hydraulics",
  col11: "Pushblock",
  col12: "Ripper",
  col13: "Scarifier",
  col14: "Blade Tip Control",
  col15: "Tire Size",
  col16: "Attachment Coupler",
  col18: "Quick-Coupler System",
  col19: "Hydraulic Flow",
  col20: "Track Type",
  col21: "Track Pad Width",
  col22: "Stick Length",
  col23: "Excavator Thumb",
  col24: "Control Pattern Changer",
  col25: "Grouser Type",
  col27: "Blade Type",
  col28: "Travel Controls",
  col29: "Differential Type",
  col30: "Steering Controls",
  CabinType: "Cab / Enclosure Type",
  Forks: "Forks Attachment",
  DrivetrainType: "Transmission / Drivetrain",
};

const FAMILY_SPEC_OVERRIDES = {
  Motorgrader: {
    col1: "All-Wheel Drive",
    col10: "Hydraulic Functions",
  },
  "Hydraulic Excavator, Track": {
    col10: "Auxiliary Hydraulics",
  },
  "Skid Steer Loader": {
    col10: "Auxiliary Hydraulics",
  },
  "Track Type Tractor, Dozer": {
    col10: "Hydraulic Valves",
    col12: "Ripper Shank",
  },
  "Wheel Loader": {
    col10: "Hydraulic Valves",
  },
};

const numberFmt = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const els = {
  form: document.getElementById("predict-form"),
  variant: document.getElementById("variant"),
  formDetails: document.getElementById("form-details"),
  manufactureYear: document.getElementById("manufacture-year"),
  hoursMeter: document.getElementById("hours-meter"),
  utilizationTier: document.getElementById("utilization-tier"),
  regionCode: document.getElementById("region-code"),
  transactionDate: document.getElementById("transaction-date"),
  specsStatus: document.getElementById("specs-status"),
  specsGrid: document.getElementById("specs-grid"),
  submitBtn: document.getElementById("submit-btn"),
  errorBanner: document.getElementById("error-banner"),
  resultEmpty: document.getElementById("result-empty"),
  resultContent: document.getElementById("result-content"),
  resultVariant: document.getElementById("result-variant"),
  resultPrice: document.getElementById("result-price"),
  xgbWeight: document.getElementById("xgb-weight"),
  xgbPrice: document.getElementById("xgb-price"),
  xgbBar: document.getElementById("xgb-bar"),
  lgbWeight: document.getElementById("lgb-weight"),
  lgbPrice: document.getElementById("lgb-price"),
  lgbBar: document.getElementById("lgb-bar"),
  hgbWeight: document.getElementById("hgb-weight"),
  hgbPrice: document.getElementById("hgb-price"),
  hgbBar: document.getElementById("hgb-bar"),
};

// Prevents stale /options responses from overwriting newer selections
let optionsRequestId = 0;

function getSpecLabel(col, variant) {
  const family = variant.split(" - ")[0];
  return FAMILY_SPEC_OVERRIDES[family]?.[col] ?? SPEC_LABELS[col] ?? col;
}

function showError(message) {
  els.errorBanner.textContent = message;
  els.errorBanner.hidden = false;
}

function hideError() {
  els.errorBanner.textContent = "";
  els.errorBanner.hidden = true;
}

function clearResult() {
  els.resultContent.hidden = true;
  els.resultEmpty.hidden = false;
}

function formatWeight(weight) {
  if (typeof weight !== "number") return "";
  return `${Number((weight * 100).toFixed(1))}%`;
}

function formatApiError(data, status) {
  if (!data || !("detail" in data)) {
    return `Request failed (HTTP ${status}).`;
  }
  if (Array.isArray(data.detail)) {
    return data.detail
      .map((item) => String(item.msg || item).replace(/^Value error,\s*/i, ""))
      .join(" | ");
  }
  return String(data.detail);
}

function populateSelect(selectEl, items, placeholderText) {
  selectEl.replaceChildren();

  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = placeholderText;
  selectEl.appendChild(placeholder);

  for (const item of items) {
    const opt = document.createElement("option");
    opt.value = String(item);
    opt.textContent = String(item);
    selectEl.appendChild(opt);
  }
}

function renderSpecFields(variant, options, defaults) {
  els.specsGrid.replaceChildren();

  const cols = Object.keys(options);
  if (cols.length === 0) {
    els.specsStatus.textContent =
      "No configurable specs for this variant — default values are applied automatically.";
    return;
  }

  els.specsStatus.textContent =
    "Pre-filled with this variant's most common specs. Adjust any you know.";

  for (const col of cols) {
    const wrapper = document.createElement("div");
    wrapper.className = "col-12 col-md-6";

    const label = document.createElement("label");
    label.className = "form-label fw-medium";
    label.htmlFor = `spec-${col}`;
    label.textContent = getSpecLabel(col, variant);

    const select = document.createElement("select");
    select.className = "form-select";
    select.id = `spec-${col}`;
    select.dataset.specCol = col;

    for (const val of options[col]) {
      const opt = document.createElement("option");
      opt.value = String(val);
      opt.textContent = String(val);
      select.appendChild(opt);
    }

    if (defaults && defaults[col] !== undefined && defaults[col] !== null) {
      select.value = String(defaults[col]);
    }

    wrapper.append(label, select);
    els.specsGrid.appendChild(wrapper);
  }
}

async function handleVariantChange() {
  const variant = els.variant.value;
  optionsRequestId += 1;
  const reqId = optionsRequestId;

  hideError();
  clearResult();

  if (!variant) {
    els.formDetails.hidden = true;
    els.formDetails.disabled = true;
    els.specsGrid.replaceChildren();
    els.specsStatus.textContent = "Loading specs for this machine...";
    return;
  }

  // Reveal Step 2 & 3 immediately once a variant is selected
  els.formDetails.hidden = false;
  els.formDetails.disabled = false;
  els.specsGrid.replaceChildren();
  els.specsStatus.textContent = "Loading specs for this machine...";

  try {
    const res = await fetch(`/options?variant=${encodeURIComponent(variant)}`);
    const data = await res.json().catch(() => null);

    // Ignore response if the user already picked another variant or clicked Reset
    if (reqId !== optionsRequestId) return;

    if (!res.ok) {
      throw new Error(formatApiError(data, res.status));
    }

    renderSpecFields(variant, data.options || {}, data.defaults || {});
  } catch (err) {
    if (reqId !== optionsRequestId) return;
    els.specsStatus.textContent = "Could not load configurable specs.";
    showError(err.message || "Failed to load options for this variant.");
  }
}

function buildPayload() {
  const payload = {
    FunctionalClassification: els.variant.value,
    ManufactureYear: Number.parseInt(els.manufactureYear.value, 10),
    specs: {},
  };

  const hoursRaw = els.hoursMeter.value.trim();
  if (hoursRaw !== "") {
    payload.OperationalHoursMeter = Number(hoursRaw);
  }

  if (els.utilizationTier.value !== "") {
    payload.UtilizationTier = els.utilizationTier.value;
  }

  if (els.regionCode.value !== "") {
    payload.RegionCode = els.regionCode.value;
  }

  if (els.transactionDate.value !== "") {
    payload.TransactionDate = els.transactionDate.value;
  }

  const specSelects = els.specsGrid.querySelectorAll("select[data-spec-col]");
  for (const select of specSelects) {
    payload.specs[select.dataset.specCol] = select.value;
  }

  return payload;
}

function updateBar(barEl, priceEl, weightEl, value, maxVal, weight) {
  const pct = Math.max(0, Math.min(100, (value / maxVal) * 100));
  barEl.style.width = `${pct.toFixed(1)}%`;
  barEl.parentElement?.setAttribute("aria-valuenow", pct.toFixed(1));
  priceEl.textContent = numberFmt.format(value);
  weightEl.textContent = formatWeight(weight);
}

function renderResult(data) {
  const { xgboost, lightgbm, hist_gradient_boost } = data.breakdown;
  const maxVal = Math.max(xgboost, lightgbm, hist_gradient_boost, 1);

  els.resultVariant.textContent = data.variant;
  els.resultPrice.textContent = numberFmt.format(data.predicted_price);

  updateBar(els.xgbBar, els.xgbPrice, els.xgbWeight, xgboost, maxVal, data.weights.XGBoost);
  updateBar(els.lgbBar, els.lgbPrice, els.lgbWeight, lightgbm, maxVal, data.weights.LightGBM);
  updateBar(
    els.hgbBar,
    els.hgbPrice,
    els.hgbWeight,
    hist_gradient_boost,
    maxVal,
    data.weights.HistGradientBoosting
  );

  els.resultEmpty.hidden = true;
  els.resultContent.hidden = false;
}

async function handleSubmit(event) {
  event.preventDefault();
  hideError();

  els.submitBtn.disabled = true;
  els.submitBtn.textContent = "Predicting...";

  try {
    const res = await fetch("/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildPayload()),
    });
    const data = await res.json().catch(() => null);

    if (!res.ok) {
      throw new Error(formatApiError(data, res.status));
    }

    renderResult(data);
  } catch (err) {
    clearResult();
    showError(err.message || "Prediction request failed.");
  } finally {
    els.submitBtn.disabled = false;
    els.submitBtn.textContent = "Predict Price";
  }
}

function handleReset() {
  optionsRequestId += 1;
  els.formDetails.hidden = true;
  els.formDetails.disabled = true;
  els.specsGrid.replaceChildren();
  els.specsStatus.textContent = "Loading specs for this machine...";
  hideError();
  clearResult();
}

async function init() {
  // Set current year cap dynamically to match schemas.py
  els.manufactureYear.max = String(new Date().getFullYear());

  els.variant.addEventListener("change", handleVariantChange);
  els.form.addEventListener("submit", handleSubmit);
  els.form.addEventListener("reset", handleReset);

  try {
    const [variantsRes, regionsRes] = await Promise.all([
      fetch("/variants"),
      fetch("/regions"),
    ]);

    if (!variantsRes.ok || !regionsRes.ok) {
      throw new Error("Failed to load machine variants or regions from the API.");
    }

    const [variants, regions] = await Promise.all([
      variantsRes.json(),
      regionsRes.json(),
    ]);

    populateSelect(els.variant, variants, "Select a machine variant...");
    populateSelect(els.regionCode, regions, "Unspecified (default)");
  } catch (err) {
    populateSelect(els.variant, [], "Failed to load variants");
    showError(err.message || "Could not initialize form data.");
  }
}

init();