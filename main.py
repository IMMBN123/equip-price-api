import json
import numpy as np
import pandas as pd
from schemas import (
    ALL_SPEC_COLS,
    DEFAULTS_CONFIG,
    VARIANT_CONFIG,
    EquipmentInput,
    ModelBreakdown,
    PredictionResponse,
    VariantOptionsResponse,
)
from pathlib import Path
import joblib
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, HTTPException, Query
import features

NUMERIC_COLS = (
    "AssetID",
    "ProductConfigID",
    "ManufactureYear",
    "OperationalHoursMeter",
)

BASE_DIR = Path(__file__).parent
ARTIFACTS_DIR = BASE_DIR / 'artifacts'
STATIC_DIR = BASE_DIR / 'static'

app = FastAPI(title="Heavy Equipment Price Predictor")

fp = joblib.load(ARTIFACTS_DIR / 'feature_processor.joblib') 
encoder = joblib.load(ARTIFACTS_DIR / 'ordinal_encoder.joblib') 
xgb_model = joblib.load(ARTIFACTS_DIR / 'xgb_model.joblib') 
lgb_model = joblib.load(ARTIFACTS_DIR / 'lgb_model.joblib') 
hgb_model = joblib.load(ARTIFACTS_DIR / 'hgb_model.joblib') 

with open(ARTIFACTS_DIR / "metadata.json", encoding="utf-8") as f:
    META = json.load(f)

@app.get('/health')
def health_check():
    return JSONResponse(status_code=200, content={"status": "ok"})

@app.get('/variants')
def variant_names() -> list[str]:
    return sorted(VARIANT_CONFIG.keys())

@app.get('/options', response_model=VariantOptionsResponse)
def get_variant_options(variant: str = Query()):
    cfg = VARIANT_CONFIG.get(variant)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f'Variant {variant} not found')
    return {
        'variant': variant,
        'options': cfg["options"],
        'defaults': {col: cfg["defaults"][col] for col in cfg["options"]}
    }

def build_raw_df(payload: EquipmentInput):
    variant = payload.FunctionalClassification
    global_defaults = DEFAULTS_CONFIG["global_defaults"]
    variant_defaults = DEFAULTS_CONFIG["variant_defaults"][variant]
    spec_defaults = VARIANT_CONFIG[variant]["defaults"]

    raw = {
        "TransactionID": 0, #dropped in pipeline
        "AssetID": np.nan, #SimpleImputer tofill
        **global_defaults,
        **variant_defaults
        }

    for col in ALL_SPEC_COLS:
        raw[col]=np.nan
    raw.update(**spec_defaults) #override NaNs with inputs

    raw["FunctionalClassification"] = variant
    raw["ManufactureYear"] = payload.ManufactureYear
    raw["OperationalHoursMeter"] = (
        np.nan
        if payload.OperationalHoursMeter is None
        else payload.OperationalHoursMeter
    )
    raw["UtilizationTier"] = payload.UtilizationTier or "Missing"
    raw["RegionCode"] = payload.RegionCode or "Missing"
    raw["TransactionDate"] = payload.TransactionDate.isoformat()
    raw.update(payload.specs)

    if raw["ProductConfigID"] is None:
        raw["ProductConfigID"] = np.nan

    df = pd.DataFrame([raw])

    for col in NUMERIC_COLS:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    for col in META['raw_cat_cols']:
        if col in df.columns:
            df[col] = df[col].astype(object)

    return df

CAT_DTYPES = {
    col: pd.CategoricalDtype(categories=cats)
    for col, cats in META["cat_categories"].items()
}

@app.post('/predict', response_model=PredictionResponse)
def predict_output(payload: EquipmentInput) -> PredictionResponse:
    raw_df = build_raw_df(payload) 
    X_base = fp.transform(raw_df)

    cat_cols = META['cat_cols']

    x_xgb = X_base.copy()
    x_xgb[cat_cols] = encoder.transform(x_xgb[cat_cols])
    x_xgb = x_xgb.drop(columns=META["dup_cols_xgb"])
    x_xgb = x_xgb[META["xgb_features"]]

    x_lgb = X_base.copy()
    for col, dtype in CAT_DTYPES.items():
        x_lgb[col] = x_lgb[col].astype(dtype)
    if META["dup_cols_lgb"]:
        x_lgb = x_lgb.drop(columns=META["dup_cols_lgb"])
    x_lgb = x_lgb[META["lgb_features"]]

    xgb_pred = max(0.0, float(np.expm1(xgb_model.predict(x_xgb))[0]))
    lgb_pred = max(0.0, float(np.expm1(lgb_model.predict(x_lgb))[0]))
    hgb_pred = max(0.0, float(np.expm1(hgb_model.predict(x_xgb))[0]))

    w = META["weights"]
    blended = (
        w["XGBoost"] * xgb_pred
        + w["LightGBM"] * lgb_pred
        + w["HistGradientBoosting"] * hgb_pred
    )
    blended = max(0.0, blended)

    return PredictionResponse(
        variant=payload.FunctionalClassification,
        predicted_price=round(blended, 2),
        breakdown=ModelBreakdown(
            xgboost=round(xgb_pred, 2),
            lightgbm=round(lgb_pred, 2),
            hist_gradient_boost=round(hgb_pred, 2),
        ),
        weights=w
    )

@app.get('/regions')
def list_regions() -> list[str]:
    return sorted(DEFAULTS_CONFIG["ui_choices"]["RegionCode"])

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get('/', include_in_schema=False)
def serve_html() -> FileResponse:
    return FileResponse(STATIC_DIR / 'index.html')