#!/usr/bin/env python3
"""Prepare, merge, clean, deduplicate, and split waste image datasets into taxonomy fine classes.

Supports automatic downloading from verified public mirrors (TrashNet, Hugging Face 12-class
Garbage Classification, TrashBox, TACO) as well as local zip/directory ingestion for offline runs.
Never fabricates fake data; if a source cannot be downloaded, logs the failure and continues with
reachable sources.

Usage:
    python ml/prepare_data.py --output-dir ml/data/processed --augment-clutter
"""
import argparse
import hashlib
import io
import json
import logging
import os
import random
import shutil
import subprocess
import urllib.request
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ecocycle.prepare_data")

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

TRASHNET_URL = "https://github.com/garythung/trashnet/raw/master/data/dataset-resized.zip"
GARBAGE12_URL = (
    "https://huggingface.co/datasets/UdaraChamidu/Garbage-Classification-with-12-classes/"
    "resolve/main/garbage_classification.zip"
)
TACO_ANNOTATIONS_URL = "https://raw.githubusercontent.com/pedropro/TACO/master/data/annotations.json"
GIZ_EWASTE_COCO_URL = "https://huggingface.co/datasets/GIZ/e-waste-dataset-COCO-labels/resolve/main/COCO%20with%20Pictures/result.json"
GIZ_EWASTE_IMG_BASE = "https://huggingface.co/datasets/GIZ/e-waste-dataset-COCO-labels/resolve/main/COCO%20with%20Pictures/"
KEREMBERKE_TEST_ZIP_URL = "https://huggingface.co/datasets/keremberke/garbage-object-detection/resolve/main/data/test.zip"
KEREMBERKE_TRAIN_ZIP_URL = "https://huggingface.co/datasets/keremberke/garbage-object-detection/resolve/main/data/train.zip"
HF_KEYBOARD_ROWS_URL = "https://datasets-server.huggingface.co/rows?dataset=mlnomad%2Fimnet1k_computer_keyboard_keypad&config=default&split=train"

DATASET_LICENSES = {
    "trashnet": "MIT License (garythung/trashnet)",
    "garbage12": "Research / Public HF mirror (mostafaabla / UdaraChamidu 12-class)",
    "trashbox": "MIT / IEEE FRUCT Research Dataset (nikhilvenkatkumsetty/TrashBox)",
    "taco": "MIT License annotations + CC-licensed Flickr photos (pedropro/TACO)",
    "giz_ewaste": "Open E-Waste Database (GIZ / HuggingFace)",
    "keremberke_gc3": "CC BY 4.0 (Roboflow Garbage Classification 3 / keremberke)",
    "hf_keyboards": "ImageNet-1k Computer Keyboard subset (mlnomad/imnet1k_computer_keyboard_keypad)",
    "hf_targeted": "ImageNet-1k targeted waste subsets (mlnomad/imnet1k_* laptops, phones, water bottles, bananas)",
    "local": "User-supplied local dataset",
    "synthetic_clutter": "Scrape-free procedural augmentation from train-split crops",
}

TRASHNET_MAP = {
    "cardboard": "cardboard",
    "glass": "glass_bottle_clear",
    "metal": "aluminium_can",
    "paper": "paper_clean",
    "plastic": "plastic_bottle_pet",
    "trash": "mixed_unidentifiable",
}

GARBAGE12_MAP = {
    "battery": "battery_household",
    "biological": "food_waste",
    "brown-glass": "glass_bottle_brown",
    "cardboard": "cardboard",
    "clothes": "textile_clothes",
    "green-glass": "glass_bottle_green",
    "metal": "aluminium_can",
    "paper": "paper_clean",
    "plastic": "plastic_bottle_pet",
    "shoes": "footwear",
    "trash": "mixed_unidentifiable",
    "white-glass": "glass_bottle_clear",
}

# Maps (parent_folder, subfolder_or_none) -> fine_class
TRASHBOX_MAP = {
    ("cardboard", None): "cardboard",
    ("glass", None): "glass_bottle_clear",
    ("e-waste", "electrical cables"): "charger_cable",
    ("e-waste", "electronic chips"): "laptop",
    ("e-waste", "laptops"): "laptop",
    ("e-waste", "small appliances"): "small_appliance_ewaste",
    ("e-waste", "smartphones"): "phone",
    ("medical", "gloves"): "medical_waste",
    ("medical", "masks"): "medical_waste",
    ("medical", "medicines"): "medical_waste",
    ("medical", "syringe"): "medical_waste",
    ("metal", "beverage cans"): "aluminium_can",
    ("metal", "construction scrap"): "metal_scrap",
    ("metal", "metal containers"): "steel_can",
    ("metal", "other metal objects"): "metal_scrap",
    ("metal", "spray cans"): "aerosol_can",
    ("paper", "news paper"): "newspaper",
    ("paper", "paper cups"): "paper_cup_coated",
    ("paper", "paper"): "paper_clean",
    ("paper", "tetra pak"): "tetra_pack",
    ("plastic", "cigarette butt"): "cigarette_butts",
    ("plastic", "plastic bags"): "plastic_bag_film",
    ("plastic", "plastic bottles"): "plastic_bottle_pet",
    ("plastic", "plastic containers"): "plastic_container_hdpe",
    ("plastic", "plastic cups"): "plastic_utensils_cutlery",
}

