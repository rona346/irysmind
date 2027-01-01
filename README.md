# IrysMind — Stateful AI Research Swarm

## Hackathon Submission

- **Event:** Irys AI Olympiad 2026–27
- **Track:** Track 2 — Open-Source Engineering & Building
- **Launchpad:** Stateful Swarms
- **Project:** IrysMind — Stateful AI Research Swarm
- **Live Demo:** https://irysmind-1080711779427.asia-south1.run.app

### Problem Statement

Conventional AI document summaries often flatten multi-document evidence into a single narrative, dropping exact source provenance and overlooking conflicting figures, dates, or obligations across clauses. IrysMind addresses this by keeping extracted claims, verbatim quote checks, page-level references, and direct contradiction relationships structured and inspectable alongside the executive summary.

IrysMind is a full-stack AI research workspace built on top of the **Stateful Swarms** (`irys-stateful-swarms`) document analysis engine. It lets you upload PDF, DOCX, and XLSX source documents, run structured multi-document research, inspect source provenance and contradictions side by side, browse saved session history, and export printable PDF reports.

> **Attribution:** IrysMind builds on the original `irys-stateful-swarms` repository in `src/`. Upstream benchmark results and whitepaper figures belong to the original Stateful Swarms project and are **not** IrysMind evaluation results.

---

## Features

- **Research Session Management:** Create isolated sessions persisted atomically on disk (`session.json`, `result.json`, and `runs/<timestamp>_<id>.json`, capped at 20 runs per session).
- **Document Upload & Ingestion:** Multi-file upload for `.pdf`, `.docx`, and `.xlsx` (15 MB per-file limit, extension allowlist, magic-byte signature validation, collision-safe filenames). Reuses `src/ingestion/`.
- **Two Research Modes:**
  - **Lightweight Mode (Demo default):** Single structured LLM call with bounded excerpts (`6,000` chars/doc, `18,000` chars total), prompt-injection boundary note, and deterministic percentage-claim fallback if the provider returns `429`, times out, or emits invalid JSON. **Evidence extracted in Lightweight Mode is never automatically verified (`verified: null`).**
  - **Full Swarm Mode:** Invokes the original `src/swarm.run_swarm()` multi-agent pipeline with configurable iteration and token limits.
- **Evidence Quality & Provenance:**
  - Distinguishes `Verified` (`verified === true`), `Unverified`, `Analysis`, `Strategy`, and `Unresolved Gap`.
  - Labels confidence honestly (`Model-reported confidence: XX%`, `Confidence: N/A`, or `Confidence: Not scored`).
  - Validates `source.document` against uploaded filenames and checks whitespace-normalized quote presence (minimum 6 non-whitespace chars), displaying `Quote found in source`, `Quote not found in source`, or `No quote provided`.
  - Resolves unique 1-based PDF page numbers (`Page N`) via `pdfplumber` when a matched quote appears on exactly one page.
- **Contradiction Explorer:** Side-by-side comparison of conflicting claims (`Claim A` vs `Claim B`) with provenance, confidence, verification status, disputed badges, and linked unresolved signals.
- **All Research Sessions & History:** Browse saved sessions newest-first, switch between sessions without re-uploading documents or calling an LLM, and restore older runs across browser refreshes.
- **Cooperative Stop Research:** Cancels in-flight runs at safe checkpoints and prevents cancelled runs from overwriting `result.json` or adding completed history entries.
- **PDF Report Export:** Zero-dependency browser Print to PDF (`window.print()`) with dedicated `@media print` styling and report header.

---

## Architecture & Tech Stack

- **Backend (`backend/`):** Python 3.12–3.13, FastAPI, Uvicorn, `python-multipart`
  - Reuses `src/ingestion/`, `src/swarm/`, and `src/providers/` without modifying the original engine.
  - Supports **Gemini**, **Anthropic**, **OpenAI**, **Groq** (`groq/*`), **Cerebras** (`cerebras/*`), and **OpenRouter** (`openrouter/*`) via environment configuration.
  - Built-in single-tenant Bearer token auth (`IRYSMIND_API_TOKEN`), thread-safe in-memory rate limiting, and explicit CORS allowlist.
