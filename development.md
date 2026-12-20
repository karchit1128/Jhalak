# Jhalak development guide

Jhalak is an event-photo app based on SmartGallery. An organizer connects a private Google Drive folder, lets the worker index the photos, and publishes a guest link. Guests sign in with Google, search with a selfie, and download their matches.

## Stack and project layout

| Area | Technology and location |
| --- | --- |
| Web app | Next.js 16.5.3, React 18, TypeScript, and Tailwind CSS in `frontend/` |
| API | FastAPI, SQLAlchemy, and psycopg in `backend/app/` |
| Database | PostgreSQL with pgvector. Schema changes live in `backend/alembic/versions/`. |
| Worker | `backend/app/worker.py` uses PostgreSQL for photo jobs, Drive sync, and scheduled cleanup. It runs directly on Windows. |
| Identity and photo source | Supabase Auth handles Google sign-in. The Google Drive API reads event folders and serves the original files. |
| Tests | `backend/tests/` covers API security, event access, indexing, and downloads. |

Use Node.js 20.9 or newer, the Python virtual environment in `backend/.venv`, and PostgreSQL with pgvector. Python 3.13 and PostgreSQL 16 were used for local development. The API, worker, and frontend run as separate processes.

## Run locally on Windows

Start from the Jhalak project root. If this checkout already has `.local-postgres`, open its database as follows. Check `pg_ctl status` first if it may already be running.

```powershell
.\.local-postgres\runtime\Library\bin\pg_ctl.exe -D .\.local-postgres\data -l .\.local-postgres\postgres.log -w start
```

The project-local database is `jhalak` at `127.0.0.1:55432`. A fresh setup can point `DATABASE_URL` at any suitable PostgreSQL instance with pgvector enabled. Keep the existing URL and secret when working with existing events. Back up an existing database before applying migrations.

For a fresh checkout, create `backend/.env` and `frontend/.env.local` from the example files in their respective folders. Install the dependencies and migrate the database from the backend folder.

```powershell
Set-Location .\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Install the locked frontend dependencies from `frontend/`.

```powershell
npm.cmd ci
```

Run each of these in its own PowerShell terminal. The first two commands are run from `backend/` and the third from `frontend/`.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

```powershell
.\.venv\Scripts\python.exe -m app.worker
```

```powershell
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

The website is at `http://localhost:3000`. Check the API at `http://localhost:8000/api/health` and its database connection at `http://localhost:8000/api/ready`. The organizer dashboard shows when the worker last checked in.

Use a production build for performance testing or hosting. Stop the dev frontend first if you want to reuse port 3000.

```powershell
npm.cmd run build
npm.cmd run start -- --hostname 127.0.0.1 --port 3000
```

## Configuration and Google sign-in

| File | Settings |
| --- | --- |
| `backend/.env` | `DATABASE_URL`, `SECRET_KEY`, `FRONTEND_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `ADMIN_EMAIL` for administrator access |
| `frontend/.env.local` | `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY` |

`NEXT_PUBLIC_SUPABASE_ANON_KEY` takes the Supabase publishable key. Keep the Supabase secret key and Google client secret in the backend. Use the same Supabase project URL in both files. Keep `SECRET_KEY` stable because the API uses it to decrypt saved Drive credentials and sign photo links. `SUPABASE_JWT_SECRET` is for the legacy JWT fallback.

1. In Google Cloud, enable the Drive API and create a web OAuth client. Set its **Authorized redirect URI** to the callback shown in the Supabase Google provider, usually `https://<project-ref>.supabase.co/auth/v1/callback`.
2. In Supabase, enable Google and enter that client’s ID and secret. For local use, set the site URL to `http://localhost:3000` and allow `http://localhost:3000/auth/callback?next=/admin` in **Redirect URLs**. Add the matching callback on the deployed domain when hosting Jhalak.
3. The guest flow requests `openid`, `email`, and `profile`. Organizers grant `drive.readonly` when connecting Drive. In Google OAuth **Testing** mode, add organizer accounts that need Drive access to the test-user list.
4. Sign in with the configured `ADMIN_EMAIL` and use `/admin` to grant organizer access. The organizer’s Google account needs read and download access to the event folder.

The optional [local setup script](scripts/setup-local.ps1) configures a loopback-only dashboard test account. It writes local environment overrides. For a real Google and Drive test in an existing checkout, check that those overrides have development sign-in disabled. Keep local test credentials out of hosted configurations.

## Main routes and flows

