import csv
import os
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient


load_dotenv()
base = Path(__file__).resolve().parent
uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
if not uri:
    raise SystemExit("MONGODB_URI is not configured.")

client = MongoClient(uri, serverSelectionTimeoutMS=3000)
client.admin.command("ping")
db = client[os.getenv("MONGODB_DB", "oilspill")]

with open(base / "metadata.csv", newline="", encoding="utf-8") as handle:
    images = list(csv.DictReader(handle))
for row in images:
    row["data_origin"] = "SYNTHETIC DEMO DATA"
    row["source"] = "demo"
    db.satellite_images.update_one({"image_id": row["image_id"]}, {"$set": row}, upsert=True)

with open(base / "detections.csv", newline="", encoding="utf-8") as handle:
    detections = list(csv.DictReader(handle))
for row in detections:
    db.detections.update_one({"detection_id": row["detection_id"]}, {"$set": row}, upsert=True)

for filename, collection in (("wind_data.csv", "wind_data"), ("ocean_current.csv", "ocean_current")):
    with open(base / filename, newline="", encoding="utf-8") as handle:
        records = list(csv.DictReader(handle))
    getattr(db, collection).delete_many({"data_origin": "SYNTHETIC DEMO DATA"})
    getattr(db, collection).insert_many(records)

print(f"Loaded {len(images)} synthetic demo images and {len(detections)} synthetic demo detections.")
