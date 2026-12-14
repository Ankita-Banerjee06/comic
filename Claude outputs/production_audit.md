# Production Readiness Audit — comic (VLQ / AMICO / AMIVI)

Audited: every file under `frontend/src` and `backend` (plus root config/build files),
excluding `node_modules`, `dist`, `venv`, `.git`, `__pycache__`.

Method: syntax-validated every file (esbuild for JS/JSX, `py_compile` for Python, `json.load`
for configs), grepped all of them for known risk patterns, then manually traced the logic of
every file that touches auth, money, file uploads, CORS, or the database. Where a risk looked
real but unproven, I actually reproduced it (see item 5) rather than guessing.

---

## HIGH — will break or cost money in production if not confirmed

**1. Frontend silently falls back to `http://127.0.0.1:8000` if `VITE_API_URL` isn't set.**
`frontend/src/services/api.js:1-3`
```js
export const API_URL =
  import.meta.env.VITE_API_URL ||
  'http://127.0.0.1:8000';
```
Vite inlines env vars at **build time**. There is no `.env`/`.env.production` committed (correctly
gitignored), so this depends entirely on an environment variable set in whatever dashboard builds
the frontend (Vercel, per `vercel.json`). If that variable is ever missing, mistyped, or dropped on
a new deploy/branch/project migration, the live site will silently try to call `127.0.0.1:8000`
from every visitor's own browser — which doesn't exist for them, and would also be blocked as
mixed content on an HTTPS page calling `http://`. Every API call fails, with no obvious error
pointing at the cause.
→ *Recommend:* make the build fail loudly (throw) if `VITE_API_URL` is unset and `import.meta.env.PROD`
is true, instead of silently defaulting.

**2. Backend CORS allow-list is a hardcoded, single production origin.**
`backend/main.py:277-285`
```python
allow_origins=[
    "http://localhost:5173", "http://localhost:5174",
    "http://127.0.0.1:5173", "http://127.0.0.1:5174",
    "https://comic-1-zbq8.onrender.com",
],
```
`frontend/vercel.json` exists, which suggests the frontend may actually be served from a Vercel
domain, not the onrender.com one listed here. If the live frontend's real origin doesn't match
this list **exactly** (scheme + host, no trailing slash), every request from production is
rejected by the browser's CORS check — this shows up as a CORS error in the browser console, not
as a 403 in your server logs, so it's easy to miss while watching the backend.
→ *Action:* confirm today's actual frontend URL and make sure it's in this list verbatim.