- **Frontend (`frontend/`):** React 18, TypeScript, Vite 5, Tailwind CSS 3, `lucide-react`
- **Original Engine (`src/`):** `irys-stateful-swarms` (CLI `irys`, MCP server `irys-state`)

```text
├── backend/              # FastAPI API, auth, rate limiter, CORS, tests
├── frontend/             # React + TypeScript + Vite + Tailwind UI
├── src/                  # Original Stateful Swarms engine (unchanged)
├── tests/                # Original engine test suite
├── data/sample_docs/     # Synthetic Unicode test PDFs (Northstar Components)
├── pyproject.toml        # Python packaging & dependencies
└── README.md
```

---

## Windows PowerShell Setup

### 1. Create and activate the virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Required if using --no-build-isolation in a fresh virtual environment
pip install "setuptools>=61.0"

pip install -e . --no-build-isolation
pip install -r backend\requirements.txt
```

### 2. Configure environment variables

Create a `.env` file in the repository root (never commit it):

```env
# Choose ONE provider and matching model IDs:

# Option A: OpenRouter
OPENROUTER_API_KEY=<your-key>
SWARM_WORKER_MODEL=openrouter/<model-id>:free
SWARM_SYNTHESIS_MODEL=openrouter/<model-id>:free
# OPENROUTER_DISABLE_REASONING=true   # default: true

# Option B: Groq
# GROQ_API_KEY=<your-key>
# SWARM_WORKER_MODEL=groq/llama-3.1-8b-instant
# SWARM_SYNTHESIS_MODEL=groq/llama-3.3-70b-versatile

# Option C: Cerebras
# CEREBRAS_API_KEY=<your-key>
# SWARM_WORKER_MODEL=cerebras/<model-id>
# SWARM_SYNTHESIS_MODEL=cerebras/<model-id>

# Option D: OpenAI / Anthropic / Gemini
# OPENAI_API_KEY=<your-key>
# ANTHROPIC_API_KEY=<your-key>
# GEMINI_API_KEY=<your-key>

# Optional swarm bounds (Full Swarm Mode code defaults shown below)
# Recommended free-tier settings: SWARM_MAX_ITERATIONS=2, SWARM_MIN_ITERATIONS=1, SWARM_TOKEN_BUDGET=40000
SWARM_MAX_ITERATIONS=3
SWARM_MIN_ITERATIONS=1
SWARM_TOKEN_BUDGET=100000
IRYSMIND_RESEARCH_TIMEOUT_S=180

# Optional backend authentication & security settings
# IRYSMIND_AUTH_MODE=disabled        # disabled | firebase (disabled is rejected in production)
# IRYSMIND_FIREBASE_PROJECT_ID=<your-firebase-project-id>
# IRYSMIND_API_TOKEN=<random-secret-token>
# IRYSMIND_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
# IRYSMIND_RATE_LIMIT_SESSIONS=20
# IRYSMIND_RATE_LIMIT_UPLOADS=15
# IRYSMIND_RATE_LIMIT_RESEARCH=6
# IRYSMIND_RATE_LIMIT_WINDOW_S=60
```

### 3. Start the Backend (Terminal 1)

```powershell
.\.venv\Scripts\uvicorn.exe backend.main:app --reload --host 127.0.0.1 --port 8000
```

### 4. Start the Frontend (Terminal 2)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173/` (Vite proxies `/api` and `/health` to `http://127.0.0.1:8000`).

---

## Testing & Verification

```powershell
# Backend test suite (91 tests, mocked — zero API credits used)
.\.venv\Scripts\python.exe -m pytest backend -q

# Frontend TypeScript check & production build
cd frontend
npm run build
```

