# Cloud Setup Plan (No Docker)

Run the frontend, API, and Python worker directly on Windows. A hosted Supabase project
provides PostgreSQL with pgvector and photographer authentication. Google Drive stores
the original photos.

## Components

| Component | Role |
| --- | --- |
| Next.js | Photographer dashboard and guest gallery |
| FastAPI | Event management, selfie search, and photo access |
| Python worker | Drive synchronization, indexing, and retention cleanup |
| Supabase | PostgreSQL with pgvector and Google sign-in for photographers |
| Google Drive API | Authorized access to the photographer's event folder |

The full workflow requires a Supabase project and a Google Cloud project with Drive API access.

## Step 1 — Supabase (database + auth)

### 1a. Create project

1. Sign up at [supabase.com](https://supabase.com)
2. **New project** → pick name, password (save it), region (choose closest to India, e.g. Singapore)
3. Wait ~2 minutes for provisioning

### 1b. Enable pgvector

In Supabase **SQL Editor**, run:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

Then run our schema migration (from your machine, after Python is installed):

```bash
cd backend
# Set DATABASE_URL to Supabase connection string (see below)
alembic upgrade head
```

**Connection string:** Project Settings → Database → Connection string → URI  
Use the **Session pooler** URL for server apps:

```
postgresql://postgres.[PROJECT-REF]:[PASSWORD]@aws-0-[region].pooler.supabase.com:5432/postgres
```

### 1c. What Supabase stores

| Data | Table |
|------|-------|
| Photographer profile | `photographers` (synced from Supabase Auth) |
| Events, photos, embeddings | `events`, `photos`, `face_embeddings` |
| Anonymous search logs | `search_sessions` |

Supabase Auth stores login sessions separately in `auth.users` — we link via email or a `user_id` column.

### 1d. Can Supabase handle Google login?

**Yes — for photographer login.** Supabase Auth supports Google OAuth out of the box.

| Auth need | Handled by |
|-----------|------------|
| Photographer sign up / sign in | **Supabase Auth** (Google provider) |
| Session / JWT for admin API | **Supabase Auth** (frontend sends JWT to FastAPI) |
| Reading Google Drive files | **Google OAuth scopes** (see Step 3) |

**Important:** Basic Google login only gives name + email. To read Drive folders you must request an **extra scope** at sign-in:

```
https://www.googleapis.com/auth/drive.readonly
```

Flow:

1. Photographer clicks "Sign in with Google" on `/dashboard`
2. Frontend calls Supabase `signInWithOAuth` with Drive scope + `access_type=offline`
3. Google asks: "Allow read access to Drive?"
4. After login, Supabase session includes `provider_refresh_token`
5. Backend saves that refresh token (encrypted) in `photographers.google_oauth_token`
6. Backend uses it to call Drive API anytime

You do **not** need a separate custom OAuth server in FastAPI if Supabase returns the refresh token. FastAPI only **validates** the Supabase JWT and **uses** the stored Drive token.

### 1e. Supabase keys (for frontend + backend)

Project Settings → API:

| Key | Where to use |
|-----|--------------|
| `Project URL` | `NEXT_PUBLIC_SUPABASE_URL` |
| `anon` (public) key | `NEXT_PUBLIC_SUPABASE_ANON_KEY` (frontend only) |
| `service_role` key | `SUPABASE_SERVICE_ROLE_KEY` (backend only — never expose to browser) |
| JWT Secret | `SUPABASE_JWT_SECRET` (backend validates tokens) |

---

## Step 2 — PostgreSQL worker

Use the same database connection in the API and the worker. Apply all migrations before
starting either process. PostgreSQL stores indexing status, retry timing, and the Drive
sync and cleanup schedule. A worker recovers an interrupted photo after its claim expires.
An optional shared Redis instance can coordinate public-search rate limits across API processes.

## Step 3 — Google Cloud (Drive API)

Supabase handles **login**, but Google Drive is a **separate API** that needs its own setup in Google Cloud Console.

### 3a. Create project

1. [Google Cloud Console](https://console.cloud.google.com) → New project → e.g. `smartgallery`
2. **APIs & Services → Library** → enable **Google Drive API**

### 3b. OAuth consent screen

1. **APIs & Services → OAuth consent screen**
2. User type: **External** (for any photographer with a Google account)
3. App name: SmartGallery
4. Add scopes:
   - `email`, `profile`, `openid` (default for login)
   - `https://www.googleapis.com/auth/drive.readonly` (read Drive photos)
5. Add your email as test user (while in "Testing" mode)

### 3c. OAuth credentials

1. **APIs & Services → Credentials → Create Credentials → OAuth client ID**
2. Type: **Web application**
3. **Authorized redirect URIs** — add Supabase's callback:

```
https://[YOUR-PROJECT-REF].supabase.co/auth/v1/callback
```

(Find `[YOUR-PROJECT-REF]` in Supabase Project Settings → General)

4. Copy **Client ID** and **Client Secret**

### 3d. Connect Google to Supabase

1. Supabase Dashboard → **Authentication → Providers → Google**
2. Enable Google
3. Paste Client ID and Client Secret from step 3c
4. Save

### 3e. Frontend sign-in (with Drive scope)

When we implement admin login, the frontend will call something like:

```typescript
await supabase.auth.signInWithOAuth({
  provider: "google",
  options: {
    scopes: "https://www.googleapis.com/auth/drive.readonly",
    redirectTo: `${window.location.origin}/auth/callback?next=/admin`,
    queryParams: {
      access_type: "offline",
      prompt: "consent",
    },
  },
});
```

`access_type=offline` + `prompt=consent` ensures Google returns a **refresh token** (needed for long-term Drive access).

---

## Step 4 — Environment variables

### Frontend (`frontend/.env.local`)

```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api
NEXT_PUBLIC_SUPABASE_URL=https://xxxxx.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=eyJhbG...
```

### Backend (`backend/.env`)

```env
# App
SECRET_KEY=generate-a-random-32-char-string
DEBUG=true
EXPOSE_API_DOCS=false
FRONTEND_URL=http://localhost:3000

# Supabase
DATABASE_URL=postgresql://postgres.[ref]:[password]@...pooler.supabase.com:5432/postgres
SUPABASE_URL=https://xxxxx.supabase.co
SUPABASE_JWT_SECRET=your-jwt-secret-from-supabase-settings
SUPABASE_SERVICE_ROLE_KEY=eyJhbG...  # backend only
SUPABASE_JWT_AUDIENCE=authenticated
GOOGLE_CLIENT_ID=your-google-oauth-client-id
GOOGLE_CLIENT_SECRET=your-google-oauth-client-secret

# PostgreSQL worker
AUTO_SYNC_INTERVAL_MINUTES=30
INDEX_LEASE_SECONDS=900

# Privacy and public-search controls
SEARCH_SESSION_RETENTION_DAYS=30
MAX_SELFIE_BYTES=8388608
MAX_IMAGE_PIXELS=25000000
PUBLIC_SEARCHES_PER_MINUTE=10
TRUSTED_PROXY_HOPS=0
PHOTO_ACCESS_TOKEN_MINUTES=15

# Face recognition
SIMILARITY_THRESHOLD=0.4
MAX_SEARCH_RESULTS=200
```

**Note:** Google OAuth login is configured in the Supabase dashboard, but the backend still needs the same `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` so it can refresh stored Google Drive tokens when calling the Drive API.

---

## Step 5 — How auth flows end-to-end

### Photographer (admin)

```
1. Visit /dashboard
2. Click "Sign in with Google"
3. Supabase → Google (login + Drive permission)
4. Redirect back to `/auth/callback?next=/admin`
5. Frontend gets Supabase session (JWT)
6. Frontend calls POST /api/auth/sync-profile with JWT
7. Backend validates JWT, saves provider_refresh_token to photographers table
8. Photographer is logged in — can create events, link Drive folders
```

### Client (guest) — no login

```
1. Visit /e/sharma-wedding
2. Take selfie
3. POST /api/public/events/sharma-wedding/search (no auth)
4. Get matched photos
```

Supabase Auth is **only for photographers**, not clients.

---

## Step 6 — Local development (no Docker)

### Prerequisites

- Node.js 20.9+
- Python 3.11+
- Accounts above configured

### Run

```bash
# Terminal 1 — API
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # fill with Supabase and Google OAuth values
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# Terminal 2 — Worker (run from backend/ with the same virtual environment)
python -m app.worker

# Terminal 3 — Frontend
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

The API and worker connect to the same hosted PostgreSQL database.

---

## Step 7 — Production deployment

| Component | Deploy to | Notes |
|-----------|-----------|-------|
| Frontend | Vercel | Connect GitHub repo, set env vars |
| FastAPI | Railway or Render | Web service on port 8000 |
| Python worker | Same backend project | Separate process running `python -m app.worker` |
| Database | Supabase | Already cloud |
| Photos | Google Drive | Photographer's account |

### Production env changes

- `FRONTEND_URL=https://yourdomain.com`
- `NEXT_PUBLIC_API_URL=https://api.yourdomain.com/api`
- Supabase Auth → add production URL to **Redirect URLs**
- Google OAuth → add production redirect if needed

---

## FAQ

### Do clients need Supabase accounts?

No. Only photographers log in. Clients use the public event link.

### Can we use email/password instead of Google?

Supabase supports email login, but photographers **must** use Google anyway — we need Drive access. Google OAuth is required for the product to work.

### Is Supabase free enough?

Yes for launch. 500MB holds ~100k+ face embeddings (vectors are small). Upgrade when you exceed limits.

### What about InsightFace / AI?

Inference runs in the API and worker processes on CPU. Provide model weights licensed for your use.

---

## Checklist — copy and tick off

```
[ ] Supabase project created
[ ] pgvector extension enabled
[ ] Supabase API keys copied to .env files
[ ] Google Cloud project + Drive API enabled
[ ] OAuth consent screen configured with drive.readonly scope
[ ] OAuth client ID/secret added to Supabase Google provider
[ ] PostgreSQL worker started with the same database as the API
[ ] alembic upgrade head run successfully
[ ] Frontend loads at localhost:3000
[ ] Backend health check at localhost:8000/api/health
[ ] Photographer can sign in with Google 
```
