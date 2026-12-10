# EcoCycle Waste Classifier Evaluation Report

- **Model Version:** `ecocycle-mv3-v2.0.0`
- **Backbone:** `mobilenetv3_large_100` (FP32)
- **ONNX Size:** `16.09 MB` (limit `<= 30 MB`)
- **ONNX vs PyTorch Max Abs Diff:** `1.53e-05`
- **Dataset Manifest SHA256:** `6adf982a635b960f3f17c3cb92bec0cead81ba6a400c71e6c4c6c5391d5b8fdf`
- **Splits:** train=3732, val=712, test=480 across 15 fine classes
- **Calibrated Temperature:** `0.8632` (Val ECE `0.0405` -> `0.0334`)

## Headline Test Metrics

| Metric | Value | Target |
| --- | --- | --- |
| Fine-Grained Top-1 Accuracy | **88.33%** | >= 90.0% |
| Fine-Grained Top-3 Accuracy | **97.08%** | — |
| Fine-Grained Macro-F1 | **0.8890** | >= 0.88 |
| Top-Level 8-Category Accuracy | **89.79%** | >= 90.0% |
| Top-Level 8-Category Macro-F1 | **0.8794** | >= 0.88 |
| Hazardous Category Recall | **94.12%** | >= 95.0% |
| E-Waste Category Recall | **95.65%** | >= 95.0% |
| Test ECE (Calibrated) | **0.0198** | < 0.05 |
| CPU Latency (mean / p95) | **4.84 ms / 7.46 ms** | <= 400 ms |

## Top-Level 8-Category Metrics

| Category | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| E-Waste | 0.985 | 0.957 | 0.971 | 69 |
| Glass | 0.903 | 0.912 | 0.907 | 102 |
| Hazardous | 0.889 | 0.941 | 0.914 | 34 |
| Metal | 0.707 | 0.853 | 0.773 | 34 |
| Organic | 0.968 | 0.882 | 0.923 | 34 |
| Other | 0.931 | 0.922 | 0.926 | 102 |
| Paper | 0.901 | 0.901 | 0.901 | 71 |
| Plastic | 0.767 | 0.676 | 0.719 | 34 |

## Per-Fine-Class Precision & Recall

| Fine Class | Top Category | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- | --- |
| `aluminium_can` | Metal | 0.707 | 0.853 | 0.773 | 34 |
| `battery_household` | Hazardous | 0.889 | 0.941 | 0.914 | 34 |
| `cardboard` | Paper | 0.912 | 0.912 | 0.912 | 34 |
| `food_waste` | Organic | 0.968 | 0.882 | 0.923 | 34 |
| `footwear` | Other | 0.892 | 0.971 | 0.930 | 34 |
| `glass_bottle_brown` | Glass | 0.886 | 0.912 | 0.899 | 34 |
| `glass_bottle_clear` | Glass | 0.794 | 0.794 | 0.794 | 34 |
| `glass_bottle_green` | Glass | 0.971 | 0.971 | 0.971 | 34 |
| `keyboard_mouse` | E-Waste | 0.967 | 0.906 | 0.935 | 32 |
| `laptop` | E-Waste | 1.000 | 0.957 | 0.978 | 23 |
| `mixed_unidentifiable` | Other | 0.844 | 0.794 | 0.818 | 34 |
| `paper_clean` | Paper | 0.865 | 0.865 | 0.865 | 37 |
| `plastic_bottle_pet` | Plastic | 0.767 | 0.676 | 0.719 | 34 |
| `small_appliance_ewaste` | E-Waste | 0.933 | 1.000 | 0.966 | 14 |
| `textile_clothes` | Other | 0.969 | 0.912 | 0.939 | 34 |

## Confusion Matrix

![Confusion Matrix](confusion_matrix.png)

## Top 15 Highest-Confidence Failure Cases

| Image | True Class | Predicted Class | Confidence |
| --- | --- | --- | --- |
| `test/plastic_bottle_pet/garbage12_00024_6fc6c377.jpg` | `plastic_bottle_pet` | `aluminium_can` | 0.998 |
| `test/glass_bottle_brown/garbage12_00025_ca58cbba.jpg` | `glass_bottle_brown` | `aluminium_can` | 0.971 |
| `test/paper_clean/keremberke_gc3_00003_08d25d46.jpg` | `paper_clean` | `aluminium_can` | 0.939 |
| `test/food_waste/garbage12_00020_72c84004.jpg` | `food_waste` | `plastic_bottle_pet` | 0.930 |
| `test/glass_bottle_clear/garbage12_00017_641007f9.jpg` | `glass_bottle_clear` | `aluminium_can` | 0.929 |
| `test/plastic_bottle_pet/keremberke_gc3_00021_01aeaa29.jpg` | `plastic_bottle_pet` | `glass_bottle_clear` | 0.911 |
| `test/footwear/garbage12_00006_7d66018b.jpg` | `footwear` | `mixed_unidentifiable` | 0.908 |
| `test/glass_bottle_clear/trashnet_00018_990e7a2c.jpg` | `glass_bottle_clear` | `plastic_bottle_pet` | 0.901 |
| `test/paper_clean/keremberke_gc3_00004_3423d3ef.jpg` | `paper_clean` | `aluminium_can` | 0.898 |
| `test/plastic_bottle_pet/trashnet_00001_4865f8be.jpg` | `plastic_bottle_pet` | `aluminium_can` | 0.882 |
| `test/textile_clothes/garbage12_00020_1cba66b1.jpg` | `textile_clothes` | `footwear` | 0.875 |
| `test/mixed_unidentifiable/garbage12_00025_0dcc994e.jpg` | `mixed_unidentifiable` | `paper_clean` | 0.871 |
| `test/aluminium_can/garbage12_00033_6fa15874.jpg` | `aluminium_can` | `battery_household` | 0.857 |
| `test/glass_bottle_brown/garbage12_00010_d5172918.jpg` | `glass_bottle_brown` | `footwear` | 0.845 |
| `test/mixed_unidentifiable/trashnet_00012_f52d65ce.jpg` | `mixed_unidentifiable` | `aluminium_can` | 0.833 |