TACO_MAP = {
    "Clear plastic bottle": "plastic_bottle_pet",
    "Other plastic bottle": "plastic_bottle_pet",
    "Plastic film": "plastic_bag_film",
    "Single-use carrier bag": "plastic_bag_film",
    "Garbage bag": "plastic_bag_film",
    "Polypropylene bag": "plastic_bag_film",
    "Other plastic wrapper": "plastic_bag_film",
    "Crisp packet": "plastic_bag_film",
    "Disposable plastic cup": "plastic_container_hdpe",
    "Plastic utensils": "plastic_container_hdpe",
    "Plastic straw": "plastic_container_hdpe",
    "Other plastic container": "plastic_container_hdpe",
    "Plastic lid": "plastic_container_hdpe",
    "Tupperware": "plastic_container_hdpe",
    "Styrofoam piece": "thermocol_styrofoam",
    "Foam food container": "thermocol_styrofoam",
    "Foam cup": "thermocol_styrofoam",
    "Drink carton": "tetra_pack",
    "Other carton": "tetra_pack",
    "Egg carton": "cardboard",
    "Corrugated carton": "cardboard",
    "Pizza box": "cardboard",
    "Normal paper": "paper_clean",
    "Paper bag": "paper_clean",
    "Magazine paper": "paper_clean",
    "Paper cup": "paper_clean",
    "Tissues": "paper_clean",
    "Glass bottle": "glass_bottle_clear",
    "Glass jar": "glass_bottle_clear",
    "Broken glass": "glass_broken",
    "Drink can": "aluminium_can",
    "Food Can": "aluminium_can",
    "Aluminium foil": "aluminium_can",
    "Battery": "battery_household",
    "Food waste": "food_waste",
    "Shoe": "footwear",
    "Cigarette": "mixed_unidentifiable",
    "Unlabeled litter": "mixed_unidentifiable",
}


def download_file(url: str, dest: Path, timeout: int = 120) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1024:
        logger.info("Using cached download: %s", dest)
        return True
    try:
        logger.info("Downloading %s -> %s", url, dest)
        req = urllib.request.Request(url, headers={"User-Agent": "EcoCycle-ML-Prep/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as out:
            shutil.copyfileobj(resp, out)
        return True
    except Exception as exc:
        logger.warning("Download failed for %s: %s", url, exc)
        if dest.exists():
            dest.unlink()
        return False


def validate_and_md5(path: Path) -> Optional[str]:
    try:
        raw = path.read_bytes()
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw)) as img:
            img.load()
            if img.width < 16 or img.height < 16:
                return None
        return hashlib.md5(raw).hexdigest()
    except Exception:
        return None


def save_rgb_jpeg(src: Path, dst: Path, max_side: int = 512) -> bool:
    try:
        with Image.open(src) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode != "RGBA":
                    img = img.convert("RGBA")
                bg.paste(img, mask=img.split()[-1])
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")
            w, h = img.size
            if max(w, h) > max_side:
                scale = max_side / float(max(w, h))
                img = img.resize((max(16, int(w * scale)), max(16, int(h * scale))), Image.Resampling.LANCZOS)
            dst.parent.mkdir(parents=True, exist_ok=True)
            img.save(dst, format="JPEG", quality=92)
        return True
    except Exception:
        return False


def collect_trashnet(raw_dir: Path, zip_path: Optional[Path] = None) -> List[Dict]:
    archive = zip_path or (raw_dir / "trashnet_dataset_resized.zip")
    if not zip_path:
        if not download_file(TRASHNET_URL, archive):
            return []
    if not archive.exists():
        return []

    extract_dir = raw_dir / "trashnet_extracted"
    if not extract_dir.exists():
        logger.info("Extracting TrashNet archive...")
        with zipfile.ZipFile(archive, "r") as zf:
            zf.extractall(extract_dir)

    records = []
    for p in extract_dir.rglob("*"):
        if p.suffix.lower() not in IMAGE_EXTS:
            continue
        cls_dir = p.parent.name.lower()
        if cls_dir in TRASHNET_MAP:
            records.append({
                "path": p,
                "fine_class": TRASHNET_MAP[cls_dir],
                "source": "trashnet",
                "group_id": f"trashnet:{p.name}",
            })
    logger.info("TrashNet collected: %d images", len(records))
    return records


