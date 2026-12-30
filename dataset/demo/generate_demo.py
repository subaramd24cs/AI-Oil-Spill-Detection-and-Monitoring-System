import csv
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


base = Path(__file__).resolve().parent
images = base / "satellite_images"
masks = base / "masks"
images.mkdir(parents=True, exist_ok=True)
masks.mkdir(parents=True, exist_ok=True)
random.seed(42)
np.random.seed(42)

rows = []
for i in range(1, 21):
    oil = i <= 10
    y, x = np.mgrid[0:128, 0:128]
    arr = np.clip(np.random.normal(105, 16, (128, 128)) + np.random.random((128, 128)) * 18, 0, 255)
    mask = np.zeros((128, 128), dtype=np.uint8)
    if oil:
        cy, cx = random.randint(45, 83), random.randint(45, 83)
        rr = ((x - cx) / 22) ** 2 + ((y - cy) / 36) ** 2
        mask[(rr < 1) & ((x - cx + (y - cy) * 0.15) > -18)] = 255
        mask = np.array(Image.fromarray(mask).filter(ImageFilter.GaussianBlur(1.2)))
        mask[mask < 100] = 0
        mask[mask >= 100] = 255
        arr[mask > 0] = np.clip(arr[mask > 0] - 55, 0, 255)
    fn = f"synthetic_sar_{i:02d}.png"
    mn = f"synthetic_mask_{i:02d}.png"
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(images / fn)
    Image.fromarray(mask).save(masks / mn)
    lat = 12.0 + (i % 10) * 0.18
    lon = 72.0 + (i // 10) * 0.22
    rows.append([f"DEMO-{i:03d}", fn, f"2026-01-{(i % 28) + 1:02d}", f"{lat:.4f}", f"{lon:.4f}",
                 "Sentinel-1A", "OIL_SPILL_LIKE" if oil else "CLEAN_OCEAN"])

with open(base / "metadata.csv", "w", newline="", encoding="utf-8") as handle:
    writer = csv.writer(handle)
    writer.writerow(["image_id", "filename", "acquisition_date", "latitude", "longitude",
                     "satellite_name", "label"])
    writer.writerows(rows)

with open(base / "detections.csv", "w", newline="", encoding="utf-8") as handle:
    writer = csv.writer(handle)
    writer.writerow(["detection_id", "image_id", "severity", "confidence", "estimated_area_km2",
                     "status", "data_origin"])
    for i, row in enumerate(rows, 1):
        oil = row[6] == "OIL_SPILL_LIKE"
        writer.writerow([f"DET-DEMO-{i:03d}", row[0], "Medium" if oil else "Low",
                         f"{0.72 + (i % 5) * 0.03:.2f}" if oil else "0.60",
                         f"{(i % 8 + 1) * 0.15:.2f}", "POSSIBLE" if oil else "NO_SPILL_LIKE",
                         "SYNTHETIC DEMO DATA"])

for filename, prefix in (("wind_data.csv", "wind"), ("ocean_current.csv", "current")):
    with open(base / filename, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["timestamp", "speed_knots", "direction_degrees", "data_origin"])
        for hour in range(24):
            speed = 8 + hour % 5 if prefix == "wind" else 0.5 + (hour % 4) * 0.2
            direction = 45 + (hour * 12) % 180 if prefix == "wind" else 110 + (hour * 8) % 140
            writer.writerow([f"2026-01-01T{hour:02d}:00:00Z", speed, direction,
                             "SYNTHETIC DEMO DATA"])

print("Created 20 synthetic SAR-style demo images and masks.")
