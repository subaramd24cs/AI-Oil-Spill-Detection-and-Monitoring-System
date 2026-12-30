# AI-Based Oil Spill Detection and Monitoring System

## Windows installation and run

```powershell
cd "E:\SEM 6 project\AI-OIL-SPILL-DETECTION-AND-MONITORING-SYSTEM"
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Open `http://127.0.0.1:5000`.

Generate and load the explicitly synthetic demo dataset:

```powershell
python dataset\demo\generate_demo.py
# Configure MONGODB_URI in .env, then:
python dataset\demo\load_demo_mongodb.py
```

Synthetic data is never represented as real observations. Trained CNN/U-Net files are required for real inference.

## Copernicus Data Space

Configure either `COPERNICUS_ACCESS_TOKEN`, or `COPERNICUS_CLIENT_ID`/`COPERNICUS_CLIENT_SECRET`. The search API is integration-ready and reports unavailable status until credentials exist. Obtain and approve access through Copernicus Data Space Ecosystem and follow its current API terms.

A Flask-based marine environmental intelligence platform for managing Sentinel-1 SAR imagery, configured CNN/U-Net inference, geospatial detections, analytics, history, and PDF/CSV reports.

## Important data and model integrity

The application does **not** invent predictions or geospatial coordinates. With no MongoDB connection it uses `data_store.json` as a development fallback. Real inference is disabled until compatible trained model files are supplied. Dashboard and analytics values are derived from stored records only; unavailable model metrics remain explicitly marked unavailable.

## Setup

1. Python 3.10+ is recommended.
2. Create an isolated environment:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and replace secrets. Flask's `python-dotenv` is not required for the app; load `.env` in your shell or add a loader before run.
4. Start MongoDB locally or configure `MONGODB_URI`; the app remains usable with a file fallback.
5. Run:
   ```powershell
   flask --app app run --debug
   ```
6. Open `http://localhost:5000`.

## MongoDB setup

Create/start MongoDB and configure:

```text
MONGODB_URI=mongodb://localhost:27017/oilspill
```

The application uses the `oilspill` database and `users`, `satellite_images`, `detections`, and `reports` collections. The current development fallback stores records in `data_store.json`; production should use MongoDB and add collection indexes.

## AI model integration

Place trained model artifacts at:

```text
models/cnn_model.h5
models/unet_model.h5
```

The current `/api/detect` route checks for these files and returns an informative 503 or 501 response. Replace the placeholder in `api_detect` with your own:

1. Load/validate both trained architectures and their preprocessing configuration.
2. Read the uploaded source (prefer rasterio for GeoTIFF).
3. Apply the exact training preprocessing (normalization, tiling, resizing).
4. Run CNN classification and U-Net segmentation, with batching and a non-blocking task queue for production.
5. Convert valid segmentation pixels to geographic coordinates using the GeoTIFF CRS/geotransform.
6. Calculate area from the source CRS and projection.
7. Store only model-generated values and provenance in `detections`.

TensorFlow/PyTorch and a model-specific architecture loader are intentionally not included because trained formats and architectures vary.

## Dataset preparation

Use licensed Sentinel-1 SAR imagery and pixel/patch labels with consistent acquisition and preprocessing metadata. Split by scene or geographic region to avoid leakage, preserve metadata/CRS, and never present test/demo data as operational detections. Add dataset/model cards for source, license, preprocessing, validation protocol, class balance, and known limitations.

## Production notes

- Set a strong `SECRET_KEY` and remove default credentials.
- Use HTTPS and a real reverse proxy.
- Configure MongoDB authentication and TLS.
- Add role-based authorization, CSRF protection, and password-change flows.
- Run model inference outside blocking Flask requests (for example, Celery/RQ).
- Add virus/content validation and object storage for imagery.