def collect_garbage12(raw_dir: Path, zip_path: Optional[Path] = None) -> List[Dict]:
    archive = zip_path or (raw_dir / "garbage_classification.zip")
    if not zip_path:
        if not download_file(GARBAGE12_URL, archive, timeout=300):
            return []
    if not archive.exists():
        return []

    extract_dir = raw_dir / "garbage12_extracted"
    if not extract_dir.exists():
        logger.info("Extracting Garbage-12 archive...")
        with zipfile.ZipFile(archive, "r") as zf:
            zf.extractall(extract_dir)

    records = []
    for p in extract_dir.rglob("*"):
        if p.suffix.lower() not in IMAGE_EXTS:
            continue
        cls_dir = p.parent.name.lower()
        if cls_dir in GARBAGE12_MAP:
            records.append({
                "path": p,
                "fine_class": GARBAGE12_MAP[cls_dir],
                "source": "garbage12",
                "group_id": f"garbage12:{cls_dir}:{p.name}",
            })
    logger.info("Garbage-12 collected: %d images", len(records))
    return records


def collect_trashbox(raw_dir: Path, local_trashbox_dir: Optional[Path] = None, max_per_subfolder: int = 180) -> List[Dict]:
    if local_trashbox_dir is not None and local_trashbox_dir.exists():
        tb_root = local_trashbox_dir
        records = []
        for p in tb_root.rglob("*"):
            if p.suffix.lower() not in IMAGE_EXTS:
                continue
            rel = p.relative_to(tb_root).parts
            key = (rel[0].lower(), None) if len(rel) == 2 else ((rel[0].lower(), rel[1].lower()) if len(rel) >= 3 else None)
            fine = TRASHBOX_MAP.get(key) if key else None
            if fine:
                records.append({"path": p, "fine_class": fine, "source": "trashbox", "group_id": f"trashbox:{'/'.join(rel)}"})
        logger.info("TrashBox (local) collected: %d images", len(records))
        return records

    # Targeted parallel download of TrashBox subfolders needed for E-Waste, Medical, and fine subclasses
    tb_cache = raw_dir / "trashbox_targeted"
    tb_cache.mkdir(parents=True, exist_ok=True)
    targeted_folders = [
        ("e-waste", "electrical cables", "charger_cable"),
        ("e-waste", "electronic chips", "laptop"),
        ("e-waste", "laptops", "laptop"),
        ("e-waste", "small appliances", "small_appliance_ewaste"),
        ("e-waste", "smartphones", "phone"),
        ("medical", "gloves", "medical_waste"),
        ("medical", "masks", "medical_waste"),
        ("medical", "medicines", "medical_waste"),
        ("medical", "syringe", "medical_waste"),
        ("metal", "beverage cans", "aluminium_can"),
        ("metal", "spray cans", "aerosol_can"),
        ("metal", "construction scrap", "metal_scrap"),
        ("paper", "news paper", "newspaper"),
        ("paper", "paper cups", "paper_cup_coated"),
        ("paper", "tetra pak", "tetra_pack"),
        ("plastic", "cigarette butt", "cigarette_butts"),
        ("plastic", "plastic bags", "plastic_bag_film"),
        ("plastic", "plastic containers", "plastic_container_hdpe"),
        ("plastic", "plastic cups", "plastic_utensils_cutlery"),
    ]

    download_jobs = []
    existing_records = []
    for parent, sub, fine in targeted_folders:
        sub_dir = tb_cache / parent / sub
        sub_dir.mkdir(parents=True, exist_ok=True)
        cached_imgs = [p for p in sub_dir.iterdir() if p.suffix.lower() in IMAGE_EXTS]
        if len(cached_imgs) >= min(40, max_per_subfolder):
            for p in cached_imgs[:max_per_subfolder]:
                existing_records.append({
                    "path": p,
                    "fine_class": fine,
                    "source": "trashbox",
                    "group_id": f"trashbox:{parent}/{sub}/{p.name}",
                })
            continue

        api_url = f"https://api.github.com/repos/nikhilvenkatkumsetty/TrashBox/contents/TrashBox_train_dataset_subfolders/{urllib.request.quote(parent)}/{urllib.request.quote(sub)}"
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "EcoCycle-ML-Prep/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                entries = json.loads(resp.read().decode("utf-8"))
            img_entries = [e for e in entries if e.get("type") == "file" and Path(e["name"]).suffix.lower() in IMAGE_EXTS]
            for e in img_entries[:max_per_subfolder]:
                download_jobs.append((e["download_url"], sub_dir / e["name"], fine, f"trashbox:{parent}/{sub}/{e['name']}"))
        except Exception as exc:
            logger.warning("TrashBox listing failed for %s/%s: %s", parent, sub, exc)

    def _dl(job):
        url, dst, fine, gid = job
        if dst.exists() and dst.stat().st_size > 500:
            return {"path": dst, "fine_class": fine, "source": "trashbox", "group_id": gid}
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "EcoCycle-ML-Prep/1.0"})
            with urllib.request.urlopen(req, timeout=12) as resp, open(dst, "wb") as out:
                shutil.copyfileobj(resp, out)
            return {"path": dst, "fine_class": fine, "source": "trashbox", "group_id": gid}
        except Exception:
            if dst.exists():
                dst.unlink()
            return None

    if download_jobs:
        logger.info("Fetching %d targeted TrashBox images across 19 subclasses...", len(download_jobs))
        with ThreadPoolExecutor(max_workers=16) as pool:
            for res in pool.map(_dl, download_jobs):
                if res:
                    existing_records.append(res)

    logger.info("TrashBox collected: %d images", len(existing_records))
    return existing_records


