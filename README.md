# Smart AI Assistant for Waste Disposal Guidance (EcoCycle)

A full-stack web application helping citizens and municipal authorities identify, segregate, report, and manage solid waste responsibly using a fine-tuned ONNX waste classifier, an India BBMP-aligned disposal knowledge base, and an administrative dispatch & analytics suite.

---

## 1. Project Overview

**EcoCycle** bridges citizens and municipal sanitation operations:
- **Citizens** upload or snap photos of waste items. A fine-tuned `MobileNetV3-Large` ONNX classifier identifies both the fine-grained item class (~30–40 classes) and top-level stream (`Organic`, `Plastic`, `Paper`, `Glass`, `Metal`, `E-Waste`, `Hazardous`, `Other`), applies calibrated confidence + safety warnings, enriches guidance with India BBMP bin placement (`Wet`, `Dry Recyclable`, `Sanitary`, `E-Waste`, `Hazardous`, `Reject-to-Landfill`), allows searching a **333-item** disposal knowledge base without a photo, lets citizens flag misclassifications for retraining, and supports GPS-pinned pickup requests.
- **Municipal Administrators** sign in at `#admin-login` to access a dedicated Operations Suite: Overview KPIs & charts, Collection Requests dispatch queue with strict state transitions + CSV export, Waste Reports audit, real OpenStreetMap Geospatial Map (Leaflet), Waste & Feedback Analytics, User Role/Activation governance, Feedback review & export, and an immutable Audit Log.

---

## 2. Features

- **Fine-Tuned ONNX Waste Classifier**: Trained on merged public waste datasets (TrashNet, Garbage-12, TrashBox, TACO) using `timm` (`mobilenetv3_large_100`), calibrated with validation temperature scaling, Test-Time Augmentation (TTA), top-3 alternatives, margin/confidence gating to `Other`, and a mandatory `>= 0.30` hazardous/e-waste safety warning.
- **India BBMP-Aligned Taxonomy & Knowledge Base**: Canonical [`taxonomy.json`](backend/app/models_ml/taxonomy.json) and 333-item [`item_knowledge_base.json`](backend/app/data/item_knowledge_base.json) powering `GET /api/waste/search?q=`.
- **Human-in-the-Loop Feedback**: Citizens submit corrections via `POST /api/waste/reports/{id}/feedback`; admins approve/reject and export training folders via [`backend/ml/export_feedback.py`](backend/ml/export_feedback.py).
- **Real-Time Request Lifecycle**: `Submitted` -> `Accepted` -> `Scheduled` -> `Collected` -> `Completed` (or `Rejected` with required reason).
- **Security Hardening**: Production `JWT_SECRET_KEY` startup guard, `slowapi` login rate limiting (`5/minute`), active-account enforcement, sanitized HTTP 500 responses, security headers, strict CORS, and multi-stage non-root Docker build.
- **Verity Design Language UI**: Deep Navy, Warm Cream, and Coral glassmorphism UI with restrained Eco Green semantic tokens and a custom SVG Coral Eco-Bot mascot.

---

## 3. Architecture

```
├── src/                          # React 18 + Vite Frontend (Verity UI)
│   ├── styles/                   # Modular CSS tokens, base, layout, components, pages, admin
│   ├── components/
│   │   ├── ui/                   # Reusable component kit + SVG Coral Mascot
│   │   ├── admin/                # 8 Admin pages + collapsible AdminLayout
│   │   └── ...                   # Citizen pages (Scanner, ReportWaste w/ Leaflet, MyReports, LearnRecycle)
│   └── services/api.js           # Centralized API client
├── backend/                      # FastAPI + SQLAlchemy + Alembic Backend
│   ├── app/
│   │   ├── models_ml/            # taxonomy.json, waste_classifier.onnx, model_card.json
│   │   ├── data/                 # item_knowledge_base.json (333 items)
│   │   ├── models/               # User, WasteReport, CollectionRequest, ClassificationFeedback, AdminAuditLog, ItemKnowledgeBase
│   │   ├── routers/              # health, auth, waste, collection, admin_collection, admin
│   │   └── services/             # ONNX classifier, knowledge_base, recycling/disposal guidance, storage
│   ├── ml/                       # prepare_data.py, train.py, train_colab.ipynb, export_feedback.py, EVAL.md
│   ├── alembic/                  # SQLite + PostgreSQL schema & data migrations
│   └── tests/                    # Automated Pytest suite (isolated SQLite test DB)
├── .github/workflows/ci.yml      # GitHub Actions (Alembic + Pytest + ESLint + Vite Build)
├── docker-compose.yml            # PostgreSQL + FastAPI container orchestration
└── render.yaml                   # Render deployment blueprint
```

