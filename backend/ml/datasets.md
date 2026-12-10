# EcoCycle Waste Classification Datasets & Licensing Guide

This document describes the public waste-image datasets, license terms, class mappings into [`taxonomy.json`](../app/models_ml/taxonomy.json), and scrape-free data augmentation strategies used by EcoCycle.

> **Policy**: EcoCycle never scrapes Google Images or unverified copyrighted web galleries. All training data comes from documented public datasets, user-approved feedback exports, or deterministic scrape-free synthetic compositions.

---

## 1. Supported Public Datasets & License Audit

| Dataset | Source / Mirror | Approx. Size | License | Commercial / Redistribution Notes |
| --- | --- | --- | --- | --- |
| **TrashNet** | `garythung/trashnet` (GitHub / Hugging Face `garythung/trashnet`) | ~2,527 images (6 classes) | **MIT License** | Permissive; attribution required in model card/docs. |
| **Garbage Classification (12-class)** | Kaggle `mostafaabla/garbage-classification` / HF mirrors | ~15,150 images (12 classes) | **CC BY-NC-SA 4.0 / CC0** (verify mirror card) | Suitable for research & portfolio models; verify mirror metadata before commercial redistribution. |
| **TrashBox** | GitHub `nikhilvenkatkumsetty/TrashBox` | ~17,785 images (7–25 sub-classes incl. e-waste, medical) | **MIT License** | Permissive; strong coverage of e-waste & medical waste. |
| **TACO** | `pedropro/TACO` (COCO JSON + Flickr URLs) | ~1,500 scenes / ~4,784 object annotations (60 categories) | **MIT License** (annotations); images per-photo CC licenses | Per-object bounding-box cropping (`bbox` + 15% margin) yields realistic cluttered-background samples. Split by `image_id` *before* cropping to avoid leakage. |
| **WaDaBa** | Waste Database (`wadaba.pwsz.krosno.pl`) | ~4,000 plastic resin images (PET, PE-HD, PP, PS) | **Academic / Non-Commercial** | Useful for resin-type verification; exclude from commercial weights unless licensed. |
| **Open Images V7 Subsets** | Google Open Images V7 (`open-images-v7` / FiftyOne) | Subset for targeted gaps (batteries, bulbs, phones, laptops, shoes, tires, paint cans) | **Annotations: CC BY 4.0**; **Images: CC BY 2.0** | Requires attribution; filter strictly for `CC BY` subset if needed. |
| **HuggingFace Garbage / Waste Mirrors** | `yangy50/garbage-classification`, `garythung/trashnet`, `keremberke/garbage-object-detection`, `GIZ/e-waste-dataset-COCO-labels`, `mlnomad/imnet1k_computer_keyboard_keypad` | 2.5k–15k images | CC BY 4.0 / MIT / Open DB | Publicly accessible via HuggingFace without Kaggle API keys. |

---

## 2. Exact Class Mappings to `taxonomy.json` (`fine_class`)

### 2.1 TrashNet (6 classes) -> `taxonomy.json`
| TrashNet Class | `fine_class` | `top_level_category` | `india_bin` |
| --- | --- | --- | --- |
| `cardboard` | `cardboard` | `Paper` | `Dry Recyclable (Blue Bin)` |
| `glass` | `glass_bottle_clear` | `Glass` | `Dry Recyclable (Blue Bin)` |
| `metal` | `aluminium_can` | `Metal` | `Dry Recyclable (Blue Bin)` |
| `paper` | `paper_clean` | `Paper` | `Dry Recyclable (Blue Bin)` |
| `plastic` | `plastic_bottle_pet` | `Plastic` | `Dry Recyclable (Blue Bin)` |
| `trash` | `mixed_unidentifiable` | `Other` | `Reject-to-Landfill` |

### 2.2 Garbage Classification (12-class) -> `taxonomy.json`
| 12-Class Label | `fine_class` | `top_level_category` | `india_bin` |
| --- | --- | --- | --- |
| `battery` | `battery_household` | `Hazardous` | `Hazardous / Special (Black/Drop-off)` |
| `biological` | `food_waste` | `Organic` | `Wet Waste (Green Bin)` |
| `brown-glass` | `glass_bottle_brown` | `Glass` | `Dry Recyclable (Blue Bin)` |
| `cardboard` | `cardboard` | `Paper` | `Dry Recyclable (Blue Bin)` |
| `clothes` | `textile_clothes` | `Other` | `Dry Recyclable (Blue Bin)` |
| `green-glass` | `glass_bottle_green` | `Glass` | `Dry Recyclable (Blue Bin)` |
| `metal` | `steel_can` | `Metal` | `Dry Recyclable (Blue Bin)` |
| `paper` | `paper_clean` | `Paper` | `Dry Recyclable (Blue Bin)` |
| `plastic` | `plastic_bottle_pet` | `Plastic` | `Dry Recyclable (Blue Bin)` |
| `shoes` | `footwear` | `Other` | `Bulky Waste` |
| `trash` | `mixed_unidentifiable` | `Other` | `Reject-to-Landfill` |
| `white-glass` | `glass_bottle_clear` | `Glass` | `Dry Recyclable (Blue Bin)` |