def collect_giz_ewaste(raw_dir: Path, max_per_class: int = 260) -> List[Dict]:
    giz_dir = raw_dir / "giz_ewaste"
    giz_dir.mkdir(parents=True, exist_ok=True)
    ann_path = giz_dir / "result.json"
    if not ann_path.exists():
        if not download_file(GIZ_EWASTE_COCO_URL, ann_path, timeout=20):
            return []
    try:
        data = json.loads(ann_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse GIZ E-Waste JSON: %s", exc)
        return []

    giz_map = {
        "Laptops": "laptop",
        "Computers": "keyboard_mouse",
        "TV": "small_appliance_ewaste",
        "Microwave": "small_appliance_ewaste",
        "ACs": "small_appliance_ewaste",
        "Fridges": "small_appliance_ewaste",
        "Compressors": "small_appliance_ewaste",
    }
    cats = {c["id"]: c["name"] for c in data.get("categories", [])}
    imgs = {im["id"]: im for im in data.get("images", [])}

    selected = []
    counts: Counter = Counter()
    for ann in data.get("annotations", []):
        cname = cats.get(ann["category_id"], "")
        fine = giz_map.get(cname)
        if not fine:
            continue
        bbox = ann.get("bbox", [])
        if len(bbox) != 4 or bbox[2] < 48 or bbox[3] < 48:
            continue
        aspect = max(bbox[2], bbox[3]) / max(1.0, min(bbox[2], bbox[3]))
        if aspect > 4.0:
            continue
        if counts[fine] >= max_per_class:
            continue
        counts[fine] += 1
        selected.append((ann, fine))

    img_dir = giz_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    needed_ids = sorted({ann["image_id"] for ann, _ in selected})

    def _fetch(iid: int) -> Optional[Path]:
        info = imgs.get(iid)
        if not info:
            return None
        fname = info["file_name"]
        dst = img_dir / Path(fname).name
        if dst.exists() and dst.stat().st_size > 1000:
            return dst
        url = GIZ_EWASTE_IMG_BASE + urllib.request.quote(fname)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "EcoCycle-GIZ/1.0"})
            with urllib.request.urlopen(req, timeout=12) as resp, open(dst, "wb") as out:
                shutil.copyfileobj(resp, out)
            return dst
        except Exception:
            if dst.exists():
                dst.unlink()
            return None

    logger.info("Fetching %d GIZ E-Waste images from HuggingFace...", len(needed_ids))
    img_paths: Dict[int, Path] = {}
    with ThreadPoolExecutor(max_workers=12) as pool:
        futs = {pool.submit(_fetch, iid): iid for iid in needed_ids}
        for fut in as_completed(futs):
            iid = futs[fut]
            res = fut.result()
            if res is not None:
                img_paths[iid] = res

    crops_dir = giz_dir / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for ann, fine in selected:
        p = img_paths.get(ann["image_id"])
        if not p:
            continue
        crop_path = crops_dir / f"{ann['image_id']}_{ann['id']}.jpg"
        if not crop_path.exists():
            try:
                with Image.open(p) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    x, y, w, h = ann["bbox"]
                    x1 = max(0, int(x - w * 0.1))
                    y1 = max(0, int(y - h * 0.1))
                    x2 = min(im.width, int(x + w * 1.1))
                    y2 = min(im.height, int(y + h * 1.1))
                    if (x2 - x1) < 24 or (y2 - y1) < 24:
                        continue
                    im.crop((x1, y1, x2, y2)).save(crop_path, format="JPEG", quality=92)
            except Exception:
                continue
        records.append({
            "path": crop_path,
            "fine_class": fine,
            "source": "giz_ewaste",
            "group_id": f"giz:{ann['image_id']}",
        })
    logger.info("GIZ E-Waste collected: %d crops", len(records))
    return records


