# Smart AI Assistant for Waste Disposal Guidance (EcoCycle)

A full-stack web application helping citizens and municipal authorities identify, segregate, report, and manage solid waste responsibly using **Google Gemini Vision API** (`google-genai`) paired with EcoCycle's canonical taxonomy, a 333-item India BBMP-aligned disposal knowledge base, and an administrative dispatch & analytics suite.

---

## 1. Project Overview

**EcoCycle** bridges citizens and municipal sanitation operations:
- **Citizens** upload or snap photos of waste items. **Gemini Vision** identifies the physical object, material, visible condition, multi-object scenes, and hazard cues using structured JSON output. EcoCycle's backend then deterministically maps the object through [`taxonomy.json`](backend/app/models_ml/taxonomy.json) into fine-grained classes and top-level streams (`Organic`, `Plastic`, `Paper`, `Glass`, `Metal`, `E-Waste`, `Hazardous`, `Other`) with India BBMP bin placement (`Wet`, `Dry Recyclable`, `Sanitary`, `E-Waste`, `Hazardous`, `Reject-to-Landfill`), enriches guidance from a **333-item** disposal knowledge base (also searchable by name without a photo), lets citizens flag misclassifications, and supports GPS-pinned pickup requests.
- **Municipal Administrators** sign in at `#admin-login` to access a dedicated Operations Suite: Overview KPIs & charts, Collection Requests dispatch queue with strict state transitions + CSV export, Waste Reports audit, real OpenStreetMap Geospatial Map (Leaflet), Waste & Feedback Analytics, User Role/Activation governance, Feedback review & export, and an immutable Audit Log.

---

## 2. Features

- **Gemini Vision API (`google-genai`) Primary Engine**: Uses structured visual object identification (`gemini-2.5-flash` configurable via `GEMINI_MODEL`) without trusting arbitrary model-reported confidence percentages. Ambiguous, multi-object, or unknown objects fall back safely to `Other` (`Confirmation Required`) and never default to `Organic`. If Gemini is unavailable or rate-limited, `/api/waste/identify` returns HTTP `503` so the UI offers retry without silently falling back to less accurate legacy inference.
- **Pluggable Provider Architecture**: Supports `AI_PROVIDER=gemini` (primary), `onnx` (legacy `MobileNetV3-Large` ONNX engine retained for offline testing & benchmarking), and `development`.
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
│   │   └── services/             # gemini_classifier, waste_classifier (ONNX/provider registry), knowledge_base, guidance, storage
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
# Edit backend/.env to set:
#   JWT_SECRET_KEY, ADMIN_EMAIL, ADMIN_PASSWORD
#   AI_PROVIDER="gemini", GEMINI_API_KEY, GEMINI_MODEL="gemini-2.5-flash"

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
| `AI_PROVIDER` | `gemini` (primary), `onnx` (local comparison), or `development` |
| `GEMINI_API_KEY` | Google AI Studio API key (`https://aistudio.google.com/apikey`) — backend only, NEVER expose in Vite/React |
| `GEMINI_MODEL` | Supported Gemini vision model (`gemini-2.5-flash`) |
| `GEMINI_TIMEOUT_SECONDS` | Request timeout for Gemini Vision calls (`25.0`) |
| `AI_MODEL_PATH` | Path to comparison ONNX model (`app/models_ml/waste_classifier.onnx`) |
| `AI_CONFIDENCE_THRESHOLD` | Minimum calibrated probability for ONNX provider before routing to `Other` (`0.60`) |
| `ENABLE_CLIP_VERIFIER` | Optional zero-shot verifier (`false` by default) |

### Obtaining a Gemini API Key (Google AI Studio)
1. Visit [Google AI Studio](https://aistudio.google.com/apikey) and sign in with your Google account.
2. Click **Create API key** and select or create a Google Cloud project.
3. Copy the generated key into `backend/.env` as `GEMINI_API_KEY=...` (keep `.env` untracked; never put it in `VITE_*` variables).

---

## 6. AI Provider, Taxonomy & Comparison

By default, EcoCycle boots with `AI_PROVIDER=gemini` (`GET /api/health` exposes `provider`, `provider_available`, `configured_model`, and `model_loaded` without leaking secrets). If `GEMINI_API_KEY` is missing or the API is rate-limited/timed out, uploads return HTTP `503` with a retry prompt rather than silently guessing.

The legacy `MobileNetV3-Large` ONNX model ([`backend/app/models_ml/waste_classifier.onnx`](backend/app/models_ml/waste_classifier.onnx)) is retained for offline CI and comparison (`python backend/ml/compare_onnx_vs_gemini.py`). To retrain the local ONNX baseline:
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
# Backend test suite (96 unit/integration tests pass offline; 1 live Gemini smoke test runs if GEMINI_API_KEY is set)
cd backend && source .venv/bin/activate && pytest -v

# Frontend lint & build
npm run lint
npm run build
```

---

## 8. Deployment

- **Docker Compose**: Set `POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD` in your environment, then run `docker compose up --build -d`.
- **Render**: Use [`render.yaml`](render.yaml) (runs `pip install -r requirements.txt && alembic upgrade head` and starts Uvicorn; configure `ADMIN_EMAIL`/`ADMIN_PASSWORD` in Render dashboard if running `python -m app.seed_admin`).
