# Smart Waste Management Backend API

FastAPI backend service for **EcoCycle** ("Smart AI Assistant for Waste Disposal Guidance").

---

## Tech Stack

- **Python** (>= 3.10)
- **FastAPI** + **Uvicorn**
- **SQLAlchemy 2.x** + **Alembic** (SQLite & PostgreSQL compatible)
- **MobileCLIP2-S0 Vision ONNX (`AI_PROVIDER="clip"`)** — Primary offline local zero-shot waste classifier (`clip_vision_s0.onnx` + `clip_text_embeddings.npy`, runtime requires only `onnxruntime`, `numpy`, `Pillow`)
- **Google Gen AI SDK (`google-genai`)** — Optional cloud provider (`AI_PROVIDER="gemini"`) preserved for comparison
- **Legacy ONNX (`waste_classifier.onnx`)** — Retained as pluggable `AI_PROVIDER="onnx"` comparison baseline
- **slowapi** (rate limiting on authentication)
- **bcrypt** + **PyJWT** (salted password hashing + HS256 JWTs)
- **pytest** (isolated SQLite test suite)

---

## Environment Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Optional: install dev/ML training tools (pytest, torch, timm, onnx, scikit-learn)
pip install -r requirements-dev.txt

cp .env.example .env
# Populate JWT_SECRET_KEY, ADMIN_EMAIL, and strong ADMIN_PASSWORD in .env
# Default AI_PROVIDER="clip" runs 100% offline with zero API keys required.

alembic upgrade head
python -m app.seed_admin
uvicorn app.main:app --reload --port 8000 --host 127.0.0.1
```

---

## Running Tests & Migrations

```bash
# Verify Alembic migrations up and down on a fresh SQLite DB
DATABASE_URL=sqlite:///./check_mig.db alembic upgrade head
DATABASE_URL=sqlite:///./check_mig.db alembic downgrade -1
DATABASE_URL=sqlite:///./check_mig.db alembic upgrade head
rm -f check_mig.db

# Run complete backend pytest suite
pytest -v
```

---

## Key API Groups (`/api`)

- **Health**: `GET /api/health` (`provider`, `provider_available`, `configured_model`, `model_loaded`, `model_version`, `taxonomy_classes`, `kb_items`)
- **Auth**: `POST /api/auth/register`, `POST /api/auth/login` (rate-limited `5/min`), `POST /api/auth/change-password`, `GET /api/auth/me`
- **Waste & Knowledge Base**: `POST /api/waste/identify`, `GET /api/waste/search?q=`, `GET /api/waste/taxonomy`, `POST /api/waste/reports/{id}/feedback`, `GET/DELETE /api/waste/reports`
- **Citizen Collection**: `POST/GET/DELETE /api/collection-requests` (supports optional `lat`/`lng`)
- **Admin Operations (`/api/admin/*`)**:
  - `GET /overview`
  - `GET /analytics/waste-by-category`, `/trend?period=7d|30d|90d`, `/top-locations`, `/status-funnel`
  - `GET/PATCH /collection-requests/*`, `GET /collection-requests/export.csv`
  - `GET/DELETE /waste-reports/*`
  - `GET/PATCH /users/*`
  - `GET/PATCH /feedback/*`, `GET /feedback/export`
  - `GET /audit-log`
