# Synthetic Demo Dataset

This folder contains 20 procedurally generated SAR-style PNGs and corresponding masks for offline interface and pipeline testing.

**These images are SYNTHETIC DEMO DATA. They are not Sentinel-1 observations and must never be presented as real satellite imagery or predictions.**

Files:
- `satellite_images/`: 20 synthetic SAR-style PNGs.
- `masks/`: corresponding synthetic masks.
- `metadata.csv`: demo metadata.
- `detections.csv`: explicitly synthetic demonstration records.
- `wind_data.csv` and `ocean_current.csv`: synthetic environmental inputs.

Generate or refresh:

```powershell
python dataset\demo\generate_demo.py
```

Load into MongoDB:

```powershell
Copy-Item .env.example .env
# Set MONGODB_URI and MONGODB_DB
python dataset\demo\load_demo_mongodb.py
```