---

## 4. Quick Setup (Local Development)

### Backend Setup
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit backend/.env to set JWT_SECRET_KEY, ADMIN_EMAIL, and a strong ADMIN_PASSWORD

alembic upgrade head
python -m app.seed_admin
uvicorn app.main:app --reload --port 8000 --host 127.0.0.1
```

### Frontend Setup
```bash
npm install
cp .env.example .env   # Set VITE_API_URL=http://localhost:8000
npm run dev
```

Visit `http://localhost:5173` (or `:3000`) for Citizen access and `#admin-login` for Administrator sign-in.

---

## 5. Environment Variables

Configure in `backend/.env` (never commit real secrets or passwords):

| Variable | Description |
|---|---|
| `ENVIRONMENT` | `development`, `test`, or `production` (production refuses weak/placeholder `JWT_SECRET_KEY`) |
| `DATABASE_URL` | SQLite (`sqlite:///./waste_management.db`) or PostgreSQL (`postgresql://...`) |
| `JWT_SECRET_KEY` | 32+ char cryptographic secret (`openssl rand -hex 32`) |
| `ADMIN_EMAIL` | Admin email used by `python -m app.seed_admin` |
| `ADMIN_PASSWORD` | Strong password (>= 10 chars, mixed case, digit, symbol) for `seed_admin` |
| `AI_MODEL_PATH` | Path to ONNX model (`app/models_ml/waste_classifier.onnx`) |
| `AI_CONFIDENCE_THRESHOLD` | Minimum calibrated probability before routing to `Other` (`0.60`) |
| `ENABLE_CLIP_VERIFIER` | Optional zero-shot verifier (`false` by default for free-tier RAM limits) |

---

## 6. AI Model & Retraining

The trained ONNX model (`backend/app/models_ml/waste_classifier.onnx`) loads automatically at startup (`GET /api/health` exposes `model_loaded` and `model_version`). If missing, `DevelopmentWasteClassifier` logs an `ERROR` and safely returns `Other` (`model unavailable`) instead of guessing.

To prepare datasets and retrain locally or on Google Colab:
```bash
cd backend
python3 -m venv ml/.venv && source ml/.venv/bin/activate
pip install -r requirements-dev.txt
python ml/prepare_data.py --output-dir ml/data/processed --augment-clutter
python ml/train.py --config ml/config.yaml
```
See [`backend/ml/README.md`](backend/ml/README.md) and [`backend/ml/EVAL.md`](backend/ml/EVAL.md) for dataset licenses, metrics, and feedback export instructions.

---

## 7. Testing & CI

```bash
# Backend test suite (81 tests across auth, RBAC, migrations, admin API, and real ONNX inference)
cd backend && source .venv/bin/activate && pytest -v

# Frontend lint & build
npm run lint
npm run build
```

---

## 8. Deployment

- **Docker Compose**: Set `POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD` in your environment, then run `docker compose up --build -d`.
- **Render**: Use [`render.yaml`](render.yaml) (runs `pip install -r requirements.txt && alembic upgrade head` and starts Uvicorn; configure `ADMIN_EMAIL`/`ADMIN_PASSWORD` in Render dashboard if running `python -m app.seed_admin`).
