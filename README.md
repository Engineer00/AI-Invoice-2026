# AI Invoice Intelligence (Local)

End-to-end local app for:

- Uploading PDFs (single or multi-page)
- Extracting invoice fields using Gemini VLM with a strict **no-hallucination** policy
- Reviewing/approving invoices in a React dashboard
- Exporting the current invoice list to Excel (backend-generated `.xlsx`)

## Project structure

- `backend/`: FastAPI backend + SQLite + file storage
- `invoice_extractor/`: shared extraction library (`lib.py`)
- `AI Invoice Intelligence Dashboard/`: React (Vite) frontend

## Prerequisites

- Node.js 18+ (for the frontend)
- Python 3.12+ (recommended)

## 1) Configure API key

Create `invoice_extractor/.env`:

```text
GEMINI_API_KEY=your_key_here
```

## 2) Run the backend

```powershell
cd "h:\RAG Latest v1\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Backend: `http://127.0.0.1:8000`

## 3) Run the frontend

```powershell
cd "h:\RAG Latest v1\AI Invoice Intelligence Dashboard"
npm install
npm run dev -- --host 127.0.0.1 --port 3000
```

Frontend: `http://127.0.0.1:3000`

The Vite dev server proxies `/api/*` to the backend.

Notes:
- Max upload size (client-side): **12MB per file**.

## Excel export

From the Invoice list page, click **Export**.

This calls the backend endpoint:

- `GET /api/invoices/export.xlsx`

which downloads a backend-generated `.xlsx`.

## Confidence / scoring (summary)

Two signals exist:

- **Model confidence** (`model_avg_confidence`, 0..1): self-reported average across field confidences.
- **System confidence** (`system_confidence`, 0..1): conservative score after gating + validations.

Recommended display: **system first**, fallback to model only when system is missing.

Field-level “low confidence”:

- If a **mandatory** field confidence \< **0.7**, the value is forced to **null** (no guessing).

## Clean reset (wipe DB and uploads)

1. Stop the backend
2. Delete:
   - `backend/data/app.db`
   - `backend/storage/*.pdf`
3. Start the backend again

## Deployment (Cloudflare Pages + Railway / Render)

This repo is split into:

- **Frontend**: `AI Invoice Intelligence Dashboard/` (static build)
- **Backend**: `backend/` (FastAPI)

### Frontend (Railway)

1. In your Railway project dashboard, click **+ New** → **GitHub Repo**
2. Select repo **Engineer00/AI-Invoice-2026**
3. Under **Settings** → **Source**:
   - **Root Directory**: `AI Invoice Intelligence Dashboard`
4. Under **Variables**, add:
   - `VITE_API_BASE_URL` = `https://ai-invoice-2026-production.up.railway.app` *(your backend URL, NOT the frontend; no trailing slash)*
5. **Settings** → **Networking** → **Generate Domain**

The frontend Dockerfile builds the React app and serves it. Each service gets its own URL.

### Frontend (Cloudflare Pages / Vercel)

- **Build command**: `npm run build`
- **Output directory**: `build`
- **Root directory**: `AI Invoice Intelligence Dashboard`
- Env: `VITE_API_BASE_URL=https://<your-backend-domain>`

### Backend (Railway)

1. Create a new project on [Railway](https://railway.app) → **New Service from GitHub**
2. Select this repo. **Leave Root Directory empty** (repo root required for `invoice_extractor` import)
3. Add environment variable: `GEMINI_API_KEY` (copy from your `invoice_extractor/.env`)
4. Generate a public domain in **Settings** → **Networking** → **Generate Domain**

Config: `railway.toml` and `nixpacks.toml` at repo root handle build and start automatically.

### Backend (Render)

- **Start command**:

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

- **Environment variables**:
  - `GEMINI_API_KEY=...`

### Storage note (important)

The backend stores:

- SQLite DB: `backend/data/app.db`
- Uploaded PDFs: `backend/storage/*.pdf`

For production reliability, plan to move PDFs to object storage (e.g. Cloudflare R2) and/or migrate DB to a managed database (Postgres).


## Hosting on Vercel (public demo)

The front end and the backend run in one Vercel project (`ai-invoice-checker`):

- `vercel.json` builds the React app and sends every `/api/...` request to `api/index.py`, which loads the FastAPI app.
- Data lives in Neon Postgres when `DATABASE_URL` (or `POSTGRES_URL`) is set; locally, without it, the backend uses SQLite as before. Uploaded PDFs are stored in the database.
- On Vercel an upload is processed inside the upload request (a function stops once it replies), so uploads are limited to 5 pages and 4 MB.

Environment variables:

| Name | Purpose |
|---|---|
| `DATABASE_URL` | Neon connection string (added by the Vercel Neon integration) |
| `GEMINI_API_KEY` | Google AI Studio key |
| `GEMINI_MODEL` | Optional, default `gemini-3.5-flash`. Change it when Google retires a model. |
| `DEMO_SEED` | `0` turns off the 10 sample invoices |
| `DEMO_RESET_HOURS` | Wipes uploads and reloads the samples every N hours (default 24 on Vercel, 0 locally) |
| `MAX_UPLOAD_PAGES`, `MAX_UPLOAD_BYTES` | Upload limits (default 5 pages, 4 MB) |

Sample invoices: `backend/demo_seed/pdfs/`, drawn by `backend/demo_seed/make_sample_pdfs.py` from the data in `backend/app/demo_seed.py`. All companies and numbers are fictional; "Jalal Sons" is a dummy buyer name.

### How invoices are checked

- Handwritten values are read and used like printed ones when they are legible. A printed figure that is crossed out and corrected by hand is replaced by the handwritten correction, and the field notes it.
- The money must add up: excluding value + sales tax = including value, and the net payable must equal including value + advance tax minus discount, return and incentive (any common combination). If not, the invoice goes to review.
- A value of 0 (no discount, no return) is a real value, not a missing one.
- Unreadable values are left empty instead of guessed, and the invoice is flagged for a rescan.