Sample synthetic Unicode PDFs for testing `₹` currency rendering, contradiction detection, and `Page 1` provenance are included in `data/sample_docs/`.

---

## Security & Known Limitations

- **Authentication (Phase 2A Foundation):**
  - When `IRYSMIND_AUTH_MODE=disabled` (default for local development), `/api/v1/*` routes allow unauthenticated localhost access (or require `IRYSMIND_API_TOKEN` if set). In `production`, `disabled` mode is rejected with HTTP `503`.
  - When `IRYSMIND_AUTH_MODE=firebase`, the backend verifies Firebase ID tokens via `firebase-admin` using Application Default Credentials (ADC) with `check_revoked=True` and never falls back to `IRYSMIND_API_TOKEN`. Configure `IRYSMIND_FIREBASE_PROJECT_ID` on the backend and public `VITE_FIREBASE_*` variables in `frontend/.env` (see `frontend/.env.example`).
  - Per-user resource ownership (`owner_id` isolation across sessions, documents, results, runs, and cancellation) is implemented in `firebase` mode (Phase 2B/2C). Ownerless legacy records fail closed with HTTP `404`.
- **In-memory rate limiting:** Default limits (`20` sessions, `15` uploads, `6` research runs per `60s` per IP) are per-process. Use a reverse proxy or Redis for multi-worker deployments.
- **Cooperative cancellation:** Python cannot forcibly terminate an active thread started by `asyncio.to_thread()`; pressing **Stop Research** sets a cooperative flag so cancelled runs stop at the next safe checkpoint and never overwrite saved results.
- **Source quote matching vs. verification:** `Quote found in source` confirms textual presence only — it does not prove factual or semantic truth.
- **Full Swarm on free tiers:** Full Swarm Mode executes many sequential LLM calls and may hit free-tier rate limits or timeouts; use **Lightweight Mode** for low-cost demos.
- **Prompt injection:** Lightweight Mode labels uploaded document text as untrusted data, which reduces risk at the prompt layer but does not completely eliminate prompt injection.

---

## Firebase & Google Cloud Deployment Checklist (Phase 3)

IrysMind includes a multi-stage [Dockerfile](Dockerfile) and [.dockerignore](.dockerignore) prepared for Cloud Run. No cloud resources have been created yet; complete these steps manually when ready to deploy:

1. **Firebase Project & Auth Providers:**
   - Enable **Email/Password** and **Google** sign-in in Firebase Authentication.
   - Add your deployed frontend domain to **Authorized domains**.
   - Supply public `VITE_FIREBASE_*` values as frontend build-args (never backend secrets).
2. **Private GCS Bucket & Firestore Database:**
   - Create a private Cloud Storage bucket (uniform bucket-level access, public access prevention enforced).
   - Objects are stored privately under `users/<owner_id>/sessions/<session_id>/documents/<stored_name>`.
   - Create a Firestore database in Native mode (`IRYSMIND_FIRESTORE_COLLECTION`, default `irysmind_sessions`).
3. **Cloud Run Service Identity & Least-Privilege IAM (use ADC, no JSON keys):**
   - `roles/storage.objectUser` scoped to the private GCS bucket.
   - `roles/datastore.user` for Firestore session/run/result persistence.
   - `roles/firebaseauth.viewer` for verifying Firebase ID tokens via ADC.
4. **Required Cloud Run Environment Variables & Secrets:**
   - `IRYSMIND_ENV=production`
   - `IRYSMIND_AUTH_MODE=firebase`
   - `IRYSMIND_FIREBASE_PROJECT_ID=<project-id>`
   - `IRYSMIND_STORAGE_BACKEND=cloud`
   - `IRYSMIND_GCS_BUCKET=<private-bucket-name>`
   - `IRYSMIND_GCP_PROJECT=<gcp-project-id>`
   - `IRYSMIND_CORS_ORIGINS=https://<your-frontend-origin>`
   - LLM provider API key(s) via Secret Manager (never baked into the image).

---

## License

See [LICENSE](LICENSE).