**3. Three upload endpoints read the whole file into memory with no size limit.**
`/api/amico/photostory/generate`, `/api/avatar/generate`, `/api/quiz/generate` all do:
```python
photo_bytes = file.file.read()   # no cap
```
Compare with `/api/amivi/extract` and `/api/classrooms/{code}/media/upload`, which correctly do
`file.file.read(MAX_..._BYTES + 1)` and reject anything over the limit. The per-hour
"heavy generation" rate limiter (see #4 below) caps how *often* someone can call these — it does
nothing to cap how *large* a single upload can be. One oversized upload (even from a legitimate
signed-in user, malicious or not) gets read entirely into memory in one request and can crash or
badly degrade the backend process.
→ *Action:* apply the same `read(MAX_BYTES + 1)` + reject pattern already used elsewhere to these
three.

---

## MEDIUM — works today, but fragile or unverifiable from the repo

**4. The rate limiter's counters live in one process's memory.**
`RateLimiter` (`main.py:897-936`) backs both login/register throttling and the "heavy"/"light"
AI-generation caps (`HEAVY_GENERATIONS_PER_HOUR` etc., well-designed otherwise — per-account,
configurable via env vars, correct `X-Forwarded-For` handling for Render's proxy). If the backend
is ever run with more than one worker process, each worker keeps its own independent counters, so
the real-world limit becomes `configured limit × worker count`. There's no Procfile/render.yaml in
the repo, so the actual start command (and worker count) lives only in Render's dashboard and can't
be checked from here.
→ *Action:* confirm the Render service runs a single worker, or move these counters to the
database/Redis before adding more.

**5. `moviepy==1.0.3` + `pillow==12.3.0` + `numpy==2.4.6` together — looked risky, tested clean.**
This combination is old-library-plus-new-libraries, which is a classic breakage pattern (moviepy
1.0.3 predates numpy 2.0 and Pillow's removal of `Image.ANTIALIAS`). Rather than flag it on
suspicion, I installed this *exact* pinned combination in an isolated environment and exercised
`ImageClip`, `set_duration`, `.resize()`, and `concatenate_videoclips` — all worked without error.
No action needed; noting it so you don't have to re-check it yourself.

**6. No Procfile / render.yaml / frontend build script in the repo.**
`render-build.sh` only installs backend Python deps + Piper. The actual backend start command and
the frontend's build/output settings exist only in each host's dashboard — nothing to review or
reproduce from version control. Not a bug, just a gap: anyone redeploying from the repo alone would
have to know these settings separately.

**7. Logging is all `print()`, including an every-request middleware.**
`log_requests` (`main.py:~14524`) prints method/path/client IP for every request, and most
error-handling paths also use `print()` instead of the `logging` module. Fine functionally on
Render (stdout is captured), but there's no way to adjust verbosity in production without editing
code and redeploying.

---

## LOW / nits

- `frontend/src/pages/Plans.jsx:10` — explicit `// TODO` noting checkout/payment isn't wired to a
  real processor yet. Not a bug, just confirms Plans is still a placeholder.
- Dozens of `print()`-based debug lines scattered through `main.py`, `generate_platform_images.py`,
  `memory_verification.py`, etc. — purely cosmetic.

---

## Verified clean (checked directly, nothing found)

- **Every** `.jsx`/`.js` file in `frontend/src` compiles with esbuild; **every** `.py` file in
  `backend` passes `py_compile`; all JSON configs parse. No syntax errors anywhere in the tree.
- Every npm package actually imported in the frontend (`react`, `react-dom`, `react-router-dom`,
  `framer-motion`, `lucide-react`) is declared in `package.json` — a fresh `npm install` won't be
  missing anything.
- No hardcoded API keys/secrets anywhere in the frontend source (which ships to the public browser).
- No `eval`, `exec`, or `dangerouslySetInnerHTML` anywhere.
- `database.py`'s SQLAlchemy engine is well configured: `pool_pre_ping=True` (handles Render
  Postgres silently dropping idle connections), sensible `pool_size`/`max_overflow`, and a
  `lock_timeout` guard around startup migrations so a slow `ALTER TABLE` can't freeze a live
  deploy if an old instance is still serving traffic.
- The one `async def` route doing real work (`/api/classrooms/{code}/live`, the long-poll) correctly
  offloads DB calls via `run_in_threadpool` and uses `asyncio.sleep` — it won't block the event loop
  under concurrent load.
- Switching your own account between student/teacher (`/api/auth/switch_role`) **cannot** be used to
  escalate privileges on a classroom you've already joined — classroom membership role is stored on
  `ClassroomMember` independently, set to `"student"` by the join endpoint or `"teacher"` only at
  classroom creation, never derived from the account's current role.
- A global `ErrorBoundary` is correctly wired at the root in `main.jsx`, so a render crash on any one
  page shows a recovery screen instead of a blank white page.

---

## Suggested fix order

1. Confirm `VITE_API_URL` is actually set on whatever builds the frontend today, and confirm the
   exact production frontend origin is in the backend's CORS list (#1, #2 — five minutes, but these
   are the two that would take the whole app down).
2. Add the same bounded `file.file.read(MAX_BYTES + 1)` guard to `/api/amico/photostory/generate`,
   `/api/avatar/generate`, and `/api/quiz/generate` (#3).
3. Confirm the Render backend runs a single worker process (#4).
4. Everything else is either already fine or a nit — no rush.