| Route | Purpose |
| --- | --- |
| `/` | Homepage with Google sign-in and an event link form |
| `/login` | Google sign-in for guests opening a shared link |
| `/welcome` | First-time profile and saved-selfie setup |
| `/admin` | Grant or remove organizer access |
| `/dashboard` | Organizer’s active and archived events |
| `/dashboard/new` | Check a Drive folder and create an event |
| `/dashboard/<slug>` | Manage one event, sync, retry, publish, unpublish, archive, or delete |
| `/me/myphotos?event=<slug>` | Published link guests receive. It opens the event gallery once they’re signed in. |
| `/me/myphotos/<slug>` | Event gallery, selfie search, and matched downloads |

**Organizer flow.** Check the Drive folder, create the event, and wait for searchable photos. New events start private. Open **Share event** and use **Publish guest link** to activate the link. The organizer can also enable gallery browsing to let signed-in guests browse the album. Drive sync queues new or changed photos. A full reindex can keep an existing face index available while replacement results are prepared. Archive preserves the event for restoration. Permanent deletion removes its Jhalak records and previews. The originals remain in Drive.

**Guest flow.** Open a published event link. Signed-out guests go to `/login` and return to the same event after signing in with Google. Deleted, archived, and unpublished links show **Event not found** before sign-in. Guests can save or replace their selfie on the event page and give consent before searching. The server discards the query selfie after processing. Jhalak saves the match references with the guest’s search record so eligible matches can reopen with fresh photo links. Single and ZIP downloads fetch the original Drive files. Gallery thumbnails are smaller previews.

## Face processing and limits

Jhalak uses InsightFace’s `buffalo_l` pack on the CPU through ONNX Runtime. **SCRFD-10GF** detects faces. **ArcFace ResNet-50 trained on WebFace600K** creates 512-number face embeddings. pgvector compares embeddings within the selected event using cosine distance. A lower `MAX_FACE_DISTANCE` is stricter. Verify the settings with permissioned selfies, wide group photos, and low-light photos before changing the cutoff.

| Setting | Current default |
| --- | --- |
| `FACE_DETECTION_SIZE` and `FACE_DETECTION_FALLBACK_SIZE` | 640 and 1024 pixels for the detector input sizes |
| `MAX_DRIVE_IMAGE_PIXELS` and `MAX_DRIVE_PHOTO_BYTES` | 64 megapixels and 32 MiB per indexed Drive photo |
| `MAX_IMAGE_PIXELS` and `MAX_SELFIE_BYTES` | 25 megapixels and 8 MiB per selfie |
| `MAX_FACE_DISTANCE` and `MAX_SEARCH_RESULTS` | 0.4 cosine distance and up to 200 distinct matching photos |
| `PUBLIC_SEARCHES_PER_MINUTE` and `SEARCH_PARALLELISM` | 60 searches per network address per minute and 2 concurrent searches per API process |
| Drive background sync and worker claim lease | 30 minutes and 15 minutes |
| Photo access links and guest search retention | 15 minutes and 30 days |
| ZIP download | Up to 200 photos and 512 MiB of original file data per archive |

Indexing accepts JPEG, PNG, and WebP. For a camera RAW file, export a JPEG for indexing. Before a hosted launch, point `FACE_MODEL_ROOT` at persistent storage and warm the model with `python -m app.worker --prepare-model` from the backend environment. InsightFace lists its public pretrained weights for non-commercial research. Use weights licensed for the intended deployment. [InsightFace model terms](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md#model-licenses)

## Checks and deployment

```powershell
# From frontend
npm.cmd run typecheck
npm.cmd run build

# From backend
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The PostgreSQL integration tests require `SMARTGALLERY_TEST_DATABASE_URL` set to a disposable database with pgvector and permission to create schemas. They create temporary schemas. The current migration head is `009`, which stores match references by guest and event.

Before an event, open the published link in a signed-out browser and check the full Google, selfie, and download flow. Compare misses and wrong-person matches separately. Test the expected number of simultaneous searches on the deployed server, including guests sharing venue Wi-Fi.

For deployment, run the built frontend, FastAPI, a persistent Python worker, and hosted PostgreSQL with pgvector. Apply migrations, disable development authentication, and keep the database and backend secrets server-side. Set `FRONTEND_URL` and `NEXT_PUBLIC_API_URL` to the deployed origins and configure the public OAuth callback. With multiple API processes, use the optional shared `REDIS_URL` limiter so the network limit is shared across processes.
