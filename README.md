# SmartGallery

[![CI](https://github.com/sayan365/smartgallery/actions/workflows/ci.yml/badge.svg)](https://github.com/sayan365/smartgallery/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-black?logo=next.js)](https://nextjs.org/)

**Open-source, AI-powered event photo discovery using face recognition and Google Drive.**

SmartGallery helps photographers turn an event folder into a searchable photo gallery.
Photographers connect a Google Drive folder, SmartGallery indexes the faces in its images,
and guests submit a selfie to find the event photos in which they appear.

[![SmartGallery homepage showing the Google Drive event photo workflow and selfie-based guest search](./docs/assets/smartgallery-homepage.png)](./docs/assets/smartgallery-homepage.png)

<p align="center"><em>Connect a Drive folder, index event photos in the background, and share a private selfie-search link with guests.</em></p>

> [!IMPORTANT]
> The complete photographer workflow requires **Supabase Auth with Google sign-in**, a
> Google Cloud OAuth application with the **Google Drive read-only scope**, PostgreSQL with
> pgvector, and a running Python worker. Local development mode can exercise the dashboard and database without
> Supabase, but it cannot browse or synchronize Google Drive without real Google OAuth access.

## Why SmartGallery?

- **Selfie-based photo search:** guests find relevant event photos without browsing thousands
  of images.
- **Google Drive workflow:** photographers continue organizing and owning their original files
  in Drive.
- **Automatic face indexing:** A Python worker detects faces and stores searchable embeddings in
  PostgreSQL with pgvector.
- **Multi-event dashboard:** create, synchronize, archive, restore, and share event galleries.
- **Privacy controls:** explicit search consent, in-memory selfie processing, configurable
  retention, rate limiting, and short-lived photo access tokens.
- **Self-hostable stack:** Next.js, FastAPI, InsightFace, and PostgreSQL with pgvector.

## How it works

```mermaid
flowchart LR
    A[Photographer signs in with Google] --> B[Selects a Google Drive folder]
    B --> C[Python worker indexes faces]
    C --> D[(PostgreSQL + pgvector)]
    E[Guest opens event link] --> F[Submits selfie with consent]
    F --> G[FastAPI creates a face embedding]
    G --> D
    D --> H[Matching event photos]
    H --> I[Short-lived view and download access]
```

Original photos stay in the photographer's Google Drive. SmartGallery stores file metadata
and face embeddings, processes guest selfies in memory, and proxies authorized photo results
through expiring, event-bound access tokens.

## Core features

| Area | Capabilities |
| --- | --- |
| Photographer | Google sign-in, Drive folder picker, event management, sync and reindex controls |
| Guest | Public event link, camera or file selfie, consent flow, matched gallery and downloads |
| Face search | InsightFace detection and embeddings, pgvector similarity search, configurable threshold |
| Background jobs | PostgreSQL-backed indexing, Drive polling, and retention cleanup |
| Security | Supabase JWT validation, encrypted OAuth tokens, upload validation, rate limiting, signed photo access |
| Privacy | No stored selfies, configurable search-record retention, deletion controls, privacy notice |

## Technology stack

| Layer | Technology |
| --- | --- |
| Web application | Next.js 16, React 18, TypeScript, Tailwind CSS |
| API | Python 3.11+, FastAPI, SQLAlchemy, Alembic |
| Face recognition | InsightFace, ONNX Runtime, OpenCV |
| Database | PostgreSQL with pgvector; Supabase recommended for hosted deployments |
| Authentication | Supabase Auth with Google OAuth |
| Photo source | Google Drive API v3 |
| Jobs | Native Python worker using PostgreSQL |

## Requirements for full functionality

SmartGallery's production workflow depends on the following services:

1. **Supabase**
   - PostgreSQL database with the pgvector extension.
   - Supabase Auth with the Google provider enabled.
   - Project URL, public anonymous key, service-role key, and JWT configuration.
2. **Google Cloud**
   - Google Drive API enabled.
   - OAuth 2.0 web client connected to the Supabase callback URL.
   - `openid`, `email`, `profile`, and
     `https://www.googleapis.com/auth/drive.readonly` scopes.
   - Offline access and consent so Drive refresh tokens are available.

`REDIS_URL` is optional and is used only for rate limiting. The default limiter is in-process.

Follow the [cloud setup guide](./docs/12-cloud-setup-plan.md) for the complete configuration,
redirect URLs, environment variables, migrations, and verification checklist.

## Quick start

Prerequisites include Node.js, Python 3.11 or newer, and a reachable PostgreSQL server with
pgvector. Run the API and worker directly on Windows. PostgreSQL can be hosted or installed locally.

### 1. Install the backend

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS or Linux
source .venv/bin/activate
```

Install the application and development dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

### 2. Choose an infrastructure setup

For the complete application, copy `backend/.env.example` to `backend/.env`, configure
PostgreSQL, Supabase Auth, and Google OAuth, then apply the migrations from `backend/`:

```bash
python -m alembic upgrade head
```

For dashboard-only testing with a local PostgreSQL database, enable pgvector, then pass its
loopback connection URL to the setup script from the repository root:

```powershell
.\scripts\setup-local.ps1 -DatabaseUrl 'postgresql://USER:PASSWORD@127.0.0.1:5432/smartgallery'
```

The script applies the migrations and generates ignored local development settings. Google
Drive operations require the organizer's Google OAuth connection.

#### Restart the project-local Windows database

If this workspace has a `.local-postgres` directory provisioned for Jhalak, start PostgreSQL
from the project root after a reboot:

```powershell
.\.local-postgres\runtime\Library\bin\pg_ctl.exe -D .\.local-postgres\data -l .\.local-postgres\postgres.log -w start
```

It listens on `127.0.0.1:55432` and uses the `jhalak` database. The generated `backend/.env`
contains the connection URL. Keep that URL when adding Supabase Auth and Google OAuth settings
for the local Drive pilot. The Google sign-in flow uses `http://localhost:3000/auth/callback?next=/admin`.

When upgrading an existing deployment, stop its Celery worker and scheduler first. Migration
`005` makes pending and interrupted photos available to the PostgreSQL worker. Set
`INDEX_LEASE_SECONDS` to the time a worker may hold a photo claim before it becomes eligible for
recovery. Each photo gets up to three attempts before it is marked failed. Manual sync and reindex
can queue failed photos again.

Migration `006` adds per-event Drive photo IDs, stable links, sync status, and photo failure details.
Stop the API and worker before applying it. Existing live events keep their guest links. New events
start unpublished. The dashboard lets you publish the link once at least one photo is searchable.
The dashboard shows the first ten failed filenames, accepts a Drive folder link or ID, and lets
you opt into importing photos from subfolders. Drive originals stay in Drive. Indexing rejects
photos above 64 megapixels or 32 MiB by default and accepts JPEG, PNG, and WebP.

### 3. Start the API and workers

Run each command in a separate terminal from `backend/`:

```bash
python -m uvicorn app.main:app --reload --port 8000
python -m app.worker
```

On a hosted installation, point `FACE_MODEL_ROOT` to storage that survives restarts and run
`python -m app.worker --prepare-model` before opening the site to guests. Use model weights
licensed for the intended use. Keep the queue worker running separately from the API.
Use `/api/health` to check the process and `/api/ready` to check database access and the required
schema. The admin dashboard shows when the worker last checked in.

`PUBLIC_SEARCHES_PER_MINUTE` controls the limit shared by clients on the same network address.
`SEARCH_PARALLELISM` controls the number of face searches that run at once per API process.
Use a shared limiter when deploying more than one API process, and measure response times at the
expected event traffic level before changing either setting.

### 4. Start the frontend

```bash
cd frontend
npm ci
```

For a full Supabase deployment, copy `frontend/.env.example` to `frontend/.env.local` and
enter the project URL and anonymous key. The local setup script creates a development-only
configuration automatically.

```bash
npm run dev
```

Open:

- Web application: <http://localhost:3000>
- Photographer dashboard: <http://localhost:3000/dashboard>
- API health check: <http://localhost:8000/api/health>
- API documentation in development: <http://localhost:8000/docs>

## Project structure

```text
smartgallery/
|-- backend/              FastAPI API, PostgreSQL worker, migrations, and tests
|-- frontend/             Next.js public gallery and photographer dashboard
|-- docs/                 Architecture, requirements, API, and deployment guides
|-- scripts/              Local development automation
`-- README.md
```

## Testing

```bash
cd backend
pytest tests -q -p no:cacheprovider

cd ../frontend
npm run lint
npm run typecheck
npm run build
```

CI runs the backend security tests, frontend linting, TypeScript checks, production build,
and dependency audits for every pull request and push to `main`.

## Security and privacy

Face recognition and contact-data collection may be regulated in your jurisdiction. Before
allowing real users, deployers must establish an appropriate legal basis, obtain required
consent, publish an operator-specific privacy notice, and configure a suitable retention
period.

SmartGallery includes secure defaults, but no default configuration makes a deployment
automatically compliant. Read:

- [Security policy and vulnerability reporting](./SECURITY.md)
- [Privacy and biometric-data considerations](./PRIVACY.md)
- [Deployment configuration guide](./docs/12-cloud-setup-plan.md)

Never commit environment files, Supabase service-role keys, Google OAuth secrets, real event
photos, selfies, face embeddings, or guest contact information.

## Documentation

| Guide | Description |
| --- | --- |
| [Documentation index](./docs/README.md) | All architecture, product, and technical documents |
| [Cloud setup](./docs/12-cloud-setup-plan.md) | Supabase, Google OAuth, and worker configuration |
| [Architecture](./docs/02-architecture.md) | Components, data flow, and design decisions |
| [Google Drive integration](./docs/05-google-drive.md) | OAuth scopes and Drive synchronization |
| [Database schema](./docs/09-database-schema.md) | PostgreSQL tables, indexes, and pgvector fields |
| [API reference](./docs/10-api-spec.md) | Authentication, events, search, and photo endpoints |

## Frequently asked questions

### Is Supabase required?

The current production authentication implementation uses Supabase Auth. The application
also requires PostgreSQL with pgvector; that database may be hosted by Supabase or another
compatible provider. A guarded local-development login is available only through the local
setup script.

### Is Google OAuth required?

Yes, for the complete photographer workflow. Google sign-in establishes the photographer's
identity, and the Drive read-only scope allows SmartGallery to browse and synchronize event
photos. Without Google Drive permission, local dashboard and database testing still work,
but photo import and indexing do not.

### Do event guests need accounts?

No. Guests open a public event URL, provide the required consent and a selfie, and receive
matching results. Photographer administration remains authenticated.

### Are selfies or original photos stored by SmartGallery?

Guest selfies are processed in memory and are not persisted. Original photos remain in
Google Drive; the application stores Drive metadata and face embeddings needed for search.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](./CONTRIBUTING.md) before opening an issue
or pull request, and follow the [Code of Conduct](./CODE_OF_CONDUCT.md).

For security vulnerabilities, use the private reporting process in [SECURITY.md](./SECURITY.md)
instead of opening a public issue.

## License

SmartGallery is released under the [MIT License](./LICENSE).
