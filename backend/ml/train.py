#!/usr/bin/env python3
"""Train, temperature-calibrate, export to ONNX, and evaluate EcoCycle waste classifier.

Usage:
    python ml/train.py --config ml/config.yaml
"""
import argparse
import json
import logging
import os
import random
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
import timm
import torch
import torch.nn as nn
import torch.nn.functional as F
import yaml
from PIL import Image, ImageOps
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import transforms

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ecocycle.train")

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


class FolderWasteDataset(Dataset):
    def __init__(self, root_dir: Path, class_to_idx: Dict[str, int], transform=None):
        self.samples: List[Tuple[Path, int]] = []
        self.transform = transform
        for cls_name, idx in class_to_idx.items():
            cls_dir = root_dir / cls_name
            if not cls_dir.exists():
                continue
            for p in sorted(cls_dir.iterdir()):
                if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                    self.samples.append((p, idx))

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int):
        path, label = self.samples[index]
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            if self.transform:
                img = self.transform(img)
        return img, label


def letterbox_resize(img: Image.Image, target_size: int) -> Image.Image:
    """Proportion-preserving resize + center pad to square target_size (matches ONNX inference)."""
    scale = target_size / float(max(img.width, img.height))
    new_w = max(1, int(round(img.width * scale)))
    new_h = max(1, int(round(img.height * scale)))
    resample_mode = getattr(Image, "Resampling", Image).BILINEAR
    resized = img.resize((new_w, new_h), resample=resample_mode)
    canvas = Image.new("RGB", (target_size, target_size), (124, 116, 104))
    canvas.paste(resized, ((target_size - new_w) // 2, (target_size - new_h) // 2))
    return canvas


class UniformContextScaleTransform:
    """With probability p, places a proportion-preserved smaller object onto a varied backdrop
    (uniform across ALL classes) so the model learns context invariance without class shortcuts."""

    def __init__(self, target_size: int, p: float = 0.30):
        self.target_size = target_size
        self.p = p
        self.backdrops = [
            (124, 116, 104),  # neutral mean
            (215, 210, 200),  # light cream tile
            (88, 92, 96),     # dark table/asphalt
            (92, 128, 62),    # turf/foliage tone
            (142, 118, 94),   # wood tabletop
        ]

    def __call__(self, img: Image.Image) -> Image.Image:
        if random.random() >= self.p:
            return img
        fill = random.choice(self.backdrops)
        canvas = Image.new("RGB", (self.target_size, self.target_size), fill)
        scale_factor = random.uniform(0.45, 0.85)
        max_dim = max(32, int(round(self.target_size * scale_factor)))
        scale = max_dim / float(max(img.width, img.height))
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(img.height * scale)))
        resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
        ox = random.randint(0, max(0, self.target_size - nw))
        oy = random.randint(0, max(0, self.target_size - nh))
        canvas.paste(resized, (ox, oy))
        return canvas


