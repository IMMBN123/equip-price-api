# equip-price-api

A FastAPI service and web UI for estimating heavy equipment prices using a blended gradient boosting ensemble. You pick an equipment type, fill in the specs you know (like manufacture year, hours, and region), and get back a blended price estimate alongside the individual predictions from each model.

- **Live App:** [equip-price-moomin.duckdns.org](https://equip-price-moomin.duckdns.org/)
- **Interactive API Docs:** [equip-price-moomin.duckdns.org/docs](https://equip-price-moomin.duckdns.org/docs)
- **Health Check:** [equip-price-moomin.duckdns.org/health](https://equip-price-moomin.duckdns.org/health)
- **Docker Hub:** `immbn123/equip-price-api:latest`
- **Model Weights:** [GitHub Releases (`v1.0.0`)](https://github.com/immbn123/equip-price-api/releases/tag/v1.0.0)

---

## How it works

Under the hood, the API preprocesses user inputs (handling hidden/internal columns silently via `defaults_config.json`) and blends predictions from three trained models:

| Model | Blend Weight | Artifact |
| :--- | :--- | :--- |
| XGBoost | `0.50` | `xgb_model.joblib` |
| LightGBM | `0.45` | `lgb_model.joblib` |
| HistGradientBoosting | `0.05` | `hgb_model.joblib` |

Preprocessing uses `feature_processor.joblib` and `ordinal_encoder.joblib`. The frontend is a lightweight Bootstrap 5 interface served directly from `static/`, and `variant_config.json` drives the dynamic spec fields for each equipment classification.

---

## API endpoints

| Method | Path | What it does |
| :--- | :--- | :--- |
| `GET` | `/` | Serves the Bootstrap 5 web UI |
| `GET` | `/health` | Quick service health check |
| `GET` | `/variants` | Lists supported equipment classifications |
| `GET` | `/options?variant=...` | Returns dynamic spec options for a given variant |
| `GET` | `/regions` | Lists valid region values |
| `POST` | `/predict` | Accepts an `EquipmentInput` payload and returns the blended prediction |

### Sample request

`FunctionalClassification` and `ManufactureYear` are required; `OperationalHoursMeter`, `UtilizationTier`, `RegionCode`, `TransactionDate`, and `specs` are optional.

```bash
curl -X POST "[https://equip-price-moomin.duckdns.org/predict](https://equip-price-moomin.duckdns.org/predict)" \
  -H "Content-Type: application/json" \
  -d '{
    "FunctionalClassification": "Hydraulic Excavator, Track - 11.0 to 12.0 Metric Tons",
    "ManufactureYear": 2009,
    "OperationalHoursMeter": 302.0,
    "UtilizationTier": "Low",
    "RegionCode": "Texas",
    "specs": {
      "col10": "Auxiliary",
      "CabinType": "EROPS w AC"
    }
  }'
```

---

## Project structure

```text
equip-price-api/
├── main.py                # FastAPI app and routes
├── schemas.py             # Pydantic input/output models (EquipmentInput, etc.)
├── features.py            # Feature processing and blended prediction logic
├── variant_config.json    # Dynamic spec options per equipment type
├── defaults_config.json   # Silent backend defaults (e.g., AssetID, DataOriginCode)
├── requirements.txt       # Python dependencies
├── Dockerfile             # python:3.13-slim + libgomp1 image definition
├── .dockerignore          # Keeps venvs, notebooks, raw data, and tests out of the image
├── static/                # Bootstrap 5 web UI
└── artifacts/             # .joblib model files (gitignored; hosted in Releases)
```

Because the trained `.joblib` files are large, they aren't tracked in Git history—`.gitignore` excludes them so cloning stays fast, while `.dockerignore` explicitly lets `artifacts/*.joblib` into the Docker build context.

---

## Run it yourself

### Option 1: Docker Hub (fastest)

The prebuilt image already includes all five `.joblib` files:

```bash
docker pull immbn123/equip-price-api:latest
docker run --rm -p 8000:8000 immbn123/equip-price-api:latest
```

Then open `http://localhost:8000/` (or `http://localhost:8000/docs`).

### Option 2: Run from source

1. **Clone the repo and install dependencies** (Python 3.13 recommended; on Linux you'll also need `libgomp1` for OpenMP):

   ```bash
   git clone [https://github.com/immbn123/equip-price-api.git](https://github.com/immbn123/equip-price-api.git)
   cd equip-price-api
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux / macOS:
   # source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Download the 5 model artifacts into `artifacts/`** from the `v1.0.0` release:

   **Windows PowerShell:**
   ```powershell
   New-Item -ItemType Directory -Force artifacts | Out-Null
   $base = "[https://github.com/immbn123/equip-price-api/releases/download/v1.0.0](https://github.com/immbn123/equip-price-api/releases/download/v1.0.0)"
   @(
     "feature_processor.joblib",
     "ordinal_encoder.joblib",
     "xgb_model.joblib",
     "lgb_model.joblib",
     "hgb_model.joblib"
   ) | ForEach-Object {
     Invoke-WebRequest -Uri "$base/$_" -OutFile "artifacts\$_"
   }
   ```

   **Linux / macOS:**
   ```bash
   mkdir -p artifacts
   BASE="[https://github.com/immbn123/equip-price-api/releases/download/v1.0.0](https://github.com/immbn123/equip-price-api/releases/download/v1.0.0)"
   for f in feature_processor.joblib ordinal_encoder.joblib xgb_model.joblib lgb_model.joblib hgb_model.joblib; do
     curl -L "$BASE/$f" -o "artifacts/$f"
   done
   ```

3. **Start the server:**

   ```bash
   uvicorn main:app --reload --port 8000
   ```

   Open `http://localhost:8000/` to test the UI.

---

## How it's deployed

- **Compute:** AWS EC2 (`t3.small`, Amazon Linux 2023) with a 20 GiB `gp3` root volume and a 4 GB swapfile for headroom when loading the model artifacts.
- **Containers:** `equip-price-api` (built from `python:3.13-slim` with `libgomp1`) runs behind `caddy:2.11` on a private Docker bridge network (`app-net`), so port `8000` isn't exposed directly to the internet.
- **HTTPS & DNS:** Caddy handles automatic TLS certificates from Let's Encrypt (TLS 1.3, HTTP/2, HTTP/3, and HTTP→HTTPS redirects) for `equip-price-moomin.duckdns.org`.

*(Since the EC2 instance runs as a demo server, it may occasionally be stopped to save credits—if the live link is temporarily down, pulling the Docker image above runs the exact same app locally.)*
