"""Prepare demo or real labelled SAR imagery for CNN/U-Net training."""
import argparse
import csv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--metadata", default="dataset/demo/metadata.csv")
    parser.add_argument("--output", default="datasets/prepared")
    args = parser.parse_args()
    metadata = Path(args.metadata)
    if not metadata.exists():
        raise SystemExit(f"Metadata not found: {metadata}")
    with metadata.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    Path(args.output).mkdir(parents=True, exist_ok=True)
    print(f"Validated {len(rows)} metadata rows. Implement format-specific splitting/preprocessing for real imagery.")


if __name__ == "__main__":
    main()
