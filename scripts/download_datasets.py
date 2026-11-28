"""Download the public datasets used to train Agri Veer models.

Usage (PowerShell, from the project root):
    python scripts/download_datasets.py --all
    python scripts/download_datasets.py --crop
    python scripts/download_datasets.py --disease --per-class 500
    python scripts/download_datasets.py --prices

Sources (see README "Dataset information" for licences/attribution):
  * Crop recommendation: the widely used "Crop Recommendation" table
    (N, P, K, temperature, humidity, ph, rainfall, label) mirrored on
    HuggingFace at Samarth-27/Crop-Recommendation-Parameters.
  * Plant disease (tomato / potato): PlantVillage colour images (Hughes &
    Salathe, 2015, CC BY-SA 3.0) mirrored at leoho36/plant_village_dataset.
  * Plant disease (rice): Rice leaf disease images (CC BY 4.0) published via
    Project-AgML/rice_leaf_disease_classification_india.
  * Market prices: Raw AGMARKNET (Govt. of India, GODL-India licence) daily
    mandi price exports for five Chhattisgarh districts, mirrored on GitHub at
    GOVIND376/AGMARKNET-EDA-PROJECT (data/raw).

The script only downloads into ./datasets; nothing is executed from the
downloaded content.
"""
from __future__ import annotations

import argparse
import io
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "datasets"
HF = "https://huggingface.co"
TIMEOUT = 60

CROP_URL = f"{HF}/datasets/Samarth-27/Crop-Recommendation-Parameters/resolve/main/Crop_recommendation.csv"

PLANTVILLAGE_REPO = "leoho36/plant_village_dataset"
# local class name -> PlantVillage folder
PLANTVILLAGE_CLASSES = {
    "Tomato___healthy": "Tomato___healthy",
    "Tomato___Early_blight": "Tomato___Early_blight",
    "Tomato___Late_blight": "Tomato___Late_blight",
    "Tomato___Leaf_Mold": "Tomato___Leaf_Mold",
    "Potato___healthy": "Potato___healthy",
    "Potato___Early_blight": "Potato___Early_blight",
    "Potato___Late_blight": "Potato___Late_blight",
}
RICE_PARQUET = f"{HF}/api/datasets/Project-AgML/rice_leaf_disease_classification_india/parquet/default/train/0.parquet"
# dataset label names -> local class name
RICE_CLASSES = {
    "Blast": "Rice___Leaf_blast",
    "Brownspot": "Rice___Brown_spot",
    "Bacterialblight": "Rice___Bacterial_blight",
}

PRICE_BASE = "https://raw.githubusercontent.com/GOVIND376/AGMARKNET-EDA-PROJECT/main/data/raw"
PRICE_FILES = ["Bilaspur", "Durg", "Raigarh", "Raipur", "Rajnandgaon"]


def _get(url: str, attempts: int = 8, **kw) -> requests.Response:
    for attempt in range(attempts):
        try:
            r = requests.get(url, timeout=TIMEOUT, **kw)
            if r.status_code == 429:  # rate limited: honour Retry-After
                wait = float(r.headers.get("Retry-After", 30))
                print(f"  rate limited, waiting {wait:.0f}s", flush=True)
                time.sleep(min(wait, 300))
                continue
            r.raise_for_status()
            return r
        except requests.RequestException as exc:  # pragma: no cover - network
            if attempt == attempts - 1:
                raise
            wait = 2 ** min(attempt, 5)
            print(f"  retry {attempt + 1} for {url}: {exc} (waiting {wait}s)", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"Giving up on {url}")


def download_crop() -> None:
    out = DATA / "crop" / "Crop_recommendation.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    print(f"[crop] {CROP_URL}")
    out.write_bytes(_get(CROP_URL).content)
    print(f"[crop] saved {out} ({out.stat().st_size} bytes)")


def _hf_list_folder(repo: str, folder: str) -> list[str]:
    files: list[str] = []
    url = f"{HF}/api/datasets/{repo}/tree/main/{quote(folder)}"
    while url:
        r = _get(url)
        files += [item["path"] for item in r.json() if item.get("type") == "file"]
        nxt = r.links.get("next", {}).get("url")
        url = nxt
    return files


def download_disease(per_class: int, seed: int = 42) -> None:
    rng = random.Random(seed)
    base = DATA / "disease" / "images"
    for local, folder in PLANTVILLAGE_CLASSES.items():
        dest = base / local
        dest.mkdir(parents=True, exist_ok=True)
        existing = len(list(dest.glob("*.jpg")))
        if existing >= per_class:
            print(f"[disease] {local}: {existing} images present, skipping")
            continue
        files = sorted(_hf_list_folder(PLANTVILLAGE_REPO, f"color/{folder}"))
        rng.shuffle(files)
        chosen = files[:per_class]
        print(f"[disease] {local}: {len(files)} available, downloading {len(chosen)}", flush=True)

        def fetch(item):
            i, path = item
            out = dest / f"{local}_{i:04d}.jpg"
            if out.exists():
                return
            url = f"{HF}/datasets/{PLANTVILLAGE_REPO}/resolve/main/{quote(path)}"
            data = _get(url).content
            tmp = out.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(out)

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(fetch, enumerate(chosen)))

    try:
        import pandas as pd
        from PIL import Image
    except ImportError:  # pragma: no cover
        print("pandas + pillow + pyarrow are required for the rice dataset")
        return
    print("[disease] rice parquet (approx. 200 MB)")
    df = pd.read_parquet(io.BytesIO(_get(RICE_PARQUET).content))
    names = ["Bacterialblight", "Blast", "Brownspot", "Tungro"]  # dataset ClassLabel order
    df["label_name"] = df["label"].map(lambda i: names[int(i)])
    for src, local in RICE_CLASSES.items():
        dest = base / local
        dest.mkdir(parents=True, exist_ok=True)
        sub = df[df["label_name"] == src].sample(frac=1.0, random_state=seed).head(per_class)
        print(f"[disease] {local}: {int((df['label_name'] == src).sum())} available, saving {len(sub)}")
        for i, row in enumerate(sub.itertuples()):
            out = dest / f"{local}_{i:04d}.jpg"
            if out.exists():
                continue
            img = Image.open(io.BytesIO(row.image["bytes"])).convert("RGB")
            img.thumbnail((512, 512))
            img.save(out, "JPEG", quality=92)


def download_prices() -> None:
    dest = DATA / "market_prices" / "raw"
    dest.mkdir(parents=True, exist_ok=True)
    for name in PRICE_FILES:
        url = f"{PRICE_BASE}/{name}.csv"
        print(f"[prices] {url}")
        (dest / f"{name}.csv").write_bytes(_get(url).content)
    print(f"[prices] saved {len(PRICE_FILES)} files to {dest}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--all", action="store_true")
    p.add_argument("--crop", action="store_true")
    p.add_argument("--disease", action="store_true")
    p.add_argument("--prices", action="store_true")
    p.add_argument("--per-class", type=int, default=500, help="images per disease class")
    a = p.parse_args(argv)
    if not (a.all or a.crop or a.disease or a.prices):
        p.print_help()
        return 1
    if a.all or a.crop:
        download_crop()
    if a.all or a.prices:
        download_prices()
    if a.all or a.disease:
        download_disease(a.per_class)
    return 0


if __name__ == "__main__":
    sys.exit(main())