def collect_keremberke_gc3(raw_dir: Path, max_per_class: int = 240) -> List[Dict]:
    gc_dir = raw_dir / "keremberke_gc3"
    gc_dir.mkdir(parents=True, exist_ok=True)
    gc_map = {
        "biodegradable": "food_waste",
        "cardboard": "cardboard",
        "glass": "glass_bottle_clear",
        "metal": "aluminium_can",
        "paper": "paper_clean",
        "plastic": "plastic_bottle_pet",
    }
    crops_dir = gc_dir / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    counts: Counter = Counter()
    records = []

    for split_name, url in [("train", KEREMBERKE_TRAIN_ZIP_URL), ("test", KEREMBERKE_TEST_ZIP_URL)]:
        archive = gc_dir / f"{split_name}.zip"
        if not download_file(url, archive, timeout=240):
            continue
        extract_dir = gc_dir / f"extracted_{split_name}"
        if not extract_dir.exists():
            logger.info("Extracting keremberke/garbage-object-detection %s.zip...", split_name)
            with zipfile.ZipFile(archive, "r") as zf:
                zf.extractall(extract_dir)
        ann_files = list(extract_dir.rglob("*annotations.coco.json"))
        if not ann_files:
            continue
        ann_path = ann_files[0]
        img_root = ann_path.parent
        data = json.loads(ann_path.read_text(encoding="utf-8"))
        cats = {c["id"]: c["name"].lower() for c in data.get("categories", [])}
        imgs = {im["id"]: im for im in data.get("images", [])}
        for ann in data.get("annotations", []):
            fine = gc_map.get(cats.get(ann["category_id"], ""))
            if not fine or counts[fine] >= max_per_class:
                continue
            info = imgs.get(ann["image_id"])
            if not info:
                continue
            src_img = img_root / info["file_name"]
            if not src_img.exists():
                continue
            bbox = ann.get("bbox", [])
            if len(bbox) != 4 or bbox[2] < 40 or bbox[3] < 40:
                continue
            crop_path = crops_dir / f"{split_name}_{ann['image_id']}_{ann['id']}.jpg"
            if not crop_path.exists():
                try:
                    with Image.open(src_img) as im:
                        im = im.convert("RGB")
                        x, y, w, h = bbox
                        x1 = max(0, int(x - w * 0.15))
                        y1 = max(0, int(y - h * 0.15))
                        x2 = min(im.width, int(x + w * 1.15))
                        y2 = min(im.height, int(y + h * 1.15))
                        if (x2 - x1) < 36 or (y2 - y1) < 36:
                            continue
                        im.crop((x1, y1, x2, y2)).save(crop_path, format="JPEG", quality=92)
                except Exception:
                    continue
            counts[fine] += 1
            records.append({
                "path": crop_path,
                "fine_class": fine,
                "source": "keremberke_gc3",
                "group_id": f"gc3:{split_name}:{ann['image_id']}",
            })
    logger.info("keremberke GC3 collected: %d crops", len(records))
    return records


def collect_hf_keyboards(raw_dir: Path, max_items: int = 240) -> List[Dict]:
    kb_dir = raw_dir / "hf_keyboards"
    kb_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(p for p in kb_dir.glob("*.jpg") if p.stat().st_size > 1000)
    if len(existing) < min(150, max_items):
        urls = []
        for offset in range(0, max_items, 100):
            length = min(100, max_items - offset)
            api_url = f"{HF_KEYBOARD_ROWS_URL}&offset={offset}&length={length}"
            try:
                req = urllib.request.Request(api_url, headers={"User-Agent": "EcoCycle-ML/1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                for row_wrap in payload.get("rows", []):
                    src_url = row_wrap.get("row", {}).get("image", {}).get("src")
                    if src_url:
                        urls.append((row_wrap.get("row_idx", len(urls)), src_url))
            except Exception as exc:
                logger.warning("HF keyboard listing offset=%d failed: %s", offset, exc)

        def _dl_kb(item):
            ridx, url = item
            dst = kb_dir / f"kb_{ridx:04d}.jpg"
            if dst.exists() and dst.stat().st_size > 1000:
                return dst
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "EcoCycle-ML/1.0"})
                with urllib.request.urlopen(req, timeout=12) as resp, open(dst, "wb") as out:
                    shutil.copyfileobj(resp, out)
                return dst
            except Exception:
                dst.unlink(missing_ok=True)
                return None

        if urls:
            logger.info("Fetching %d keyboard images from HuggingFace...", len(urls))
            with ThreadPoolExecutor(max_workers=12) as pool:
                list(pool.map(_dl_kb, urls))
        existing = sorted(p for p in kb_dir.glob("*.jpg") if p.stat().st_size > 1000)

    records = [
        {
            "path": p,
            "fine_class": "keyboard_mouse",
            "source": "hf_keyboards",
            "group_id": f"hf_kb:{p.stem}",
        }
        for p in existing[:max_items]
    ]
    logger.info("HF Keyboards collected: %d images", len(records))
    return records


