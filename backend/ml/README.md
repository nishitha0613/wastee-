# EcoCycle ML Training & Dataset Pipeline

This directory contains the reproducible dataset preparation, PyTorch training, temperature calibration, ONNX export, evaluation, and feedback-export scripts for the EcoCycle waste classifier.

---

## Quick Start (Local CPU or GPU)

### 1. Create ML Virtual Environment
Training dependencies (`torch`, `torchvision`, `timm`, `onnx`, `onnxscript`, `scikit-learn`, `matplotlib`) are isolated from production runtime dependencies (`requirements.txt`):

```bash
cd backend
python3 -m venv ml/.venv
source ml/.venv/bin/activate
pip install -r requirements-dev.txt
```

### 2. Prepare Datasets (Download + Merge + Split + Manifest)
`prepare_data.py` downloads reachable public mirrors (TrashNet, Hugging Face 12-class Garbage Classification, TrashBox, TACO) or ingests local zip/folder archives, normalizes labels to `backend/app/models_ml/taxonomy.json`, performs **leakage-free stratified splitting** (75% train / 15% val / 10% test), applies scrape-free synthetic clutter augmentation on `train/` only for minority classes, and saves `backend/ml/data/processed/manifest.json`.

```bash
# Auto-download reachable datasets (or pass local paths if offline)
python ml/prepare_data.py \
  --output-dir ml/data/processed \
  --augment-clutter

# Offline / local zip usage example:
python ml/prepare_data.py \
  --trashnet-zip /path/to/dataset-resized.zip \
  --garbage12-zip /path/to/garbage_classification.zip \
  --trashbox-dir /path/to/TrashBox_train_dataset_subfolders \
  --taco-dir /path/to/TACO/data \
  --output-dir ml/data/processed
```

#### Expected Local Folder Layout (if supplying `--local-dir`)
```
<local-dir>/
  plastic_bottle_pet/
    img_001.jpg
  battery_household/
    batt_001.jpg
  ... (folders named after fine_class keys in app/models_ml/taxonomy.json)
```

#### Manual Dataset Download Commands
```bash
# TrashNet (MIT, ~42 MB)
curl -L -o trashnet.zip https://github.com/garythung/trashnet/raw/master/data/dataset-resized.zip

# Garbage Classification 12-class (HF mirror, ~251 MB)
curl -L -o garbage_classification.zip https://huggingface.co/datasets/UdaraChamidu/Garbage-Classification-with-12-classes/resolve/main/garbage_classification.zip

# TrashBox (MIT/research, sparse clone or zip)
git clone --depth 1 https://github.com/nikhilvenkatkumsetty/TrashBox.git

# TACO (MIT annotations + Flickr images)
git clone --depth 1 https://github.com/pedropro/TACO.git
```

### 3. Train, Calibrate, Export ONNX & Evaluate
```bash
python ml/train.py --config ml/config.yaml
```
This script:
1. Trains a `mobilenetv3_large_100` (or `efficientnet_b0`) backbone in two stages (head warmup -> full fine-tune with lower LR).
2. Uses `WeightedRandomSampler`, class-weighted CrossEntropy with label smoothing, and strong training augmentations.
3. Fits scalar **temperature scaling** on the validation set (`val` split) to calibrate output probabilities.
4. Exports `backend/app/models_ml/waste_classifier.onnx` (opset >= 17, dynamic batch, `1x3x224x224`) and verifies `max(|PyTorch - ONNX|) < 1e-4`.
5. Benchmarks INT8 dynamic quantization (applied only if accuracy drop < 1.0% and ensures final size <= 30 MB).
6. Writes `backend/app/models_ml/model_card.json`, `backend/ml/EVAL.md`, and `backend/ml/confusion_matrix.png`.

### 4. Full-Scale GPU Training (Google Colab)
Open [`train_colab.ipynb`](train_colab.ipynb) in Google Colab (T4/A100 GPU) to run full epochs across all datasets, then download the resulting `waste_classifier.onnx` and `model_card.json` into `backend/app/models_ml/`.

### 5. Retraining from Approved Citizen Feedback
Export citizen corrections approved by admins into a labeled image folder ready to merge with `prepare_data.py --local-dir`:
```bash
python ml/export_feedback.py --output-dir ml/data/feedback_export
```
