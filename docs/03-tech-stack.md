# Tech Stack

Chosen for lowest cost, fastest build time, and best free tier availability. **No Docker** — all infra is cloud-hosted.

## Frontend (client website + admin)

| Layer | Choice | Cost |
|-------|--------|------|
| Framework | Next.js 16 (App Router, React) | Free |
| Hosting | Vercel | Free tier |
| Styling | Tailwind CSS | Free |
| Auth (photographer) | Supabase Auth + Google OAuth | Free |
| Camera | react-webcam / native browser API | Free |
| Gallery UI | react-photo-album | Free |

## Backend (API server)

| Layer | Choice | Cost |
|-------|--------|------|
| Language | Python 3.11+ (FastAPI) | Free |
| Hosting | Railway.app or Render.com | Free tier |
| Task queue | PostgreSQL photo queue and a Python worker | Included in the database and backend |
| Auth validation | Supabase JWT (verify photographer) | Free |
| Drive tokens | Stored per photographer from Supabase OAuth | Free |

## AI / Face recognition

| Layer | Choice | Cost |
|-------|--------|------|
| Primary model | InsightFace (ArcFace backbone) | Free / OSS |
| Alternative | DeepFace (multi-model wrapper) | Free / OSS |
| Face detection | RetinaFace (via InsightFace) | Free |
| Runtime | ONNX Runtime (CPU is fine) | Free |

## Database

| Layer | Choice | Cost |
|-------|--------|------|
| Main DB | PostgreSQL + pgvector | Free |
| Hosting | **Supabase** (500MB free) | Free tier |
| ORM | SQLAlchemy + Alembic | Free |
| Auth users | Supabase Auth (`auth.users`) | Free |

## Background work

| Layer | Choice | Cost |
|-------|--------|------|
| Queue and schedules | PostgreSQL | Included in the database |
| Worker | Native Python process | Included in the backend |
| Shared public-search rate limiting | Optional Redis | Depends on deployment |

## Google Drive integration

| Layer | Choice | Cost |
|-------|--------|------|
| API | Google Drive API v3 | Free (quota limits) |
| SDK | google-api-python-client | Free |
| Login + Drive scope | Google OAuth via **Supabase Auth** | Free |
| Webhooks | Drive Push Notifications (v2) | Free |

## Local development

Run the API and worker directly on the development machine.

| Layer | Choice |
|-------|--------|
| DB | Local PostgreSQL with pgvector or hosted Supabase |
| Worker | `python -m app.worker` |
| Env | `.env` + `.env.example` |

See [12 — Cloud Setup Plan](./12-cloud-setup-plan.md) for step-by-step account setup.

## Monorepo layout

```
smartgallery/
├── docs/           # Documentation
├── frontend/       # Next.js app
├── backend/        # FastAPI + native Python worker
└── README.md
```