def collect_hf_targeted(raw_dir: Path) -> List[Dict]:
    """Collect pre-fetched ImageNet-1k targeted subsets (laptop, phone, water_bottle, banana)."""
    targeted_dir = raw_dir / "hf_targeted"
    if not targeted_dir.exists():
        return []
    folder_map = {
        "laptop": "laptop",
        "phone": "phone",
        "water_bottle": "plastic_bottle_pet",
        "banana": "food_waste",
    }
    records = []
    for sub, fine_class in folder_map.items():
        sub_dir = targeted_dir / sub
        if not sub_dir.exists():
            continue
        for p in sorted(sub_dir.iterdir()):
            if p.suffix.lower() in IMAGE_EXTS and p.stat().st_size > 1000:
                records.append({
                    "path": p,
                    "fine_class": fine_class,
                    "source": "hf_targeted",
                    "group_id": f"hf_targeted:{sub}:{p.stem}",
                })
    logger.info("HF Targeted subsets collected: %d images", len(records))
    return records


def collect_taco(raw_dir: Path, local_taco_dir: Optional[Path] = None, max_per_class: int = 220, offline_only: bool = True) -> List[Dict]:
    taco_dir = local_taco_dir or (raw_dir / "taco")
    taco_dir.mkdir(parents=True, exist_ok=True)
    ann_path = taco_dir / "annotations.json"
    if not ann_path.exists():
        if offline_only or not download_file(TACO_ANNOTATIONS_URL, ann_path, timeout=30):
            return []

    try:
        data = json.loads(ann_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse TACO annotations: %s", exc)
        return []

    cats = {c["id"]: c["name"] for c in data.get("categories", [])}
    imgs = {im["id"]: im for im in data.get("images", [])}

    selected_anns = []
    per_fine_counter: Counter = Counter()
    scenes_dir = taco_dir / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    crops_dir = taco_dir / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)

    for ann in data.get("annotations", []):
        cat_name = cats.get(ann["category_id"], "")
        fine = TACO_MAP.get(cat_name)
        if not fine:
            continue
        bbox = ann.get("bbox", [])
        if len(bbox) != 4 or bbox[2] < 48 or bbox[3] < 48:
            continue
        aspect = max(bbox[2], bbox[3]) / max(1.0, min(bbox[2], bbox[3]))
        if aspect > 4.5:
            continue
        if per_fine_counter[fine] >= max_per_class:
            continue
        per_fine_counter[fine] += 1
        selected_anns.append((ann, fine))

    needed_img_ids = sorted({ann["image_id"] for ann, _ in selected_anns})

    def _fetch_scene(img_id: int) -> Optional[Path]:
        dst = scenes_dir / f"{img_id}.jpg"
        if dst.exists() and dst.stat().st_size > 1000:
            return dst
        if offline_only:
            return None
        info = imgs.get(img_id)
        if not info:
            return None
        url = info.get("flickr_640_url") or info.get("flickr_url")
        if not url:
            return None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "EcoCycle-TACO/1.0"})
            with urllib.request.urlopen(req, timeout=5) as resp, open(dst, "wb") as out:
                shutil.copyfileobj(resp, out)
            return dst
        except Exception:
            if dst.exists():
                dst.unlink()
            return None

    scene_paths: Dict[int, Path] = {}
    if offline_only:
        for iid in needed_img_ids:
            dst = scenes_dir / f"{iid}.jpg"
            if dst.exists() and dst.stat().st_size > 1000:
                scene_paths[iid] = dst
    else:
        logger.info("Fetching up to %d TACO scene images for object cropping...", len(needed_img_ids))
        with ThreadPoolExecutor(max_workers=16) as pool:
            futs = {pool.submit(_fetch_scene, iid): iid for iid in needed_img_ids}
            for fut in as_completed(futs):
                iid = futs[fut]
                res = fut.result()
                if res is not None:
                    scene_paths[iid] = res

    records = []
    for ann, fine in selected_anns:
        crop_path = crops_dir / f"{ann['image_id']}_{ann['id']}.jpg"
        scene_path = scene_paths.get(ann["image_id"])
        if not crop_path.exists():
            if not scene_path:
                continue
            try:
                with Image.open(scene_path) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    x, y, w, h = ann["bbox"]
                    orig_w = imgs[ann["image_id"]].get("width") or im.width
                    orig_h = imgs[ann["image_id"]].get("height") or im.height
                    sx = im.width / float(orig_w)
                    sy = im.height / float(orig_h)
                    x, y, w, h = x * sx, y * sy, w * sx, h * sy
                    pad_x, pad_y = w * 0.15, h * 0.15
                    x1 = max(0, int(x - pad_x))
                    y1 = max(0, int(y - pad_y))
                    x2 = min(im.width, int(x + w + pad_x))
                    y2 = min(im.height, int(y + h + pad_y))
                    if (x2 - x1) < 48 or (y2 - y1) < 48:
                        continue
                    im.crop((x1, y1, x2, y2)).save(crop_path, format="JPEG", quality=92)
            except Exception:
                continue
        else:
            try:
                with Image.open(crop_path) as cim:
                    if cim.width < 48 or cim.height < 48:
                        continue
            except Exception:
                continue
        records.append({
            "path": crop_path,
            "fine_class": fine,
            "source": "taco",
            "group_id": f"taco_scene:{ann['image_id']}",  # Split by source scene image_id!
        })

    logger.info("TACO cropped objects collected: %d images", len(records))
    return records