### 2.3 TrashBox -> `taxonomy.json`
| TrashBox Folder / Subclass | `fine_class` | `top_level_category` |
| --- | --- | --- |
| `cardboard` | `cardboard` | `Paper` |
| `e-waste` / `laptop`, `phone`, `keyboard`, `wires` | `phone` / `laptop` / `keyboard_mouse` / `charger_cable` / `small_appliance_ewaste` | `E-Waste` |
| `glass` | `glass_bottle_clear` | `Glass` |
| `medical` / `syringe`, `medicine`, `mask`, `gloves` | `medical_waste` | `Hazardous` |
| `metal` / `beverage cans`, `construction scrap`, `spray cans` | `aluminium_can` / `metal_scrap` / `aerosol_can` | `Metal` / `Hazardous` |
| `paper` / `news paper`, `tetra pak` | `paper_clean` / `newspaper` / `tetra_pack` | `Paper` |
| `plastic` / `plastic bags`, `plastic bottles`, `plastic containers`, `plastic cups` | `plastic_bag_film` / `plastic_bottle_pet` / `plastic_container_hdpe` / `plastic_utensils_cutlery` | `Plastic` |

### 2.4 TACO (COCO Annotations -> Per-Object Cropping)
TACO's 60 COCO categories map directly onto fine classes (`Clear plastic bottle` -> `plastic_bottle_pet`, `Plastic film` -> `plastic_bag_film`, `Crisp packet` -> `plastic_wrapper_multilayer`, `Drink carton` -> `tetra_pack`, `Paper cup` -> `paper_cup_coated`, `Broken glass` -> `glass_broken`, `Aluminium foil` -> `foil`, `Battery` -> `battery_household`, `Foam cup` / `Styrofoam piece` -> `thermocol_styrofoam`, `Cigarette` -> `cigarette_butts`, `Food waste` -> `food_waste`, `Shoe` -> `footwear`, etc.).

**Anti-Leakage Rule for TACO**:
1. Group annotations by `image_id` (source photograph).
2. Assign each `image_id` to `train` (75%), `val` (15%), or `test` (10%) **before** cropping individual bounding boxes.
3. Crop each annotation `bbox = [x, y, w, h]` expanded by `15%` context padding, skipping tiny boxes `< 32x32` px.

### 2.5 WaDaBa & Open Images V7 Gap-Filling
- **WaDaBa**: Map `01-PET` -> `plastic_bottle_pet`, `02-PE-HD` -> `plastic_container_hdpe`, `05-PP` -> `plastic_container_hdpe`, `06-PS` -> `plastic_utensils_cutlery`.
- **Open Images V7**: Download via `fiftyone` or OIDv4 annotations for underrepresented safety-critical classes:
  - `Mobile phone` -> `phone`
  - `Laptop` -> `laptop`
  - `Computer keyboard` / `Computer mouse` -> `keyboard_mouse`
  - `Light bulb` (CFL/LED) -> `bulb_cfl_led`
  - `Battery` -> `battery_household` / `battery_lithium`
  - `Diaper` -> `diaper_sanitary`
  - `Syringe` -> `medical_waste`
  - `Tire` -> `rubber`

---

## 3. Scrape-Free Augmentation & Clutter Synthesis

Because many public waste datasets contain clean white-background studio shots (e.g., TrashNet) while real smartphone uploads feature kitchen counters, outdoor bins, shadows, and multiple materials, `prepare_data.py` and `train.py` apply:
1. **Training-split-only geometric & photometric augmentation**: `RandomResizedCrop`, random horizontal/vertical flip, affine rotation (±25°), perspective warp, Gaussian blur, and `ColorJitter`.
2. **Synthetic Clutter & Background Mixing** (`--augment-clutter` in `prepare_data.py`, applied strictly to `train` split only):
   - Generates realistic textured backgrounds (kitchen tile, granite counter, grass/soil, asphalt, concrete, bin liner) procedurally using PIL/NumPy noise and gradients.
   - Composites foreground training crops or random-erased cutouts onto varied lighting/shadow backgrounds so the classifier learns object shape/texture rather than studio white backgrounds.
3. **Strict Golden-Test Isolation**: `backend/tests/fixtures/images/` is **never** included in training or validation splits; it remains strictly held-out for end-to-end golden regression testing.