def build_transforms(img_size: int):
    train_tf = transforms.Compose([
        UniformContextScaleTransform(img_size, p=0.30),
        transforms.RandomResizedCrop(img_size, scale=(0.45, 1.0), ratio=(0.75, 1.33)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.10),
        transforms.RandomPerspective(distortion_scale=0.12, p=0.25),
        transforms.RandomRotation(degrees=15),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.22, hue=0.05),
        transforms.RandomApply([transforms.GaussianBlur(kernel_size=3, sigma=(0.2, 1.2))], p=0.2),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    eval_tf = transforms.Compose([
        transforms.Lambda(lambda im: letterbox_resize(im, img_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    return train_tf, eval_tf


def evaluate_model(model: nn.Module, loader: DataLoader, device: torch.device):
    model.eval()
    all_logits = []
    all_labels = []
    with torch.no_grad():
        for x, y in loader:
            x = x.to(device)
            logits = model(x)
            all_logits.append(logits.cpu().numpy())
            all_labels.append(y.numpy())
    logits_np = np.concatenate(all_logits, axis=0)
    labels_np = np.concatenate(all_labels, axis=0)
    preds_np = np.argmax(logits_np, axis=1)
    acc = accuracy_score(labels_np, preds_np)
    macro_f1 = f1_score(labels_np, preds_np, average="macro", zero_division=0)
    return acc, macro_f1, logits_np, labels_np


def fit_temperature(val_logits: np.ndarray, val_labels: np.ndarray) -> float:
    logits_t = torch.tensor(val_logits, dtype=torch.float32)
    labels_t = torch.tensor(val_labels, dtype=torch.long)
    log_temp = nn.Parameter(torch.zeros(1))
    optimizer = torch.optim.LBFGS([log_temp], lr=0.05, max_iter=60)
    criterion = nn.CrossEntropyLoss()

    def _closure():
        optimizer.zero_grad()
        temp = torch.exp(log_temp).clamp(0.25, 5.0)
        loss = criterion(logits_t / temp, labels_t)
        loss.backward()
        return loss

    optimizer.step(_closure)
    fitted = float(torch.exp(log_temp).clamp(0.25, 5.0).item())
    return round(fitted, 4)


def softmax_np(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    scaled = logits / max(temperature, 1e-4)
    shifted = scaled - np.max(scaled, axis=1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=1, keepdims=True)


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    confidences = np.max(probs, axis=1)
    predictions = np.argmax(probs, axis=1)
    accuracies = (predictions == labels).astype(np.float32)
    bin_edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(labels)
    for i in range(n_bins):
        mask = (confidences > bin_edges[i]) & (confidences <= bin_edges[i + 1])
        if np.any(mask):
            ece += (np.sum(mask) / n) * abs(np.mean(accuracies[mask]) - np.mean(confidences[mask]))
    return round(float(ece), 4)


def run_onnx_eval(onnx_path: Path, test_loader: DataLoader, temperature: float):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    all_logits = []
    all_labels = []
    for x, y in test_loader:
        out = sess.run(None, {in_name: x.numpy()})[0]
        all_logits.append(out)
        all_labels.append(y.numpy())
    logits_np = np.concatenate(all_logits, axis=0)
    labels_np = np.concatenate(all_labels, axis=0)
    probs = softmax_np(logits_np, temperature=temperature)
    preds = np.argmax(probs, axis=1)
    acc = accuracy_score(labels_np, preds)
    macro_f1 = f1_score(labels_np, preds, average="macro", zero_division=0)
    return acc, macro_f1, logits_np, probs, labels_np, sess, in_name


def save_confusion_matrix(cm: np.ndarray, class_names: List[str], out_path: Path) -> None:
    fig_size = max(10, int(len(class_names) * 0.45))
    fig, ax = plt.subplots(figsize=(fig_size, fig_size))
    im = ax.imshow(cm, interpolation="nearest", cmap=plt.cm.Blues)
    ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set(
        xticks=np.arange(len(class_names)),
        yticks=np.arange(len(class_names)),
        xticklabels=class_names,
        yticklabels=class_names,
        title="EcoCycle Fine-Grained Confusion Matrix (Test Split)",
        ylabel="True Label",
        xlabel="Predicted Label",
    )
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right", rotation_mode="anchor", fontsize=8)
    plt.setp(ax.get_yticklabels(), fontsize=8)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Train and export EcoCycle waste classifier")
    parser.add_argument("--config", default="ml/config.yaml")
    args = parser.parse_args()

    backend_dir = Path(__file__).resolve().parent.parent
    cfg_path = (backend_dir / args.config) if not Path(args.config).is_absolute() else Path(args.config)
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    seed_everything(int(cfg["seed"]))

    processed_dir = backend_dir / cfg["data"]["processed_dir"]
    taxonomy_path = backend_dir / cfg["data"]["taxonomy_path"]
    manifest_path = processed_dir / "manifest.json"

    taxonomy = json.loads(taxonomy_path.read_text(encoding="utf-8"))
    tax_by_fine = {c["fine_class"]: c for c in taxonomy["classes"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    fine_classes = sorted(
        d.name for d in (processed_dir / "train").iterdir() if d.is_dir() and any(d.iterdir())
    )
    class_to_idx = {c: i for i, c in enumerate(fine_classes)}
    num_classes = len(fine_classes)
    logger.info("Training %d fine classes: %s", num_classes, fine_classes)

    img_size = int(cfg["data"]["img_size"])
    train_tf, eval_tf = build_transforms(img_size)
    train_ds = FolderWasteDataset(processed_dir / "train", class_to_idx, transform=train_tf)
    val_ds = FolderWasteDataset(processed_dir / "val", class_to_idx, transform=eval_tf)
    test_ds = FolderWasteDataset(processed_dir / "test", class_to_idx, transform=eval_tf)
    logger.info("Dataset sizes -> train=%d, val=%d, test=%d", len(train_ds), len(val_ds), len(test_ds))

    # Class balancing weights
    label_counts = Counter(lbl for _, lbl in train_ds.samples)
    total_train = len(train_ds)
    class_weights_list = [
        (total_train / (num_classes * max(1, label_counts[i]))) ** 0.5 for i in range(num_classes)
    ]
    sample_weights = [class_weights_list[lbl] for _, lbl in train_ds.samples]
    samples_per_epoch = int(cfg["training"].get("samples_per_epoch") or len(sample_weights))
    sampler = WeightedRandomSampler(sample_weights, num_samples=min(samples_per_epoch, len(sample_weights)), replacement=True)

    batch_size = int(cfg["training"]["batch_size"])
    num_workers = int(cfg["training"].get("num_workers", 0))
    train_loader = DataLoader(train_ds, batch_size=batch_size, sampler=sampler, num_workers=num_workers)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers)

    device = torch.device(
        "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
    )
    logger.info("Training device: %s | Backbone: %s", device, cfg["model"]["backbone"])

    model = timm.create_model(
        cfg["model"]["backbone"],
        pretrained=bool(cfg["model"]["pretrained"]),
        num_classes=num_classes,
        drop_rate=float(cfg["model"]["dropout"]),
    ).to(device)

    weight_tensor = torch.tensor(class_weights_list, dtype=torch.float32, device=device)
    criterion = nn.CrossEntropyLoss(
        weight=weight_tensor if cfg["training"]["use_class_weights"] else None,
        label_smoothing=float(cfg["training"]["label_smoothing"]),
    )

    best_val_f1 = -1.0
    best_state = None

    def _run_epochs(epochs: int, lr: float, stage_name: str):
        nonlocal best_val_f1, best_state
        params = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(params, lr=lr, weight_decay=float(cfg["training"]["weight_decay"]))
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs))
        for ep in range(1, epochs + 1):
            t0 = time.time()
            model.train()
            running_loss = 0.0
            for x, y in train_loader:
                x, y = x.to(device), y.to(device)
                optimizer.zero_grad()
                logits = model(x)
                loss = criterion(logits, y)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(params, 2.0)
                optimizer.step()
                running_loss += loss.item() * x.size(0)
            scheduler.step()
            val_acc, val_f1, _, _ = evaluate_model(model, val_loader, device)
            elapsed = time.time() - t0
            logger.info(
                "[%s Epoch %d/%d] loss=%.4f val_acc=%.4f val_macro_f1=%.4f (%.1fs)",
                stage_name, ep, epochs, running_loss / max(1, len(train_ds)), val_acc, val_f1, elapsed,
            )
            if val_f1 >= best_val_f1:
                best_val_f1 = val_f1
                best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    # Stage 1: freeze backbone, train head
    head_keywords = ("classifier", "fc", "head")
    for name, p in model.named_parameters():
        p.requires_grad = any(k in name for k in head_keywords)
    _run_epochs(int(cfg["training"]["epochs_head"]), float(cfg["training"]["lr_head"]), "Stage1-Head")

    # Stage 2: unfreeze full network on GPU, or top semantic blocks on CPU for efficient fine-tuning
    cpu_prefixes = tuple(cfg["training"].get("cpu_unfreeze_prefixes", []))
    if device.type == "cpu" and cpu_prefixes:
        for name, p in model.named_parameters():
            p.requires_grad = any(k in name for k in cpu_prefixes)
        stage2_name = "Stage2-TopBlocks"
    else:
        for p in model.parameters():
            p.requires_grad = True
        stage2_name = "Stage2-Full"
    _run_epochs(int(cfg["training"]["epochs_full"]), float(cfg["training"]["lr_full"]), stage2_name)

    model.load_state_dict(best_state)
    model.to(torch.device("cpu"))
    model.eval()

    # Temperature calibration on val split
    _, _, val_logits, val_labels = evaluate_model(model, val_loader, torch.device("cpu"))
    ece_before = compute_ece(softmax_np(val_logits, temperature=1.0), val_labels)
    temperature = fit_temperature(val_logits, val_labels)
    ece_after = compute_ece(softmax_np(val_logits, temperature=temperature), val_labels)
    logger.info("Fitted temperature=%.4f | Val ECE: %.4f -> %.4f", temperature, ece_before, ece_after)

    # Export to ONNX (opset >= 17, self-contained)
    onnx_path = backend_dir / cfg["export"]["onnx_path"]
    onnx_path.parent.mkdir(parents=True, exist_ok=True)
    dummy = torch.randn(1, 3, img_size, img_size, dtype=torch.float32)

    export_kwargs = dict(
        export_params=True,
        opset_version=int(cfg["export"]["opset_version"]),
        do_constant_folding=True,
        input_names=["input"],
        output_names=["output"],
        dynamic_axes={"input": {0: "batch_size"}, "output": {0: "batch_size"}},
    )
    try:
        torch.onnx.export(model, dummy, str(onnx_path), dynamo=False, **export_kwargs)
    except TypeError:
        torch.onnx.export(model, dummy, str(onnx_path), **export_kwargs)

    # Verify PyTorch vs ONNX numerical parity
    with torch.no_grad():
        pt_out = model(dummy).numpy()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    ort_sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    ort_out = ort_sess.run(None, {"input": dummy.numpy()})[0]
    max_diff = float(np.max(np.abs(pt_out - ort_out)))
    logger.info("ONNX exported -> %s (%.2f MB) | max_abs_diff=%.6e", onnx_path, onnx_path.stat().st_size / 1e6, max_diff)
    assert max_diff < 1e-4, f"ONNX parity check failed: max_diff={max_diff}"

    # Evaluate FP32 ONNX on held-out test set
    fp32_acc, fp32_f1, test_logits, test_probs, test_labels, sess, in_name = run_onnx_eval(
        onnx_path, test_loader, temperature
    )

    # Check INT8 quantization if requested and beneficial
    quantized_applied = False
    if cfg["export"].get("quantize_int8_if_beneficial", False):
        try:
            from onnxruntime.quantization import QuantType, quantize_dynamic
            int8_path = onnx_path.with_suffix(".int8.onnx")
            quantize_dynamic(str(onnx_path), str(int8_path), weight_type=QuantType.QUInt8)
            q_acc, q_f1, q_logits, q_probs, _, _, _ = run_onnx_eval(int8_path, test_loader, temperature)
            fp32_mb = onnx_path.stat().st_size / 1e6
            q_mb = int8_path.stat().st_size / 1e6
            acc_drop = (fp32_acc - q_acc) * 100.0
            logger.info("INT8 check: %.2f MB (vs %.2f MB FP32), acc=%.4f (drop=%.2f pts)", q_mb, fp32_mb, q_acc, acc_drop)
            if acc_drop < 1.0 and q_mb <= float(cfg["export"]["max_model_size_mb"]):
                shutil_replace = True
                int8_path.replace(onnx_path)
                fp32_acc, fp32_f1, test_logits, test_probs = q_acc, q_f1, q_logits, q_probs
                quantized_applied = True
                logger.info("Adopted INT8 ONNX model (%.2f MB)", onnx_path.stat().st_size / 1e6)
            else:
                int8_path.unlink(missing_ok=True)
        except Exception as q_exc:
            logger.warning("INT8 quantization skipped: %s", q_exc)

    final_size_mb = round(onnx_path.stat().st_size / (1024 * 1024), 2)
    assert final_size_mb <= float(cfg["export"]["max_model_size_mb"]), f"Model exceeds size budget: {final_size_mb} MB"

    # Reload final session for latency & full metrics
    test_acc, test_macro_f1, test_logits, test_probs, test_labels, sess, in_name = run_onnx_eval(
        onnx_path, test_loader, temperature
    )
    preds = np.argmax(test_probs, axis=1)
    top3_idx = np.argsort(-test_probs, axis=1)[:, :3]
    top3_acc = float(np.mean([test_labels[i] in top3_idx[i] for i in range(len(test_labels))]))
    test_ece = compute_ece(test_probs, test_labels)

    # Top-level 8-category roll-up evaluation
    fine_to_top = [tax_by_fine[c]["top_level_category"] for c in fine_classes]
    true_top = [fine_to_top[i] for i in test_labels]
    pred_top = [fine_to_top[i] for i in preds]
    top_level_acc = accuracy_score(true_top, pred_top)
    top_cats = sorted(set(true_top) | set(pred_top))
    top_report_dict = classification_report(true_top, pred_top, labels=top_cats, output_dict=True, zero_division=0)

    # CPU single-image latency benchmark (50 warm runs)
    sample_x = np.random.randn(1, 3, img_size, img_size).astype(np.float32)
    for _ in range(5):
        sess.run(None, {in_name: sample_x})
    latencies_ms = []
    for _ in range(50):
        t0 = time.perf_counter()
        sess.run(None, {in_name: sample_x})
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
    mean_latency_ms = round(float(np.mean(latencies_ms)), 2)
    p95_latency_ms = round(float(np.percentile(latencies_ms, 95)), 2)

    # Confusion matrix image
    cm = confusion_matrix(test_labels, preds, labels=list(range(num_classes)))
    cm_path = backend_dir / cfg["export"]["confusion_matrix_path"]
    save_confusion_matrix(cm, fine_classes, cm_path)

    # Fine-grained per-class report
    fine_report_dict = classification_report(
        test_labels, preds, target_names=fine_classes, output_dict=True, zero_division=0
    )

    # 15 worst failure cases (highest confidence incorrect predictions)
    failures = []
    for idx, (sample_path, true_idx) in enumerate(test_ds.samples):
        pred_idx = int(preds[idx])
        if pred_idx != true_idx:
            failures.append({
                "file": str(sample_path.relative_to(processed_dir)),
                "true_class": fine_classes[true_idx],
                "pred_class": fine_classes[pred_idx],
                "confidence": round(float(test_probs[idx, pred_idx]), 4),
            })
    failures.sort(key=lambda r: r["confidence"], reverse=True)
    worst_15 = failures[:15]

    # Save model_card.json
    model_version = cfg["export"]["model_version"]
    model_card = {
        "model_version": model_version,
        "backbone": cfg["model"]["backbone"],
        "quantized_int8": quantized_applied,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input_size": img_size,
        "normalization": {"mean": IMAGENET_MEAN, "std": IMAGENET_STD},
        "temperature": temperature,
        "num_classes": num_classes,
        "classes": fine_classes,
        "dataset_manifest_sha256": manifest.get("manifest_sha256"),
        "dataset_splits": {"train": len(train_ds), "val": len(val_ds), "test": len(test_ds)},
        "model_size_mb": final_size_mb,
        "onnx_pytorch_max_diff": round(max_diff, 8),
        "metrics": {
            "fine_top1_accuracy": round(float(test_acc), 4),
            "fine_top3_accuracy": round(top3_acc, 4),
            "fine_macro_f1": round(float(test_macro_f1), 4),
            "top_level_8cat_accuracy": round(float(top_level_acc), 4),
            "top_level_macro_f1": round(float(top_report_dict["macro avg"]["f1-score"]), 4),
            "hazardous_recall": round(float(top_report_dict.get("Hazardous", {}).get("recall", 0.0)), 4),
            "ewaste_recall": round(float(top_report_dict.get("E-Waste", {}).get("recall", 0.0)), 4),
            "ece_test": test_ece,
            "ece_val_before_temp": ece_before,
            "ece_val_after_temp": ece_after,
            "cpu_latency_mean_ms": mean_latency_ms,
            "cpu_latency_p95_ms": p95_latency_ms,
        },
    }
    card_path = backend_dir / cfg["export"]["model_card_path"]
    card_path.write_text(json.dumps(model_card, indent=2), encoding="utf-8")

    # Write EVAL.md
    eval_lines = [
        "# EcoCycle Waste Classifier Evaluation Report",
        "",
        f"- **Model Version:** `{model_version}`",
        f"- **Backbone:** `{cfg['model']['backbone']}` ({'INT8 Quantized' if quantized_applied else 'FP32'})",
        f"- **ONNX Size:** `{final_size_mb} MB` (limit `<= 30 MB`)",
        f"- **ONNX vs PyTorch Max Abs Diff:** `{max_diff:.2e}`",
        f"- **Dataset Manifest SHA256:** `{manifest.get('manifest_sha256')}`",
        f"- **Splits:** train={len(train_ds)}, val={len(val_ds)}, test={len(test_ds)} across {num_classes} fine classes",
        f"- **Calibrated Temperature:** `{temperature}` (Val ECE `{ece_before}` -> `{ece_after}`)",
        "",
        "## Headline Test Metrics",
        "",
        "| Metric | Value | Target |",
        "| --- | --- | --- |",
        f"| Fine-Grained Top-1 Accuracy | **{test_acc * 100:.2f}%** | >= 90.0% |",
        f"| Fine-Grained Top-3 Accuracy | **{top3_acc * 100:.2f}%** | — |",
        f"| Fine-Grained Macro-F1 | **{test_macro_f1:.4f}** | >= 0.88 |",
        f"| Top-Level 8-Category Accuracy | **{top_level_acc * 100:.2f}%** | >= 90.0% |",
        f"| Top-Level 8-Category Macro-F1 | **{top_report_dict['macro avg']['f1-score']:.4f}** | >= 0.88 |",
        f"| Hazardous Category Recall | **{top_report_dict.get('Hazardous', {}).get('recall', 0.0) * 100:.2f}%** | >= 95.0% |",
        f"| E-Waste Category Recall | **{top_report_dict.get('E-Waste', {}).get('recall', 0.0) * 100:.2f}%** | >= 95.0% |",
        f"| Test ECE (Calibrated) | **{test_ece:.4f}** | < 0.05 |",
        f"| CPU Latency (mean / p95) | **{mean_latency_ms} ms / {p95_latency_ms} ms** | <= 400 ms |",
        "",
        "## Top-Level 8-Category Metrics",
        "",
        "| Category | Precision | Recall | F1 | Support |",
        "| --- | --- | --- | --- | --- |",
    ]
    for cat in top_cats:
        st = top_report_dict.get(cat, {})
        eval_lines.append(
            f"| {cat} | {st.get('precision', 0):.3f} | {st.get('recall', 0):.3f} | {st.get('f1-score', 0):.3f} | {int(st.get('support', 0))} |"
        )

    eval_lines.extend([
        "",
        "## Per-Fine-Class Precision & Recall",
        "",
        "| Fine Class | Top Category | Precision | Recall | F1 | Support |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for fc in fine_classes:
        st = fine_report_dict.get(fc, {})
        eval_lines.append(
            f"| `{fc}` | {tax_by_fine[fc]['top_level_category']} | {st.get('precision', 0):.3f} | {st.get('recall', 0):.3f} | {st.get('f1-score', 0):.3f} | {int(st.get('support', 0))} |"
        )

    eval_lines.extend([
        "",
        "## Confusion Matrix",
        "",
        "![Confusion Matrix](confusion_matrix.png)",
        "",
        "## Top 15 Highest-Confidence Failure Cases",
        "",
        "| Image | True Class | Predicted Class | Confidence |",
        "| --- | --- | --- | --- |",
    ])
    for fail in worst_15:
        eval_lines.append(
            f"| `{fail['file']}` | `{fail['true_class']}` | `{fail['pred_class']}` | {fail['confidence']:.3f} |"
        )

    eval_path = backend_dir / cfg["export"]["eval_report_path"]
    eval_path.write_text("\n".join(eval_lines) + "\n", encoding="utf-8")
    logger.info("Evaluation report written -> %s", eval_path)


if __name__ == "__main__":
    main()