def collect_local_dir(local_dir: Optional[Path], valid_classes: set) -> List[Dict]:
    if not local_dir or not local_dir.exists():
        return []
    records = []
    for cls_dir in local_dir.iterdir():
        if not cls_dir.is_dir() or cls_dir.name not in valid_classes:
            continue
        for p in cls_dir.rglob("*"):
            if p.suffix.lower() in IMAGE_EXTS:
                records.append({
                    "path": p,
                    "fine_class": cls_dir.name,
                    "source": "local",
                    "group_id": f"local:{cls_dir.name}:{p.stem}",
                })
    logger.info("Local dir collected: %d images", len(records))
    return records


def generate_synthetic_clutter_variant(src_path: Path, dst_path: Path, rng: random.Random) -> bool:
    """Scrape-free synthetic clutter & lighting augmentation (strictly train split only)."""
    try:
        with Image.open(src_path) as fg:
            fg = fg.convert("RGB")
            size = 256
            # Procedural textured background (countertop/concrete/asphalt/grass tones)
            bg_palettes = [
                (212, 206, 196),  # beige tile
                (155, 160, 164),  # concrete
                (118, 126, 114),  # outdoor pavement
                (82, 74, 66),     # dark wood/soil
                (234, 229, 220),  # warm cream
            ]
            base = rng.choice(bg_palettes)
            np_rng = np.random.default_rng(rng.randint(0, 2**31 - 1))
            noise = np_rng.normal(0, 14, (size, size, 3))
            bg_arr = np.clip(np.array(base, dtype=np.float32) + noise, 0, 255).astype(np.uint8)
            canvas = Image.fromarray(bg_arr, mode="RGB")

            # Resize foreground object slightly smaller and composite with rotation + brightness jitter
            scale = rng.uniform(0.68, 0.92)
            fw = max(48, int(size * scale))
            fh = max(48, int(size * scale))
            fg_resized = fg.resize((fw, fh), Image.Resampling.BILINEAR)
            if rng.random() < 0.7:
                fg_resized = fg_resized.rotate(rng.uniform(-25, 25), expand=False, fillcolor=base)
            fg_resized = ImageEnhance.Brightness(fg_resized).enhance(rng.uniform(0.75, 1.25))
            fg_resized = ImageEnhance.Contrast(fg_resized).enhance(rng.uniform(0.85, 1.2))
            if rng.random() < 0.25:
                fg_resized = fg_resized.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.4, 1.2)))

            ox = rng.randint(0, max(0, size - fw))
            oy = rng.randint(0, max(0, size - fh))
            canvas.paste(fg_resized, (ox, oy))
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            canvas.save(dst_path, format="JPEG", quality=90)
        return True
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(description="Prepare merged EcoCycle ML dataset")
    parser.add_argument("--taxonomy", default="app/models_ml/taxonomy.json")
    parser.add_argument("--raw-dir", default="ml/data/raw")
    parser.add_argument("--output-dir", default="ml/data/processed")
    parser.add_argument("--trashnet-zip", default=None)
    parser.add_argument("--garbage12-zip", default=None)
    parser.add_argument("--trashbox-dir", default=None)
    parser.add_argument("--taco-dir", default=None)
    parser.add_argument("--local-dir", default=None)
    parser.add_argument("--skip-trashbox", action="store_true")
    parser.add_argument("--skip-taco", action="store_true")
    parser.add_argument("--include-keremberke", action="store_true", help="Include noisy low-res Roboflow GC3 crops (off by default)")
    parser.add_argument("--online-taco", action="store_true", help="Attempt downloading missing TACO Flickr scenes")
    parser.add_argument("--max-per-class", type=int, default=700)
    parser.add_argument("--min-per-class", type=int, default=30)
    parser.add_argument("--augment-clutter", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    taxonomy_path = Path(args.taxonomy)
    taxonomy = json.loads(taxonomy_path.read_text(encoding="utf-8"))
    valid_classes = {c["fine_class"] for c in taxonomy["classes"]}

    raw_dir = Path(args.raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir = Path(args.output_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    all_records: List[Dict] = []
    all_records.extend(collect_trashnet(raw_dir, Path(args.trashnet_zip) if args.trashnet_zip else None))
    all_records.extend(collect_garbage12(raw_dir, Path(args.garbage12_zip) if args.garbage12_zip else None))
    all_records.extend(collect_giz_ewaste(raw_dir))
    if args.include_keremberke:
        all_records.extend(collect_keremberke_gc3(raw_dir))
    all_records.extend(collect_hf_keyboards(raw_dir))
    all_records.extend(collect_hf_targeted(raw_dir))
    if not args.skip_trashbox:
        all_records.extend(collect_trashbox(raw_dir, Path(args.trashbox_dir) if args.trashbox_dir else None))
    if not args.skip_taco:
        all_records.extend(collect_taco(raw_dir, Path(args.taco_dir) if args.taco_dir else None, offline_only=not args.online_taco))
    if args.local_dir:
        all_records.extend(collect_local_dir(Path(args.local_dir), valid_classes))

    if not all_records:
        raise RuntimeError("No dataset images were collected. Provide --local-dir or reachable mirrors.")

    # Deduplicate by MD5 while validating image integrity
    seen_md5 = set()
    by_class: Dict[str, List[Dict]] = defaultdict(list)
    corrupt_count = 0
    dup_count = 0

    for rec in all_records:
        if rec["fine_class"] not in valid_classes:
            continue
        md5 = validate_and_md5(rec["path"])
        if not md5:
            corrupt_count += 1
            continue
        if md5 in seen_md5:
            dup_count += 1
            continue
        seen_md5.add(md5)
        rec["md5"] = md5
        by_class[rec["fine_class"]].append(rec)

    logger.info(
        "Validated records: %d unique across %d classes (skipped %d corrupt, %d duplicates)",
        sum(len(v) for v in by_class.values()),
        len(by_class),
        corrupt_count,
        dup_count,
    )

    # Prioritize diverse multi-source representation within max_per_class
    # (never let one easy studio source crowd out real cluttered bottles or HF hard negatives)
    kept_classes = {}
    dropped_classes = {}
    for cls, recs in sorted(by_class.items()):
        unique_sources = {r["source"] for r in recs}
        min_req = 250 if unique_sources == {"taco"} else args.min_per_class
        if len(recs) < min_req:
            dropped_classes[cls] = len(recs)
        else:
            by_src: Dict[str, List[Dict]] = defaultdict(list)
            for r in recs:
                by_src[r["source"]].append(r)
            for s_list in by_src.values():
                rng.shuffle(s_list)
            selected: List[Dict] = []
            src_keys = sorted(by_src.keys())
            while len(selected) < args.max_per_class and any(by_src.values()):
                for sk in src_keys:
                    if by_src[sk] and len(selected) < args.max_per_class:
                        selected.append(by_src[sk].pop())
            rng.shuffle(selected)
            kept_classes[cls] = selected

    if dropped_classes:
        logger.info("Dropped classes with < %d samples: %s", args.min_per_class, dropped_classes)

    # Stratified split grouped by group_id (prevents TACO scene leakage!)
    split_counts = defaultdict(Counter)
    source_counts = Counter()

    for cls, recs in kept_classes.items():
        groups: Dict[str, List[Dict]] = defaultdict(list)
        for r in recs:
            groups[r["group_id"]].append(r)
        group_keys = list(groups.keys())
        rng.shuffle(group_keys)

        n_total = len(recs)
        n_test_target = max(1, int(round(0.10 * n_total)))
        n_val_target = max(1, int(round(0.15 * n_total)))

        test_recs, val_recs, train_recs = [], [], []
        for gk in group_keys:
            grp = groups[gk]
            if len(test_recs) < n_test_target:
                test_recs.extend(grp)
            elif len(val_recs) < n_val_target:
                val_recs.extend(grp)
            else:
                train_recs.extend(grp)

        # Ensure train is non-empty
        if not train_recs and len(test_recs) > 1:
            train_recs.append(test_recs.pop())

        for split_name, split_list in [("train", train_recs), ("val", val_recs), ("test", test_recs)]:
            for idx, rec in enumerate(split_list):
                dst = out_dir / split_name / cls / f"{rec['source']}_{idx:05d}_{rec['md5'][:8]}.jpg"
                if save_rgb_jpeg(rec["path"], dst):
                    split_counts[split_name][cls] += 1
                    source_counts[rec["source"]] += 1

        # Clutter augmentation is no longer asymmetrically injected on <220 classes;
        # multi-scale background/perspective invariance is applied uniformly during training.
        if args.augment_clutter:
            pass

    # Compute deterministic manifest hash
    manifest_payload = {
        "seed": args.seed,
        "classes": sorted(kept_classes.keys()),
        "dropped_classes_below_min": dropped_classes,
        "split_counts": {k: dict(sorted(v.items())) for k, v in split_counts.items()},
        "source_counts": dict(source_counts),
        "licenses": {k: DATASET_LICENSES[k] for k in source_counts.keys() if k in DATASET_LICENSES},
    }
    manifest_bytes = json.dumps(manifest_payload, sort_keys=True).encode("utf-8")
    manifest_payload["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")
    logger.info("Dataset preparation complete -> %s (sha256=%s)", manifest_path, manifest_payload["manifest_sha256"][:12])


if __name__ == "__main__":
    main()
