# VLQ Platform

**Learn at the speed of sight.** VLQ is a visual learning platform built around two AI content engines — **AMIVI**, which turns text or source material into a narrated, visual micro-lesson, and **AMICO**, which turns a topic or a photo into a comic-style story — alongside quiz generation, a personal content Library, a full Classroom system for teacher-led classes, and Collaborative Learning rooms for peer study groups.

## Features

- **AMIVI (Visual Lessons)** — paste text, upload a PDF/Word/text file, or paste a video link, and get back a narrated lesson broken into bite-sized "micro-bits," each with its own image and a short slogan plus a deeper explanation. Teachers can present any saved lesson live to a class (INTRODUCE / EXPLAIN modes).
- **AMICO (Comics & Photo Stories)** — turn a homework topic into a multi-panel illustrated comic with dialogue, or upload a single photo and get a labeled, diagram-style "Photo Story" broken into as many stages as you choose. Saved character avatars keep a character's appearance consistent across a comic's panels.
- **Quiz** — generate a multiple-choice quiz from a topic, pasted material, or an uploaded file; wrong answers are saved to a personal retake bank.
- **Library & Essential Learning** — every generated AMIVI lesson, AMICO comic, and quiz is saved automatically and browsable by search, type, or subject/chapter.
- **Classroom** — teacher-led classes with a student join code and a private teacher re-login code. Teacher Workspace adds hand-authored lessons, teaching materials, a manual quiz builder, assignments (quiz / AMIVI / AMICO / lesson / file, with due dates and per-student submissions), live presentation, and a student roster. Students get a read-only parent-access code to share with a parent/guardian.
- **Creative Learning** — a cross-classroom page where a teacher shares links to material outside the normal syllabus.
- **Collaborate** — peer-to-peer "Learning Rooms," joined by a room code, with shared material, a linked AMIVI/AMICO/Quiz project, and group chat — no teacher required.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite 8, Tailwind CSS 4, React Router 7, Framer Motion, lucide-react |
| Backend | Python, FastAPI, Uvicorn, SQLAlchemy |
| Database | PostgreSQL |
| AI — text & reasoning | OpenAI API (GPT-5.6 family) |
| AI — images | OpenAI image generation (`gpt-image-2`) |
| AI — transcription | OpenAI `gpt-4o-mini-transcribe` |
| Text-to-speech | Piper TTS (self-hosted, runs locally on the backend server) |
| Video assembly | MoviePy |
| Document/source ingestion | pypdf, python-docx, BeautifulSoup4, yt-dlp |

## Project structure

```
comic/
├── backend/            FastAPI app, SQLAlchemy models, requirements.txt
│   ├── main.py          All API routes
│   ├── models.py         Database models
│   └── database.py        Engine/session setup + lightweight migrations
├── frontend/           React + Vite app
│   ├── src/pages/        One file per route/page
│   ├── src/components/    Shared UI components
│   ├── src/services/api.js  All backend API calls
│   └── public/           Images, videos, and other static assets
└── render-build.sh     Render build command for the backend
```

## Getting started locally

### Backend

```bash
cd backend
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python install_piper.py                            # fetches the Piper TTS voice engine, once
```

Create a `.env` file in `backend/` with:

```
DATABASE_URL=postgresql://user:password@host:port/dbname
OPENAI_API_KEY=sk-...
```

Then run the server:

```bash
uvicorn main:app --reload
```

Tables are created/updated automatically on startup — no manual migration step.

### Frontend

```bash
cd frontend
npm install
```

Create a `.env` file in `frontend/` with:

```
VITE_API_URL=http://localhost:8000
```

Then run the dev server:

```bash
npm run dev
```

The app serves on `http://localhost:5174`.

### Requirements

- Python 3.11.9 (pinned in `backend/.python-version`)
- Node.js (any version compatible with Vite 8)
- A PostgreSQL database (local or hosted — there is no SQLite fallback)
- An OpenAI API key

## Environment variables

**Backend**

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `OPENAI_API_KEY` | Yes | All AI generation (text, image, transcription) |
| `SESSION_MAX_AGE_DAYS` | No | How long a login session stays valid |
| `HEAVY_GENERATIONS_PER_HOUR` | No | Rate limit for expensive generation calls per account |
| `LIGHT_GENERATIONS_PER_HOUR` | No | Rate limit for cheaper generation calls |
| `LOGIN_ATTEMPTS_PER_IP` | No | Brute-force protection on login, by IP |
| `LOGIN_FAILS_PER_EMAIL` | No | Brute-force protection on login, by email |
| `REGISTER_PER_IP_PER_HOUR` | No | Abuse protection on account registration |

**Frontend**

| Variable | Required | Purpose |
|---|---|---|
| `VITE_API_URL` | Yes | Base URL of the backend API. Baked in at build time by Vite. |

## Deployment

Backend, frontend, and database all run on **Render**, as three resources under one account:

- **Backend** — a Render web service. Build command: `render-build.sh` (installs `backend/requirements.txt` and runs `backend/install_piper.py`).
- **Frontend** — a separate Render web service. Build command: `npm run build` (output: `frontend/dist/`); start command: `npm start`, which runs `serve -s dist -l $PORT`.
- **Database** — Render's managed PostgreSQL, provisioned alongside the backend.

Set the environment variables above on each service through the Render dashboard.

## Documentation

Further documentation (architecture, full database structure, API reference, and a complete user guide) is available in the `Claude outputs/` folder:

- `VLQ_Technical_Documentation.docx`
- `VLQ_User_Documentation.docx`
- `VLQ_Services_Access_Assets_Handover.docx`
