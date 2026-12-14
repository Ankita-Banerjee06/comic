from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Header, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont

from datetime import datetime, timezone

import os
import json
import base64
import math
import colorsys
import tempfile
import random
import subprocess
import platform
import io
import glob
import re
import secrets
import shutil
import uuid
import textwrap
import time
import asyncio
import threading

import ipaddress
import socket

from urllib.parse import urlparse, urljoin, quote
from concurrent.futures import ThreadPoolExecutor
from collections import deque

from openai import OpenAI

from moviepy.editor import (
    ImageClip,
    AudioFileClip,
    concatenate_videoclips,
)

# pyrefly: ignore [missing-import]
from pypdf import PdfReader
from docx import Document

import requests
import yt_dlp
import bcrypt

from bs4 import BeautifulSoup

from database import SessionLocal, engine, create_tables

from models import (
    User,
    UserSession,
    Project,
    MediaAsset,
    Comic,
    Quiz,
    AmiviChunk,
    Avatar,
    WrongAnswer,
    LearningRoom,
    RoomMember,
    RoomMessage,
    Classroom,
    ClassroomMember,
    Assignment,
    AssignmentSubmission,
    Lesson,
    TeachingMaterial,
    CreativeLearningItem,
    ClassroomLiveSession,
)


# ============================================================
# ENVIRONMENT
# ============================================================

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")


# ============================================================
# OPENAI MODELS
# ============================================================

TERRA_MODEL = "gpt-5.6-terra"
SOL_MODEL = "gpt-5.6-sol"
LUNA_MODEL = "gpt-5.6-luna"

IMAGE_MODEL = "gpt-image-2"
TRANSCRIBE_MODEL = "gpt-4o-mini-transcribe"

# Composed AMICO comic / Photo Story PAGES (the full multi-panel
# sheet, not the individual 1024x1024 panel art) used to be saved
# as full-resolution (3200-3400px wide) lossless PNGs — 10-15MB
# each — even though the UI never displays one wider than
# max-w-5xl (1024 CSS px, ~2048px accounting for a 2x retina
# screen). That size mismatch was the single biggest contributor
# to Render memory pressure: every /api/media/{id} request for one
# of these pages had to load the full multi-megabyte blob into
# process memory. Every finished page canvas is now downscaled to
# this width (still comfortably sharper than it's ever displayed)
# before being saved — see the end of render_amico_page and
# render_photostory_page below.
COMIC_PAGE_MAX_WIDTH = 2200

# ============================================================
# COMIC STORY — preset avatars and story backgrounds
# ============================================================
#
# Quick-pick options for the AMICO Comic flow so a user can start a
# story right away without uploading a photo first. Each avatar is
# a plain text appearance description (exactly what a user-uploaded
# Avatar's own `description` field already holds — see
# amico_generate below), so these slot straight into the same
# character_reference/character_name prompt wiring as a saved
# Avatar, with no new image generation or database row required.
# The key is what the frontend sends back as `preset_avatar`.

PRESET_AVATARS = {
    "amara": {
        "name": "Ms. Amara",
        "gender": "female",
        "description": (
            "a warm, friendly young woman teacher with curly black "
            "hair, warm brown skin, glasses, wearing a soft yellow "
            "cardigan over a white blouse"
        ),
    },
    "priya": {
        "name": "Ms. Priya",
        "gender": "female",
        "description": (
            "a warm, friendly teacher with long straight dark hair "
            "tied in a ponytail, light brown skin, wearing a bright "
            "teal blouse and a simple necklace"
        ),
    },
    "daniel": {
        "name": "Mr. Daniel",
        "gender": "male",
        "description": (
            "a warm, friendly male teacher with short brown hair, "
            "light skin, glasses, wearing a navy sweater vest over "
            "a collared shirt"
        ),
    },
    "arjun": {
        "name": "Mr. Arjun",
        "gender": "male",
        "description": (
            "a warm, friendly male teacher with short black hair, "
            "a neat short beard, brown skin, wearing a light green "
            "collared shirt with sleeves rolled up"
        ),
    },
    "ananya": {
        "name": "Ananya",
        "gender": "female",
        "description": (
            "a cheerful young girl student with long wavy dark "
            "hair, a pink bow clip, light brown skin, wearing a "
            "white school shirt with a blue tie and a pink backpack"
        ),
    },
    "rohan": {
        "name": "Rohan",
        "gender": "male",
        "description": (
            "a cheerful young boy student with short curly dark "
            "hair, light brown skin, wearing a white school shirt "
            "with a blue tie and a navy backpack"
        ),
    },
    "mitali": {
        "name": "Mitali",
        "gender": "female",
        "description": (
            "a cheerful young girl student with dark hair in two "
            "braids, round glasses, light brown skin, wearing a "
            "white school shirt with a blue tie and a backpack"
        ),
    },
    "study_team": {
        "name": "Study Team",
        "gender": "group",
        "description": (
            "a group of three cheerful young students — a girl "
            "with long wavy dark hair and a pink bow, a boy with "
            "short curly dark hair, and a girl with dark hair in "
            "braids and round glasses — all in white school shirts "
            "with blue ties, standing together with arms around "
            "each other"
        ),
    },
    "mom": {
        "name": "Mom",
        "gender": "female",
        "description": (
            "a warm woman in her mid-40s with a big smile, long "
            "wavy auburn hair with warm highlights falling past "
            "her shoulders, warm light skin, pearl stud earrings, "
            "a thin gold necklace with a single pearl pendant, "
            "wearing a cream cardigan over a matching top"
        ),
    },
    "dad": {
        "name": "Dad",
        "gender": "male",
        "description": (
            "a warm man in his late-40s with a big smile, short "
            "wavy dark hair greying at the sides, black rectangular "
            "glasses, a neatly trimmed salt-and-pepper beard and "
            "mustache, warm light-tan skin, wearing a navy blue "
            "collared button-up shirt with a chest pocket"
        ),
    },
}

# Which PRESET_AVATARS are teachers (the rest are students). The
# AMICO screen lets the user pick one teacher AND one student.
PRESET_TEACHER_KEYS = {"amara", "priya", "daniel", "arjun"}

# Which PRESET_AVATARS make up the "Parents" quick-pick category —
# an optional third role the user can add alongside the teacher
# and/or student (see the parent_avatar merge in amico_generate).
PRESET_PARENT_KEYS = {"mom", "dad"}

# The individual students the "Study Team" preset stands for.
STUDY_TEAM_KEYS = ("ananya", "rohan", "mitali")

# Each value is spliced directly into the comic's setting
# instruction (see generate_amico_comic) so every panel's scene is
# grounded in the chosen place instead of the AI picking one freely.

PRESET_BACKGROUNDS = {
    "garden": "a bright, colorful outdoor garden with flowers, grass, and sunlight",
    "lakeside": "a calm lakeside with clear blue water, a grassy bank, and distant hills",
    "jungle": "a lush green jungle with tall trees, vines, and dappled sunlight",
    "breakfast_table": "a cozy kitchen breakfast table with morning light, plates, and cups",
}


client = (
    OpenAI(api_key=OPENAI_API_KEY)
    if OPENAI_API_KEY
    else None
)


# ============================================================
# FASTAPI
# ============================================================

app = FastAPI(
    title="AMIVI & AMICO API",
    description="Backend for Visual Learning and Comic Generation",
    version="2.3.0",
)


# ============================================================
# CORS
# ============================================================

# The dev-server origins plus whatever production frontend this was
# originally deployed to. If the live frontend ever moves (a new
# Vercel domain, a custom domain, a different host entirely) and
# this hardcoded list isn't updated, every request from production
# gets silently rejected by the BROWSER's CORS check — it never even
# reaches this server's logs as an error, so it's easy to miss.
# ALLOWED_ORIGINS lets the real domain be added via an environment
# variable (comma-separated) without touching code or redeploying
# from a new commit — set it in Render's dashboard if the frontend's
# origin isn't (or stops being) one of the defaults below.
_DEFAULT_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
    "https://comic-1-zbq8.onrender.com",
]

_env_origins = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

ALLOWED_ORIGINS = _DEFAULT_ORIGINS + [
    origin for origin in _env_origins if origin not in _DEFAULT_ORIGINS
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# STARTUP
# ============================================================

@app.on_event("startup")
def startup():

    if not OPENAI_API_KEY:
        print("WARNING: OPENAI_API_KEY is not set.")

    if not DATABASE_URL:
        print("WARNING: DATABASE_URL is not set.")

    if engine:
        create_tables()
        print("PostgreSQL tables are ready.")


# ============================================================
# REQUEST MODELS
# ============================================================

class AuthRegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    role: str = "student"  # "student" | "teacher"


class AuthLoginRequest(BaseModel):
    email: str
    password: str


class AuthSwitchRoleRequest(BaseModel):
    role: str  # "student" | "teacher"


class AmiviRequest(BaseModel):
    text: str = ""
    language: str = "en"
    generate_video: bool = True
    video_url: str | None = None
    # Build the lesson from an existing AMICO/Quiz/AMIVI project's
    # source material instead of free text (Essential Learning's
    # "generate the missing AMIVI for this chapter" button).
    source_project_id: int | None = None


class AmiviRegenerateImageRequest(BaseModel):
    project_id: int | None = None
    chunk_id: int | None = None
    text: str = ""
    slogan: str = ""
    description: str = ""
    image_prompt: str = ""
    language: str = "en"


class AmiviEditChunkRequest(BaseModel):
    project_id: int | None = None
    chunk_id: int | None = None
    text: str = ""
    slogan: str = ""
    description: str = ""
    voice_script: str = ""
    language: str = "en"


class AmiviVideoRequest(BaseModel):
    project_id: int


class AmicoPhotoStoryFromAmiviRequest(BaseModel):
    project_id: int
    language: str = "en"


class AmiviCompleteVisualRequest(BaseModel):
    project_id: int
    language: str = "en"


class AmicoRequest(BaseModel):
    homework_prompt: str = ""
    language: str = "en"

    # Pull the source material from an existing AMIVI project
    # instead of (or in addition to) free-typed homework_prompt.
    source_project_id: int | None = None

    # 2-7 panels per page, 1+ pages, matching the AMICO brief.
    panels_per_page: int = 4
    pages: int = 1

    # "horizontal" (wide grid, like the current sheet) or
    # "vertical" (single-column, stacked panels).
    layout: str = "horizontal"

    # A previously saved Avatar to keep the main character's
    # appearance consistent across panels.
    avatar_id: int | None = None

    # A quick-pick built-in avatar (see PRESET_AVATARS) — an
    # alternative to avatar_id for a user who hasn't uploaded a
    # photo of their own. Checked first if both are somehow set.
    preset_avatar: str | None = None

    # A quick-pick built-in TEACHER avatar (one of
    # PRESET_TEACHER_KEYS), chosen alongside the student above.
    # When both are set the comic gets both: the teacher explains,
    # the student(s) react.
    teacher_avatar: str | None = None

    # A quick-pick built-in PARENT avatar (one of
    # PRESET_PARENT_KEYS), optionally chosen alongside the
    # teacher/student above. Folds into the same fixed cast as the
    # teacher does — see the parent_avatar merge in amico_generate.
    parent_avatar: str | None = None

    # A quick-pick built-in story setting (see PRESET_BACKGROUNDS),
    # e.g. "garden", "lakeside", "jungle", "breakfast_table".
    background_setting: str | None = None


class AmicoRegeneratePanelRequest(BaseModel):
    project_id: int | None = None
    panel_number: int | None = None
    title: str = ""
    scene: str = ""
    image_prompt: str = ""


class AmicoEditPanelRequest(BaseModel):
    project_id: int
    panel_number: int
    title: str | None = None
    dialogue: str | None = None
    learning_point: str | None = None


class AmicoAddPanelRequest(BaseModel):
    project_id: int
    language: str = "en"
    insert_after: int = 0
    topic_hint: str = ""


class AmicoRecomposeRequest(BaseModel):
    project_id: int
    panels: list = []
    panels_per_page: int = 4
    layout: str = "horizontal"


class WrongAnswerRequest(BaseModel):
    quiz_id: int | None = None
    quiz_title: str = ""
    q: str = ""
    options: list = []
    correct: int = 0
    explanation: str = ""
    image_id: int | None = None
    video_id: int | None = None


# ------------------------------------------------------------
# COLLABORATIVE LEARNING ROOMS
# ------------------------------------------------------------

class RoomCreateRequest(BaseModel):
    name: str
    topic: str = ""
    description: str = ""
    display_name: str


class RoomJoinRequest(BaseModel):
    room_code: str
    display_name: str


class RoomMaterialRequest(BaseModel):
    member_token: str
    shared_material: str = ""


class RoomMessageRequest(BaseModel):
    member_token: str
    message: str


class RoomLinkRequest(BaseModel):
    member_token: str
    kind: str  # "amivi" | "amico" | "quiz"
    project_id: int


class RoomScoreRequest(BaseModel):
    member_token: str
    score: int
    total: int


class RoomLeaveRequest(BaseModel):
    member_token: str


# ------------------------------------------------------------
# TEACHER/STUDENT CLASSROOMS
# ------------------------------------------------------------

class ClassroomCreateRequest(BaseModel):
    name: str
    subject: str = ""
    description: str = ""
    display_name: str
    # Optional — Teacher Workspace's "Create New Class" form asks
    # for these; the older plain Classroom page's form doesn't send
    # them at all, which is fine, they just stay unset.
    grade_level: str = ""
    topic: str = ""


class ClassroomJoinRequest(BaseModel):
    class_code: str
    display_name: str


class AttachmentRef(BaseModel):
    media_asset_id: int
    filename: str = ""
    mime_type: str = ""


class AssignmentCreateRequest(BaseModel):
    member_token: str
    title: str
    instructions: str = ""
    # Optional — a teacher can assign just Visuals and/or a Comic
    # with no quiz at all. A quiz is only needed when the homework
    # should be auto-graded with a score.
    quiz_project_id: int | None = None
    amivi_project_id: int | None = None
    amico_project_id: int | None = None
    # "student" — no amico_project_id is attached; each student makes
    # and submits their own comic instead (see submit_assignment_comic
    # below). Anything else (including unset) is the original
    # behavior: amico_project_id, if any, is the teacher's own comic
    # for every student to view.
    amico_mode: str | None = None
    # Teacher Workspace additions — a manually-written Lesson, and/or
    # plain files, with no AI content at all.
    lesson_id: int | None = None
    attachments: list[AttachmentRef] = []
    due_at: str | None = None  # ISO 8601, optional


class LibraryCategorizeRequest(BaseModel):
    category: str
    group: str | None = None
    topic: str | None = None


class ComicSubmissionCreateRequest(BaseModel):
    member_token: str
    project_id: int


class SubmissionAnswer(BaseModel):
    question_index: int
    selected: int | None = None
    correct: int | None = None
    is_correct: bool = False


class SubmissionCreateRequest(BaseModel):
    member_token: str
    score: int
    total: int
    answers: list[SubmissionAnswer] = []
    # Progress saving: the quiz player calls /submit after EVERY
    # answer. The first call (no submission_id) creates the attempt,
    # later calls pass its id back to update the same row, and the
    # call after the last question sends completed=True. Old clients
    # that send neither field still create one completed row, as before.
    submission_id: int | None = None
    completed: bool = True


class ClassroomLeaveRequest(BaseModel):
    member_token: str


class ParentCodeRequest(BaseModel):
    member_token: str
    regenerate: bool = False


class ParentLoginRequest(BaseModel):
    parent_code: str


class TeacherCodeRequest(BaseModel):
    member_token: str
    regenerate: bool = False


class TeacherLoginRequest(BaseModel):
    teacher_code: str


class StudentCodeRequest(BaseModel):
    member_token: str
    regenerate: bool = False


class StudentLoginRequest(BaseModel):
    student_code: str


# ------------------------------------------------------------
# LIVE PRESENT — the teacher presents an AMIVI lesson / AMICO
# comic / quiz and every student in the class follows along on
# their own screen, slide for slide.
# ------------------------------------------------------------

class LiveStartRequest(BaseModel):
    member_token: str
    kind: str  # "amivi" | "amico" | "quiz"
    project_id: int


class LiveUpdateRequest(BaseModel):
    member_token: str
    position: int
    reveal: bool = False


class LiveStopRequest(BaseModel):
    member_token: str


class DesignSaveRequest(BaseModel):
    member_token: str
    title: str = ""
    data: dict = {}
    design_id: int | None = None


# ------------------------------------------------------------
# TEACHER WORKSPACE — manually-authored classes content, fully
# independent of AMIVI/AMICO/Quiz Generator. Every write here uses
# the same member_token + require_teacher() pattern as the rest of
# the Classroom endpoints above, not the platform-wide Bearer auth.
# ------------------------------------------------------------

class ClassroomUpdateRequest(BaseModel):
    member_token: str
    name: str | None = None
    subject: str | None = None
    grade_level: str | None = None
    topic: str | None = None
    description: str | None = None


class LessonCreateRequest(BaseModel):
    member_token: str
    title: str
    topic: str = ""
    description: str = ""
    content: str = ""
    status: str = "draft"  # "draft" | "published"
    attachments: list[AttachmentRef] = []


class LessonUpdateRequest(BaseModel):
    member_token: str
    title: str | None = None
    topic: str | None = None
    description: str | None = None
    content: str | None = None
    status: str | None = None
    attachments: list[AttachmentRef] | None = None


class MaterialCreateRequest(BaseModel):
    member_token: str
    title: str
    description: str = ""
    attachments: list[AttachmentRef] = []


CREATIVE_LEARNING_SHAPES = {"square", "wide", "tall", "circle"}


class CreativeLearningItemCreateRequest(BaseModel):
    member_token: str
    title: str
    url: str
    blurb: str = ""
    image_media_id: int | None = None
    card_shape: str = "square"


class CreativeLearningItemUpdateRequest(BaseModel):
    member_token: str
    title: str | None = None
    url: str | None = None
    blurb: str | None = None
    image_media_id: int | None = None
    card_shape: str | None = None


class ManualQuizQuestion(BaseModel):
    question: str
    options: list[str]
    correct: int
    explanation: str = ""
    image_media_id: int | None = None
    marks: int = 1
    # Set only on a question that came from "Generate from Lesson" —
    # which Microbit it was drawn from (e.g. "Microbit 2"), shown to
    # the teacher on the review screen so an answer/explanation can
    # be checked against the actual lesson content. Never set (and
    # never shown) on a question typed by hand via Start Blank.
    microbit_reference: str | None = None


class ManualQuizCreateRequest(BaseModel):
    member_token: str
    title: str
    description: str = ""
    duration_minutes: int | None = None
    status: str = "draft"  # "draft" | "published"
    questions: list[ManualQuizQuestion] = []
    # "manual" (Start Blank, hand-typed) or "generated" (reviewed
    # from an AI draft built off a lesson's Microbits). Anything
    # else collapses to "manual" below rather than erroring, so an
    # older client that never sends this field keeps working exactly
    # as before.
    created_via: str = "manual"
    # The quiz's own content language — "en" or "es". For a
    # generated quiz this must be the source lesson's language (see
    # generate_quiz_draft's response above); for Start Blank it's
    # whatever language the teacher is currently working in. Anything
    # unrecognized (including an older client that never sends this
    # field) collapses to "en" below, same pattern as created_via.
    language: str = "en"


class ManualQuizUpdateRequest(BaseModel):
    member_token: str
    title: str | None = None
    description: str | None = None
    duration_minutes: int | None = None
    status: str | None = None
    questions: list[ManualQuizQuestion] | None = None


class GenerateQuizDraftRequest(BaseModel):
    member_token: str
    # An AMIVI lesson already saved to this teacher's Library.
    source_project_id: int
    language: str = "en"


# ============================================================
# AUTH — REGISTER / LOGIN / SESSION
#
# The platform's real, account-based auth: email + password,
# hashed with bcrypt, session identified by an opaque token (the
# same "token in the browser" idea used everywhere else in this
# app — RoomMember, ClassroomMember — just platform-wide via
# UserSession instead of scoped to one room/classroom). The token
# travels as `Authorization: Bearer <token>` and is looked up via
# the get_current_user dependency on any endpoint that needs to
# know who's asking.
# ============================================================

def hash_password(password: str) -> str:

    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:

    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        # a malformed/missing hash should never match
        return False


def serialize_user(user) -> dict:

    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


# How long a login stays valid. Sessions used to never expire, so a
# token left on a shared school computer (or leaked) worked forever.
SESSION_MAX_AGE_DAYS = int(os.getenv("SESSION_MAX_AGE_DAYS", "30"))


def session_is_expired(session) -> bool:

    if not session.created_at:
        return False

    age = datetime.utcnow() - session.created_at

    return age.total_seconds() > SESSION_MAX_AGE_DAYS * 86400


def get_current_user(authorization: str | None = Header(default=None)):

    if not authorization or not authorization.lower().startswith("bearer "):

        raise HTTPException(status_code=401, detail="Not signed in.")

    token = authorization[7:].strip()

    if not token:
        raise HTTPException(status_code=401, detail="Not signed in.")

    db = SessionLocal()

    try:

        session = (
            db.query(UserSession)
            .filter(UserSession.token == token)
            .first()
        )

        if not session:
            raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")

        if session_is_expired(session):
            db.delete(session)
            db.commit()
            raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")

        user = db.query(User).filter(User.id == session.user_id).first()

        if not user:
            raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")

        return user

    finally:
        db.close()


def get_current_user_optional(authorization: str | None = Header(default=None)):
    """
    Same lookup as get_current_user, but returns None instead of
    raising when there's no (or an invalid) session — for endpoints
    like Classroom join/create that must keep working for someone
    who isn't logged into a real account, but should silently link
    the membership to their account when they are.
    """

    if not authorization or not authorization.lower().startswith("bearer "):
        return None

    token = authorization[7:].strip()

    if not token:
        return None

    db = SessionLocal()

    try:

        session = (
            db.query(UserSession)
            .filter(UserSession.token == token)
            .first()
        )

        if not session or session_is_expired(session):
            return None

        return db.query(User).filter(User.id == session.user_id).first()

    finally:
        db.close()


# ============================================================
# RATE LIMITING
#
# In-memory sliding-window limits, per process. Enough for a single
# Render instance; if the backend is ever scaled to several
# instances/workers, each keeps its own counts (limits become
# per-instance), and a shared store like Redis would be needed for
# exact global limits.
# ============================================================

class RateLimiter:

    def __init__(self):
        self._hits = {}
        self._lock = threading.Lock()

    def _prune(self, key, window, now):
        hits = self._hits.get(key)
        if hits is None:
            hits = self._hits[key] = deque()
        while hits and hits[0] <= now - window:
            hits.popleft()
        return hits

    def is_limited(self, key, limit, window):
        """True if `key` already has `limit` hits in the last `window` seconds."""
        now = time.monotonic()
        with self._lock:
            return len(self._prune(key, window, now)) >= limit

    def hit(self, key, limit, window):
        """Records a hit; returns False (without recording) if over the limit."""
        now = time.monotonic()
        with self._lock:
            hits = self._prune(key, window, now)
            if len(hits) >= limit:
                return False
            hits.append(now)
            # Opportunistic cleanup so idle keys don't pile up forever.
            if len(self._hits) > 50000:
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]
            return True

    def reset(self, key):
        with self._lock:
            self._hits.pop(key, None)


rate_limiter = RateLimiter()

# Login / registration. The per-IP limits are deliberately generous:
# a whole school class often shares one public IP address.
LOGIN_FAILS_PER_EMAIL = int(os.getenv("LOGIN_FAILS_PER_EMAIL", "10"))
LOGIN_ATTEMPTS_PER_IP = int(os.getenv("LOGIN_ATTEMPTS_PER_IP", "100"))
LOGIN_WINDOW_SECONDS = 15 * 60
REGISTER_PER_IP_PER_HOUR = int(os.getenv("REGISTER_PER_IP_PER_HOUR", "60"))

# Paid AI generation, per signed-in account per hour. "Heavy" = a
# full lesson/comic/quiz/photo story/avatar; "light" = one extra
# image, panel or narration on something already generated.
HEAVY_GENERATIONS_PER_HOUR = int(os.getenv("HEAVY_GENERATIONS_PER_HOUR", "40"))
LIGHT_GENERATIONS_PER_HOUR = int(os.getenv("LIGHT_GENERATIONS_PER_HOUR", "150"))


def client_ip(request: Request) -> str:
    """
    Render (like most hosts) sits behind a proxy, so request.client
    is the proxy, not the user. The proxy appends the real client
    address as the LAST X-Forwarded-For entry; earlier entries can
    be forged by the client, so they're ignored.
    """

    forwarded = request.headers.get("x-forwarded-for")

    if forwarded:
        last = forwarded.split(",")[-1].strip()
        if last:
            return last

    return request.client.host if request.client else "unknown"


def too_many_requests(detail):

    return HTTPException(status_code=429, detail=detail)


def limit_heavy_generation(current_user=Depends(get_current_user)):

    if not rate_limiter.hit(
        f"gen-heavy:{current_user.id}", HEAVY_GENERATIONS_PER_HOUR, 3600
    ):
        raise too_many_requests(
            "You've reached the hourly limit for creating new content. "
            "Please wait a little while and try again."
        )


def limit_light_generation(current_user=Depends(get_current_user)):

    if not rate_limiter.hit(
        f"gen-light:{current_user.id}", LIGHT_GENERATIONS_PER_HOUR, 3600
    ):
        raise too_many_requests(
            "You've made a lot of edits in a short time. "
            "Please wait a little while and try again."
        )


@app.post("/api/auth/register")
def auth_register(payload: AuthRegisterRequest, request: Request):

    if not rate_limiter.hit(
        f"register-ip:{client_ip(request)}", REGISTER_PER_IP_PER_HOUR, 3600
    ):
        raise too_many_requests(
            "Too many accounts have been created from this network "
            "recently. Please try again later."
        )

    name = payload.name.strip()
    email = payload.email.strip().lower()
    password = payload.password
    role = payload.role.strip().lower() if payload.role else "student"

    if not name:
        raise HTTPException(status_code=400, detail="Your name is required.")

    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="A valid email is required.")

    if not password or len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    if role not in ("student", "teacher"):
        role = "student"

    db = SessionLocal()

    try:

        existing = db.query(User).filter(User.email == email).first()

        if existing:
            raise HTTPException(status_code=409, detail="An account with that email already exists.")

        user = User(
            name=name,
            email=email,
            role=role,
            password_hash=hash_password(password),
        )

        db.add(user)
        db.commit()
        db.refresh(user)

        session = UserSession(
            user_id=user.id,
            token=secrets.token_urlsafe(32),
        )

        db.add(session)
        db.commit()

        return {
            "status": "success",
            "user": serialize_user(user),
            "token": session.token,
        }

    finally:
        db.close()


@app.post("/api/auth/login")
def auth_login(payload: AuthLoginRequest, request: Request):

    email = payload.email.strip().lower()
    password = payload.password

    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are both required.")

    email_key = f"login-fail:{email}"

    if not rate_limiter.hit(
        f"login-ip:{client_ip(request)}", LOGIN_ATTEMPTS_PER_IP, LOGIN_WINDOW_SECONDS
    ) or rate_limiter.is_limited(
        email_key, LOGIN_FAILS_PER_EMAIL, LOGIN_WINDOW_SECONDS
    ):
        raise too_many_requests(
            "Too many login attempts. Please wait 15 minutes and try again."
        )

    db = SessionLocal()

    try:

        user = db.query(User).filter(User.email == email).first()

        if not user or not user.password_hash or not verify_password(password, user.password_hash):
            rate_limiter.hit(email_key, LOGIN_FAILS_PER_EMAIL, LOGIN_WINDOW_SECONDS)
            raise HTTPException(status_code=401, detail="Incorrect email or password.")

        rate_limiter.reset(email_key)

        session = UserSession(
            user_id=user.id,
            token=secrets.token_urlsafe(32),
        )

        db.add(session)
        db.commit()

        return {
            "status": "success",
            "user": serialize_user(user),
            "token": session.token,
        }

    finally:
        db.close()


@app.post("/api/auth/logout")
def auth_logout(authorization: str | None = Header(default=None)):

    if not authorization or not authorization.lower().startswith("bearer "):
        return {"status": "success"}

    token = authorization[7:].strip()

    db = SessionLocal()

    try:

        session = db.query(UserSession).filter(UserSession.token == token).first()

        if session:
            db.delete(session)
            db.commit()

        return {"status": "success"}

    finally:
        db.close()


@app.get("/api/auth/me")
def auth_me(current_user=Depends(get_current_user)):

    return {"user": serialize_user(current_user)}


# Lets a signed-in person flip their OWN account between the
# Teacher and Student experiences in place — same account, same
# saved Library content, no re-registering. Mainly for testing/
# demoing both sides of the platform without two separate logins.
@app.post("/api/auth/switch_role")
def auth_switch_role(
    payload: AuthSwitchRoleRequest,
    current_user=Depends(get_current_user),
):

    role = payload.role.strip().lower()

    if role not in ("student", "teacher"):

        raise HTTPException(
            status_code=400,
            detail='role must be "student" or "teacher".',
        )

    db = SessionLocal()

    try:

        user = db.query(User).filter(User.id == current_user.id).first()

        if not user:
            raise HTTPException(status_code=404, detail="Account not found.")

        user.role = role

        db.commit()
        db.refresh(user)

        return {"user": serialize_user(user)}

    finally:
        db.close()


# ============================================================
# BASIC HELPERS
# ============================================================

def require_services():

    if not client:
        raise HTTPException(
            status_code=500,
            detail="OPENAI_API_KEY is not set.",
        )

    if not SessionLocal:
        raise HTTPException(
            status_code=500,
            detail="DATABASE_URL is not set.",
        )


class UserFacingError(Exception):
    """
    An error whose message is written for the end user (e.g. "Could
    not extract enough spoken content from the video."). Raise this
    instead of a plain Exception when the text should reach the
    browser as-is; every other unexpected error is replaced by a
    generic message in friendly_error_detail().
    """


GENERIC_ERROR_MESSAGE = (
    "Something went wrong on our side. Please try again in a "
    "moment — if it keeps happening, contact support"
)


def friendly_error_detail(exc):
    """
    Turns an exception caught by an endpoint's catch-all handler
    into the text sent to the browser.

    - Known OpenAI failure modes (out of credits, rate limited,
      blocked by moderation) become short, plain-language messages
      — this was added after a real production incident where a
      client saw raw "insufficient_quota" SDK text.
    - UserFacingError messages pass through unchanged.
    - Anything else used to be sent verbatim, which could expose
      internals (file paths, database errors, raw model output). It
      is now logged server-side with its full traceback under a
      short reference code, and the browser only gets a generic
      message carrying that same code, so a report from a user can
      still be matched to the exact log entry.
    """

    text = str(exc)
    lowered = text.lower()

    if (
        "insufficient_quota" in lowered
        or "credit_balance_exhausted" in lowered
    ):

        return (
            "We're temporarily unable to generate new content — "
            "our AI service has run out of credits. Please try "
            "again later."
        )

    if (
        "rate_limit_exceeded" in lowered
        or "rate limit" in lowered
    ):

        return (
            "We're receiving a lot of requests right now — please "
            "wait a moment and try again."
        )

    if "moderation_blocked" in lowered:

        return (
            "That request was blocked by our content safety "
            "system. Please try different wording or a different "
            "photo."
        )

    if isinstance(exc, UserFacingError):
        return text

    import traceback

    ref = uuid.uuid4().hex[:8]

    print(
        f"ERROR ref={ref}: unhandled {type(exc).__name__}\n"
        + "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__)
        )
    )

    return f"{GENERIC_ERROR_MESSAGE} (ref {ref})."


def require_project_access(project_id, current_user):
    """
    Loads a project and makes sure the signed-in user may touch it.
    Same rule as the Library endpoints: legacy (pre-auth) projects
    with no owner stay accessible; a project owned by someone else
    is reported as not-found rather than forbidden, so we don't
    leak whether a given project id exists. Returns None when
    project_id is None (an unsaved, in-progress generation).
    """

    if project_id is None:
        return None

    project = get_project(project_id)

    if project.user_id is not None and project.user_id != current_user.id:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    return project


def require_project_source_access(project_id, current_user):
    """
    Read-only variant of require_project_access, for endpoints that
    only USE a project as source material for something new (an
    AMICO comic, a Photo Story, a Quiz, an AMIVI lesson) and never
    change it.

    On top of the owner rule, it also allows a project the teacher
    attached to an assignment in a classroom this account belongs
    to. A teacher creates the homework with their own account and a
    student opens it with theirs, so the student is never the owner.
    Without this, "Send to AMICO" or "Quiz" from an assigned lesson
    failed with "Project not found."

    Classroom membership is matched by account (ClassroomMember.
    user_id), which is set when the student joins or logs in to the
    class while signed in. Anything else is still reported as
    not-found, as before.
    """

    if project_id is None:
        return None

    project = get_project(project_id)

    if project.user_id is None or project.user_id == current_user.id:
        return project

    db = SessionLocal()

    try:

        assigned_to_me = (
            db.query(Assignment.id)
            .join(
                ClassroomMember,
                ClassroomMember.classroom_id == Assignment.classroom_id,
            )
            .filter(
                ClassroomMember.user_id == current_user.id,
                (
                    (Assignment.amivi_project_id == project.id)
                    | (Assignment.amico_project_id == project.id)
                    | (Assignment.quiz_project_id == project.id)
                ),
            )
            .first()
        )

    finally:
        db.close()

    if not assigned_to_me:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    return project


# ============================================================
# GUARDRAILS
# (AMIVI, AMICO and Quiz are used by students and teachers —
# every piece of free text and every uploaded photo passes
# through here before it reaches a model, and every generated
# image is forced into a kid-safe style.)
# ============================================================

MODERATION_MODEL = "omni-moderation-latest"

KID_SAFE_IMAGE_SUFFIX = (
    " The image must be clearly safe and appropriate for "
    "children: bright, friendly, educational art style. "
    "No violence, weapons, blood, gore, or scary/disturbing "
    "imagery. No nudity, no suggestive poses, no adult or "
    "revealing clothing of any kind. Any people shown must be "
    "fully and modestly dressed in ordinary, everyday, "
    "age-appropriate clothing suitable for a children's "
    "classroom."
)


# Categories that always block text, even educational/historical/
# literary material, because a K-12 learning tool has no legitimate
# reason to surface them. Plain "violence" and "illicit" are
# deliberately left OUT of this list: a lesson on Macbeth, World
# War 2, the French Revolution, or any number of other standard
# classroom topics is going to involve violence in the subject
# matter, and OpenAI's moderation model flags that broad category
# even for an innocuous title/topic line with nothing graphic in
# it (e.g. "Macbeth by Shakespeare - key points, 12 panels"). The
# categories below stay blocked because they have no educational
# upside at any age.
BLOCKED_MODERATION_CATEGORIES = (
    "sexual",
    "sexual_minors",
    "hate",
    "hate_threatening",
    "harassment_threatening",
    "self_harm",
    "self_harm_intent",
    "self_harm_instructions",
    "violence_graphic",
    "illicit_violent",
)


def moderate_text(text, context="This"):
    """
    Blocks clearly unsafe text (sexual, sexual/minors, hateful,
    self-harm, graphic violence, etc.) using OpenAI's moderation
    endpoint. Deliberately does NOT block on the broad "violence"
    or "illicit" categories alone — see BLOCKED_MODERATION_CATEGORIES
    above — so that legitimate educational material covering history,
    literature, or current events (which routinely mentions war,
    death, murder, etc. without being graphic) isn't rejected.
    Fails OPEN (allows the request through) if the moderation
    call itself errors, so a transient API hiccup never blocks
    normal classroom use.
    """

    if not text or not text.strip() or not client:
        return

    try:

        result = client.moderations.create(
            model=MODERATION_MODEL,
            input=text[:8000],
        )

        categories = result.results[0].categories

        flagged = any(
            getattr(categories, cat, False)
            for cat in BLOCKED_MODERATION_CATEGORIES
        )

    except Exception as exc:

        print(
            f"Text moderation check failed "
            f"(allowing through): {exc}"
        )
        return

    if flagged:

        raise HTTPException(
            status_code=400,
            detail=(
                f"{context} isn't appropriate for this "
                "learning tool. Please use age-appropriate, "
                "educational content only."
            ),
        )


def moderate_image_bytes(image_bytes, mime_type, context="This photo"):
    """
    Same idea as moderate_text but for an uploaded photo (avatar
    photo, photo-story photo). Fails open on any error.
    """

    if not image_bytes or not client:
        return

    try:

        encoded = base64.b64encode(
            image_bytes
        ).decode("utf-8")

        result = client.moderations.create(
            model=MODERATION_MODEL,
            input=[
                {
                    "type": "image_url",
                    "image_url": {
                        "url": (
                            f"data:{mime_type};base64,{encoded}"
                        )
                    },
                }
            ],
        )

        flagged = result.results[0].flagged

    except Exception as exc:

        print(
            f"Image moderation check failed "
            f"(allowing through): {exc}"
        )
        return

    if flagged:

        raise HTTPException(
            status_code=400,
            detail=(
                f"{context} isn't appropriate for this "
                "learning tool. Please upload a different photo."
            ),
        )


def verify_educational_content(text, min_length=12):
    """
    Scope-lock: rejects text that plainly isn't educational /
    learning material (off-topic chit-chat, personal messages,
    etc.). Skips very short strings and fails open on errors.
    """

    text = (text or "").strip()

    if len(text) < min_length or not client:
        return

    try:

        result = call_json_model(
            LUNA_MODEL,
            (
                "You are a strict content-scope classifier for a "
                "K-12 educational app used by students and "
                "teachers. Decide whether the supplied text is "
                "educational / learning material suitable for a "
                "classroom: a topic, subject matter, textbook "
                "excerpt, article, or homework prompt all count. "
                "Off-topic chit-chat, personal messages, adult "
                "content, or anything unrelated to learning "
                "should be rejected.\n\n"
                'Return ONLY JSON: {"is_educational": true or false}'
            ),
            text[:4000],
        )

    except Exception as exc:

        print(
            f"Educational-scope check failed "
            f"(allowing through): {exc}"
        )
        return

    if result.get("is_educational") is False:

        raise HTTPException(
            status_code=400,
            detail=(
                "Please use educational / learning material "
                "only — this doesn't look like study content."
            ),
        )


def guard_learning_input(text, context="This"):
    """
    Combined guardrail for a primary content field a student or
    teacher submits directly (a topic, pasted material, extracted
    file text, a homework prompt): must pass moderation AND look
    like real educational content.
    """

    moderate_text(text, context)
    verify_educational_content(text)


def get_language_instruction(language: str) -> str:

    if language == "es":

        return (
            "Generate ALL output in natural, child-friendly Spanish. "
            "Do not mix English and Spanish. "
            "All chunks, slogans, descriptions, image prompts, "
            "dialogue and narration must be written in Spanish."
        )

    return "Generate all output in English."


def call_json_model(
    model: str,
    instructions: str,
    user_input: str,
) -> dict:

    require_services()

    response = client.responses.create(
        model=model,
        instructions=instructions,
        input=user_input,
    )

    raw_output = response.output_text.strip()

    raw_output = (
        raw_output
        .replace("```json", "")
        .replace("```", "")
        .strip()
    )

    try:
        return json.loads(raw_output)

    except json.JSONDecodeError as exc:

        raise Exception(
            f"{model} returned invalid JSON: "
            f"{exc}. Output: {raw_output[:1500]}"
        )


# ============================================================
# DATABASE HELPERS
# ============================================================

def save_project(
    project_type,
    title,
    input_text,
    language,
    data,
    user_id=None,
):

    db = SessionLocal()

    try:

        row = Project(
            project_type=project_type,
            title=title,
            input_text=input_text,
            language=language,
            data=data,
            user_id=user_id,
        )

        db.add(row)
        db.commit()
        db.refresh(row)

        return row.id

    finally:
        db.close()


def save_media(
    data: bytes,
    filename: str,
    mime_type: str,
    asset_type: str,
    project_id=None,
):

    db = SessionLocal()

    try:

        row = MediaAsset(
            project_id=project_id,
            asset_type=asset_type,
            filename=filename,
            mime_type=mime_type,
            data=data,
        )

        db.add(row)
        db.commit()
        db.refresh(row)

        return row.id

    finally:
        db.close()


def save_amivi_chunk(
    project_id,
    chunk_number,
    key_point,
    text,
    slogan,
    description,
    image_id,
    audio_id,
    voice_script,
    image2_id=None,
    mcq_question=None,
    mcq_option_a=None,
    mcq_option_b=None,
    mcq_correct=None,
):

    db = SessionLocal()

    try:

        row = AmiviChunk(
            project_id=project_id,
            chunk_number=chunk_number,
            key_point=key_point,
            text=text,
            slogan=slogan,
            description=description,
            image_id=image_id,
            image2_id=image2_id,
            audio_id=audio_id,
            voice_script=voice_script,
            mcq_question=mcq_question,
            mcq_option_a=mcq_option_a,
            mcq_option_b=mcq_option_b,
            mcq_correct=mcq_correct,
        )

        db.add(row)
        db.commit()
        db.refresh(row)

        return row.id

    finally:
        db.close()


def save_comic(
    project_id,
    title,
    data,
):

    db = SessionLocal()

    try:

        row = Comic(
            project_id=project_id,
            title=title,
            data=data,
        )

        db.add(row)
        db.commit()
        db.refresh(row)

        return row.id

    finally:
        db.close()


def save_quiz(
    project_id,
    title,
    data,
):

    db = SessionLocal()

    try:

        row = Quiz(
            project_id=project_id,
            title=title,
            data=data,
        )

        db.add(row)
        db.commit()
        db.refresh(row)

        return row.id

    finally:
        db.close()


def save_wrong_answer(
    user_id,
    quiz_id,
    quiz_title,
    question_text,
    options,
    correct,
    explanation,
    image_id,
    video_id,
):

    db = SessionLocal()

    try:

        row = WrongAnswer(
            user_id=user_id,
            quiz_id=quiz_id,
            quiz_title=quiz_title,
            question_text=question_text,
            options=options,
            correct=correct,
            explanation=explanation,
            image_id=image_id,
            video_id=video_id,
        )

        db.add(row)
        db.commit()
        db.refresh(row)

        return row.id

    finally:
        db.close()


def list_wrong_answers(user_id: int):

    db = SessionLocal()

    try:

        return (
            db.query(WrongAnswer)
            .filter(WrongAnswer.user_id == user_id)
            .order_by(WrongAnswer.created_at.desc())
            .all()
        )

    finally:
        db.close()


def delete_wrong_answer(wrong_answer_id: int, user_id: int):

    db = SessionLocal()

    try:

        row = (
            db.query(WrongAnswer)
            .filter(
                WrongAnswer.id == wrong_answer_id,
                WrongAnswer.user_id == user_id,
            )
            .first()
        )

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Wrong answer not found.",
            )

        db.delete(row)
        db.commit()

    finally:
        db.close()


def get_media(media_id: int):

    db = SessionLocal()

    try:

        row = (
            db.query(MediaAsset)
            .filter(
                MediaAsset.id == media_id
            )
            .first()
        )

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Media not found.",
            )

        return row

    finally:
        db.close()


def get_project(project_id: int):

    db = SessionLocal()

    try:

        row = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Project not found.",
            )

        return row

    finally:
        db.close()


def list_projects(project_type: str | None = None, user_id: int | None = None):

    db = SessionLocal()

    try:

        query = db.query(Project)

        if user_id is not None:
            # Own projects plus legacy (pre-auth, ownerless) ones —
            # same visibility rule as the Library.
            query = query.filter(
                (Project.user_id == user_id) | (Project.user_id.is_(None))
            )

        if project_type:

            query = query.filter(
                Project.project_type == project_type
            )

        return (
            query.order_by(Project.id.desc())
            .limit(100)
            .all()
        )

    finally:
        db.close()


def get_comic(comic_id: int):

    db = SessionLocal()

    try:

        row = (
            db.query(Comic)
            .filter(Comic.id == comic_id)
            .first()
        )

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Comic not found.",
            )

        return row

    finally:
        db.close()


def list_comics(user_id: int | None = None):

    db = SessionLocal()

    try:

        query = db.query(Comic)

        if user_id is not None:
            query = query.join(Project, Comic.project_id == Project.id).filter(
                (Project.user_id == user_id) | (Project.user_id.is_(None))
            )

        return (
            query
            .order_by(Comic.id.desc())
            .limit(100)
            .all()
        )

    finally:
        db.close()


def update_comic(comic_id: int, data: dict):

    db = SessionLocal()

    try:

        row = (
            db.query(Comic)
            .filter(Comic.id == comic_id)
            .first()
        )

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Comic not found.",
            )

        row.data = data

        db.add(row)
        db.commit()
        db.refresh(row)

        return row

    finally:
        db.close()


def latest_comic_for_project(project_id: int):

    db = SessionLocal()

    try:

        return (
            db.query(Comic)
            .filter(Comic.project_id == project_id)
            .order_by(Comic.id.desc())
            .first()
        )

    finally:
        db.close()


def latest_quiz_for_project(project_id: int):

    db = SessionLocal()

    try:

        return (
            db.query(Quiz)
            .filter(Quiz.project_id == project_id)
            .order_by(Quiz.id.desc())
            .first()
        )

    finally:
        db.close()


def list_amivi_chunks_for_project(project_id: int):

    db = SessionLocal()

    try:

        return (
            db.query(AmiviChunk)
            .filter(AmiviChunk.project_id == project_id)
            .order_by(AmiviChunk.chunk_number.asc())
            .all()
        )

    finally:
        db.close()


def update_project_data(project_id: int, patch: dict):
    """
    Merges `patch` into the project's existing `data` JSON
    (creating it if it doesn't exist yet) instead of overwriting
    it. Used after generation finishes to record things like
    `thumbnail_media_id` / `video_id`, once the underlying media
    actually exists.

    Best-effort: swallows errors so a Library bookkeeping hiccup
    never breaks the AMIVI/AMICO generation flow that's already
    returned its result to the user.
    """

    db = SessionLocal()

    try:

        row = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if not row:
            return

        merged = dict(row.data or {})
        merged.update(patch)
        row.data = merged

        db.add(row)
        db.commit()

    except Exception as exc:

        print(
            f"update_project_data failed for "
            f"project {project_id} (non-fatal): {exc}"
        )
        db.rollback()

    finally:
        db.close()


def delete_project(project_id: int):
    """
    Deletes a project. Related media, AMIVI chunks, comics and
    quizzes are removed automatically via the existing PostgreSQL
    foreign-key ON DELETE CASCADE relationships defined in
    models.py — no manual cleanup needed here.
    """

    db = SessionLocal()

    try:

        row = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Project not found.",
            )

        db.delete(row)
        db.commit()

    finally:
        db.close()


def save_avatar(
    name,
    description,
    image_id,
    user_id=None,
):

    db = SessionLocal()

    try:

        row = Avatar(
            name=name,
            description=description,
            image_id=image_id,
            user_id=user_id,
        )

        db.add(row)
        db.commit()
        db.refresh(row)

        return row.id

    finally:
        db.close()


def list_avatars(user_id: int):

    # Scoped strictly to this account — an avatar created by one
    # user must never show up, or be usable, in another user's
    # "Character Avatar" picker.

    db = SessionLocal()

    try:

        return (
            db.query(Avatar)
            .filter(Avatar.user_id == user_id)
            .order_by(Avatar.id.desc())
            .limit(100)
            .all()
        )

    finally:
        db.close()


def get_avatar(avatar_id: int, user_id: int | None = None):

    db = SessionLocal()

    try:

        row = (
            db.query(Avatar)
            .filter(Avatar.id == avatar_id)
            .first()
        )

        # Reported as a plain "not found" rather than "forbidden" —
        # same pattern used for projects elsewhere — so a mismatched
        # avatar_id can't be used to probe whether another account's
        # avatar exists.
        if not row or (
            user_id is not None
            and row.user_id != user_id
        ):

            raise HTTPException(
                status_code=404,
                detail="Avatar not found.",
            )

        return row

    finally:
        db.close()


def delete_avatar(avatar_id: int, user_id: int):

    db = SessionLocal()

    try:

        row = (
            db.query(Avatar)
            .filter(Avatar.id == avatar_id)
            .first()
        )

        if not row or row.user_id != user_id:

            raise HTTPException(
                status_code=404,
                detail="Avatar not found.",
            )

        db.delete(row)
        db.commit()

    finally:
        db.close()


# ============================================================
# FILE EXTRACTION
# ============================================================

def extract_text_from_file(
    file_bytes: bytes,
    filename: str,
) -> str:

    extension = os.path.splitext(
        filename
    )[1].lower()

    # TXT
    if extension == ".txt":

        return file_bytes.decode(
            "utf-8",
            errors="ignore",
        )

    # PDF
    if extension == ".pdf":

        reader = PdfReader(
            io.BytesIO(file_bytes)
        )

        pages = []

        for page in reader.pages:

            text = page.extract_text()

            if text:
                pages.append(text)

        return "\n".join(pages)

    # DOCX
    if extension == ".docx":

        document = Document(
            io.BytesIO(file_bytes)
        )

        return "\n".join(
            paragraph.text
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        )

    raise HTTPException(
        status_code=400,
        detail=(
            "Unsupported file type. "
            "Supported formats: PDF, DOCX and TXT."
        ),
    )


# ============================================================
# WEBSITE URL EXTRACTION (AMIVI "paste a website URL" option —
# pulls the readable article text out of a webpage, the same way
# extract_text_from_file does for an uploaded document)
# ============================================================

def assert_public_url(url: str) -> None:
    """
    Refuses any URL whose host resolves to a private, loopback,
    link-local or otherwise internal address, so the server can't
    be used to read its own internal network (localhost services,
    the cloud metadata endpoint at 169.254.169.254, etc.) through
    the "paste a URL" features.
    """

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:

        raise HTTPException(
            status_code=400,
            detail="Please provide a valid http/https URL.",
        )

    try:

        infos = socket.getaddrinfo(parsed.hostname, None)

    except socket.gaierror:

        raise HTTPException(
            status_code=400,
            detail="Couldn't find that website — check the link and try again.",
        )

    for info in infos:

        ip = ipaddress.ip_address(info[4][0].split("%")[0])

        if not ip.is_global or ip.is_multicast:

            raise HTTPException(
                status_code=400,
                detail="That URL points to a private or internal address and can't be used.",
            )


def extract_text_from_url(url: str) -> str:

    if not url or not url.strip():

        raise HTTPException(
            status_code=400,
            detail="Please provide a URL.",
        )

    url = url.strip()

    if not re.match(r"^https?://", url, re.IGNORECASE):

        url = f"https://{url}"

    try:

        # Redirects are followed by hand (max 5 hops) so every hop
        # is checked by assert_public_url — otherwise a public URL
        # could simply redirect to an internal one.
        response = None

        for _ in range(6):

            assert_public_url(url)

            response = requests.get(
                url,
                timeout=15,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (compatible; VLQ-AMIVI/1.0; "
                        "+https://vlq.app)"
                    ),
                },
                # A page could be huge (or not actually a text page at
                # all) — cap how much we'll read instead of buffering
                # an unbounded response.
                stream=True,
                allow_redirects=False,
            )

            if response.is_redirect and response.headers.get("location"):

                url = urljoin(url, response.headers["location"])
                response.close()
                continue

            break

        else:

            raise HTTPException(
                status_code=400,
                detail="That URL redirects too many times.",
            )

        response.raise_for_status()

        content_type = (
            response.headers.get("content-type", "")
        ).lower()

        if "html" not in content_type and "text" not in content_type:

            raise HTTPException(
                status_code=400,
                detail=(
                    "That URL doesn't look like a readable "
                    "webpage (not an HTML/text page)."
                ),
            )

        max_bytes = 5 * 1024 * 1024  # 5 MB cap

        raw = b""

        for chunk in response.iter_content(
            chunk_size=65536
        ):

            raw += chunk

            if len(raw) >= max_bytes:
                break

    except HTTPException:
        raise

    except requests.exceptions.RequestException as exc:

        print(f"URL fetch failed for {url}: {exc}")

        raise HTTPException(
            status_code=400,
            detail=(
                "Couldn't fetch that URL — it may be "
                "unreachable, blocking automated requests, or "
                "the link may be incorrect."
            ),
        )

    soup = BeautifulSoup(
        raw,
        "html.parser",
    )

    for tag in soup(
        [
            "script",
            "style",
            "nav",
            "header",
            "footer",
            "aside",
            "noscript",
            "form",
            "svg",
        ]
    ):

        tag.decompose()

    # Prefer the page's main content container when there clearly
    # is one, so navigation/sidebar clutter around it (that isn't
    # already caught by the tag strip above) doesn't dilute the
    # actual article text.
    main_container = (
        soup.find("article")
        or soup.find("main")
        or soup.find(
            id=re.compile(r"content", re.IGNORECASE)
        )
        or soup.body
        or soup
    )

    text = main_container.get_text(
        separator="\n",
    )

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    cleaned = "\n".join(lines)

    cleaned = re.sub(
        r"\n{3,}",
        "\n\n",
        cleaned,
    )

    # Keep this in line with the other "too thin to be real
    # material" guards elsewhere in AMIVI/Quiz generation instead
    # of silently handing the model an almost-empty page.
    if len(cleaned) < 200:

        raise HTTPException(
            status_code=400,
            detail=(
                "Couldn't find enough readable text on that "
                "page to build a lesson from."
            ),
        )

    # A very long page is trimmed rather than rejected — the
    # downstream AMIVI/quiz generation prompts already work from
    # as much material as is given them.
    max_chars = 20000

    if len(cleaned) > max_chars:

        cleaned = cleaned[:max_chars]

    return cleaned


# ============================================================
# VIDEO URL EXTRACTION
# ============================================================

def clean_caption_text(
    text: str,
) -> str:

    text = re.sub(
        r"<[^>]+>",
        " ",
        text,
    )

    text = re.sub(
        r"\[[^\]]*\]",
        " ",
        text,
    )

    text = re.sub(
        r"\([^)]*\)",
        " ",
        text,
    )

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


def get_caption_url(
    caption_dict,
    language,
):

    if not caption_dict:
        return None

    language = (
        language or "en"
    ).lower()

    preferred_languages = (
        [
            "es",
            "es-ES",
            "en",
            "en-US",
            "en-GB",
        ]
        if language == "es"
        else [
            "en",
            "en-US",
            "en-GB",
            "es",
            "es-ES",
        ]
    )

    for preferred in preferred_languages:

        if preferred in caption_dict:

            tracks = caption_dict[
                preferred
            ]

            if tracks:
                return tracks[-1].get(
                    "url"
                )

    for key, tracks in caption_dict.items():

        if key.lower().startswith(
            language
        ):

            if tracks:
                return tracks[-1].get(
                    "url"
                )

    for tracks in caption_dict.values():

        if tracks:

            url = tracks[-1].get(
                "url"
            )

            if url:
                return url

    return None


def parse_vtt_text(
    vtt_text: str,
) -> str:

    lines = []

    for raw_line in vtt_text.splitlines():

        line = raw_line.strip()

        if not line:
            continue

        if line.upper() == "WEBVTT":
            continue

        if "-->" in line:
            continue

        if re.match(
            r"^\d+$",
            line,
        ):
            continue

        line = re.sub(
            r"<[^>]+>",
            "",
            line,
        )

        if line:
            lines.append(line)

    cleaned = []
    previous = None

    for line in lines:

        if line != previous:
            cleaned.append(line)

        previous = line

    return clean_caption_text(
        " ".join(cleaned)
    )


def transcribe_video_audio(
    audio_path: str,
    language: str = "en",
) -> str:

    require_services()

    with open(
        audio_path,
        "rb",
    ) as audio_file:

        transcript = (
            client.audio.transcriptions.create(
                model=TRANSCRIBE_MODEL,
                file=audio_file,
            )
        )

    if hasattr(
        transcript,
        "text",
    ):
        return transcript.text

    return str(transcript)


def extract_video_text(
    video_url: str,
    language: str = "en",
) -> dict:

    if not video_url:

        raise HTTPException(
            status_code=400,
            detail="Video URL is required.",
        )

    assert_public_url(video_url)

    parsed = urlparse(
        video_url
    )

    if parsed.scheme not in {
        "http",
        "https",
    }:

        raise HTTPException(
            status_code=400,
            detail=(
                "Please provide a valid "
                "http/https video URL."
            ),
        )

    temp_dir = tempfile.mkdtemp(
        prefix="amivi_video_"
    )

    try:

        info_options = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
        }

        with yt_dlp.YoutubeDL(
            info_options
        ) as ydl:

            info = ydl.extract_info(
                video_url,
                download=False,
            )

        title = info.get(
            "title",
            "Video",
        )

        duration = info.get(
            "duration"
        )

        caption_url = (
            get_caption_url(
                info.get("subtitles"),
                language,
            )
            or
            get_caption_url(
                info.get("automatic_captions"),
                language,
            )
        )

        if caption_url:

            response = requests.get(
                caption_url,
                timeout=30,
            )

            response.raise_for_status()

            caption_text = parse_vtt_text(
                response.text
            )

            if len(caption_text) > 100:

                return {
                    "title": title,
                    "duration": duration,
                    "text": caption_text,
                    "source": "captions",
                    "url": video_url,
                }

        output_template = os.path.join(
            temp_dir,
            "%(id)s.%(ext)s",
        )

        download_options = {
            "format": "bestaudio/best",
            "outtmpl": output_template,
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
        }

        with yt_dlp.YoutubeDL(
            download_options
        ) as ydl:

            info = ydl.extract_info(
                video_url,
                download=True,
            )

            title = info.get(
                "title",
                title,
            )

            duration = info.get(
                "duration",
                duration,
            )

        downloaded_files = [
            path
            for path in glob.glob(
                os.path.join(
                    temp_dir,
                    "*",
                )
            )
            if os.path.isfile(path)
        ]

        if not downloaded_files:

            raise UserFacingError(
                "The video audio could not be downloaded."
            )

        transcript_text = (
            transcribe_video_audio(
                downloaded_files[0],
                language,
            )
        )

        transcript_text = clean_caption_text(
            transcript_text
        )

        if len(transcript_text) < 50:

            raise UserFacingError(
                "Could not extract enough spoken content from the video."
            )

        return {
            "title": title,
            "duration": duration,
            "text": transcript_text,
            "source": "openai_transcription",
            "url": video_url,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=400,
            detail=(
                str(exc)
                if isinstance(exc, UserFacingError)
                else (
                    "Could not process this video URL. Make sure "
                    "it's a public video link and try again."
                )
            ),
        )

    finally:

        shutil.rmtree(
            temp_dir,
            ignore_errors=True,
        )


# ============================================================
# AMIVI
# ============================================================

def derive_fallback_title(text, max_words=6):
    """
    Builds a short, on-topic fallback title directly from what the
    person typed, for the rare case the AI's own title generation
    comes back empty. Takes the first line/sentence, trims it to a
    handful of words, and only falls back to a generic label if
    there's truly nothing usable to work with.
    """

    text = (text or "").strip()

    if not text:
        return "AMIVI Visual Learning"

    first_line = text.splitlines()[0].strip()

    # Stop at the first sentence-ending punctuation too, so a long
    # paragraph pasted in as "material" doesn't become the title.
    for stop in (".", "!", "?"):
        if stop in first_line:
            first_line = first_line.split(stop)[0].strip()
            break

    words = first_line.split()

    if not words:
        return "AMIVI Visual Learning"

    return " ".join(words[:max_words])[:80]


def generate_amivi_content(
    text_input,
    language="en",
):

    prompt = (
        "You are AMIVI, an educational visual synthesis engine.\n\n"

        "The user will provide one large educational passage.\n\n"

        "Transform that material into meaningful educational "
        "micro-bits or chunks.\n\n"

        "Rules:\n"
        "- Create a short, clear title (roughly 2 to 6 words) that genuinely captures the MAIN TOPIC of the material — a real heading someone would recognize, not a vague or overly clipped label. If the material already names its subject (a book, person, event, concept), use that name plainly rather than paraphrasing it away.\n"
        "- Create 5 to 10 chunks depending on the length and complexity.\n"
        "- Redesign the AMIVI output as a simple, visual-first learning card system.\n"
        "- Every individual AMIVI visual card must be exactly 11.7 × 14.7 in the required format.\n"
        "- Each card should contain only: One clear educational illustration representing the key concept, and One short Key Point in large, bold, highly readable text.\n"
        "- Clean, simple educational styling. No slogans, long descriptions, audio controls, buttons, or unnecessary text.\n"
        "- The visual and Key Point should work together as one simple educational explanation.\n"
        "- The FINAL chunk in the 'chunks' array MUST be the 'Complete Visual'. Its image_prompt should combine all previous concepts into one connected educational visual. Its key_point should just be the MAIN TOPIC, and its text should summarize the concepts.\n"
        "- Create a detailed supporting image prompt for each chunk incorporating the 11.7 x 14.7 size requirement.\n"
        "- CRITICAL: the image_prompt for a chunk must depict the SPECIFIC scenario, objects, and activity named in that SAME chunk's 'text' and 'key_point' — never a generic, loosely-related, or metaphorical 'hands-on learning' scene instead. If the text names a concrete example (a particular object, activity, place, character, or process), the image must show THAT exact example — not a different example that merely illustrates the same general idea. Re-read this chunk's own text before writing its image_prompt and make sure every concrete noun/activity in the text is represented in the image.\n"
        "- CRITICAL: Do NOT include any text, words, labels, or typography in the image_prompt itself. The generated image must be completely text-free. The UI will render the key point text separately.\n"
        "- Create a SECOND supporting image prompt for the same chunk from a different angle.\n"
        "- Flow: Learning Material -> Key Points -> Individual Visual Cards -> Complete Connected Visual.\n"
        "- Keep the design clean, colorful, consistent, educational, and easy to understand at a glance.\n"
        "- Create one quick 'check yourself' multiple-choice question for each chunk with EXACTLY two answer options (one correct, one plausible but wrong).\n\n"

        "Return ONLY valid JSON in this exact structure:\n"
        "{\n"
        '  "title": "...",\n'
        '  "chunks": [\n'
        "    {\n"
        '      "chunk_number": 1,\n'
        '      "key_point": "...",\n'
        '      "text": "...",\n'
        '      "slogan": "...",\n'
        '      "description": "...",\n'
        '      "image_prompt": "...",\n'
        '      "image_prompt_2": "...",\n'
        '      "voice_script": "...",\n'
        '      "mcq": {\n'
        '        "question": "...",\n'
        '        "option_a": "...",\n'
        '        "option_b": "...",\n'
        '        "correct": "a"\n'
        "      }\n"
        "    }\n"
        "  ]\n"
        "}\n\n"

        + get_language_instruction(
            language
        )
    )

    return call_json_model(
        TERRA_MODEL,
        prompt,
        text_input,
    )


# ============================================================
# AMICO STORY GENERATION
# ============================================================

def build_amico_structure_hint(total_panels):

    middle_count = max(
        0,
        total_panels - 2,
    )

    return (
        f"Panel 1: Introduce the topic through a character "
        f"and an engaging question. Give a simple, plain-language "
        f"definition of the topic here — assume the reader has "
        f"never heard of it before.\n"

        f"Panels 2 to {total_panels - 1} ({middle_count} panels): "
        f"progressively and COMPLETELY explain the concept, "
        f"spreading the explanation ONE PIECE AT A TIME across "
        f"these panels so a total beginner fully understands it "
        f"by the end — together these panels should cover, in "
        f"order: what it actually is, WHY or HOW it happens (the "
        f"real cause or mechanism, not just a description of what "
        f"it looks like), the key steps or parts in the correct "
        f"order, and a concrete real-world example a beginner can "
        f"picture. EACH INDIVIDUAL PANEL should focus on just ONE "
        f"of these pieces (or one step) — never try to fit several "
        f"pieces into a single panel. Define any term the first "
        f"time it is used. Do not skip a piece that's needed to "
        f"understand the topic — if there are more pieces than "
        f"panels, prioritize the most essential ones and only "
        f"combine the smallest, most closely related pieces into "
        f"one panel when there truly isn't room for a panel each.\n"

        f"Panel {total_panels}: End with a memorable recap, "
        f"mnemonic, question, or fun takeaway that reinforces the "
        f"WHY, not just the what.\n\n"
    )


def build_amico_quickstart_structure_hint(total_panels):

    # The "Daily Check-in" narrative arc: a parent opens by asking
    # what the child learned, the child recalls and explains the
    # concept piece by piece (pointing to simple visual aids as they
    # go), the parent then asks a genuine real-life follow-up
    # question, the child applies the concept to answer it, and the
    # comic closes on a mostly-visual panel that shows the idea now
    # visibly at work in their everyday life — making the learning
    # visible, not just repeating the definition again.

    if total_panels >= 5:

        # Reserve panel 1 (ask), panel 2 (recall), and the last 3
        # panels (follow-up question, answer, visible payoff);
        # whatever's left goes to explaining the mechanism.
        middle_count = max(0, total_panels - 5)

        middle_block = (
            f"Panels 3 to {2 + middle_count} ({middle_count} "
            "panels): the child progressively and COMPLETELY "
            "explains the concept's mechanism, ONE PIECE AT A TIME "
            "— what it actually is, WHY or HOW it happens (the real "
            "cause, not just what it looks like), and the key steps "
            "in the correct order. EACH PANEL covers just one "
            "piece. Have the child gesture at or point to a simple "
            "visual aid (a drawing, a diagram, the real thing in "
            "front of them) while explaining, so the explanation "
            "feels grounded and visible, not just spoken. Define "
            "any term the first time it's used.\n"
            if middle_count > 0
            else ""
        )

        return (
            "Panel 1: A parent (or other family member) opens the "
            "comic with a warm, genuinely curious question about "
            "what the child learned recently — e.g. at school "
            "yesterday. They do not know the answer themselves.\n"

            "Panel 2: The child recalls the topic and gives one "
            "simple, plain-language definition of it in their own "
            "words — assume the reader has never heard of it "
            "before.\n"

            + middle_block

            + f"Panel {total_panels - 2}: The parent asks a "
            "genuine, practical follow-up question that invites "
            "connecting the concept to something they can both "
            "actually see or do nearby (not just repeating the "
            "definition) — e.g. asking why something around them "
            "is the way it is.\n"

            + f"Panel {total_panels - 1}: The child answers by "
            "applying the concept directly to that real-life "
            "question, in their own simple words.\n"

            + f"Panel {total_panels}: End on a mostly VISUAL panel "
            "— at most one very short closing line, nothing new to "
            "explain — that shows the concept now visibly at work "
            "in their everyday life (the thing they were just "
            "talking about, actually happening in the scene right "
            "in front of them), so the picture itself makes the "
            "learning visible, not just the words.\n\n"
        )

    # Too few panels for the full arc — compress sensibly rather
    # than erroring.
    return (
        "Panel 1: A parent (or other family member) opens with a "
        "warm, curious question about what the child learned; the "
        "child begins recalling and explaining it in their own "
        "words.\n"

        + (
            f"Panels 2 to {total_panels - 1}: the child continues "
            "explaining the concept's key idea simply and "
            "completely, pointing to a visual aid where it helps.\n"
            if total_panels > 2
            else ""
        )

        + f"Panel {total_panels}: The parent asks a real-life "
        "follow-up question and the child answers by applying the "
        "concept, ending on a visual that makes the learning "
        "visible.\n\n"
    )


def generate_amico_comic(
    topic,
    language="en",
    total_panels=8,
    character_reference="",
    character_name="",
    background_setting="",
    character_group=None,
    explainer_name="",
    questioner_leads=False,
):

    if character_group and explainer_name:

        # A teacher + student(s) cast picked on the AMICO screen:
        # everyone appears together, the teacher is the explainer
        # and the students are the ones reacting.

        member_lines = "\n".join(
            f"- \"{member['name']}\": {member['description']}"
            for member in character_group
        )

        names_list = ", ".join(
            f"\"{member['name']}\""
            for member in character_group
        )

        character_line = (
            "This comic's cast is fixed: exactly these "
            f"{len(character_group)} characters, who appear "
            "TOGETHER in every single panel — never leave one out. "
            f"Use their EXACT names ({names_list}) in the dialogue "
            "and characters list (never invent different names "
            "for them, and never add extra characters), and each "
            "one's appearance MUST match exactly in every panel:\n"
            f"{member_lines}\n"
            f"\"{explainer_name}\" already knows this topic and MUST "
            "be the explainer character in every panel, confidently "
            "walking the others through it step by step; the others "
            "react, ask curious follow-up questions, and guess — "
            "whether they're a teacher, a parent, or a fellow "
            "student, NONE of them already know the answer "
            f"themselves, only \"{explainer_name}\" does.\n\n"
        ) + (
            "ORDER MATTERS in this cast: in EVERY panel, one of the "
            "other characters must speak FIRST with a short, "
            "genuinely curious question about this panel's small "
            "idea (as if they truly don't know the answer yet — "
            "e.g. \"What does a leaf need?\"), and only THEN does "
            f"\"{explainer_name}\" answer it. Never have "
            f"\"{explainer_name}\" state the fact first and the "
            "others react afterward — the question always comes "
            "before the answer, every single panel.\n\n"
            if questioner_leads
            else ""
        )

    elif character_group:

        # An ensemble cast (e.g. the "Study Team" preset, which is
        # three named friends photographed together, not one
        # person) — all of them must appear TOGETHER in every
        # panel, each keeping their own exact name and appearance,
        # instead of the single "one main character" framing below
        # (which doesn't fit a group and was producing comics that
        # ignored the chosen avatar entirely).

        member_lines = "\n".join(
            f"- \"{member['name']}\": {member['description']}"
            for member in character_group
        )

        names_list = ", ".join(
            f"\"{member['name']}\""
            for member in character_group
        )

        character_line = (
            "This comic's main characters are a fixed group of "
            f"{len(character_group)} friends who appear TOGETHER "
            "in every single panel — never show just one of them "
            f"alone and never leave one out. Use their EXACT names "
            f"({names_list}) in the dialogue and characters list "
            "(never invent different names for them, and never "
            "invent extra characters instead of them), and each "
            "one's appearance MUST match exactly in every panel:\n"
            f"{member_lines}\n\n"
        )

    elif character_name and character_reference:

        character_line = (
            "The main character's name MUST be exactly "
            f"\"{character_name}\" — use that exact name (not a "
            "different name of your own choosing) for this "
            "character in every panel's dialogue and in the "
            "characters list, and their appearance MUST match "
            f"exactly in every panel: {character_reference}.\n\n"
        )

    elif character_name:

        character_line = (
            "The main character's name MUST be exactly "
            f"\"{character_name}\" — use that exact name (not a "
            "different name of your own choosing) for this "
            "character in every panel's dialogue and in the "
            "characters list.\n\n"
        )

    elif character_reference:

        character_line = (
            "The main character MUST match this appearance "
            f"exactly in every panel: {character_reference}.\n\n"
        )

    else:

        character_line = ""

    prompt = (
        "You are AMICO's storytelling engine.\n\n"

        f"Create a connected {total_panels}-panel educational "
        "comic that teaches the learner the given topic through "
        "storytelling and visual explanation.\n\n"

        "MOST IMPORTANT RULE: the comic must be genuinely "
        "DESCRIPTIVE and COMPLETE. Write for someone who has "
        "never heard of this topic before — by the last panel "
        "they should fully understand it, with no gaps. Always "
        "explain WHY or HOW something happens (the real cause or "
        "mechanism), not just WHAT it looks like or a surface-"
        "level description. Define every key term in plain "
        "language the first time it appears. Completeness and "
        "correctness always come before brevity or decoration — "
        "if a step is needed to understand the topic, include it.\n\n"

        "ALSO IMPORTANT: use simple, easy everyday words a young "
        "learner can read at a glance — short, plain sentences "
        "instead of long or complicated ones. Each panel should "
        "focus on just ONE small idea, explained in ONE short "
        "simple line. Do not try to pack a big idea into a single "
        "panel by piling up extra dialogue lines — if an idea is "
        "too big for one short line, split it ACROSS PANELS "
        "(following the structure below), not into extra lines "
        "inside the same panel.\n\n"

        "- Create a very short, maximum 2-word title that captures the MAIN TOPIC of the comic (for example: 'Water Cycle' or 'Photosynthesis').\n\n"
        "The comic must follow this structure:\n"

        + (
            build_amico_quickstart_structure_hint(total_panels)
            if questioner_leads
            else build_amico_structure_hint(total_panels)
        )

        + "Keep the story connected across all panels.\n"
        "Characters must remain visually consistent.\n"

        + (
            "The story's setting/backdrop MUST be "
            f"{background_setting} — every panel's scene should "
            "visibly take place in or clearly incorporate this "
            "setting, unless the story genuinely needs a brief, "
            "meaningful change.\n\n"
            if background_setting
            else
            "The setting should remain consistent unless the "
            "story requires a meaningful change.\n\n"
        )

        + character_line

        + "Each panel must contain:\n"
        "- panel_number\n"
        "- title\n"
        "- scene\n"
        "- image_prompt\n"
        "- dialogue\n"
        "- learning_point\n\n"

        "Dialogue should read like a warm, natural GROUP "
        "conversation, not a strict back-and-forth between only "
        "two people. "
        + (
            "One character — the questioner — speaks FIRST in "
            "every panel with a short, genuinely curious question "
            "about this panel's small idea, as if they truly don't "
            "know the answer yet (e.g. \"What does a leaf "
            "need?\"). Then the 'explainer' character — whichever "
            "character actually already knows this topic — "
            "answers with ONE short, simple line using easy "
            "everyday words, starting with the key term in CAPITAL "
            "LETTERS followed by one short explanation, e.g. "
            "\"PHOTOSYNTHESIS - plants use sunlight to make "
            "sugar.\". The question always comes before the "
            "answer — never the other way around. Every line must "
            "be prefixed with that character's name, e.g. \"Mom: "
            "What does a leaf need?\\nRohan: PHOTOSYNTHESIS - "
            "plants use sunlight to make sugar.\".\n\n"
            if questioner_leads
            else
            "Use one consistent 'explainer' character — "
            "whichever character actually already knows this topic "
            "(this can just as easily be a child who studied it as a "
            "grandparent, parent, or teacher — never assume the adult "
            "in the scene is the one who knows the answer) — who "
            "introduces each panel's idea in ONE short, simple line using easy "
            "everyday words — start with the key term in CAPITAL "
            "LETTERS followed by one short explanation, e.g. "
            "\"EVAPORATION - the sun heats the water.\". Then have one "
            "of the other recurring characters react in a short, "
            "natural burst — a question, a guess, or a quick "
            "interjection like \"Really?\", \"Something we can't "
            "see!\", or \"True!\" — so the group feels like they are "
            "genuinely listening and reacting together across the "
            "whole comic. Every line must be prefixed with that "
            "character's name, e.g. \"Grandpa: EVAPORATION - the sun "
            "heats the water.\\nMia: Something we can't see!\".\n\n"
        )

        + "STRICT LIMIT: each panel's dialogue must contain EXACTLY "
        "ONE line from the explainer character, plus at most two "
        "short reaction lines from OTHER characters (3 lines "
        "total, never more). The explainer NEVER speaks twice in "
        "the same panel, even briefly — do not add a second "
        "explainer line, and do not have the same character speak "
        "back-to-back. Keep every line short: reaction lines under "
        "8 words, the explainer line under 15 words. If this "
        "panel's idea is too big to explain in that one short "
        "line, do NOT add a second line from the explainer — "
        "instead simplify to the single clearest point for this "
        "panel, and let the rest of the idea unfold naturally "
        "across the panels that follow.\n\n"

        "For PANEL 1 ONLY, the image_prompt may also describe a "
        "small caption-style tag in a corner of the scene (a soft "
        "rounded label with a short setting description, e.g. "
        "\"A lovely garden in springtime\"), the way a comic book "
        "grounds its story's setting — this is optional polish, "
        "not required for every panel.\n\n"

        "The image_prompt must describe the complete visual scene "
        "for that panel, explicitly preserve character appearance, "
        "clothing, age, hairstyle and other important visual traits, "
        "and MUST also instruct the image model to draw the dialogue "
        "directly in the image as large, clean, easily readable "
        "comic speech bubbles (oversized white bubble with generous "
        "padding, thick black outline, big bold black lettering "
        "sized so it is comfortably readable at a glance, a pointed "
        "tail toward the speaking character) — one bubble per line "
        "of dialogue (at most 3 bubbles total), positioned near the "
        "character who says it, using EXACTLY the same wording as "
        "this panel's dialogue field, with no other text anywhere "
        "in the image. Inside each bubble, the speaker's name (the "
        "word before the colon) must be written in bold colored "
        "lettering — a distinct color per character, kept "
        "consistent for that character across every panel — while "
        "the rest of the line stays in plain black lettering, so "
        "each speaker is easy to tell apart at a glance.\n"
        "The image_prompt must explicitly instruct the image model "
        "to draw ONE single, unified scene for this panel — never "
        "a grid, filmstrip, sequence of smaller pictures, or "
        "multiple sub-panels crammed into one image. It should "
        "look like one continuous illustration with its (at most "
        "3) speech bubbles placed on it, not a collage or comic "
        "strip within the panel.\n"

        "VISUAL FOCUS: whenever a panel is explaining or showing "
        "something about the topic (a process, a diagram, an "
        "object, a mechanism), make that subject matter — the "
        "actual thing being taught — the dominant visual element "
        "of the scene: large, clear, and easy to read at a glance. "
        "Characters belong naturally around or beside it, pointing, "
        "gesturing, or reacting to it, never standing in front of "
        "it or crowding it out. The topic itself should catch the "
        "eye first, not the characters, especially in a panel with "
        "more than one or two characters in it.\n"

        + (
            # The user picked this cast on the AMICO screen, so the
            # usual "keep the cast to ~2" advice below must not
            # apply — it was making the model drop picked students.
            "IMPORTANT: the cast above was chosen by the user and "
            "is FIXED. Every one of those "
            f"{len(character_group)} characters MUST be drawn in "
            "EVERY panel's image_prompt, each named and described "
            "by appearance — even the ones with no dialogue line "
            "in that panel (they can be listening, nodding, or "
            "pointing). They don't all need to be large or "
            "centered — keep them secondary in size and placement "
            "to this panel's subject matter (per VISUAL FOCUS "
            "above), just present and identifiable. Never drop, "
            "merge, or replace any of them.\n\n"
            if character_group
            else
            "IMPORTANT: Choose a small, consistent cast whose SIZE "
            "fits this specific topic — usually just 2 characters "
            "is enough (e.g. two friends figuring something out "
            "together, or — for a 'what did you learn today' style "
            "topic — a child explaining what they studied while a "
            "parent asks curious follow-up questions as if they "
            "don't already know the answer). Only "
            "use 3-4 characters when the topic genuinely benefits from "
            "more voices reacting — do not add extra characters just "
            "to fill a quota, since a crowded panel is harder to draw "
            "clearly and harder to read than a focused one. Whatever "
            "size you choose, include the same cast together in every "
            "panel's image_prompt so they can talk and react to each "
            "other throughout the whole comic.\n\n"
        )

        + "Return ONLY valid JSON using exactly this structure:\n\n"

        "{\n"
        '  "title": "...",\n'
        '  "learning_objective": "...",\n'
        '  "characters": [\n'
        "    {\n"
        '      "name": "...",\n'
        '      "role": "...",\n'
        '      "appearance": "..."\n'
        "    }\n"
        "  ],\n"
        '  "panels": [\n'
        "    {\n"
        '      "panel_number": 1,\n'
        '      "title": "...",\n'
        '      "scene": "...",\n'
        '      "image_prompt": "...",\n'
        '      "dialogue": "...",\n'
        '      "learning_point": "..."\n'
        "    }\n"
        "  ]\n"
        "}\n\n"

        f"Generate exactly {total_panels} panels.\n\n"

        + get_language_instruction(
            language
        )
    )

    return call_json_model(
        TERRA_MODEL,
        prompt,
        topic,
    )


# ============================================================
# AMICO REVIEW
# ============================================================

def enforce_fixed_cast(comic, cast):
    """
    Makes sure every user-picked character is in every panel's
    image_prompt and in the comic's characters list. Panels that
    already name a character are left as they are.
    """

    if not isinstance(comic, dict):
        return comic

    for panel in comic.get("panels") or []:

        if not isinstance(panel, dict):
            continue

        image_prompt = str(panel.get("image_prompt") or "")
        lowered = image_prompt.lower()

        missing = [
            member
            for member in cast
            if member["name"].lower() not in lowered
        ]

        if missing:

            extra = "; ".join(
                f"{member['name']} ({member['description']})"
                for member in missing
            )

            panel["image_prompt"] = (
                f"{image_prompt.rstrip()}\n\nAlso include, smaller "
                "and off to the side so they don't crowd out this "
                "panel's subject matter, together in this same "
                f"scene with the others, watching and reacting: "
                f"{extra}."
            ).strip()

    characters = comic.get("characters")

    if isinstance(characters, list):

        listed = {
            str(c.get("name", "")).lower()
            for c in characters
            if isinstance(c, dict)
        }

        for member in cast:

            if member["name"].lower() not in listed:

                characters.append(
                    {
                        "name": member["name"],
                        "role": "",
                        "appearance": member["description"],
                    }
                )

    return comic


def review_amico_comic(
    comic,
    language="en",
    total_panels=8,
    fixed_cast=None,
    questioner_leads=False,
):

    if fixed_cast:

        names_list = ", ".join(
            f"\"{member['name']}\""
            for member in fixed_cast
        )

        cast_rule = (
            "11. The cast was CHOSEN BY THE USER and is fixed: "
            f"{names_list}. Every one of them MUST appear (named "
            "and described by appearance) in EVERY panel's "
            "image_prompt, even when they have no dialogue line in "
            "that panel. Do NOT trim, merge, rename, or replace any "
            "of them, and do not add other characters. Keep the "
            "dialogue limit by giving some of them a silent "
            "reaction (listening, nodding, pointing) instead of a "
            "line. When a panel is explaining or showing something "
            "about the topic, check that the subject matter (a "
            "diagram, object, or process) still reads as the "
            "dominant visual, not crowded out by the cast — if a "
            "panel has become mostly about the characters with the "
            "topic's visual an afterthought, fix the image_prompt "
            "to make characters smaller/secondary rather than "
            "removing any of them.\n"
        ) + (
            "11b. ORDER MATTERS: in every panel, the non-explainer "
            "character's short curious question MUST come FIRST, "
            "and the explainer's answer comes SECOND. If any panel "
            "has the explainer's line first and the question "
            "after, swap their order so the question always leads.\n"
            if questioner_leads
            else ""
        )

    else:

        cast_rule = (
            "11. Ensure a small, consistent cast appears together "
            "throughout, with one explainer introducing each idea and "
            "the other(s) reacting in short, natural bursts. The cast "
            "size should fit the topic — usually just 2 characters is "
            "plenty; only 3-4 if the topic genuinely benefits from "
            "more voices. If characters were added beyond what the "
            "story needs, trim the cast down rather than leaving it "
            "crowded.\n"
        )

    prompt = (
        "You are AMICO quality control.\n\n"

        "Review the complete educational comic and correct any problems.\n\n"

        "Check:\n"
        "1. Educational accuracy.\n"
        "2. Learner-friendly explanations.\n"
        f"3. Story continuity across all {total_panels} panels.\n"
        "4. Character consistency.\n"
        "5. Visual consistency between image prompts.\n"
        "6. Dialogue uses short, simple, easy-to-read sentences "
        "(reaction lines under 8 words, the explainer line under "
        "15 words) AND every panel has EXACTLY ONE line from the "
        "explainer plus at most two reaction lines from OTHER "
        "characters (3 lines total, never more, and the explainer "
        "never speaks twice or back-to-back in the same panel). If "
        "a panel breaks this — too many lines, a line too long, or "
        "the same character speaking twice — do NOT just add or "
        "lengthen lines: simplify the panel to its single clearest "
        "point and move the rest to a later panel, so no panel "
        "ever ends up crowded with speech bubbles.\n"
        "7. Correct concept ordering.\n"
        "8. Whether every panel contributes to learning.\n"
        "9. Whether the final panel provides a useful recap, "
        "mnemonic or memorable takeaway.\n"
        f"10. Whether there are exactly {total_panels} panels.\n"
        + cast_rule
        + "12. Ensure EVERY image_prompt explicitly instructs the image "
        "model to render that panel's dialogue as large, easily "
        "readable comic speech bubbles with big bold lettering "
        "(exact wording, one bubble per line) drawn directly in "
        "the image, next to the character who says it, with each "
        "speaker's name highlighted in a distinct color (consistent "
        "per character) inside the bubble, AND explicitly instructs "
        "the image model to draw ONE single unified scene — never "
        "a grid, filmstrip, or multiple sub-panels within one "
        "image.\n"
        "13. Beginner completeness: imagine a reader who has never "
        "heard of this topic before. Confirm every cause or "
        "mechanism is genuinely EXPLAINED (the real WHY/HOW), not "
        "just described on the surface; every key term is defined "
        "in plain language the first time it appears; and no "
        "logical step needed to understand the topic was skipped "
        "just to save space. If any panel would leave a total "
        "beginner confused or with an unanswered 'why', fix it "
        "WITHOUT exceeding 3 dialogue lines on any single panel: "
        "either tighten that panel's explainer line to state the "
        "missing piece more clearly, or move the missing piece "
        "into its own panel earlier or later in the comic — never "
        "by stacking extra lines onto one panel.\n\n"

        "If anything is incorrect, incomplete, repetitive, "
        "or confusing, fix it.\n\n"

        "Maintain the same characters unless a correction "
        "is necessary.\n\n"

        "Return ONLY the COMPLETE corrected comic "
        "using exactly the same JSON structure.\n\n"

        "{\n"
        '  "title": "...",\n'
        '  "learning_objective": "...",\n'
        '  "characters": [...],\n'
        '  "panels": [\n'
        "    {\n"
        '      "panel_number": 1,\n'
        '      "title": "...",\n'
        '      "scene": "...",\n'
        '      "image_prompt": "...",\n'
        '      "dialogue": "...",\n'
        '      "learning_point": "..."\n'
        "    }\n"
        "  ]\n"
        "}\n\n"

        f"The final response must contain exactly {total_panels} panels.\n\n"

        + get_language_instruction(
            language
        )
    )

    return call_json_model(
        SOL_MODEL,
        prompt,
        json.dumps(
            comic,
            ensure_ascii=False,
        ),
    )


# ============================================================
# AMICO PHOTO STORY (one uploaded photo -> a character-free,
# diagram-style educational story, e.g. a "Water Cycle Diagram")
# ============================================================

def build_photostory_structure_hint(total_panels):

    middle_count = max(
        0,
        total_panels - 2,
    )

    return (
        f"Panel 1: Show the very first stage of the process or "
        f"cycle, defined in simple plain language — assume the "
        f"reader has never heard of this topic before.\n"

        f"Panels 2 to {total_panels - 1} ({middle_count} panels): "
        f"each panel is the NEXT stage of the process, in the "
        f"correct causal order, genuinely explaining WHY or HOW "
        f"that stage happens (the real cause or mechanism, not "
        f"just what it looks like). Define any term the first "
        f"time it appears.\n"

        f"Panel {total_panels}: the final stage that completes "
        f"the cycle or process, or a closing panel that ties "
        f"everything together.\n\n"
    )


def generate_amico_photostory(
    photo_description,
    language="en",
    total_panels=6,
):

    prompt = (
        "You are AMICO's Photo Story engine.\n\n"

        "A user uploaded a photo. Below is a short description of "
        "it. Based on what it shows, pick the single most fitting "
        "educational NATURAL PROCESS, CYCLE, or HOW-SOMETHING-"
        "WORKS topic it relates to (for example, a photo of rain "
        "or a lake suggests 'the water cycle'; a photo of a plant "
        "suggests 'photosynthesis'; a photo of a bicycle suggests "
        "'how a bicycle works'), then create a "
        f"{total_panels}-panel visual diagram story that teaches "
        "that topic step by step — like a real educational process "
        "diagram poster (e.g. a 'Water Cycle Diagram'), NOT a "
        "comic strip with characters.\n\n"

        "MOST IMPORTANT RULES:\n"
        "- Do NOT include any human or animal characters, "
        "dialogue, or speech bubbles anywhere. Every panel is a "
        "clean, labeled illustration of that stage of the process "
        "— no one talking about it.\n"
        "- The story must be genuinely DESCRIPTIVE and COMPLETE: "
        "write for someone who has never heard of this topic "
        "before — by the last panel they should fully understand "
        "the whole process, with no gaps. Always explain WHY or "
        "HOW each stage happens (the real cause or mechanism), not "
        "just WHAT it looks like. Define every key term in plain "
        "language the first time it appears.\n"
        "- Every panel must use the exact same clean, colorful, "
        "flat illustration art style so the panels feel like one "
        "consistent diagram set.\n\n"

        "- Create a very short, maximum 2-word title that captures the MAIN TOPIC of the story (for example: 'Water Cycle' or 'Photosynthesis').\n\n"
        "The story must follow this structure:\n"

        + build_photostory_structure_hint(
            total_panels
        )

        + "Each panel must contain:\n"
        "- panel_number\n"
        "- title (a short 1-3 word stage name, e.g. "
        "\"Evaporation\")\n"
        "- caption (1-3 full sentences explaining that stage — "
        "usually 25-45 words, but completeness comes first: if "
        "fully and correctly explaining this stage's WHY/HOW "
        "genuinely needs more room, let it run a little longer "
        "rather than leaving the explanation vague or "
        "incomplete)\n"
        "- image_prompt\n\n"

        "The image_prompt must describe a clean, colorful, "
        "labeled educational diagram-style illustration of that "
        "single stage only (use arrows, icons, or simple labels "
        "inside the artwork where helpful to show direction or "
        "movement, e.g. an upward arrow for rising water vapor), "
        "matching the same consistent art style, color palette, "
        "and setting across every panel. The image_prompt must "
        "explicitly instruct the image model NOT to draw any "
        "people, animals, speech bubbles, or paragraphs of text "
        "inside the image — the title and caption are added "
        "separately underneath.\n\n"

        "Return ONLY valid JSON using exactly this structure:\n\n"

        "{\n"
        '  "title": "...",\n'
        '  "panels": [\n'
        "    {\n"
        '      "panel_number": 1,\n'
        '      "title": "...",\n'
        '      "caption": "...",\n'
        '      "image_prompt": "..."\n'
        "    }\n"
        "  ]\n"
        "}\n\n"

        f"Generate exactly {total_panels} panels.\n\n"

        + get_language_instruction(
            language
        )
    )

    return call_json_model(
        TERRA_MODEL,
        prompt,
        photo_description,
    )


def review_amico_photostory(
    story,
    language="en",
    total_panels=6,
):

    prompt = (
        "You are AMICO quality control for Photo Stories.\n\n"

        "Review the complete diagram-style visual story and "
        "correct any problems.\n\n"

        "Check:\n"
        "1. Educational accuracy.\n"
        "2. Learner-friendly explanations.\n"
        f"3. Correct step order across all {total_panels} panels.\n"
        "4. Visual consistency between image prompts (same art "
        "style, color palette, and setting).\n"
        "5. Caption clarity and length.\n"
        "6. Whether every panel contributes to understanding the "
        "process end to end.\n"
        f"7. Whether there are exactly {total_panels} panels.\n"
        "8. Ensure NO panel's caption or image_prompt introduces "
        "human/animal characters, dialogue, or speech bubbles — "
        "this is a character-free diagram story.\n"
        "9. Beginner completeness: imagine a reader who has never "
        "heard of this topic before. Confirm every cause or "
        "mechanism is genuinely EXPLAINED (the real WHY/HOW), not "
        "just described on the surface, and every key term is "
        "defined in plain language the first time it appears. If "
        "any panel would leave a total beginner confused, rewrite "
        "that panel's caption to close the gap.\n\n"

        "If anything is incorrect, incomplete, repetitive, or "
        "confusing, fix it.\n\n"

        "Return ONLY the COMPLETE corrected story using exactly "
        "the same JSON structure.\n\n"

        "{\n"
        '  "title": "...",\n'
        '  "panels": [\n'
        "    {\n"
        '      "panel_number": 1,\n'
        '      "title": "...",\n'
        '      "caption": "...",\n'
        '      "image_prompt": "..."\n'
        "    }\n"
        "  ]\n"
        "}\n\n"

        f"The final response must contain exactly {total_panels} panels.\n\n"

        + get_language_instruction(
            language
        )
    )

    return call_json_model(
        SOL_MODEL,
        prompt,
        json.dumps(
            story,
            ensure_ascii=False,
        ),
    )


# ============================================================
# QUIZ
# ============================================================

def generate_quiz_from_source(
    source_text,
    topic,
    language="en",
    num_questions=5,
    require_microbit_reference=False,
):
    """
    Standalone Quiz generator.

    If `source_text` is supplied, the quiz is built strictly
    from that material (uploaded / pasted). Otherwise the quiz
    is built from the model's own knowledge of `topic`.

    Each question includes an `image_prompt` describing a simple,
    neutral illustration of the question's general subject — never
    one that depicts, labels, or hints at which option is correct,
    since that would let a learner guess the answer from the
    picture alone instead of actually working it out.

    require_microbit_reference=True additionally asks for a
    `microbit_reference` field per question — used only by the
    Teacher Quiz Workflow's "Generate from Lesson" path, where
    `source_text` has already been assembled by the caller as
    numbered "Microbit 1: ...", "Microbit 2: ..." blocks, so the
    model can cite exactly which one each question came from. Off
    by default so every other existing caller (the personal
    Library/Courses quiz generator) is completely unaffected.
    """

    num_questions = max(
        1,
        min(
            int(num_questions or 5),
            15,
        ),
    )

    if source_text:

        grounding = (
            "Create a "
            f"{num_questions}-question multiple-choice quiz "
            "strictly from the supplied educational material. "
            "Do not invent facts outside the material. Every "
            "question must test the concepts, events, or facts the "
            "material actually teaches — never ask about the "
            "material's own wording, title, formatting, or length "
            "(e.g. never ask things like \"what is the first word "
            "of the title\"). If the supplied material is too thin "
            "to write a genuine comprehension question from, write "
            "about the subject it names using accurate general "
            "knowledge instead of asking about the text itself.\n\n"
        )

        user_input = source_text

    else:

        grounding = (
            "Create a "
            f"{num_questions}-question multiple-choice quiz "
            "about the following topic, using your own accurate "
            "knowledge. Keep every question factually correct.\n\n"
        )

        user_input = topic or "General knowledge"

    prompt = (
        grounding

        + "Each question must contain: "
        "q (the question), "
        "options (EXACTLY 4 short answer choices — never 3, "
        "never 5 — one correct and three plausible but wrong), "
        "correct (integer index of the right option), "
        "explanation (1-2 short, simple sentences explaining "
        "why the correct answer is right), "

        + (
            "microbit_reference (copy the exact heading of the "
            "single \"Microbit N\" section above — e.g. "
            "\"Microbit 2\" — that this question is drawn from; "
            "every question must be traceable to exactly one "
            "Microbit this way), "
            if require_microbit_reference
            else ""
        )

        + "and "
        "image_prompt (a short description of a simple, clear, "
        "NEUTRAL illustration that sets the scene for the "
        "question's general subject only. It must NOT depict, "
        "label, circle, highlight, or otherwise hint at which "
        "option is correct — base it only on what the question "
        "itself is about, never on any specific option's text. A "
        "learner must not be able to tell the answer just by "
        "looking at the image. It must also be specific and "
        "clearly recognizable as belonging to this exact topic or "
        "material — name the actual characters, setting, objects, "
        "or era involved wherever the question's subject has them, "
        "instead of a vague generic scene (e.g. for a Harry Potter "
        "quiz, describe the wizarding-world setting/characters "
        "relevant to that question, not an unrelated plain "
        "storybook on a desk) — so the picture is instantly "
        "recognizable as being about this topic, not a random "
        "generic stock illustration.).\n\n"

        "Every question must be directly meaningful and relevant "
        "to the given topic or material — test real understanding "
        "of it, not generic trivia or facts unrelated to what's "
        "actually being taught. Cover a good spread of the "
        "topic/material instead of repeating the same fact in "
        "different words, and keep each question's difficulty "
        "appropriate for someone actually learning this subject.\n\n"

        'Return ONLY JSON in this structure: '
        '{"quiz":{"title":"...","questions":[...]}}\n\n'

        + get_language_instruction(
            language
        )
    )

    # The model doesn't always follow "exactly 4 options" on the
    # first try, which is what let 3-option questions reach the
    # learner despite the instruction above asking for 4. Retry a
    # couple of times (LLM output is non-deterministic, so a
    # re-roll usually self-corrects), and if it still isn't
    # compliant, fix the remaining questions in place rather than
    # shipping a quiz with the wrong option count.
    result = None

    for _attempt in range(3):

        result = call_json_model(
            TERRA_MODEL,
            prompt,
            user_input,
        )

        candidate_quiz = result.get("quiz", result)

        candidate_questions = candidate_quiz.get(
            "questions", []
        )

        if candidate_questions and all(
            len(question.get("options") or []) == 4
            for question in candidate_questions
        ):

            return result

    quiz = result.get("quiz", result)

    for question in quiz.get("questions", []):

        _ensure_four_quiz_options(question, language)

    return result


def _ensure_four_quiz_options(question, language="en"):
    """
    Guarantees `question["options"]` has exactly 4 entries and
    `question["correct"]` still points at the right one, as a
    last-resort fix-up for whatever generate_quiz_from_source's
    retries didn't already resolve. Existing options are never
    reordered or removed, so a valid `correct` index keeps
    pointing at the same answer text throughout.
    """

    options = list(question.get("options") or [])
    correct = question.get("correct", 0)

    if not (0 <= correct < len(options)):
        correct = 0

    if len(options) == 4:
        question["options"] = options
        question["correct"] = correct
        return

    if len(options) > 4:

        correct_text = (
            options[correct] if options else ""
        )

        trimmed = options[:4]

        if correct_text and correct_text not in trimmed:
            trimmed[-1] = correct_text

        question["options"] = trimmed
        question["correct"] = (
            trimmed.index(correct_text)
            if correct_text in trimmed
            else 0
        )
        return

    # Fewer than 4 — ask the model for just enough additional
    # plausible-but-wrong options to fill the remaining slots,
    # without touching the existing ones (so `correct`'s position
    # among them never shifts).
    missing = 4 - len(options)

    new_options = []

    try:

        fix_prompt = (
            "You are given one multiple-choice quiz question that "
            "currently has too few answer options. Add EXACTLY "
            f"{missing} new, plausible-but-WRONG answer option(s) "
            "so the question has 4 options in total. Do not change, "
            "reorder, or remove any of the existing options, and do "
            "not reveal which one is correct. Match the style and "
            "length of the existing options.\n\n"
            'Return ONLY JSON: {"new_options":["...", ...]}\n\n'
            + get_language_instruction(language)
        )

        fix_input = json.dumps({
            "question": question.get("q", ""),
            "existing_options": options,
            "correct_option_text": (
                options[correct] if options else ""
            ),
        })

        fix_result = call_json_model(
            TERRA_MODEL,
            fix_prompt,
            fix_input,
        )

        new_options = list(
            fix_result.get("new_options", []) or []
        )

    except Exception as fix_exc:

        print(
            "Quiz option fix-up failed, falling back to "
            f"generic distractors: {fix_exc}"
        )

    combined = options + new_options

    # The fix-up call failing (or returning too few) is the only
    # way this still falls short — pad with generic distractors as
    # an absolute last resort so the UI never renders fewer than 4
    # options.
    generic_fillers = [
        "None of the above",
        "Not enough information",
        "All of the above",
    ]

    for filler in generic_fillers:

        if len(combined) >= 4:
            break

        if filler not in combined:
            combined.append(filler)

    question["options"] = combined[:4]
    question["correct"] = correct


# ============================================================
# GPT IMAGE 2
# ============================================================

def generate_image(
    prompt,
    filename,
    project_id=None,
):

    require_services()

    safe_prompt = (
        (prompt or "Educational illustration")
        + KID_SAFE_IMAGE_SUFFIX
    )

    result = client.images.generate(
        model=IMAGE_MODEL,
        prompt=safe_prompt,
        size="1024x1024",
    )

    if (
        not result.data
        or not result.data[0].b64_json
    ):

        raise Exception(
            "OpenAI returned no image data."
        )

    image_data = base64.b64decode(
        result.data[0].b64_json
    )

    # The model returns a 1-2MB lossless PNG; re-encoding as JPEG
    # (these illustrations are always opaque) cuts that to ~150-250KB
    # with no visible difference, which is what every /api/media
    # request then sends to the browser.
    mime_type = "image/png"

    try:

        with Image.open(io.BytesIO(image_data)) as img:

            buffer = io.BytesIO()
            img.convert("RGB").save(
                buffer,
                "JPEG",
                quality=85,
                optimize=True,
            )

        image_data = buffer.getvalue()
        mime_type = "image/jpeg"
        filename = os.path.splitext(filename)[0] + ".jpg"

    except Exception as exc:

        print(f"JPEG re-encode failed, keeping PNG: {exc}")

    return save_media(
        data=image_data,
        filename=filename,
        mime_type=mime_type,
        asset_type="image",
        project_id=project_id,
    )


def generate_image_resilient(
    prompt,
    filename,
    project_id=None,
    fallback_label=None,
):

    """
    Wraps generate_image() so ONE failed image — most commonly
    OpenAI's content-safety system blocking a generated prompt —
    never takes down an entire batch of chunks/panels that were
    generating in parallel. Tries the real prompt first; on any
    failure, retries once with a generic, clearly G-rated fallback
    prompt that still names the real subject; if THAT also fails
    (seen with real-world sensitive topics — e.g. a lesson on an
    actual election or other current/political event — where
    simply asking for a "wholesome cartoon" doesn't help because
    the image model refuses based on the subject itself, not the
    tone), falls back once more to a fully generic, topic-blind
    illustration with no reference to the subject at all, so a
    chunk/panel practically never ends up with no image. Only
    returns None if even that last, maximally-safe prompt fails.
    """

    try:

        return generate_image(
            prompt=prompt,
            filename=filename,
            project_id=project_id,
        )

    except Exception as exc:

        print(
            "Image generation failed, retrying with a "
            f"safe fallback prompt: {exc}"
        )

        safe_subject = (
            fallback_label or "the lesson"
        )

        fallback_prompt = (
            "A simple, wholesome, cartoon-style educational "
            f"illustration representing: {safe_subject}. "
            "Bright friendly colors, G-rated, suitable for a "
            "children's classroom, no people unless clearly "
            "and modestly dressed."
        )

        try:

            return generate_image(
                prompt=fallback_prompt,
                filename=filename,
                project_id=project_id,
            )

        except Exception as retry_exc:

            print(
                "Fallback image generation also failed — "
                f"retrying once more with a fully generic, "
                f"topic-blind prompt: {retry_exc}"
            )

            generic_prompt = (
                "A bright, cheerful, G-rated cartoon-style "
                "illustration for a classroom lesson: an open "
                "storybook, a lightbulb, a graduation cap, and "
                "colorful abstract shapes. No real people, no "
                "real places, no text, no logos or flags — "
                "purely decorative and generic."
            )

            try:

                return generate_image(
                    prompt=generic_prompt,
                    filename=filename,
                    project_id=project_id,
                )

            except Exception as final_exc:

                print(
                    "Generic fallback image generation also "
                    f"failed: {final_exc}"
                )

                return None


# ============================================================
# AVATAR (photo -> appearance description -> comic avatar)
# ============================================================

def describe_photo_for_avatar(photo_bytes, mime_type):

    require_services()

    encoded = base64.b64encode(
        photo_bytes
    ).decode("utf-8")

    response = client.responses.create(
        model=TERRA_MODEL,
        instructions=(
            "You describe a person's visible appearance for use "
            "as a consistent comic-book character design in a "
            "children's educational app: hair style and color, "
            "skin tone, approximate age range, and any "
            "distinctive visual features. Keep it to 2-3 "
            "sentences, purely visual and descriptive, suitable "
            "for an image generation prompt. Do not identify or "
            "name the person.\n\n"
            "CLOTHING SAFETY RULE: always describe the character "
            "wearing simple, modest, fully-covering everyday "
            "clothing appropriate for a children's classroom "
            "(e.g. a t-shirt and pants, a plain dress, a sweater) "
            "— regardless of what the person is actually wearing "
            "in the photo. Never describe swimwear, underwear, "
            "or any revealing or adult clothing."
        ),
        input=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "Describe this person's appearance "
                            "for a comic-book avatar."
                        ),
                    },
                    {
                        "type": "input_image",
                        "image_url": (
                            f"data:{mime_type};base64,{encoded}"
                        ),
                    },
                ],
            }
        ],
    )

    return response.output_text.strip()


def describe_photo_for_story(photo_bytes, mime_type):

    require_services()

    encoded = base64.b64encode(
        photo_bytes
    ).decode("utf-8")

    response = client.responses.create(
        model=TERRA_MODEL,
        instructions=(
            "You describe a photo's subject in plain, factual "
            "language, and identify what real-world natural "
            "process, cycle, or mechanism it most relates to, so "
            "an educational diagram-style story can be built about "
            "it. Keep it to 2-4 sentences: what the photo shows, "
            "and the single most fitting topic to explain (e.g. "
            "\"the water cycle\", \"photosynthesis\", \"how "
            "volcanoes erupt\")."
        ),
        input=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "Describe this photo and suggest the "
                            "best educational process/cycle topic "
                            "it relates to."
                        ),
                    },
                    {
                        "type": "input_image",
                        "image_url": (
                            f"data:{mime_type};base64,{encoded}"
                        ),
                    },
                ],
            }
        ],
    )

    return response.output_text.strip()


def generate_avatar_image(
    description,
    style,
    filename,
    fallback_label=None,
):

    style_text = (
        style
        or "colorful, friendly educational comic-book style"
    )

    prompt = (
        "A comic-book character avatar illustration, "
        f"{style_text}. Appearance: {description}. "
        "Clear face, upper-body portrait, plain simple "
        "background, no text, no watermark, no speech bubbles."
    )

    # Resilient wrapper: if OpenAI's safety system blocks the
    # portrait, retry once with a generic G-rated prompt instead of
    # failing outright. Returns None only if that is blocked too.
    return generate_image_resilient(
        prompt=prompt,
        filename=filename,
        fallback_label=fallback_label,
    )


# ============================================================
# PIPER
# ============================================================

def generate_voice(
    text,
    filename,
    language="en",
    project_id=None,
):

    if not text:

        raise Exception(
            "Voice text is empty."
        )

    piper_exec = (
        "piper.exe"
        if platform.system() == "Windows"
        else "piper"
    )

    piper_path = os.path.join(
        os.path.dirname(__file__),
        "piper",
        piper_exec,
    )

    if not os.path.exists(
        piper_path
    ):

        piper_path = piper_exec

    model_name = (
        "es_ES-sharvard-medium.onnx"
        if language == "es"
        else "en_US-lessac-medium.onnx"
    )

    model_path = os.path.join(
        os.path.dirname(__file__),
        "piper",
        model_name,
    )

    if not os.path.exists(
        model_path
    ):

        raise Exception(
            f"Piper model not found: {model_path}"
        )

    temp_path = None

    try:

        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            delete=False,
        ) as temp_file:

            temp_path = temp_file.name

        subprocess.run(
            [
                piper_path,
                "--model",
                model_path,
                "--output_file",
                temp_path,
            ],
            input=text.encode(
                "utf-8"
            ),
            check=True,
            # A hung Piper process would otherwise hold this worker
            # thread forever.
            timeout=180,
        )

        with open(
            temp_path,
            "rb",
        ) as audio_file:

            audio_data = (
                audio_file.read()
            )

        return save_media(
            data=audio_data,
            filename=filename,
            mime_type="audio/wav",
            asset_type="audio",
            project_id=project_id,
        )

    finally:

        if (
            temp_path
            and os.path.exists(temp_path)
        ):

            os.remove(temp_path)


# ============================================================
# AMIVI VIDEO
# ============================================================

def create_amivi_video(
    chunks,
    filename,
    project_id=None,
):

    clips = []
    temp_paths = []
    output_path = None

    try:

        for chunk in chunks:

            # A chunk whose image or narration generation failed
            # (e.g. an image blocked by content moderation, even
            # after the safe-fallback retry) shouldn't take down
            # the whole video — just leave that chunk out of it.

            if not chunk.get("image_id") or not chunk.get("audio_id"):
                continue

            # Everything below, for THIS one slide, is wrapped so a
            # problem specific to this chunk (a missing/corrupt
            # media row, an audio file moviepy can't decode, a
            # codec hiccup building its clip) only drops this one
            # slide from the video — the same "skip it, keep going"
            # treatment as the missing-image/audio case just above,
            # applied to every slide, not only the first failure
            # mode that already had it.

            try:

                image_asset = get_media(
                    chunk["image_id"]
                )

                audio_asset = get_media(
                    chunk["audio_id"]
                )

                image_file = tempfile.NamedTemporaryFile(
                    suffix=(
                        ".jpg"
                        if image_asset.mime_type == "image/jpeg"
                        else ".png"
                    ),
                    delete=False,
                )

                image_file.write(
                    image_asset.data
                )

                image_file.close()

                # Tracked for cleanup immediately, so this temp
                # file still gets removed even if a later step in
                # this same slide fails below.
                temp_paths.append(image_file.name)

                # Add text overlay to the image so it shows up in the video
                text_to_draw = chunk.get("key_point") or chunk.get("text")
                if text_to_draw:
                    try:
                        with Image.open(image_file.name) as img:
                            img = img.convert("RGB")
                            draw = ImageDraw.Draw(img)
                            width, height = img.size
                            # Bumped up from the old max(24, width*0.06) —
                            # that read small on a real video frame.
                            # Also switched from a bare "arialbd.ttf"
                            # lookup (which silently fell back to
                            # PIL's tiny, fixed-size default font if
                            # that exact filename wasn't on the
                            # system's font search path — quietly
                            # ignoring font_size entirely) to
                            # get_font(), which actually searches the
                            # real Windows/Linux font paths first.
                            font_size = max(40, int(width * 0.09))
                            font = get_font(font_size, bold=True)

                            char_width = draw.textlength("A", font=font) if hasattr(draw, 'textlength') else 15
                            max_chars = int((width * 0.9) / (char_width or 10))
                            max_chars = max(15, max_chars)
                            lines = textwrap.wrap(text_to_draw, width=max_chars)

                            line_height = draw.textbbox((0,0), "A", font=font)[3] if hasattr(draw, 'textbbox') else font_size
                            line_spacing = int(line_height * 0.2)
                            total_text_height = (line_height * len(lines)) + (line_spacing * (len(lines) - 1))

                            current_y = height - total_text_height - int(height * 0.05)
                            stroke_width = max(2, int(font_size * 0.05))

                            for line in lines:
                                line_w = draw.textlength(line, font=font) if hasattr(draw, 'textlength') else len(line)*char_width
                                x = (width - line_w) / 2
                                draw.text((x, current_y), line, font=font, fill="white", stroke_width=stroke_width, stroke_fill="black")
                                current_y += line_height + line_spacing

                            img.save(image_file.name)
                    except Exception as e:
                        print("Error overlaying text on video image:", e)

                audio_file = tempfile.NamedTemporaryFile(
                    suffix=".wav",
                    delete=False,
                )

                audio_file.write(
                    audio_asset.data
                )

                audio_file.close()

                temp_paths.append(audio_file.name)

                audio_clip = AudioFileClip(
                    audio_file.name
                )

                duration = audio_clip.duration

                image_clip = (
                    ImageClip(
                        image_file.name
                    )
                    .set_duration(
                        duration
                    )
                )

                video_clip = (
                    image_clip.set_audio(
                        audio_clip
                    )
                )

                clips.append(
                    video_clip
                )

            except Exception as slide_exc:

                # This one slide couldn't be turned into a video
                # clip (bad media row, a format moviepy choked on,
                # anything) — skip it and keep building the video
                # from the remaining slides instead of losing the
                # whole thing over one bad chunk.

                print(
                    f"Skipping one AMIVI video slide "
                    f"(chunk {chunk.get('chunk_id')}): {slide_exc}"
                )

                continue

        if not clips:

            # Every chunk was missing its image and/or audio —
            # there's nothing to compile a video from. That's a
            # degraded result (no video), not a fatal error for
            # the whole AMIVI generation, so return None instead
            # of raising.

            return None

        with tempfile.NamedTemporaryFile(
            suffix=".mp4",
            delete=False,
        ) as video_file:

            output_path = video_file.name

        final_video = concatenate_videoclips(
            clips,
            method="compose",
        )

        final_video.write_videofile(
            output_path,
            fps=24,
            codec="libx264",
            audio_codec="aac",
            # "ultrafast" produced files several times larger than
            # needed — every byte of which is re-sent each time the
            # video is watched. These are still-image slides with
            # spoken narration, so "veryfast" + CRF 30 + 64k speech
            # audio is visually identical at a fraction of the size.
            preset="veryfast",
            audio_bitrate="64k",
            threads=4,
            logger=None,
            # Without this, ffmpeg writes the MP4's metadata (the
            # "moov atom") at the END of the file, which is the
            # single most common reason a browser's <video> element
            # silently refuses to play (or even show a duration
            # for) an ffmpeg-generated MP4 — the browser can't find
            # the metadata it needs until the whole file is in, so
            # playback and even the Range-based partial loads the
            # media endpoint now supports can both fail. This moves
            # that metadata to the front, which is the standard fix
            # (same "faststart" flag you'd pass ffmpeg directly).
            ffmpeg_params=["-movflags", "+faststart", "-crf", "30"],
        )

        with open(
            output_path,
            "rb",
        ) as video_file:

            video_data = (
                video_file.read()
            )

        return save_media(
            data=video_data,
            filename=filename,
            mime_type="video/mp4",
            asset_type="video",
            project_id=project_id,
        )

    finally:

        for clip in clips:

            try:
                clip.close()

            except Exception:
                pass

        for path in temp_paths:

            if os.path.exists(path):

                os.remove(path)

        if (
            output_path
            and os.path.exists(output_path)
        ):

            os.remove(
                output_path
            )


# ============================================================
# QUIZ EXPLANATION VIDEO
# (narrated audio over the question's supporting image)
# ============================================================

def generate_quiz_explanation_video(
    explanation_text,
    image_id,
    filename,
    language="en",
    project_id=None,
):

    if not explanation_text:
        return None

    audio_id = generate_voice(
        text=explanation_text,
        filename=filename.replace(
            ".mp4",
            ".wav",
        ),
        language=language,
        project_id=project_id,
    )

    return create_amivi_video(
        [
            {
                "image_id": image_id,
                "audio_id": audio_id,
            }
        ],
        filename,
        project_id,
    )


# ============================================================
# AMICO COMIC COMPOSER
# PostgreSQL -> PIL -> PostgreSQL
# ============================================================

def get_font(
    size: int,
    bold: bool = False,
):

    possible_paths = []

    if platform.system() == "Windows":

        possible_paths.extend(
            [
                r"C:\Windows\Fonts\arialbd.ttf"
                if bold
                else r"C:\Windows\Fonts\arial.ttf",
                r"C:\Windows\Fonts\calibrib.ttf"
                if bold
                else r"C:\Windows\Fonts\calibri.ttf",
            ]
        )

    possible_paths.extend(
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )

    for path in possible_paths:

        try:

            if os.path.exists(path):

                return ImageFont.truetype(
                    path,
                    size,
                )

        except Exception:
            pass

    return ImageFont.load_default()


def wrap_text(
    text: str,
    font,
    max_width: int,
):

    if not text:
        return []

    words = text.split()
    lines = []
    current = ""

    dummy_image = Image.new(
        "RGB",
        (10, 10),
    )

    draw = ImageDraw.Draw(
        dummy_image
    )

    for word in words:

        candidate = (
            f"{current} {word}".strip()
        )

        bbox = draw.textbbox(
            (0, 0),
            candidate,
            font=font,
        )

        width = bbox[2] - bbox[0]

        if width <= max_width:

            current = candidate

        else:

            if current:
                lines.append(current)

            current = word

    if current:
        lines.append(current)

    return lines


def build_placeholder_panel_image(label, size=1024):

    """
    Neutral filler artwork for a panel/chunk whose real
    illustration couldn't be generated (most commonly: OpenAI's
    content moderation blocked the prompt) or couldn't be loaded.
    Used so a comic page or poster still composes successfully
    instead of the whole batch crashing over one bad panel.
    """

    image = Image.new(
        "RGB",
        (size, size),
        "#E9ECF5",
    )

    draw = ImageDraw.Draw(image)

    # Simple picture-frame icon (rounded frame + sun + mountain),
    # drawn with primitive shapes since emoji glyphs aren't
    # guaranteed to render with the bundled font.

    icon_w, icon_h = 220, 160
    icon_x = (size - icon_w) // 2
    icon_y = size // 2 - 190

    draw.rounded_rectangle(
        (
            icon_x,
            icon_y,
            icon_x + icon_w,
            icon_y + icon_h,
        ),
        radius=18,
        outline="#A0A8C0",
        width=10,
    )

    draw.ellipse(
        (
            icon_x + 24,
            icon_y + 24,
            icon_x + 64,
            icon_y + 64,
        ),
        fill="#A0A8C0",
    )

    draw.polygon(
        [
            (icon_x + 20, icon_y + icon_h - 20),
            (icon_x + icon_w * 0.42, icon_y + icon_h * 0.45),
            (icon_x + icon_w * 0.62, icon_y + icon_h * 0.68),
            (icon_x + icon_w * 0.78, icon_y + icon_h * 0.42),
            (icon_x + icon_w - 20, icon_y + icon_h - 20),
        ],
        fill="#A0A8C0",
    )

    font = get_font(46, bold=True)

    text = (
        (label or "").strip()
        or "Illustration unavailable"
    )

    lines = wrap_text(
        text,
        font,
        size - 160,
    )[:3]

    text_y = size // 2 + 10

    for line in lines:

        draw.text(
            (size // 2, text_y),
            line,
            font=font,
            fill="#5A6178",
            anchor="ma",
        )

        text_y += 60

    return image


def draw_wrapped_text(
    draw,
    text,
    xy,
    font,
    fill,
    max_width,
    line_spacing=6,
):

    lines = wrap_text(
        text,
        font,
        max_width,
    )

    x, y = xy

    bbox = draw.textbbox(
        (0, 0),
        "Ag",
        font=font,
    )

    line_height = (
        bbox[3] - bbox[1]
        + line_spacing
    )

    for line in lines:

        draw.text(
            (x, y),
            line,
            font=font,
            fill=fill,
        )

        y += line_height

    return y


def cover_crop(
    image,
    target_width,
    target_height,
):

    """
    Resizes an image to fit ENTIRELY inside a target_width x
    target_height box (CSS object-fit: contain) and centers it
    on a white background sized exactly to that box — no part of
    the artwork is ever cropped away.

    Panels can be a very different shape from the square source
    art (e.g. a tall 2-per-row A4 grid cell), and hard-cropping
    to fill the panel was slicing dialogue speech bubbles off
    whichever edge the crop trimmed. Padding instead of cropping
    guarantees every bubble stays fully readable, at the cost of
    a thin white bar on panels whose shape doesn't match the
    source image.
    """

    src_width, src_height = image.size

    scale = min(
        target_width / src_width,
        target_height / src_height,
    )

    new_width = max(1, round(src_width * scale))
    new_height = max(1, round(src_height * scale))

    resized = image.resize(
        (
            new_width,
            new_height,
        ),
        Image.LANCZOS,
    )

    padded = Image.new(
        "RGB",
        (
            target_width,
            target_height,
        ),
        "#FFFFFF",
    )

    paste_x = (target_width - new_width) // 2
    paste_y = (target_height - new_height) // 2

    padded.paste(
        resized,
        (
            paste_x,
            paste_y,
        ),
    )

    return padded


def cover_fill_crop(
    image,
    target_width,
    target_height,
):

    """
    Resizes an image to completely FILL a target_width x
    target_height box (CSS object-fit: cover), cropping away
    whatever doesn't fit, so it never leaves a white padding bar
    on any edge — unlike cover_crop above. This is what was
    actually causing the "white gap" between two side-by-side
    Photo Story panels even after the gap between the panels
    themselves was set to zero: each image was being letterboxed
    to fit inside its cell, and the white letterbox bars from two
    touching panels lined up right where the panels met.

    Used only for Photo Story panels, which are plain diagram-
    style illustrations with nothing important pinned to an edge.
    AMICO's character comic keeps cover_crop's padding instead,
    since cropping could slice off a baked-in dialogue bubble.
    """

    src_width, src_height = image.size

    scale = max(
        target_width / src_width,
        target_height / src_height,
    )

    new_width = max(1, round(src_width * scale))
    new_height = max(1, round(src_height * scale))

    resized = image.resize(
        (
            new_width,
            new_height,
        ),
        Image.LANCZOS,
    )

    left = (new_width - target_width) // 2
    top = (new_height - target_height) // 2

    return resized.crop(
        (
            left,
            top,
            left + target_width,
            top + target_height,
        )
    )


def split_into_rows(panel_count):

    """
    Splits a page's panels into rows of up to 2 panels each (any
    leftover panel gets its own final row) — the classic comic
    book / manga page grid, e.g. 4 panels -> a 2x2 grid, 5 panels
    -> two rows of 2 plus a final row of 1. Every row's panels
    are stretched to span the whole page width, so there is never
    a leftover empty grid cell.
    """

    rows = []

    remaining = panel_count

    while remaining > 0:

        take = min(2, remaining)

        rows.append(take)

        remaining -= take

    return rows


def distribute(total, count):

    """
    Splits an integer `total` into `count` near-equal integer
    parts that sum back to exactly `total` (any leftover pixel
    goes to the first few parts) — used to size rows/panels so
    they butt up against each other with no rounding gaps.
    """

    base = total // count
    extra = total % count

    return [
        base + (1 if i < extra else 0)
        for i in range(count)
    ]


def draw_rainbow_frame(
    draw,
    width,
    height,
    thickness,
    radius,
):

    """
    Draws a soft pastel rainbow ring around the whole canvas — a
    stack of concentric rounded-rectangle outlines that sweep
    through the hue wheel from the outer edge inward, giving the
    page a gentle glowing frame (low saturation, high brightness,
    so it reads as pastel rather than neon).
    """

    for i in range(thickness):

        hue = i / thickness

        r, g, b = colorsys.hsv_to_rgb(hue, 0.4, 1.0)

        color = (
            int(r * 255),
            int(g * 255),
            int(b * 255),
        )

        draw.rounded_rectangle(
            (
                i,
                i,
                width - 1 - i,
                height - 1 - i,
            ),
            radius=max(radius - i, 0),
            outline=color,
            width=2,
        )


def render_amico_page(
    panels,
    page_number,
    total_pages,
    comic_title,
    objective,
    layout,
    panels_per_page=None,
):

    """
    Renders one AMICO comic page (2-7 panels) to PNG bytes,
    reading each panel's image straight from PostgreSQL
    MediaAsset.data. No media/ folder and no file_path used.

    Dialogue is baked directly into each panel's artwork now, so
    panels are drawn edge-to-edge like a real comic book page —
    no per-panel number badge, title bar, or caption strip. The
    whole page sits inside a glowing rainbow border frame, with
    "Produced by Amit" in the footer.
    """

    panel_images = []

    for panel in panels:

        image_id = panel.get(
            "image_id"
        )

        image = None

        if image_id:

            try:

                media = get_media(
                    image_id
                )

                if media.data:

                    image = Image.open(
                        io.BytesIO(
                            media.data
                        )
                    ).convert("RGB")

            except Exception as exc:

                # A missing/unopenable panel image (e.g. its
                # generation was blocked by content moderation and
                # even the safe-fallback retry failed) shouldn't
                # take down the whole page — fall back to a
                # placeholder for just this one panel instead.

                print(
                    f"Could not load panel image {image_id}, "
                    f"using a placeholder instead: {exc}"
                )

        if image is None:

            image = build_placeholder_panel_image(
                panel.get("title")
                or panel.get("learning_point")
                or panel.get("scene")
            )

        panel_images.append(
            (
                image,
                panel,
            )
        )

    # --------------------------------------------------------
    # Layout: "horizontal" arranges panels into a fixed
    # A4-portrait page (rows of up to 2 panels — e.g. 4 panels
    # becomes a 2x2 grid, like a real comic book page), or a
    # single "vertical" scrolling column. Every row's panels
    # are stretched to span the whole page width, so there is
    # never a leftover empty grid cell, and every page of a
    # comic keeps the exact same page shape regardless of how
    # many panels it holds.
    # --------------------------------------------------------

    row_plan = (
        [1] * len(panels)
        if layout == "vertical"
        else split_into_rows(len(panels))
    )

    frame_thickness = 81
    frame_radius = 103

    outer_padding = frame_thickness + 32
    gap = 23
    # Panels in the same row sit much closer together than the gap
    # between rows — just the thin black outline between them,
    # instead of a visible white gutter down the middle of the page.
    column_gap = 0

    # Room for the title plus up to two wrapped lines of subtitle
    # (objective + "Page N of M") — it used to be sized for one
    # line only, so a longer objective would run straight off the
    # edges of the page instead of wrapping.
    header_height = 420 if comic_title else 0
    footer_height = 185

    if layout == "vertical":

        content_width = 2062

        row_layouts = []
        row_heights = []

        for row_count in row_plan:

            row_height = 1102

            row_span = (
                content_width
                - (row_count - 1) * column_gap
            )

            row_widths = distribute(
                row_span,
                row_count,
            )

            row_layouts.append(
                (
                    row_widths,
                    row_height,
                )
            )

            row_heights.append(row_height)

    else:

        # Every AMICO panel image is generated as a 1024x1024
        # SQUARE (see generate_image's size="1024x1024"). Each
        # panel's cell is sized square too — instead of being
        # forced into a tall A4-shaped rectangle — so cover_crop
        # never needs to pad the art with big white bars above and
        # below it to make it fit. That padding (not a gap in the
        # layout itself) is what was showing up as a big blank
        # space between rows, and before the footer, even though
        # panels sitting side by side already had zero gap between
        # them. The page's total height grows to fit the square
        # panels instead of forcing them into a fixed A4-shaped
        # sheet.

        page_width = 3200

        content_width = page_width - outer_padding * 2

        # One consistent square size is used for every panel on the
        # page (based on a full 2-up row), rather than recomputing
        # it per row — otherwise a trailing lone panel would get
        # stretched to the full page width and come out far bigger
        # than its neighbours above it.

        standard_width = distribute(
            content_width - column_gap,
            2,
        )[0]

        row_height = standard_width

        row_layouts = []
        row_heights = []

        for row_count in row_plan:

            if row_count == 2:

                row_span = (
                    content_width
                    - (row_count - 1) * column_gap
                )

                row_widths = distribute(
                    row_span,
                    row_count,
                )

            else:

                # A lone trailing panel keeps the same square size
                # as every other panel instead of being stretched to
                # fill the whole row — it's centered in the row
                # instead of blown up.

                row_widths = [standard_width]

            row_layouts.append(
                (
                    row_widths,
                    row_height,
                )
            )

            row_heights.append(row_height)

    content_height = (
        sum(row_heights)
        + (len(row_heights) - 1) * gap
    )

    canvas_width = (
        outer_padding * 2
        + content_width
    )

    canvas_height = (
        outer_padding * 2
        + header_height
        + content_height
        + footer_height
    )

    canvas = Image.new(
        "RGB",
        (
            canvas_width,
            canvas_height,
        ),
        "#0b0b12",
    )

    draw = ImageDraw.Draw(
        canvas
    )

    # White "page" card, inset from the rainbow frame

    draw.rounded_rectangle(
        (
            outer_padding - 17,
            outer_padding - 17,
            canvas_width - outer_padding + 17,
            canvas_height - outer_padding + 17,
        ),
        radius=49,
        fill="#FFFFFF",
    )

    # --------------------------------------------------------
    # Fonts
    # --------------------------------------------------------

    title_font = get_font(
        132,
        bold=True,
    )

    subtitle_font = get_font(
        68,
        bold=False,
    )

    footer_font = get_font(
        49,
        bold=True,
    )

    logo_font = get_font(
        64,
        bold=True,
    )

    # --------------------------------------------------------
    # Header (kept slim — the art is the star now)
    # --------------------------------------------------------

    if comic_title:

        draw.text(
            (
                canvas_width // 2,
                outer_padding + 20,
            ),
            comic_title,
            fill="#111111",
            font=title_font,
            anchor="ma",
        )

        header_subtitle = objective

        if total_pages > 1:

            page_label = f"Page {page_number} of {total_pages}"

            header_subtitle = (
                f"{objective}  •  {page_label}"
                if objective
                else page_label
            )

        if header_subtitle:

            # Wrapped instead of a single unbroken line — a longer
            # objective (plus the "Page N of M" suffix) used to run
            # straight past the edges of the page instead of
            # staying inside it.

            subtitle_bbox = draw.textbbox(
                (0, 0),
                "Ag",
                font=subtitle_font,
            )

            subtitle_line_height = (
                subtitle_bbox[3] - subtitle_bbox[1] + 16
            )

            subtitle_lines = wrap_text(
                header_subtitle,
                subtitle_font,
                content_width - 120,
            )

            subtitle_y = outer_padding + 190

            for line in subtitle_lines:

                draw.text(
                    (
                        canvas_width // 2,
                        subtitle_y,
                    ),
                    line,
                    fill="#555555",
                    font=subtitle_font,
                    anchor="ma",
                )

                subtitle_y += subtitle_line_height

    # --------------------------------------------------------
    # Panel rendering — every row's panels are widened so they
    # together span the full content width exactly (no gaps),
    # and art fills each panel completely (cover-crop, no
    # letterboxing), butting up against its neighbors with
    # only a thin dark gutter between them.
    # --------------------------------------------------------

    panels_top = outer_padding + header_height

    panel_index = 0
    y = panels_top

    for row_index, row_count in enumerate(row_plan):

        row_widths, row_height = row_layouts[row_index]

        # Centers a row whose panels don't add up to the full
        # content width (a lone trailing panel) instead of leaving
        # it pinned to the left edge.

        row_used_width = (
            sum(row_widths)
            + (row_count - 1) * column_gap
        )

        x = outer_padding + (
            content_width - row_used_width
        ) // 2

        for column in range(row_count):

            this_width = row_widths[column]

            image, panel = panel_images[panel_index]

            panel_index += 1

            cover_image = cover_crop(
                image,
                this_width,
                row_height,
            )

            canvas.paste(
                cover_image,
                (
                    x,
                    y,
                ),
            )

            # A thin white border around each panel's art so
            # adjacent panels (sitting edge-to-edge with zero gap
            # between them) read as separate comic panels instead
            # of blending straight into one another.

            draw.rectangle(
                (
                    x,
                    y,
                    x + this_width - 1,
                    y + row_height - 1,
                ),
                outline="#FFFFFF",
                width=6,
            )

            x += this_width + column_gap

        y += row_height + gap

    # --------------------------------------------------------
    # Footer — "Produced by Amit", matching the reference
    # comic-book page.
    # --------------------------------------------------------

    footer_y = (
        canvas_height
        - outer_padding
        - footer_height // 2
    )

    draw.text(
        (
            canvas_width // 2,
            footer_y,
        ),
        "Produced by Amit",
        fill="#222222",
        font=footer_font,
        anchor="mm",
    )

    # --------------------------------------------------------
    # Glowing rainbow border frame around the whole page
    # --------------------------------------------------------

    draw_rainbow_frame(
        draw,
        canvas_width,
        canvas_height,
        frame_thickness,
        frame_radius,
    )

    # --------------------------------------------------------
    # Downscale to COMIC_PAGE_MAX_WIDTH (still sharper than the
    # page is ever displayed at) and encode as WebP instead of
    # PNG — PNG is lossless and barely compresses this kind of
    # illustrated/photographic art, which is why these pages were
    # landing at 10-15MB each. A high-quality lossy WebP looks
    # visually identical at normal viewing/zoom sizes, including
    # the baked-in dialogue text, at a fraction of the size.
    # --------------------------------------------------------

    if canvas_width > COMIC_PAGE_MAX_WIDTH:

        scale = COMIC_PAGE_MAX_WIDTH / canvas_width

        canvas = canvas.resize(
            (
                COMIC_PAGE_MAX_WIDTH,
                max(
                    1,
                    round(canvas_height * scale),
                ),
            ),
            Image.LANCZOS,
        )

    output_buffer = io.BytesIO()

    canvas.save(
        output_buffer,
        format="WEBP",
        quality=88,
        method=6,
    )

    output_buffer.seek(0)

    return output_buffer.read()


def compose_amico_comic(
    project_id,
    comic,
    panels_per_page=4,
    layout="horizontal",
):

    """
    Creates one AMICO comic sheet PNG per page (2-7 panels each,
    "horizontal" grid or single "vertical" column) and saves
    every page straight into PostgreSQL. No media/ folder and
    no file_path are used.

    Returns a list of {page_number, comic_image_id,
    comic_image_url} — one entry per page.
    """

    panels = comic.get(
        "panels",
        [],
    )

    panels_per_page = max(
        2,
        min(7, panels_per_page),
    )

    if not panels:

        raise ValueError(
            "AMICO comic has no panels."
        )

    title = comic.get(
        "title",
        "AMICO Educational Comic",
    )

    objective = comic.get(
        "learning_objective",
        "",
    )

    # The last page may end up with fewer panels than
    # panels_per_page (e.g. after adding/removing a panel) —
    # render_amico_page handles any panel count from 1-7 fine.

    total_pages = math.ceil(
        len(panels) / panels_per_page
    )

    pages = []

    for page_index in range(total_pages):

        page_panels = panels[
            page_index * panels_per_page
            : (page_index + 1) * panels_per_page
        ]

        page_bytes = render_amico_page(
            page_panels,
            page_index + 1,
            total_pages,
            title,
            objective,
            layout,
            panels_per_page,
        )

        media_id = save_media(
            data=page_bytes,
            filename=(
                f"amico_comic_{project_id}"
                f"_page_{page_index + 1}.webp"
            ),
            mime_type="image/webp",
            asset_type="image",
            project_id=project_id,
        )

        pages.append(
            {
                "page_number": page_index + 1,
                "comic_image_id": media_id,
                "comic_image_url": f"/api/media/{media_id}",
            }
        )

    return pages


def render_photostory_page(
    panels,
    page_number,
    total_pages,
    story_title,
    layout,
):

    """
    Renders one AMICO Photo Story page (2-8 panels) to PNG bytes.
    Unlike the character comic, a Photo Story panel has NO baked-
    in dialogue or speech bubbles — each panel is a clean labeled
    illustration with its stage title and explanation captioned
    underneath in a light gray box, the way a real educational
    process/diagram poster looks (e.g. a "Water Cycle Diagram").
    """

    panel_images = []

    for panel in panels:

        image_id = panel.get(
            "image_id"
        )

        image = None

        if image_id:

            try:

                media = get_media(
                    image_id
                )

                if media.data:

                    image = Image.open(
                        io.BytesIO(
                            media.data
                        )
                    ).convert("RGB")

            except Exception as exc:

                # Same reasoning as render_amico_page: don't let
                # one panel's missing/unopenable image (e.g. a
                # moderation-blocked generation) crash the whole
                # sheet — use a placeholder for that panel only.

                print(
                    f"Could not load panel image {image_id}, "
                    f"using a placeholder instead: {exc}"
                )

        if image is None:

            image = build_placeholder_panel_image(
                panel.get("title")
                or panel.get("caption")
            )

        panel_images.append(
            (
                image,
                panel,
            )
        )

    row_plan = (
        [1] * len(panels)
        if layout == "vertical"
        else split_into_rows(len(panels))
    )

    # Sized up well past a real A4 sheet (like the character
    # comic page) so the diagram and its captions fill more of
    # the screen and stay sharp when viewed full screen or
    # zoomed in.

    frame_thickness = 86
    frame_radius = 110

    outer_padding = frame_thickness + 34
    gap = 29
    # Panels within the same row sit much closer together than the
    # gap between rows — the thin black outline on each panel is
    # the only separation, like a real comic grid, instead of a
    # wide white gutter down the middle of the page.
    column_gap = 0

    footer_height = 196

    if layout == "vertical":

        content_width = 2190

        row_layouts = []
        row_heights = []

        for row_count in row_plan:

            row_height = 940

            caption_height = max(
                225,
                round(row_height * 0.40),
            )

            image_height = (
                row_height
                - caption_height
                - 10
            )

            row_span = (
                content_width
                - (row_count - 1) * column_gap
            )

            row_widths = distribute(
                row_span,
                row_count,
            )

            row_layouts.append(
                (
                    row_widths,
                    image_height,
                    caption_height,
                    row_height,
                )
            )

            row_heights.append(row_height)

    else:

        page_width = 3400

        content_width = page_width - outer_padding * 2

        # Each AMIVI panel image is generated as a 1024x1024 SQUARE
        # (see generate_image's size="1024x1024"), so every cell's
        # image area is sized to be square too (width == height).
        # That makes cover_fill_crop below a perfect, crop-free fit
        # instead of slicing meaningful baked-in content (like a
        # banner headline) off the top or bottom of the picture —
        # which is exactly what happened when the image area was
        # shorter and wider than the square source. The page's
        # total height grows to fit whatever that produces, instead
        # of forcing panels into a fixed A4-shaped sheet.

        # One consistent square size is used for every panel on the
        # page (based on a full 2-up row), rather than recomputing
        # it per row — otherwise a trailing lone panel (e.g. the 3rd
        # of 3) would get stretched to the full page width and come
        # out far bigger than its neighbours above it.

        standard_width = distribute(
            content_width - column_gap,
            2,
        )[0]

        image_height = standard_width

        caption_height = max(
            260,
            round(image_height * 0.32),
        )

        row_height = (
            image_height
            + caption_height
            + 10
        )

        row_layouts = []
        row_heights = []

        for row_count in row_plan:

            if row_count == 2:

                row_span = (
                    content_width
                    - (row_count - 1) * column_gap
                )

                row_widths = distribute(
                    row_span,
                    row_count,
                )

            else:

                # A lone trailing panel keeps the same square size
                # as every other panel instead of being stretched to
                # fill the whole row — it's centered in the row
                # instead of blown up.

                row_widths = [standard_width]

            row_layouts.append(
                (
                    row_widths,
                    image_height,
                    caption_height,
                    row_height,
                )
            )

            row_heights.append(row_height)

    # --------------------------------------------------------
    # Title — wrapped so a long lesson/topic name can no longer
    # run straight past the edges of the page the way a single
    # unbroken line used to. header_height now grows to fit
    # however many lines the title actually needs (plus the
    # "Page N of M" line below it), instead of a fixed budget
    # that only ever allowed room for one line.
    # --------------------------------------------------------

    title_font = get_font(
        140,
        bold=True,
    )

    subtitle_font = get_font(
        72,
        bold=False,
    )

    story_title_lines = (
        wrap_text(
            story_title.upper(),
            title_font,
            content_width - 160,
        )
        if story_title
        else []
    )

    max_title_lines = 2

    if len(story_title_lines) > max_title_lines:

        story_title_lines = story_title_lines[:max_title_lines]

        story_title_lines[-1] = (
            story_title_lines[-1].rstrip() + "…"
        )

    title_line_height = 0

    if story_title_lines:

        _measure_img = Image.new("RGB", (10, 10))
        _measure_draw = ImageDraw.Draw(_measure_img)

        _title_bbox = _measure_draw.textbbox(
            (0, 0),
            "Ag",
            font=title_font,
        )

        title_line_height = (
            _title_bbox[3] - _title_bbox[1] + 14
        )

    header_height = 300 if story_title else 0

    if len(story_title_lines) > 1:

        # The fixed 300px budget above only ever assumed a single
        # title line — each extra wrapped line needs that much
        # more room so it doesn't collide with the "Page N of M"
        # line or the panels starting right below the header.

        header_height += (
            title_line_height
            * (len(story_title_lines) - 1)
        )

    content_height = (
        sum(row_heights)
        + (len(row_heights) - 1) * gap
    )

    canvas_width = (
        outer_padding * 2
        + content_width
    )

    canvas_height = (
        outer_padding * 2
        + header_height
        + content_height
        + footer_height
    )

    canvas = Image.new(
        "RGB",
        (
            canvas_width,
            canvas_height,
        ),
        "#0b0b12",
    )

    draw = ImageDraw.Draw(
        canvas
    )

    draw.rounded_rectangle(
        (
            outer_padding - 18,
            outer_padding - 18,
            canvas_width - outer_padding + 18,
            canvas_height - outer_padding + 18,
        ),
        radius=52,
        fill="#FFFFFF",
    )

    # title_font and subtitle_font were already loaded above (next
    # to the story_title_lines wrapping) since header_height needed
    # to know how many lines the title takes before the canvas
    # itself could be sized.

    panel_title_font = get_font(
        78,
        bold=True,
    )

    caption_font = get_font(
        58,
        bold=False,
    )

    footer_font = get_font(
        52,
        bold=True,
    )

    logo_font = get_font(
        68,
        bold=True,
    )

    if story_title_lines:

        title_y = outer_padding + 22

        for line in story_title_lines:

            draw.text(
                (
                    canvas_width // 2,
                    title_y,
                ),
                line,
                fill="#111111",
                font=title_font,
                anchor="ma",
            )

            title_y += title_line_height

        if total_pages > 1:

            draw.text(
                (
                    canvas_width // 2,
                    title_y + 18,
                ),
                f"Page {page_number} of {total_pages}",
                fill="#555555",
                font=subtitle_font,
                anchor="ma",
            )

    # --------------------------------------------------------
    # Panel rendering — each cell is the illustration on top and
    # a captioned label strip underneath (no in-image text), so
    # every explanation stays crisp and readable regardless of
    # how well the image model follows instructions.
    # --------------------------------------------------------

    panels_top = outer_padding + header_height

    palette = [
        "#E64980", "#1E88E5", "#F5A623",
        "#43A047", "#8E24AA", "#00897B",
        "#EF5350", "#5C6BC0",
    ]

    panel_index = 0
    y = panels_top

    for row_index, row_count in enumerate(row_plan):

        row_widths, image_height, caption_height, row_height = (
            row_layouts[row_index]
        )

        # Centers a row whose panels don't add up to the full
        # content width (a lone trailing panel) instead of leaving
        # it pinned to the left edge.

        row_used_width = (
            sum(row_widths)
            + (row_count - 1) * column_gap
        )

        x = outer_padding + (
            content_width - row_used_width
        ) // 2

        for column in range(row_count):

            this_width = row_widths[column]

            image, panel = panel_images[panel_index]

            color = palette[
                panel_index % len(palette)
            ]

            panel_index += 1

            fitted_image = cover_fill_crop(
                image,
                this_width,
                image_height,
            )

            canvas.paste(
                fitted_image,
                (
                    x,
                    y,
                ),
            )

            caption_top = (
                y
                + image_height
                + 10
            )

            draw.rectangle(
                (
                    x,
                    caption_top,
                    x + this_width - 1,
                    caption_top + caption_height - 10,
                ),
                fill="#F1F1F4",
            )

            text_x = x + 40
            text_y = caption_top + 24

            panel_title = panel.get(
                "title",
                "",
            )

            if panel_title:

                # Wrapped and clipped exactly like the caption below
                # it, instead of drawn as one unbroken line — a long
                # title used to run straight past the panel's right
                # edge instead of staying inside the box.

                title_line_spacing = 10

                title_bbox = draw.textbbox(
                    (0, 0),
                    "Ag",
                    font=panel_title_font,
                )

                title_line_height = (
                    title_bbox[3] - title_bbox[1]
                    + title_line_spacing
                )

                title_lines = wrap_text(
                    panel_title,
                    panel_title_font,
                    this_width - 80,
                )

                max_title_lines = 2

                if len(title_lines) > max_title_lines:

                    title_lines = title_lines[:max_title_lines]
                    title_lines[-1] = (
                        title_lines[-1].rstrip() + "…"
                    )

                for line in title_lines:

                    draw.text(
                        (
                            text_x,
                            text_y,
                        ),
                        line,
                        fill=color,
                        font=panel_title_font,
                    )

                    text_y += title_line_height

                text_y += 14

            # Clip the caption to however many lines actually fit
            # inside the caption box (rather than trusting the
            # model's word count), so a longer-than-expected
            # caption can never visually collide with the next
            # row of panels — it just ends with an ellipsis.

            caption_line_spacing = 14

            line_bbox = draw.textbbox(
                (0, 0),
                "Ag",
                font=caption_font,
            )

            caption_line_height = (
                line_bbox[3] - line_bbox[1]
                + caption_line_spacing
            )

            available_caption_height = (
                caption_top
                + caption_height
                - 24
                - text_y
            )

            max_caption_lines = max(
                1,
                available_caption_height // caption_line_height,
            )

            caption_lines = wrap_text(
                panel.get(
                    "caption",
                    "",
                ),
                caption_font,
                this_width - 80,
            )

            if len(caption_lines) > max_caption_lines:

                caption_lines = caption_lines[:max_caption_lines]
                caption_lines[-1] = (
                    caption_lines[-1].rstrip() + "…"
                )

            caption_y = text_y

            for line in caption_lines:

                draw.text(
                    (
                        text_x,
                        caption_y,
                    ),
                    line,
                    font=caption_font,
                    fill="#222222",
                )

                caption_y += caption_line_height

            x += this_width + column_gap

        y += row_height + gap

    footer_y = (
        canvas_height
        - outer_padding
        - footer_height // 2
    )

    draw.text(
        (
            canvas_width // 2,
            footer_y,
        ),
        "Produced by Amit",
        fill="#222222",
        font=footer_font,
        anchor="mm",
    )

    draw_rainbow_frame(
        draw,
        canvas_width,
        canvas_height,
        frame_thickness,
        frame_radius,
    )

    # Same downscale + WebP treatment as render_amico_page above —
    # see COMIC_PAGE_MAX_WIDTH's definition for why.

    if canvas_width > COMIC_PAGE_MAX_WIDTH:

        scale = COMIC_PAGE_MAX_WIDTH / canvas_width

        canvas = canvas.resize(
            (
                COMIC_PAGE_MAX_WIDTH,
                max(
                    1,
                    round(canvas_height * scale),
                ),
            ),
            Image.LANCZOS,
        )

    output_buffer = io.BytesIO()

    canvas.save(
        output_buffer,
        format="WEBP",
        quality=88,
        method=6,
    )

    output_buffer.seek(0)

    return output_buffer.read()


def compose_amico_photostory(
    project_id,
    story,
    panels_per_page=6,
    layout="horizontal",
):

    """
    Creates one Photo Story sheet PNG per page (2-8 panels each)
    and saves every page straight into PostgreSQL, mirroring
    compose_amico_comic but for the character-free, diagram-style
    Photo Story format.
    """

    panels = story.get(
        "panels",
        [],
    )

    panels_per_page = max(
        2,
        min(8, panels_per_page),
    )

    if not panels:

        raise ValueError(
            "Photo Story has no panels."
        )

    title = story.get(
        "title",
        "Photo Story",
    )

    total_pages = math.ceil(
        len(panels) / panels_per_page
    )

    pages = []

    for page_index in range(total_pages):

        page_panels = panels[
            page_index * panels_per_page
            : (page_index + 1) * panels_per_page
        ]

        page_bytes = render_photostory_page(
            page_panels,
            page_index + 1,
            total_pages,
            title,
            layout,
        )

        media_id = save_media(
            data=page_bytes,
            filename=(
                f"amico_photostory_{project_id}"
                f"_page_{page_index + 1}.webp"
            ),
            mime_type="image/webp",
            asset_type="image",
            project_id=project_id,
        )

        pages.append(
            {
                "page_number": page_index + 1,
                "comic_image_id": media_id,
                "comic_image_url": f"/api/media/{media_id}",
            }
        )

    return pages


# ============================================================
# AMIVI UPLOADS — "1. Upload a document" / "2. Paste a website
# URL", both on the AMIVI create screen. Each just fills in the
# lesson's text material automatically; actual lesson generation
# still happens through /api/amivi/generate below once the
# teacher reviews/edits the extracted text and clicks Generate.
# ============================================================

class AmiviExtractUrlRequest(BaseModel):
    url: str
    language: str = "en"


MAX_EXTRACT_UPLOAD_BYTES = 25 * 1024 * 1024


@app.post("/api/amivi/extract")
def amivi_extract_file(
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
):

    try:

        file_bytes = file.file.read(MAX_EXTRACT_UPLOAD_BYTES + 1)

        if len(file_bytes) > MAX_EXTRACT_UPLOAD_BYTES:

            raise HTTPException(
                status_code=400,
                detail="Files must be 25MB or smaller.",
            )

        if not file_bytes:

            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty.",
            )

        text = extract_text_from_file(
            file_bytes,
            file.filename or "upload.txt",
        )

        if not text or not text.strip():

            raise HTTPException(
                status_code=400,
                detail=(
                    "Couldn't find any readable text in that "
                    "file."
                ),
            )

        return {"text": text}

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


@app.post("/api/amivi/extract_url")
def amivi_extract_url(
    request: AmiviExtractUrlRequest,
    current_user=Depends(get_current_user),
):

    try:

        text = extract_text_from_url(
            request.url
        )

        return {"text": text}

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMIVI GENERATE
# ============================================================

@app.post("/api/amivi/generate", dependencies=[Depends(limit_heavy_generation)])
def amivi_generate(
    request: AmiviRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        source_text = (
            request.text.strip()
        )

        # Fallback ONLY — used if the AI's own title generation
        # comes back empty. Derived from what the person actually
        # typed (first line/sentence of their topic) rather than a
        # generic label, so even the fallback reads as a real,
        # on-topic heading instead of "AMIVI Visual Learning" for
        # everything.
        source_title = (
            derive_fallback_title(source_text)
        )

        source_url = None

        # -----------------------------------------------------
        # Video input
        # -----------------------------------------------------

        if request.video_url:

            video_result = extract_video_text(
                request.video_url,
                request.language,
            )

            source_text = (
                video_result["text"]
            )

            source_title = (
                f"AMIVI - "
                f"{video_result['title']}"
            )

            source_url = (
                request.video_url
            )

        if not source_text and request.source_project_id:

            source_project = require_project_source_access(
                request.source_project_id,
                current_user,
            )

            source_text = (
                source_project.input_text
                or source_project.title
                or ""
            ).strip()

            if source_project.title:
                source_title = source_project.title

        if not source_text:

            raise HTTPException(
                status_code=400,
                detail=(
                    "Please provide learning "
                    "text or a video URL."
                ),
            )

        guard_learning_input(
            source_text,
            "Your learning material",
        )

        # -----------------------------------------------------
        # Terra
        # -----------------------------------------------------

        content = generate_amivi_content(
            source_text,
            request.language,
        )

        chunks = content.get(
            "chunks",
            [],
        )

        if not chunks:

            raise HTTPException(
                status_code=500,
                detail=(
                    "AMIVI did not generate "
                    "any chunks."
                ),
            )

        # -----------------------------------------------------
        # Project
        # -----------------------------------------------------

        final_title = content.get("title") or source_title

        project_id = save_project(
            project_type="amivi",
            title=final_title,
            input_text=source_text,
            language=request.language,
            data={
                **content,
                "source_url": source_url,
            },
            user_id=current_user.id,
        )

        processed_chunks = [None] * len(chunks)

        # -----------------------------------------------------
        # Generate each chunk's image + narration (in parallel —
        # these are independent per-chunk network calls, so
        # running them one at a time was the main reason AMIVI
        # generation was slow; each chunk still saves through
        # its own DB session via save_amivi_chunk, so this is
        # safe to run concurrently, same pattern as AMICO panels)
        # -----------------------------------------------------

        import concurrent.futures

        def process_amivi_chunk(index, chunk):

            # Always numbered by position, never by the number the
            # AI wrote: if the model repeated or skipped a number,
            # two chunks of one lesson could share a chunk_number
            # (and display order, which sorts by it, would be wrong).
            chunk_number = index + 1

            key_point = chunk.get(
                "key_point",
                "",
            )

            text = chunk.get(
                "text",
                "",
            )

            slogan = chunk.get(
                "slogan",
                "",
            )

            description = chunk.get(
                "description",
                "",
            )

            voice_script = chunk.get(
                "voice_script",
                "",
            )

            image_id = generate_image_resilient(
                prompt=chunk.get(
                    "image_prompt",
                    "",
                ),
                filename=(
                    f"amivi_{project_id}"
                    f"_chunk_{index}.png"
                ),
                project_id=project_id,
                fallback_label=(
                    slogan or key_point or text
                ),
            )

            # Second supporting image — best-effort: a chunk still
            # works fine with only its first image if this fails.
            image2_id = None

            image_prompt_2 = chunk.get(
                "image_prompt_2",
                "",
            )

            if image_prompt_2:

                image2_id = generate_image_resilient(
                    prompt=image_prompt_2,
                    filename=(
                        f"amivi_{project_id}"
                        f"_chunk_{index}_b.png"
                    ),
                    project_id=project_id,
                    fallback_label=(
                        slogan or key_point or text
                    ),
                )

            mcq = chunk.get("mcq") or {}

            mcq_question = mcq.get("question", "")
            mcq_option_a = mcq.get("option_a", "")
            mcq_option_b = mcq.get("option_b", "")

            mcq_correct = (
                mcq.get("correct", "") or ""
            ).strip().lower()[:1]

            if mcq_correct not in ("a", "b"):
                mcq_correct = None

            # An incomplete MCQ (model skipped a field) shouldn't
            # be shown as a broken half-question.
            if not (
                mcq_question
                and mcq_option_a
                and mcq_option_b
                and mcq_correct
            ):
                mcq_question = None
                mcq_option_a = None
                mcq_option_b = None
                mcq_correct = None

            # Best-effort, same reasoning as the images above: a
            # chunk still works fine (just silently, without
            # narration) if voice synthesis fails for it.
            audio_id = None

            try:

                audio_id = generate_voice(
                    text=voice_script,
                    filename=(
                        f"amivi_{project_id}"
                        f"_chunk_{index}.wav"
                    ),
                    language=request.language,
                    project_id=project_id,
                )

            except Exception as audio_exc:

                print(
                    "AMIVI voice generation "
                    f"failed for chunk {index}: "
                    f"{audio_exc}"
                )

            chunk_id = save_amivi_chunk(
                project_id=project_id,
                chunk_number=chunk_number,
                key_point=key_point,
                text=text,
                slogan=slogan,
                description=description,
                image_id=image_id,
                image2_id=image2_id,
                audio_id=audio_id,
                voice_script=voice_script,
                mcq_question=mcq_question,
                mcq_option_a=mcq_option_a,
                mcq_option_b=mcq_option_b,
                mcq_correct=mcq_correct,
            )

            return {
                "chunk_id": chunk_id,
                "chunk_number": chunk_number,
                "key_point": key_point,
                "text": text,
                "slogan": slogan,
                "description": description,
                "image_prompt": chunk.get(
                    "image_prompt",
                    "",
                ),
                "image_prompt_2": image_prompt_2,
                "voice_script": voice_script,
                "image_id": image_id,
                "image_url": (
                    f"/api/media/{image_id}"
                    if image_id
                    else None
                ),
                "image2_id": image2_id,
                "image2_url": (
                    f"/api/media/{image2_id}"
                    if image2_id
                    else None
                ),
                "audio_id": audio_id,
                "audio_url": (
                    f"/api/media/{audio_id}"
                    if audio_id
                    else None
                ),
                "mcq_question": mcq_question,
                "mcq_option_a": mcq_option_a,
                "mcq_option_b": mcq_option_b,
                "mcq_correct": mcq_correct,
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = {
                executor.submit(process_amivi_chunk, idx, c): idx
                for idx, c in enumerate(chunks)
            }

            for future in concurrent.futures.as_completed(futures):
                idx = futures[future]
                processed_chunks[idx] = future.result()

        # -----------------------------------------------------
        # Optional video
        # -----------------------------------------------------
        #
        # "Video" is an optional add-on on top of the real result
        # (the text/image/audio chunks, already fully processed
        # above). Stitching an MP4 with moviepy is slow and has
        # more ways to fail (ffmpeg hiccups, a transient OOM, a
        # corrupt intermediate frame) than everything before it,
        # so a problem here must never take the whole generation
        # down with it — the user still gets their lesson, just
        # without a video, exactly like a single bad chunk image
        # doesn't take down the rest of the chunks above.

        video_id = None

        if (
            request.generate_video
            and processed_chunks
        ):

            try:

                video_id = create_amivi_video(
                    processed_chunks,
                    f"amivi_{project_id}.mp4",
                    project_id,
                )

            except Exception as video_exc:

                print(
                    f"AMIVI video generation failed for project "
                    f"{project_id}, continuing without video: "
                    f"{video_exc}"
                )

                video_id = None

        # -----------------------------------------------------
        # Record the Library thumbnail (first chunk's image)
        # and the video, now that they actually exist.
        # -----------------------------------------------------

        update_project_data(
            project_id,
            {
                "thumbnail_media_id": (
                    processed_chunks[0]["image_id"]
                    if processed_chunks
                    else None
                ),
                "video_id": video_id,
            },
        )

        return {
            "status": "success",
            "project_id": project_id,
            # Was missing: without it, the frontend's heading block
            # (gated on `result?.title`) just didn't render right
            # after a fresh generation — it only ever showed up on
            # reopening the lesson from the Library, since the title
            # was being saved to the project correctly, just never
            # sent back in this response.
            "title": final_title,
            "source_url": source_url,
            "video_id": video_id,
            "video_url": (
                f"/api/media/{video_id}"
                if video_id
                else None
            ),
            "chunks": processed_chunks,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMIVI REGENERATE IMAGE
# ============================================================

@app.post("/api/amivi/regenerate_image", dependencies=[Depends(limit_light_generation)])
def amivi_regenerate_image(
    request: AmiviRegenerateImageRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        require_project_access(request.project_id, current_user)

        project_id = (
            request.project_id
            or None
        )

        prompt = (
            request.image_prompt
            or request.description
            or request.text
            or "Educational illustration"
        )

        moderate_text(prompt, "This image request")

        image_id = generate_image_resilient(
            prompt=prompt,
            filename=(
                f"amivi_regen_"
                f"{uuid.uuid4().hex[:8]}.png"
            ),
            project_id=project_id,
            fallback_label=(
                request.text or request.slogan or "this lesson"
            ),
        )

        if image_id is None:

            raise HTTPException(
                status_code=400,
                detail=(
                    "We couldn't regenerate this image — it may have been "
                    "blocked by the safety system. "
                    "Please try different wording."
                ),
            )

        return {
            "status": "success",
            "image_id": image_id,
            "image_url": (
                f"/api/media/{image_id}"
            ),
        }

    except HTTPException:
        raise

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMIVI EDIT CHUNK
# ============================================================

@app.post("/api/amivi/edit_chunk", dependencies=[Depends(limit_light_generation)])
def amivi_edit_chunk(
    request: AmiviEditChunkRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        require_project_access(request.project_id, current_user)

        project_id = (
            request.project_id
            or None
        )

        audio_id = None

        if request.voice_script:

            audio_id = generate_voice(
                request.voice_script,
                (
                    f"amivi_edit_"
                    f"{uuid.uuid4().hex[:8]}.wav"
                ),
                request.language,
                project_id,
            )

        return {
            "status": "success",
            "audio_id": audio_id,
            "audio_url": (
                f"/api/media/{audio_id}"
                if audio_id
                else None
            ),
            "text": request.text,
            "slogan": request.slogan,
            "description": request.description,
            "voice_script": request.voice_script,
        }

    except HTTPException:
        raise

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMIVI PHOTO STORY
# (composes all of a project's already-generated chunk images
# into one poster-style sheet — reuses AMICO's Photo Story
# composer/renderer rather than a separate implementation, since
# the two outputs are the same "labeled diagram poster" format.)
# ============================================================

@app.post("/api/amivi/generate_video", dependencies=[Depends(limit_heavy_generation)])
def amivi_generate_video(
    request: AmiviVideoRequest,
    current_user=Depends(get_current_user),
):
    """
    Builds the narrated lesson video on demand, after the lesson
    already exists — Photo Story's old slot on the AMIVI result
    page (Photo Story itself now lives in AMICO, sourced from an
    AMIVI lesson there; see amico_photostory_from_amivi below).
    Every chunk's image and narration audio were already generated
    when the lesson itself was built (see process_amivi_chunk in
    amivi_generate), so this never re-runs any AI generation — it
    only stitches the already-saved media into an MP4, the same way
    amivi_generate's own inline video step always did.
    """

    try:

        require_services()

        project = require_project_access(request.project_id, current_user)

        if project.project_type != "amivi":

            raise HTTPException(
                status_code=404,
                detail="AMIVI project not found.",
            )

        chunks = list_amivi_chunks_for_project(
            request.project_id
        )

        chunk_dicts = [
            {
                "image_id": chunk.image_id,
                "audio_id": chunk.audio_id,
                "key_point": chunk.key_point,
                "text": chunk.text,
            }
            for chunk in chunks
        ]

        if not any(
            c["image_id"] and c["audio_id"]
            for c in chunk_dicts
        ):

            raise HTTPException(
                status_code=400,
                detail=(
                    "No chunk has both an image and narration "
                    "audio yet, so a video can't be built."
                ),
            )

        video_id = create_amivi_video(
            chunk_dicts,
            f"amivi_{request.project_id}.mp4",
            request.project_id,
        )

        if not video_id:

            raise HTTPException(
                status_code=500,
                detail="The video couldn't be built this time — please try again.",
            )

        update_project_data(
            request.project_id,
            {"video_id": video_id},
        )

        return {
            "status": "success",
            "video_id": video_id,
            "video_url": f"/api/media/{video_id}",
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMIVI COMPLETE VISUAL — optional Stage 3. One new illustration
# that visually connects every already-generated Microbit (chunk)
# into a single cohesive scene, instead of the chunk-by-chunk
# images alone.
# ============================================================

@app.post("/api/amivi/generate_complete_visual", dependencies=[Depends(limit_light_generation)])
def amivi_generate_complete_visual(
    request: AmiviCompleteVisualRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        project = require_project_access(request.project_id, current_user)

        if project.project_type != "amivi":

            raise HTTPException(
                status_code=404,
                detail="AMIVI project not found.",
            )

        chunks = list_amivi_chunks_for_project(
            request.project_id
        )

        if not chunks:

            raise HTTPException(
                status_code=400,
                detail=(
                    "This AMIVI project has no generated "
                    "content yet to build a Complete Visual from."
                ),
            )

        key_points = [
            (chunk.key_point or chunk.slogan or chunk.text or "").strip()
            for chunk in chunks
        ]
        key_points = [kp for kp in key_points if kp]

        topic = project.title or "this topic"

        prompt = (
            f"A single, cohesive educational illustration about "
            f"\"{topic}\" that visually connects and summarizes "
            f"these key ideas in one unified scene, showing how "
            f"they relate to each other rather than as separate "
            f"panels: "
            + "; ".join(key_points[:8])
        )

        moderate_text(prompt, "This Complete Visual request")

        image_id = generate_image_resilient(
            prompt=prompt,
            filename=f"amivi_complete_visual_{request.project_id}_{uuid.uuid4().hex[:8]}.png",
            project_id=request.project_id,
            fallback_label=topic,
        )

        if image_id is None:

            raise HTTPException(
                status_code=400,
                detail=(
                    "We couldn't create the Complete Visual — it may have been "
                    "blocked by the safety system. "
                    "Please try again."
                ),
            )

        image_url = f"/api/media/{image_id}"

        update_project_data(
            request.project_id,
            {"complete_visual_image_url": image_url},
        )

        return {
            "status": "success",
            "image_id": image_id,
            "image_url": image_url,
        }

    except HTTPException:
        raise

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMICO GENERATE
# ============================================================

@app.post("/api/amico/generate", dependencies=[Depends(limit_heavy_generation)])
def amico_generate(
    request: AmicoRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        # -----------------------------------------------------
        # Resolve panel/page counts and layout
        # -----------------------------------------------------

        panels_per_page = max(
            2,
            min(7, request.panels_per_page),
        )

        pages_count = max(
            1,
            min(6, request.pages),
        )

        layout = (
            "vertical"
            if request.layout == "vertical"
            else "horizontal"
        )

        total_panels = panels_per_page * pages_count

        # -----------------------------------------------------
        # Resolve the source material: free-typed homework
        # prompt, an existing AMIVI project, or both
        # -----------------------------------------------------

        topic = request.homework_prompt.strip()

        if request.source_project_id:

            source_project = require_project_source_access(
                request.source_project_id,
                current_user,
            )

            source_text = (
                source_project.input_text
                or source_project.title
                or ""
            )

            topic = (
                f"{topic}\n\nBased on this material:\n{source_text}"
                if topic
                else source_text
            )

        if not topic:

            raise HTTPException(
                status_code=400,
                detail=(
                    "Please provide a homework topic or "
                    "select an AMIVI project as the source."
                ),
            )

        guard_learning_input(
            topic,
            "Your homework topic",
        )

        # -----------------------------------------------------
        # Resolve a saved avatar for character consistency — a
        # built-in preset avatar takes priority over a saved one
        # if somehow both are set, since picking a preset is a
        # deliberate, explicit choice made on this same screen.
        # -----------------------------------------------------

        character_reference = ""
        character_name = ""
        character_group = None

        # Tracks what role character_reference/character_name (when
        # set outside character_group) actually represents, so the
        # parent-merge block below knows who should explain and who
        # should be asking the questions — see its use there.
        other_role = None

        if request.preset_avatar == "study_team":

            # A group avatar — "Study Team" is Ananya, Rohan and
            # Mitali photographed together, not a single person —
            # so it needs the ensemble-cast path in
            # generate_amico_comic instead of the single
            # character_name/character_reference fields below.
            # Passing it through as a normal single "character"
            # (one "main character" named "Study Team" whose
            # appearance description was actually three different
            # people) was confusing the model into ignoring the
            # chosen avatar and inventing its own characters.

            character_group = [
                PRESET_AVATARS[key]
                for key in STUDY_TEAM_KEYS
                if key in PRESET_AVATARS
            ]

        elif request.preset_avatar and request.preset_avatar in PRESET_AVATARS:

            preset = PRESET_AVATARS[request.preset_avatar]

            character_reference = preset["description"]
            character_name = preset["name"]
            other_role = "student"

        elif request.avatar_id:

            avatar = get_avatar(
                request.avatar_id,
                current_user.id,
            )

            character_reference = (
                avatar.description or ""
            )

            # "My Avatar" is just the placeholder name used when
            # the user left the name field blank while uploading —
            # don't force the story to literally name a character
            # that.
            if avatar.name and avatar.name != "My Avatar":

                character_name = avatar.name

            other_role = "student"

        # -----------------------------------------------------
        # A teacher picked alongside the student: merge both into
        # one fixed cast, with the teacher as the explainer. With
        # no student picked, the teacher is simply the single
        # main character.
        # -----------------------------------------------------

        explainer_name = ""

        teacher_key = request.teacher_avatar or ""

        if teacher_key in PRESET_TEACHER_KEYS and teacher_key in PRESET_AVATARS:

            teacher = PRESET_AVATARS[teacher_key]

            if character_group:

                students = character_group

            elif character_reference or character_name:

                students = [
                    {
                        "name": character_name or "Student",
                        "description": (
                            character_reference
                            or "a cheerful young student"
                        ),
                    }
                ]

            else:

                students = []

            if students:

                character_group = [teacher] + students
                explainer_name = teacher["name"]
                character_reference = ""
                character_name = ""

            else:

                character_reference = teacher["description"]
                character_name = teacher["name"]
                other_role = "teacher"

        # -----------------------------------------------------
        # A parent picked alongside everyone else. Unlike the
        # teacher above, the parent is NOT the explainer by
        # default — the whole point of "what did you learn
        # today?" is that the CHILD explains what they learned
        # while the parent asks curious follow-up questions. So
        # when the other character present is a student, the
        # student keeps (or becomes) the explainer; the parent
        # only becomes the explainer when it's the single main
        # character with nobody else picked at all. A teacher
        # already picked (with or without a separate student)
        # keeps explaining, same as without a parent — the parent
        # is just an extra character in that cast.
        # -----------------------------------------------------

        parent_key = request.parent_avatar or ""

        # Set only for the "Parent + student" merge below: that's
        # the quiz-like "what did you learn today?" case, where the
        # parent's curious question must come BEFORE the student's
        # answer in every panel's dialogue, not after it.
        questioner_leads = False

        if parent_key == "parents":

            # The "Parents" quick-pick avatar shows Mom and Dad
            # together, happily — like "Study Team" for teachers/
            # students, this expands into BOTH named members instead
            # of a single character, so either one can speak a given
            # line while both still appear together in every panel.
            parent_members = [
                PRESET_AVATARS[key]
                for key in ("mom", "dad")
                if key in PRESET_AVATARS
            ]

        elif parent_key in PRESET_PARENT_KEYS and parent_key in PRESET_AVATARS:

            parent_members = [PRESET_AVATARS[parent_key]]

        else:

            parent_members = []

        if parent_members:

            if character_group:

                # Already a teacher(+student) cast, or the Study
                # Team — leave explainer_name exactly as it was
                # (the teacher, or unset for an ensemble with no
                # teacher); the parent(s) just join the cast.
                character_group = parent_members + character_group

            elif character_reference or character_name:

                if other_role == "teacher":

                    # Parent + teacher, no separate student: the
                    # teacher keeps explaining (e.g. a parent-teacher
                    # chat), the parent is the one listening/asking.
                    explainer_name = character_name

                else:

                    # Parent + student (the common "Daily Check-in"
                    # case): the student explains what they
                    # learned; the parent asks the questions.
                    explainer_name = character_name or "Student"
                    questioner_leads = True

                character_group = parent_members + [
                    {
                        "name": character_name or "Student",
                        "description": (
                            character_reference
                            or "a cheerful young student"
                        ),
                    },
                ]
                character_reference = ""
                character_name = ""

            elif len(parent_members) == 1:

                character_reference = parent_members[0]["description"]
                character_name = parent_members[0]["name"]

            else:

                # The "Parents" combo with nobody else picked at
                # all — Mom and Dad are the whole cast, as an
                # ensemble (no single explainer forced).
                character_group = parent_members

        # A built-in story setting (Garden / Lakeside / Jungle /
        # Breakfast table) — unrecognized or missing values are
        # simply ignored, leaving the AI free to choose its own.

        background_setting = (
            PRESET_BACKGROUNDS.get(
                request.background_setting or "",
                "",
            )
        )

        # -----------------------------------------------------
        # Terra creates the panel structure
        # -----------------------------------------------------

        comic = generate_amico_comic(
            topic,
            request.language,
            total_panels,
            character_reference,
            character_name,
            background_setting,
            character_group,
            explainer_name,
            questioner_leads,
        )

        # -----------------------------------------------------
        # Sol reviews and corrects it
        # -----------------------------------------------------

        comic = review_amico_comic(
            comic,
            request.language,
            total_panels,
            character_group,
            questioner_leads,
        )

        # Safety net: even with the prompts above, a model can still
        # leave a picked character out of a panel. Any picked
        # character not named in a panel's image_prompt is added to
        # it here, so the image model always draws the whole cast.
        if character_group:
            enforce_fixed_cast(comic, character_group)

        # -----------------------------------------------------
        # Validate the expected panel count
        # -----------------------------------------------------

        panels = comic.get(
            "panels",
            [],
        )

        if len(panels) != total_panels:

            raise HTTPException(
                status_code=500,
                detail=(
                    f"AMICO must generate exactly "
                    f"{total_panels} panels."
                ),
            )

        # -----------------------------------------------------
        # Remember the layout choices on the comic itself, so
        # later edits/regenerations/recomposes don't need them
        # passed in again.
        # -----------------------------------------------------

        comic["panels_per_page"] = panels_per_page
        comic["layout"] = layout

        # -----------------------------------------------------
        # Save project
        # -----------------------------------------------------

        project_id = save_project(
            project_type="amico",
            title=comic.get(
                "title",
                "AMICO Comic",
            ),
            input_text=topic,
            language=request.language,
            data=comic,
            user_id=current_user.id,
        )

        # -----------------------------------------------------
        # Generate each panel image (in parallel)
        # -----------------------------------------------------

        import concurrent.futures

        processed_panels = [None] * len(panels)

        def process_panel(index, panel):
            panel_number = panel.get("panel_number", index + 1)
            image_prompt = panel.get("image_prompt", "")

            if not image_prompt:
                image_prompt = (
                    "Educational comic panel "
                    f"for panel {panel_number}: "
                    f"{panel.get('scene', '')}"
                )

            image_id = generate_image_resilient(
                prompt=image_prompt,
                filename=(
                    f"amico_{project_id}"
                    f"_panel_{index + 1}.png"
                ),
                project_id=project_id,
                fallback_label=(
                    panel.get("title")
                    or panel.get("learning_point")
                ),
            )

            return {
                "panel_number": panel_number,
                "title": panel.get("title", ""),
                "scene": panel.get("scene", ""),
                "dialogue": panel.get("dialogue", ""),
                "learning_point": panel.get("learning_point", ""),
                "image_prompt": image_prompt,
                "image_id": image_id,
                "image_url": (
                    f"/api/media/{image_id}"
                    if image_id
                    else None
                ),
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = {
                executor.submit(process_panel, idx, p): idx
                for idx, p in enumerate(panels)
            }

            for future in concurrent.futures.as_completed(futures):
                idx = futures[future]
                processed_panels[idx] = future.result()

        # -----------------------------------------------------
        # Put processed panels back into comic
        # -----------------------------------------------------

        comic["panels"] = (
            processed_panels
        )

        # -----------------------------------------------------
        # Compose one comic sheet per page
        # -----------------------------------------------------

        pages = compose_amico_comic(
            project_id=project_id,
            comic=comic,
            panels_per_page=panels_per_page,
            layout=layout,
        )

        comic["pages"] = pages

        # -----------------------------------------------------
        # Save comic JSON
        # -----------------------------------------------------

        comic_id = save_comic(
            project_id,
            comic.get(
                "title",
                "AMICO Comic",
            ),
            comic,
        )

        # -----------------------------------------------------
        # Record the Library thumbnail (the final composed
        # comic sheet for the first page), now that it exists.
        # -----------------------------------------------------

        first_page = pages[0] if pages else None

        update_project_data(
            project_id,
            {
                "thumbnail_media_id": (
                    first_page["comic_image_id"]
                    if first_page
                    else None
                ),
                "comic_id": comic_id,
            },
        )

        # -----------------------------------------------------
        # Response
        # -----------------------------------------------------

        return {
            "status": "success",
            "project_id": project_id,
            "comic_id": comic_id,
            "panels_per_page": panels_per_page,
            "pages_count": pages_count,
            "layout": layout,
            "pages": pages,
            # Back-compatible single-image fields (first page).
            "comic_image_id": (
                first_page["comic_image_id"]
                if first_page
                else None
            ),
            "comic_image_url": (
                first_page["comic_image_url"]
                if first_page
                else None
            ),
            "title": comic.get(
                "title",
                "",
            ),
            "learning_objective": comic.get(
                "learning_objective",
                "",
            ),
            "characters": comic.get(
                "characters",
                [],
            ),
            "panels": processed_panels,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMICO REGENERATE PANEL
# ============================================================

@app.post("/api/amico/regenerate_panel", dependencies=[Depends(limit_light_generation)])
def amico_regenerate_panel(
    request: AmicoRegeneratePanelRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        require_project_access(request.project_id, current_user)

        prompt = (
            request.image_prompt
            or request.scene
            or request.title
            or "Educational comic panel"
        )

        moderate_text(prompt, "This panel request")

        image_id = generate_image_resilient(
            prompt=prompt,
            filename=(
                f"amico_regen_"
                f"{uuid.uuid4().hex[:8]}.png"
            ),
            project_id=request.project_id,
            fallback_label=request.title or "this panel",
        )

        if image_id is None:

            raise HTTPException(
                status_code=400,
                detail=(
                    "We couldn't regenerate this panel's image — it may have been "
                    "blocked by the safety system. "
                    "Please try different wording."
                ),
            )

        return {
            "status": "success",
            "image_id": image_id,
            "image_url": (
                f"/api/media/{image_id}"
            ),
        }

    except HTTPException:
        raise

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMICO EDIT PANEL
# ============================================================

@app.post("/api/amico/edit_panel", dependencies=[Depends(limit_light_generation)])
def amico_edit_panel(
    request: AmicoEditPanelRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_project_access(request.project_id, current_user)

        comic_row = latest_comic_for_project(
            request.project_id
        )

        if not comic_row:

            raise HTTPException(
                status_code=404,
                detail="No comic found for this project.",
            )

        data = dict(comic_row.data or {})
        panels = data.get("panels", [])

        found = False
        target_panel = None
        dialogue_changed = False

        for panel in panels:

            if panel.get("panel_number") == request.panel_number:

                dialogue_changed = (
                    request.dialogue is not None
                    and request.dialogue != panel.get("dialogue", "")
                )

                if request.title is not None:
                    panel["title"] = request.title

                if request.dialogue is not None:
                    panel["dialogue"] = request.dialogue

                if request.learning_point is not None:
                    panel["learning_point"] = request.learning_point

                found = True
                target_panel = panel
                break

        if not found:

            raise HTTPException(
                status_code=404,
                detail="Panel not found.",
            )

        # The dialogue is drawn directly inside the panel image, so
        # editing it means the artwork has to be redrawn with the
        # new wording — the old picture still shows the old text.

        if dialogue_changed:

            require_services()

            base_prompt = (
                target_panel.get("image_prompt", "")
                or target_panel.get("scene", "")
            )

            override_prompt = (
                base_prompt
                + "\n\nIMPORTANT OVERRIDE: ignore any earlier "
                "dialogue wording in this description. Draw ONLY "
                "this dialogue as large, easily readable comic "
                "speech bubbles (oversized white bubble with "
                "generous padding, thick black outline, big bold "
                "black lettering sized to be comfortably readable "
                "at a glance, tail toward the speaker), one bubble "
                "per line, with each speaker's name (the word "
                "before the colon) highlighted in bold colored "
                "lettering — a distinct color per character — "
                "while the rest of the line stays plain black, "
                f"with no other text:\n{request.dialogue}"
            )

            new_image_id = generate_image_resilient(
                prompt=override_prompt,
                filename=(
                    f"amico_edit_{uuid.uuid4().hex[:8]}.png"
                ),
                project_id=request.project_id,
                fallback_label=(
                    target_panel.get("title") or "this panel"
                ),
            )

            if new_image_id is None:

                raise HTTPException(
                    status_code=400,
                    detail=(
                        "We couldn't redraw this panel with the "
                        "new dialogue — it may have been blocked "
                        "by the safety system. Please try "
                        "different wording."
                    ),
                )

            target_panel["image_id"] = new_image_id
            target_panel["image_url"] = f"/api/media/{new_image_id}"

        data["panels"] = panels

        update_comic(comic_row.id, data)

        return {
            "status": "success",
            "comic_id": comic_row.id,
            "panels": panels,
        }

    except HTTPException:
        raise

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMICO ADD PANEL
# ============================================================

@app.post("/api/amico/add_panel", dependencies=[Depends(limit_light_generation)])
def amico_add_panel(
    request: AmicoAddPanelRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        require_project_access(request.project_id, current_user)

        comic_row = latest_comic_for_project(
            request.project_id
        )

        if not comic_row:

            raise HTTPException(
                status_code=404,
                detail="No comic found for this project.",
            )

        data = dict(comic_row.data or {})
        panels = data.get("panels", [])

        if request.topic_hint:
            moderate_text(request.topic_hint, "Your panel topic")

        prompt = (
            "You are AMICO's storytelling engine.\n\n"
            "A comic titled "
            f"\"{data.get('title', '')}\" already exists with "
            f"{len(panels)} panels. Write ONE new panel to be "
            f"inserted into the story"
            + (
                f" about: {request.topic_hint}.\n\n"
                if request.topic_hint
                else ".\n\n"
            )
            + "The panel must fit naturally with the existing "
            "story and characters described below.\n\n"
            "Existing comic JSON:\n"
            + json.dumps(data, ensure_ascii=False)
            + "\n\nReturn ONLY valid JSON for the single new "
            "panel using exactly this structure:\n\n"
            "{\n"
            '  "title": "...",\n'
            '  "scene": "...",\n'
            '  "image_prompt": "...",\n'
            '  "dialogue": "...",\n'
            '  "learning_point": "..."\n'
            "}\n\n"
            "This panel must be genuinely DESCRIPTIVE and focus on "
            "ONE small idea: write it for a reader who has never "
            "heard of this topic before, so the dialogue covers "
            "WHY or HOW this specific idea happens (the real cause "
            "or mechanism, not just what it looks like) and defines "
            "any key term the first time it appears. Use simple, "
            "easy everyday words.\n"
            "Dialogue must fit the existing cast's natural group "
            "conversation style: one explainer character "
            "introduces the idea in ONE short line, and one of the "
            "other existing characters reacts in a short, natural "
            "burst (a question, a guess, a quick interjection) "
            "rather than a strict two-person back-and-forth. Every "
            "line must be prefixed with that character's name — "
            "keep every line short and simple: reaction lines under "
            "8 words, the explainer line under 15 words. STRICT "
            "LIMIT: EXACTLY one line from the explainer plus at "
            "most two reaction lines from OTHER characters (3 "
            "lines total, never more) — the explainer never speaks "
            "twice in this panel; if the idea is too big for one "
            "short line, simplify to its single clearest point "
            "rather than adding a second explainer line.\n"
            "The image_prompt must instruct the image model to draw "
            "that exact dialogue directly in the image as large, "
            "easily readable comic speech bubbles (oversized white "
            "bubble with generous padding, thick black outline, "
            "big bold black lettering sized to be comfortably "
            "readable at a glance, tail toward the speaker) — one "
            "bubble per line (at most 3 total), with each speaker's "
            "name highlighted in bold colored lettering (a distinct "
            "color per character) while the rest of the line stays "
            "plain black, with no other text anywhere in the image. "
            "The image_prompt must also instruct the image model to "
            "draw ONE single unified scene — never a grid, "
            "filmstrip, or multiple sub-panels within one image.\n\n"
            + get_language_instruction(
                request.language
            )
        )

        new_panel = call_json_model(
            TERRA_MODEL,
            prompt,
            request.topic_hint or data.get("title", ""),
        )

        image_id = generate_image_resilient(
            prompt=new_panel.get("image_prompt", ""),
            filename=(
                f"amico_add_"
                f"{uuid.uuid4().hex[:8]}.png"
            ),
            project_id=request.project_id,
            fallback_label=(
                new_panel.get("title") or "this new panel"
            ),
        )

        if image_id is None:

            raise HTTPException(
                status_code=400,
                detail=(
                    "We couldn't generate an image for the new panel — it may have been "
                    "blocked by the safety system. "
                    "Please try a different topic hint."
                ),
            )

        insert_at = max(
            0,
            min(len(panels), request.insert_after),
        )

        panels.insert(
            insert_at,
            {
                "panel_number": insert_at + 1,
                "title": new_panel.get("title", ""),
                "scene": new_panel.get("scene", ""),
                "dialogue": new_panel.get("dialogue", ""),
                "learning_point": new_panel.get("learning_point", ""),
                "image_prompt": new_panel.get("image_prompt", ""),
                "image_id": image_id,
                "image_url": f"/api/media/{image_id}",
            },
        )

        for position, panel in enumerate(panels):
            panel["panel_number"] = position + 1

        data["panels"] = panels

        update_comic(comic_row.id, data)

        return {
            "status": "success",
            "comic_id": comic_row.id,
            "panels": panels,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMICO RECOMPOSE (re-render pages after edit/regenerate/
# add/remove panel, without calling the LLM again)
# ============================================================

@app.post("/api/amico/recompose", dependencies=[Depends(limit_light_generation)])
def amico_recompose(
    request: AmicoRecomposeRequest,
    current_user=Depends(get_current_user),
):

    try:

        require_project_access(request.project_id, current_user)

        comic_row = latest_comic_for_project(
            request.project_id
        )

        if not comic_row:

            raise HTTPException(
                status_code=404,
                detail="No comic found for this project.",
            )

        data = dict(comic_row.data or {})

        panels = (
            request.panels
            or data.get("panels", [])
        )

        for position, panel in enumerate(panels):
            panel["panel_number"] = position + 1

        panels_per_page = max(
            2,
            min(7, request.panels_per_page),
        )

        layout = (
            "vertical"
            if request.layout == "vertical"
            else "horizontal"
        )

        data["panels"] = panels
        data["panels_per_page"] = panels_per_page
        data["layout"] = layout

        pages = compose_amico_comic(
            project_id=request.project_id,
            comic=data,
            panels_per_page=panels_per_page,
            layout=layout,
        )

        data["pages"] = pages

        update_comic(comic_row.id, data)

        return {
            "status": "success",
            "comic_id": comic_row.id,
            "pages": pages,
            "panels": panels,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AMICO PHOTO STORY GENERATE
# ============================================================

# Same 25MB ceiling as /api/amivi/extract and the classroom media
# upload endpoint. Without a cap here, file.file.read() would pull
# an arbitrarily large upload entirely into memory in one request —
# the per-hour generation rate limit only controls how often this
# endpoint can be called, not how large any one call's upload is.
MAX_PHOTO_UPLOAD_BYTES = 25 * 1024 * 1024

@app.post("/api/amico/photostory/generate", dependencies=[Depends(limit_heavy_generation)])
def amico_photostory_generate(
    file: UploadFile = File(...),
    language: str = Form("en"),
    panel_count: int = Form(6),
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        total_panels = max(
            4,
            min(8, panel_count),
        )

        # -----------------------------------------------------
        # Look at the uploaded photo and pick the topic
        # -----------------------------------------------------

        photo_bytes = file.file.read(MAX_PHOTO_UPLOAD_BYTES + 1)

        if len(photo_bytes) > MAX_PHOTO_UPLOAD_BYTES:
            raise HTTPException(
                status_code=400,
                detail="Photos must be 25MB or smaller.",
            )

        moderate_image_bytes(
            photo_bytes,
            file.content_type or "image/jpeg",
            "This photo",
        )

        photo_description = describe_photo_for_story(
            photo_bytes,
            file.content_type or "image/jpeg",
        )

        moderate_text(photo_description, "This photo")

        # -----------------------------------------------------
        # Terra writes the diagram-style panel structure
        # -----------------------------------------------------

        story = generate_amico_photostory(
            photo_description,
            language,
            total_panels,
        )

        # -----------------------------------------------------
        # Sol reviews and corrects it
        # -----------------------------------------------------

        story = review_amico_photostory(
            story,
            language,
            total_panels,
        )

        panels = story.get(
            "panels",
            [],
        )

        if len(panels) != total_panels:

            raise HTTPException(
                status_code=500,
                detail=(
                    f"AMICO Photo Story must generate exactly "
                    f"{total_panels} panels."
                ),
            )

        story["panels_per_page"] = total_panels
        story["layout"] = "horizontal"

        # -----------------------------------------------------
        # Save project
        # -----------------------------------------------------

        project_id = save_project(
            project_type="amico_photostory",
            title=story.get(
                "title",
                "Photo Story",
            ),
            input_text=photo_description,
            language=language,
            data=story,
            user_id=current_user.id,
        )

        # -----------------------------------------------------
        # Generate each panel image (in parallel)
        # -----------------------------------------------------

        import concurrent.futures

        processed_panels = [None] * len(panels)

        def process_panel(index, panel):
            panel_number = panel.get("panel_number", index + 1)
            image_prompt = panel.get("image_prompt", "")

            if not image_prompt:
                image_prompt = (
                    "Clean educational diagram illustration "
                    f"for stage {panel_number}: "
                    f"{panel.get('title', '')}"
                )

            image_id = generate_image_resilient(
                prompt=image_prompt,
                filename=(
                    f"amico_photostory_{project_id}"
                    f"_panel_{index + 1}.png"
                ),
                project_id=project_id,
                fallback_label=panel.get("title"),
            )

            return {
                "panel_number": panel_number,
                "title": panel.get("title", ""),
                "caption": panel.get("caption", ""),
                "image_prompt": image_prompt,
                "image_id": image_id,
                "image_url": (
                    f"/api/media/{image_id}"
                    if image_id
                    else None
                ),
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = {
                executor.submit(process_panel, idx, p): idx
                for idx, p in enumerate(panels)
            }

            for future in concurrent.futures.as_completed(futures):
                idx = futures[future]
                processed_panels[idx] = future.result()

        story["panels"] = (
            processed_panels
        )

        # -----------------------------------------------------
        # Compose the diagram sheet
        # -----------------------------------------------------

        pages = compose_amico_photostory(
            project_id=project_id,
            story=story,
            panels_per_page=total_panels,
            layout="horizontal",
        )

        story["pages"] = pages

        # -----------------------------------------------------
        # Save story JSON (reuses the same Comic table as AMICO
        # comics — it's just a generic project_id + title + data
        # record)
        # -----------------------------------------------------

        comic_id = save_comic(
            project_id,
            story.get(
                "title",
                "Photo Story",
            ),
            story,
        )

        first_page = pages[0] if pages else None

        return {
            "status": "success",
            "project_id": project_id,
            "comic_id": comic_id,
            "pages": pages,
            "comic_image_id": (
                first_page["comic_image_id"]
                if first_page
                else None
            ),
            "comic_image_url": (
                first_page["comic_image_url"]
                if first_page
                else None
            ),
            "title": story.get(
                "title",
                "",
            ),
            "panels": processed_panels,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


@app.post("/api/amico/photostory/from_amivi", dependencies=[Depends(limit_heavy_generation)])
def amico_photostory_from_amivi(
    request: AmicoPhotoStoryFromAmiviRequest,
    current_user=Depends(get_current_user),
):
    """
    AMICO's Photo Story, built from an already-generated AMIVI
    lesson instead of an uploaded photo — Photo Story's new home
    for what used to be a separate button on the AMIVI page itself
    (see amivi_generate_video above, which took its old slot
    there). Reuses the lesson's own chunk images directly (no new
    AI image generation at all), composed through the exact same
    compose_amico_photostory() sheet layout as the photo-upload
    path, so both sources end up as the same kind of AMICO project.
    """

    try:

        require_services()

        source_project = require_project_source_access(request.project_id, current_user)

        if source_project.project_type != "amivi":

            raise HTTPException(
                status_code=404,
                detail="AMIVI lesson not found.",
            )

        chunks = list_amivi_chunks_for_project(
            request.project_id
        )

        panels = [
            {
                "panel_number": index + 1,
                "image_id": chunk.image_id,
                "image_url": (
                    f"/api/media/{chunk.image_id}"
                    if chunk.image_id
                    else None
                ),
                "title": (
                    chunk.slogan
                    or chunk.key_point
                    or f"Chunk {chunk.chunk_number}"
                ),
                "caption": (
                    chunk.description
                    or chunk.text
                    or ""
                ),
            }
            for index, chunk in enumerate(chunks)
            if chunk.image_id
        ]

        if not panels:

            raise HTTPException(
                status_code=400,
                detail=(
                    "No chunk images are available yet on that "
                    "lesson to build a Photo Story."
                ),
            )

        title = source_project.title or "AMIVI Visual Learning"

        story = {
            "title": title,
            "panels": panels,
            # Capped at 4 per page (a clean 2x2 grid) instead of
            # cramming everything onto one sheet — more panels just
            # spill onto additional pages.
            "panels_per_page": min(4, max(2, len(panels))),
            "layout": "horizontal",
        }

        project_id = save_project(
            project_type="amico_photostory",
            title=title,
            input_text=None,
            language=request.language,
            data=story,
            user_id=current_user.id,
        )

        pages = compose_amico_photostory(
            project_id=project_id,
            story=story,
            panels_per_page=story["panels_per_page"],
            layout="horizontal",
        )

        story["pages"] = pages

        comic_id = save_comic(
            project_id,
            title,
            story,
        )

        first_page = pages[0] if pages else None

        return {
            "status": "success",
            "project_id": project_id,
            "comic_id": comic_id,
            "pages": pages,
            "comic_image_id": (
                first_page["comic_image_id"]
                if first_page
                else None
            ),
            "comic_image_url": (
                first_page["comic_image_url"]
                if first_page
                else None
            ),
            "title": title,
            "panels": panels,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# AVATARS
# ============================================================

@app.post("/api/avatar/generate", dependencies=[Depends(limit_heavy_generation)])
def avatar_generate(
    file: UploadFile = File(...),
    name: str = Form(""),
    style: str = Form(""),
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        photo_bytes = file.file.read(MAX_PHOTO_UPLOAD_BYTES + 1)

        if len(photo_bytes) > MAX_PHOTO_UPLOAD_BYTES:
            raise HTTPException(
                status_code=400,
                detail="Photos must be 25MB or smaller.",
            )

        moderate_image_bytes(
            photo_bytes,
            file.content_type or "image/jpeg",
            "This photo",
        )

        moderate_text(name, "This avatar name")
        moderate_text(style, "This avatar style")

        description = describe_photo_for_avatar(
            photo_bytes,
            file.content_type or "image/jpeg",
        )

        moderate_text(description, "This avatar photo")

        image_id = generate_avatar_image(
            description,
            style,
            filename=(
                f"avatar_{uuid.uuid4().hex[:8]}.png"
            ),
            fallback_label=name or "a friendly comic character",
        )

        if image_id is None:

            # Even the safe retry was blocked. Don't save an avatar
            # with no picture (it would show as a broken tile).
            raise HTTPException(
                status_code=400,
                detail=(
                    "We couldn't generate an avatar image from "
                    "this photo — it may have been blocked by the "
                    "safety system. Please try a different photo "
                    "or style."
                ),
            )

        avatar_id = save_avatar(
            name=name or "My Avatar",
            description=description,
            image_id=image_id,
            user_id=current_user.id,
        )

        return {
            "status": "success",
            "avatar_id": avatar_id,
            "name": name or "My Avatar",
            "description": description,
            "image_id": image_id,
            "image_url": f"/api/media/{image_id}",
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


@app.get("/api/avatars")
def avatars_list(current_user=Depends(get_current_user)):

    avatars = list_avatars(current_user.id)

    return {
        "avatars": [
            {
                "avatar_id": row.id,
                "name": row.name,
                "description": row.description,
                "image_id": row.image_id,
                "image_url": (
                    f"/api/media/{row.image_id}"
                    if row.image_id
                    else None
                ),
                "created_at": (
                    row.created_at.isoformat()
                    if row.created_at
                    else None
                ),
            }
            for row in avatars
        ]
    }


@app.delete("/api/avatar/{avatar_id}")
def avatar_delete(avatar_id: int, current_user=Depends(get_current_user)):

    try:

        delete_avatar(avatar_id, current_user.id)

        return {
            "status": "success",
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# PROJECTS + COMICS (for the Library and "import from AMIVI")
# ============================================================

@app.get("/api/projects")
def projects_list(
    project_type: str | None = None,
    current_user=Depends(get_current_user),
):

    projects = list_projects(project_type, user_id=current_user.id)

    return {
        "projects": [
            {
                "project_id": row.id,
                "project_type": row.project_type,
                "title": row.title,
                "language": row.language,
                "created_at": (
                    row.created_at.isoformat()
                    if row.created_at
                    else None
                ),
            }
            for row in projects
        ]
    }


@app.get("/api/comics")
def comics_list(current_user=Depends(get_current_user)):

    comics = list_comics(user_id=current_user.id)

    results = []

    for row in comics:

        data = row.data or {}

        pages = data.get("pages", [])

        results.append(
            {
                "comic_id": row.id,
                "project_id": row.project_id,
                "title": row.title,
                "pages": pages,
                "thumbnail_url": (
                    pages[0]["comic_image_url"]
                    if pages
                    else None
                ),
                "created_at": (
                    row.created_at.isoformat()
                    if row.created_at
                    else None
                ),
            }
        )

    return {"comics": results}


@app.get("/api/comics/{comic_id}")
def comic_detail(comic_id: int, current_user=Depends(get_current_user)):

    row = get_comic(comic_id)

    if row.project_id is not None:
        require_project_access(row.project_id, current_user)

    return {
        "comic_id": row.id,
        "project_id": row.project_id,
        "title": row.title,
        "data": row.data,
        "created_at": (
            row.created_at.isoformat()
            if row.created_at
            else None
        ),
    }


# ============================================================
# LIBRARY
#
# The central place a user can see, open and delete every
# AMIVI / AMICO / Quiz project they've created. Built entirely
# on the existing Project / MediaAsset / AmiviChunk / Comic /
# Quiz tables and their existing FK ON DELETE CASCADE
# relationships — no new storage, no static media folder.
# ============================================================

LIBRARY_PROJECT_TYPES = ("amivi", "amico", "quiz")


def list_library_projects(user_id=None):

    db = SessionLocal()

    try:

        query = db.query(Project).filter(
            Project.project_type.in_(LIBRARY_PROJECT_TYPES)
        )

        if user_id is not None:
            # A user sees their own projects, plus the legacy
            # ones created before accounts existed (user_id is
            # NULL on those) — those stay visible to everyone
            # rather than becoming orphaned and invisible.
            query = query.filter(
                (Project.user_id == user_id) | (Project.user_id.is_(None))
            )

        return query.order_by(Project.id.desc()).all()

    finally:
        db.close()


@app.get("/api/library")
def library_list(current_user=Depends(get_current_user)):

    projects = list_library_projects(user_id=current_user.id)

    results = []

    for row in projects:

        data = row.data or {}

        thumbnail_media_id = data.get(
            "thumbnail_media_id"
        )

        results.append(
            {
                "id": row.id,
                "type": row.project_type,
                "title": row.title,
                "input_text": row.input_text,
                "language": row.language,
                "subject": row.subject,
                "chapter": row.chapter,
                "created_at": (
                    row.created_at.isoformat()
                    if row.created_at
                    else None
                ),
                "thumbnail_url": (
                    f"/api/media/{thumbnail_media_id}"
                    if thumbnail_media_id
                    else None
                ),
            }
        )

    return {"projects": results}


# Shared by the owner-only /api/library/{id} endpoint below AND
# by the classroom-scoped assignment_project_view endpoint (a
# member who only joined with a class code, no full account, is
# still allowed to see whatever project their teacher attached to
# a homework assignment — see that endpoint for the access check).
def serialize_library_project(project) -> dict:

    # Start from whatever's on the project itself, then layer
    # in the fully up-to-date content from the child table that
    # actually stays current across edits (AmiviChunk rows for
    # AMIVI, the latest Comic row for AMICO, the latest Quiz row
    # for Quiz) — Project.data alone can be stale for AMIVI/AMICO
    # since their images are generated *after* the project row
    # is first created.

    data = dict(project.data or {})

    if project.project_type == "amivi":

        chunks = list_amivi_chunks_for_project(
            project.id
        )

        data["chunks"] = [
            {
                "chunk_id": chunk.id,
                "chunk_number": chunk.chunk_number,
                "key_point": chunk.key_point,
                "text": chunk.text,
                "slogan": chunk.slogan,
                "description": chunk.description,
                "voice_script": chunk.voice_script,
                "image_id": chunk.image_id,
                "image_url": (
                    f"/api/media/{chunk.image_id}"
                    if chunk.image_id
                    else None
                ),
                "image2_id": chunk.image2_id,
                "image2_url": (
                    f"/api/media/{chunk.image2_id}"
                    if chunk.image2_id
                    else None
                ),
                "audio_id": chunk.audio_id,
                "audio_url": (
                    f"/api/media/{chunk.audio_id}"
                    if chunk.audio_id
                    else None
                ),
                "mcq_question": chunk.mcq_question,
                "mcq_option_a": chunk.mcq_option_a,
                "mcq_option_b": chunk.mcq_option_b,
                "mcq_correct": chunk.mcq_correct,
            }
            for chunk in chunks
        ]

        video_id = data.get("video_id")

        data["video_url"] = (
            f"/api/media/{video_id}"
            if video_id
            else None
        )

        # A previously generated Photo Story (built on demand, not
        # part of the original generation) — surface it if present
        # so reopening the project shows it without regenerating.
        data["photo_story_pages"] = data.get(
            "photo_story_pages",
            [],
        )

    elif project.project_type == "amico":

        comic = latest_comic_for_project(
            project.id
        )

        if comic:
            data = dict(comic.data or {})

    elif project.project_type == "quiz":

        # The quiz's own cover thumbnail lives on the PROJECT's data
        # (set by quiz_generate via update_project_data, the same way
        # AMIVI/AMICO record theirs), not on the Quiz row below — grab
        # it before that row's data replaces `data` wholesale, so the
        # Preview popup can show the real generated picture too.
        thumbnail_media_id = data.get("thumbnail_media_id")

        quiz = latest_quiz_for_project(
            project.id
        )

        if quiz:
            data = dict(quiz.data or {})

        data["thumbnail_media_id"] = thumbnail_media_id
        data["thumbnail_url"] = (
            f"/api/media/{thumbnail_media_id}"
            if thumbnail_media_id
            else None
        )

    return {
        "id": project.id,
        "type": project.project_type,
        "title": project.title,
        "input_text": project.input_text,
        "language": project.language,
        "data": data,
        "subject": project.subject,
        "chapter": project.chapter,
        "created_at": (
            project.created_at.isoformat()
            if project.created_at
            else None
        ),
    }


@app.get("/api/library/{project_id}")
def library_project_detail(project_id: int, current_user=Depends(get_current_user)):

    project = get_project(project_id)

    if project.project_type not in LIBRARY_PROJECT_TYPES:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    # Legacy (pre-auth) projects have no owner and stay visible to
    # everyone. A project owned by someone else is reported as
    # not-found rather than forbidden, so we don't leak whether a
    # given project id exists.
    if project.user_id is not None and project.user_id != current_user.id:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    return serialize_library_project(project)


# Classroom-scoped exception to the owner-only endpoint above — a
# student (or parent) who only joined a classroom with a code, with
# no full account of their own, has no "ownership" over the
# teacher's project in the normal sense. This lets them view
# whatever project their teacher actually attached to a homework
# assignment, authorized by classroom membership (member_token)
# instead of account ownership.
@app.get("/api/classrooms/{class_code}/assignments/{assignment_id}/project/{kind}")
def assignment_project_view(
    class_code: str,
    assignment_id: int,
    kind: str,
    member_token: str,
):

    if kind not in ("quiz", "amivi", "amico"):

        raise HTTPException(
            status_code=400,
            detail='kind must be "quiz", "amivi", or "amico".',
        )

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        get_classroom_member_by_token(db, classroom.id, member_token)

        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == assignment_id,
                Assignment.classroom_id == classroom.id,
            )
            .first()
        )

        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found.")

        project_id = {
            "quiz": assignment.quiz_project_id,
            "amivi": assignment.amivi_project_id,
            "amico": assignment.amico_project_id,
        }[kind]

        if not project_id:

            raise HTTPException(
                status_code=404,
                detail=f"This assignment has no {kind} attached.",
            )

        project = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")

        return serialize_library_project(project)

    finally:
        db.close()


@app.delete("/api/library/{project_id}")
def library_project_delete(project_id: int, current_user=Depends(get_current_user)):

    project = get_project(project_id)

    if project.project_type not in LIBRARY_PROJECT_TYPES:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    # Legacy (pre-auth) projects have no owner and remain deletable
    # by anyone, consistent with the "keep globally visible" choice.
    # A project owned by someone else is reported as not-found rather
    # than forbidden, so we don't leak whether a given project id exists.
    if project.user_id is not None and project.user_id != current_user.id:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    delete_project(project_id)

    return {
        "status": "success",
        "project_id": project_id,
        "message": "Project deleted.",
    }


# Lets the Library "Save" modal's Category / Group / Subject picker
# actually persist, by writing into the same subject/chapter/
# chapter_key columns the Essential Learning auto-classifier below
# already uses — no new columns, no migration. "category" (the
# mockup's top-level picker, e.g. "Science") maps to Project.subject
# and must be one of the fixed SUBJECT_CATEGORIES; "group" + "topic"
# (the mockup's "Group" and "Subject" fields, e.g. "Biology" and
# "Photosynthesis") are combined into Project.chapter so a reopened
# project can show exactly what was picked.
@app.post("/api/library/{project_id}/categorize")
def library_project_categorize(
    project_id: int,
    body: LibraryCategorizeRequest,
    current_user=Depends(get_current_user),
):

    project = get_project(project_id)

    if project.project_type not in LIBRARY_PROJECT_TYPES:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    if project.user_id is not None and project.user_id != current_user.id:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    category = (body.category or "").strip()

    if category not in SUBJECT_CATEGORIES:

        raise HTTPException(
            status_code=400,
            detail=f"category must be one of: {', '.join(SUBJECT_CATEGORIES)}",
        )

    group = (body.group or "").strip()
    topic = (body.topic or "").strip()

    if group and topic:
        chapter = f"{group} — {topic}"
    else:
        chapter = group or topic or project.title or "Unsorted"

    db = SessionLocal()

    try:

        row = db.query(Project).filter(Project.id == project_id).first()

        if not row:
            raise HTTPException(status_code=404, detail="Project not found.")

        row.subject = category
        row.chapter = chapter
        row.chapter_key = normalize_chapter_key(chapter)

        db.add(row)
        db.commit()
        db.refresh(row)

        return {
            "status": "success",
            "project_id": project_id,
            "subject": row.subject,
            "chapter": row.chapter,
            "chapter_key": row.chapter_key,
        }

    finally:
        db.close()


# ============================================================
# ESSENTIAL LEARNING — SUBJECT / CHAPTER GROUPING
#
# Every AMIVI / AMICO / Quiz project is auto-classified into one of
# a fixed set of subject buckets, plus a "chapter" (the specific
# topic — e.g. "Photosynthesis") so the Essential Learning page can
# show Subject -> Chapter -> {AMIVI, AMICO, Quiz} without the user
# doing any manual organizing. Classification happens lazily, the
# first time a project is seen by these endpoints, and is cached on
# the Project row (subject / chapter / chapter_key) so it only runs
# once per project. chapter_key is a normalized slug of chapter used
# to silently merge near-duplicate chapter names ("Photosynthesis" /
# "photosynthesis!" / "Photosynthesis ") without fuzzy matching.
# ============================================================

SUBJECT_CATEGORIES = (
    "Science", "Math", "History", "Language", "Arts", "Technology", "Other",
)


def normalize_chapter_key(chapter: str) -> str:

    key = (chapter or "").strip().lower()
    key = re.sub(r"[^a-z0-9]+", "-", key)
    key = key.strip("-")

    return key or "unsorted"


def classify_subject_chapter(title: str, input_text: str) -> tuple[str, str]:
    """Ask the model to bucket a project into one of the fixed
    SUBJECT_CATEGORIES and name its chapter/topic. Falls back to
    ("Other", <title>) on any failure so classification never blocks
    a project from showing up in Essential Learning."""

    basis = (title or "").strip() or (input_text or "")[:500].strip()
    fallback_chapter = (title or "").strip() or "Unsorted"

    if not basis:
        return ("Other", fallback_chapter)

    try:

        result = call_json_model(
            TERRA_MODEL,
            (
                "Classify this learning material into exactly one school "
                f"subject from this fixed list: {', '.join(SUBJECT_CATEGORIES)}. "
                "Also give it a short, specific chapter/topic name (2 to 6 "
                "words) that other material on the same topic would share "
                '— e.g. "Photosynthesis", "World War II", "Quadratic '
                'Equations". Return strict JSON only: '
                '{"subject": "...", "chapter": "..."}. subject must be '
                "exactly one of the listed options, chosen as the closest "
                "fit even if imperfect."
            ),
            basis,
        )

        subject = result.get("subject") or "Other"

        if subject not in SUBJECT_CATEGORIES:
            subject = "Other"

        chapter = (result.get("chapter") or "").strip() or fallback_chapter

        return (subject, chapter)

    except Exception as exc:

        print(f"Subject/chapter classification failed (defaulting): {exc}")

        return ("Other", fallback_chapter)


def ensure_projects_classified(db, projects) -> None:
    """Backfill subject/chapter/chapter_key on every project in
    `projects` that doesn't already have it, running the model calls
    in parallel so a library with many never-classified projects
    doesn't time out the request. Commits each row as it finishes."""

    unclassified = [p for p in projects if not p.subject or not p.chapter_key]

    if not unclassified:
        return

    def classify_one(project):
        return (project, classify_subject_chapter(project.title, project.input_text))

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(classify_one, unclassified))

    for project, (subject, chapter) in results:
        project.subject = subject
        project.chapter = chapter
        project.chapter_key = normalize_chapter_key(chapter)
        db.add(project)

    db.commit()


def _chapter_project_summary(project):

    if not project:
        return None

    data = project.data or {}
    thumbnail_media_id = data.get("thumbnail_media_id")

    return {
        "id": project.id,
        "title": project.title,
        "thumbnail_url": (
            f"/api/media/{thumbnail_media_id}"
            if thumbnail_media_id
            else None
        ),
    }


def _library_projects_for_user(db, user_id):

    return (
        db.query(Project)
        .filter(
            Project.project_type.in_(LIBRARY_PROJECT_TYPES),
            (Project.user_id == user_id) | (Project.user_id.is_(None)),
        )
        .all()
    )


@app.get("/api/chapters")
def chapters_subjects(current_user=Depends(get_current_user)):

    db = SessionLocal()

    try:

        projects = _library_projects_for_user(db, current_user.id)
        ensure_projects_classified(db, projects)

        subjects: dict[str, set[str]] = {}

        for project in projects:
            subject = project.subject or "Other"
            subjects.setdefault(subject, set()).add(
                project.chapter_key or "unsorted"
            )

        results = [
            {"subject": subject, "chapter_count": len(keys)}
            for subject, keys in subjects.items()
        ]
        results.sort(key=lambda s: s["subject"])

        return {"subjects": results}

    finally:
        db.close()


@app.get("/api/chapters/{subject}")
def chapters_for_subject(subject: str, current_user=Depends(get_current_user)):

    db = SessionLocal()

    try:

        projects = _library_projects_for_user(db, current_user.id)
        ensure_projects_classified(db, projects)

        matching = [p for p in projects if (p.subject or "Other") == subject]

        grouped: dict[str, dict] = {}

        for p in matching:

            key = p.chapter_key or "unsorted"

            bucket = grouped.setdefault(
                key,
                {
                    "chapter_key": key,
                    "chapter": p.chapter or "Unsorted",
                    "amivi": None,
                    "amico": None,
                    "quiz": None,
                },
            )

            bucket[p.project_type] = _chapter_project_summary(p)

        chapters = sorted(grouped.values(), key=lambda c: c["chapter"].lower())

        return {"chapters": chapters}

    finally:
        db.close()


@app.get("/api/chapters/{subject}/{chapter_key}")
def chapter_hub(
    subject: str,
    chapter_key: str,
    current_user=Depends(get_current_user),
):

    db = SessionLocal()

    try:

        projects = _library_projects_for_user(db, current_user.id)
        ensure_projects_classified(db, projects)

        matching = [
            p for p in projects
            if (p.subject or "Other") == subject
            and (p.chapter_key or "unsorted") == chapter_key
        ]

        if not matching:
            raise HTTPException(status_code=404, detail="Chapter not found.")

        hub = {
            "chapter": matching[0].chapter or "Unsorted",
            "chapter_key": chapter_key,
            "subject": subject,
            "amivi": None,
            "amico": None,
            "quiz": None,
        }

        for p in matching:
            hub[p.project_type] = serialize_library_project(p)

        return hub

    finally:
        db.close()


# ============================================================
# QUIZ
# ============================================================

@app.post("/api/quiz/generate", dependencies=[Depends(limit_heavy_generation)])
def quiz_generate(
    mode: str = Form("topic"),
    topic: str = Form(""),
    material_text: str = Form(""),
    language: str = Form("en"),
    num_questions: int = Form(5),
    generate_images: bool = Form(True),
    generate_videos: bool = Form(True),
    source_project_id: int | None = Form(None),
    file: UploadFile | None = File(None),
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        source_text = material_text.strip()
        topic_clean = topic.strip()
        source_title = ""

        if file is not None:

            file_bytes = file.file.read(MAX_PHOTO_UPLOAD_BYTES + 1)

            if len(file_bytes) > MAX_PHOTO_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=400,
                    detail="Files must be 25MB or smaller.",
                )

            if file_bytes:

                extracted = extract_text_from_file(
                    file_bytes,
                    file.filename or "upload.txt",
                )

                source_text = (
                    f"{source_text}\n{extracted}"
                    if source_text
                    else extracted
                )

        # A saved AMIVI/AMICO project picked as the quiz's source
        # (Library's "Create Quiz" button sends source_project_id
        # alone, with no typed topic or pasted material) — pull its
        # material so a quiz can be built from it directly, the same
        # way AMICO already reuses a source AMIVI project.
        if (
            source_project_id
            and not source_text
            and not topic_clean
        ):

            source_project = require_project_source_access(source_project_id, current_user)

            source_title = source_project.title or ""

            real_material = ""

            # For an AMIVI lesson, ground the quiz strictly in the
            # Microbits (AmiviChunk rows) the student actually saw
            # on screen — not the raw pasted/uploaded source
            # document. The raw input_text can be far larger than,
            # and different from, what AMIVI actually turned into
            # visible Microbits, so a quiz built from it could ask
            # about details the student never saw. Building from
            # the Microbits' own key_point/slogan/description means
            # every question is answerable from material the
            # student has actually been shown.
            if source_project.project_type == "amivi":

                microbit_chunks = list_amivi_chunks_for_project(
                    source_project_id
                )

                microbit_blocks = []

                for chunk in microbit_chunks:

                    headline = (
                        chunk.key_point or chunk.text or ""
                    ).strip()

                    block_lines = (
                        [headline] if headline else []
                    )

                    if chunk.slogan and chunk.slogan.strip():

                        block_lines.append(
                            chunk.slogan.strip()
                        )

                    if (
                        chunk.description
                        and chunk.description.strip()
                    ):

                        block_lines.append(
                            chunk.description.strip()
                        )

                    if block_lines:

                        microbit_blocks.append(
                            "\n".join(block_lines)
                        )

                real_material = "\n\n".join(
                    microbit_blocks
                ).strip()

            if not real_material:

                # Not an AMIVI project (e.g. AMICO), or an AMIVI
                # project with no generated Microbits yet — fall
                # back to whatever raw lesson text was saved on the
                # project, same as before.

                real_material = (
                    source_project.input_text or ""
                ).strip()

            if real_material:

                # There's actual saved lesson content on this
                # project — build the quiz strictly from it, same
                # as pasted/uploaded material.

                source_text = real_material

            else:

                # No saved lesson text, only a short title (e.g.
                # "Harry Potter") — nowhere near enough to ground a
                # "strictly from this material" quiz in. Forcing
                # that produced degenerate questions like "What is
                # the first word in the supplied title?" because the
                # model had nothing real to ask about. Use the title
                # as a TOPIC instead, so the model draws on its own
                # real knowledge of the subject.

                topic_clean = source_title

        use_material = bool(source_text) and (
            mode == "material"
            or bool(source_project_id)
        )

        if mode == "material" and not source_text:

            raise HTTPException(
                status_code=400,
                detail=(
                    "Please paste or upload learning "
                    "material for the quiz."
                ),
            )

        if (
            mode != "material"
            and not source_project_id
            and not topic_clean
        ):

            raise HTTPException(
                status_code=400,
                detail="Please enter a topic for the quiz.",
            )

        # Only re-run the moderation / "is this educational content"
        # classifier on input the learner is typing or pasting right
        # now. Material or a title pulled from an existing saved
        # project already passed these same checks when that project
        # was first created — re-checking it here just risks a false
        # rejection (a bare title like "Harry Potter", with no
        # surrounding context, can read as ambiguous to the strict
        # educational-scope classifier), which is what was turning a
        # normal "Create Quiz" click on an already-approved project
        # into a 400 error.
        if not source_project_id:

            guard_learning_input(
                source_text if use_material else topic_clean,
                "This quiz material"
                if use_material
                else "This quiz topic",
            )

        result = generate_quiz_from_source(
            source_text if use_material else "",
            topic_clean,
            language,
            num_questions,
        )

        quiz = result.get(
            "quiz",
            result,
        )

        quiz_title = quiz.get(
            "title",
            topic_clean or source_title or "Quiz",
        )

        project_id = save_project(
            project_type="quiz",
            title=quiz_title,
            input_text=source_text or topic_clean,
            language=language,
            data=quiz,
            user_id=current_user.id,
        )

        # Each question's image (and, if that succeeds, its
        # narrated video) used to be generated one question at a
        # time — with videos on by default, a 5-question quiz meant
        # 5 sequential image calls *plus* 5 sequential video calls,
        # which is what was making this take minutes. The work for
        # one question doesn't depend on any other, so it's safe to
        # run every question's image+video pipeline in parallel
        # instead, the same way AMICO already parallelizes its
        # per-panel image generation above.

        import concurrent.futures

        questions = quiz.get("questions", [])

        processed_questions = [None] * len(questions)

        def process_quiz_question(index, question):

            image_id = None
            video_id = None

            if generate_images:

                try:

                    image_id = generate_image(
                        prompt=question.get(
                            "image_prompt",
                            question.get("q", ""),
                        ),
                        filename=(
                            f"quiz_{project_id}"
                            f"_q{index}.png"
                        ),
                        project_id=project_id,
                    )

                except Exception as image_exc:

                    print(
                        "Quiz image generation "
                        f"failed for question {index}: "
                        f"{image_exc}"
                    )

            if generate_videos and image_id:

                try:

                    video_id = generate_quiz_explanation_video(
                        explanation_text=question.get(
                            "explanation",
                            "",
                        ),
                        image_id=image_id,
                        filename=(
                            f"quiz_{project_id}"
                            f"_q{index}.mp4"
                        ),
                        language=language,
                        project_id=project_id,
                    )

                except Exception as video_exc:

                    print(
                        "Quiz video generation "
                        f"failed for question {index}: "
                        f"{video_exc}"
                    )

            # The AI tends to list the right answer first — left
            # alone, "correct" lands on option A almost every time.
            # Shuffle each question's own options (and carry the
            # correct index along with them) so the right answer
            # ends up at a random position — A, B, C, or D — instead
            # of being predictable from one question to the next.

            shuffled_options = question.get(
                "options",
                [],
            )

            shuffled_correct = question.get(
                "correct",
                0,
            )

            try:
                shuffled_correct = int(shuffled_correct)
            except (TypeError, ValueError):
                shuffled_correct = 0

            if (
                shuffled_options
                and 0 <= shuffled_correct < len(shuffled_options)
            ):

                order = list(range(len(shuffled_options)))
                random.shuffle(order)

                shuffled_options = [
                    shuffled_options[i] for i in order
                ]

                shuffled_correct = order.index(shuffled_correct)

            return {
                "question_id": index,
                "q": question.get("q", ""),
                "options": shuffled_options,
                "correct": shuffled_correct,
                "explanation": question.get(
                    "explanation",
                    "",
                ),
                "image_id": image_id,
                "image_url": (
                    f"/api/media/{image_id}"
                    if image_id
                    else None
                ),
                "video_id": video_id,
                "video_url": (
                    f"/api/media/{video_id}"
                    if video_id
                    else None
                ),
            }

        # A real, AI-generated cover picture for this quiz's own
        # topic — shown on the Library card and in the Preview popup
        # instead of (or alongside, as a fallback) a hand-picked
        # generic illustration. Generated in parallel with the
        # per-question images on the same executor so it adds no
        # extra wait time.
        thumbnail_future = None

        with ThreadPoolExecutor(max_workers=9) as executor:

            futures = {
                executor.submit(
                    process_quiz_question, idx, q
                ): idx
                for idx, q in enumerate(questions)
            }

            if generate_images:

                thumbnail_future = executor.submit(
                    generate_image_resilient,
                    prompt=(
                        "A colorful, eye-catching cover "
                        "illustration representing the quiz "
                        f"topic: {quiz_title}. Single clear focal "
                        "subject, no text, no words, no letters, "
                        "no numbers."
                    ),
                    filename=f"quiz_{project_id}_cover.png",
                    project_id=project_id,
                    fallback_label=quiz_title,
                )

            for future in concurrent.futures.as_completed(futures):

                idx = futures[future]
                processed_questions[idx] = future.result()

            thumbnail_id = None

            if thumbnail_future is not None:

                try:
                    thumbnail_id = thumbnail_future.result()

                except Exception as thumb_exc:

                    print(
                        "Quiz cover thumbnail generation failed "
                        f"for project {project_id}: {thumb_exc}"
                    )

        if thumbnail_id:

            update_project_data(
                project_id,
                {"thumbnail_media_id": thumbnail_id},
            )

        final_quiz = {
            "title": quiz_title,
            "questions": processed_questions,
        }

        quiz_id = save_quiz(
            project_id,
            quiz_title,
            final_quiz,
        )

        return {
            "status": "success",
            "project_id": project_id,
            "quiz_id": quiz_id,
            "quiz": final_quiz,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# FIX QUIZ IMAGES (repair pass for an OLDER saved quiz whose
# question image accidentally gives the answer away — e.g. a
# labeled poster/diagram that only makes sense next to the
# correct option. Regenerates image_prompt + image for every
# question under an explicit "don't depict the answer" rule, and
# saves the result as a new Quiz version. Leaves q/options/correct/
# explanation completely untouched — this only touches images.)
# ============================================================

@app.post("/api/library/{project_id}/fix_quiz_images", dependencies=[Depends(limit_heavy_generation)])
def fix_quiz_images(project_id: int, current_user=Depends(get_current_user)):

    require_services()

    project = get_project(project_id)

    if project.project_type != "quiz":

        raise HTTPException(
            status_code=400,
            detail="This isn't a quiz project.",
        )

    if project.user_id is not None and project.user_id != current_user.id:

        raise HTTPException(
            status_code=404,
            detail="Project not found.",
        )

    quiz_row = latest_quiz_for_project(project_id)

    if not quiz_row or not quiz_row.data:

        raise HTTPException(
            status_code=404,
            detail="No saved quiz found for this project.",
        )

    quiz_data = dict(quiz_row.data)
    questions = list(quiz_data.get("questions", []))

    if not questions:

        raise HTTPException(
            status_code=400,
            detail="This quiz has no questions to fix.",
        )

    # One batched call for a safe, answer-blind image_prompt per
    # question — never mention the correct option, only the
    # question's general subject, so the regenerated illustration
    # can't be used to guess the answer.
    try:

        rewrite = call_json_model(
            TERRA_MODEL,
            (
                "For each quiz question below, write a short "
                "description of a simple, clear educational "
                "illustration for it. The illustration must be "
                "neutral and must NOT depict, hint at, or make "
                "obvious which answer option is correct — base it "
                "only on the general subject of the question, "
                "never on any specific option text.\n\n"
                'Return ONLY JSON: {"image_prompts":["...", ...]} '
                "with exactly one entry per question, in the same "
                "order."
            ),
            "\n".join(
                f"{i + 1}. {q.get('q', '')}"
                for i, q in enumerate(questions)
            ),
        )

        safe_prompts = rewrite.get("image_prompts", [])

    except Exception as exc:

        print(f"Quiz image-prompt rewrite failed: {exc}")
        safe_prompts = []

    updated_questions = []

    for index, question in enumerate(questions):

        question = dict(question)

        safe_prompt = (
            safe_prompts[index]
            if index < len(safe_prompts) and safe_prompts[index]
            else f"A simple, neutral educational illustration about: {question.get('q', '')}"
        )

        try:

            image_id = generate_image(
                prompt=safe_prompt,
                filename=f"quiz_{project_id}_q{index}_fixed.png",
                project_id=project_id,
            )

            question["image_id"] = image_id
            question["image_url"] = f"/api/media/{image_id}"

        except Exception as image_exc:

            print(
                "Quiz image fix failed for question "
                f"{index}: {image_exc}"
            )
            # Leave this question's existing image alone rather
            # than wiping it out on a transient failure.

        question["image_prompt"] = safe_prompt

        updated_questions.append(question)

    final_quiz = {
        **quiz_data,
        "questions": updated_questions,
    }

    save_quiz(
        project_id,
        quiz_data.get("title", project.title),
        final_quiz,
    )

    return {
        "status": "success",
        "quiz": final_quiz,
    }


# ============================================================
# QUIZ QUESTION IMAGE (standalone — generates one illustration,
# and optionally a narrated explanation video, for a single
# question. Used by category quizzes, which build their
# questions directly from a curated bank on the frontend rather
# than through /api/quiz/generate, but still want the same
# AI-illustrated look as a generated quiz.)
# ============================================================

@app.post("/api/quiz/generate_question_image", dependencies=[Depends(limit_light_generation)])
def quiz_generate_question_image(
    prompt: str = Form(...),
    explanation: str = Form(""),
    language: str = Form("en"),
    current_user=Depends(get_current_user),
):

    try:

        require_services()

        image_id = generate_image_resilient(
            prompt=prompt,
            filename=f"quiz_category_{uuid.uuid4().hex[:8]}.png",
            project_id=None,
            fallback_label=prompt,
        )

        video_id = None

        if image_id and explanation:

            try:

                video_id = generate_quiz_explanation_video(
                    explanation_text=explanation,
                    image_id=image_id,
                    filename=f"quiz_category_{uuid.uuid4().hex[:8]}.mp4",
                    language=language,
                    project_id=None,
                )

            except Exception as video_exc:

                import traceback

                traceback.print_exc()

                print(
                    "Category quiz video generation "
                    f"failed: {video_exc}"
                )

        return {
            "status": "success",
            "image_id": image_id,
            "image_url": (
                f"/api/media/{image_id}"
                if image_id
                else None
            ),
            "video_id": video_id,
            "video_url": (
                f"/api/media/{video_id}"
                if video_id
                else None
            ),
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# QUIZ WRONG ANSWERS BANK
# (durable — persists in PostgreSQL until answered correctly
# during a bank retake, so teachers can come back after a
# month or a year and still find it here)
# ============================================================

@app.post("/api/quiz/wrong_answers")
def quiz_wrong_answer_save(
    request: WrongAnswerRequest,
    current_user=Depends(get_current_user),
):

    try:

        wrong_answer_id = save_wrong_answer(
            user_id=current_user.id,
            quiz_id=request.quiz_id,
            quiz_title=request.quiz_title,
            question_text=request.q,
            options=request.options,
            correct=request.correct,
            explanation=request.explanation,
            image_id=request.image_id,
            video_id=request.video_id,
        )

        return {
            "status": "success",
            "id": wrong_answer_id,
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


@app.get("/api/quiz/wrong_answers")
def quiz_wrong_answers_list(current_user=Depends(get_current_user)):

    rows = list_wrong_answers(current_user.id)

    return {
        "items": [
            {
                "id": row.id,
                "quiz_id": row.quiz_id,
                "quiz_title": row.quiz_title,
                "q": row.question_text,
                "options": row.options or [],
                "correct": row.correct,
                "explanation": row.explanation,
                "image_id": row.image_id,
                "image_url": (
                    f"/api/media/{row.image_id}"
                    if row.image_id
                    else None
                ),
                "video_id": row.video_id,
                "video_url": (
                    f"/api/media/{row.video_id}"
                    if row.video_id
                    else None
                ),
                "created_at": (
                    row.created_at.isoformat()
                    if row.created_at
                    else None
                ),
            }
            for row in rows
        ]
    }


@app.delete("/api/quiz/wrong_answers/{wrong_answer_id}")
def quiz_wrong_answer_delete(
    wrong_answer_id: int,
    current_user=Depends(get_current_user),
):

    try:

        delete_wrong_answer(wrong_answer_id, current_user.id)

        return {
            "status": "success",
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=friendly_error_detail(exc),
        )


# ============================================================
# MEDIA ENDPOINT
# ============================================================

@app.get("/api/media/{media_id}")
def media(
    request: Request,
    media_id: int,
    download: bool = False,
):

    start_time = time.monotonic()

    asset = get_media(
        media_id
    )

    disposition = (
        "attachment"
        if download
        else "inline"
    )

    # Media rows are write-once — nothing ever updates asset.data
    # for an existing id, a new generation always gets a brand new
    # row — so the id itself is a perfectly stable ETag. Combined
    # with the long Cache-Control below, this is what actually
    # stops "repeated requests for the same media_id" (visible in
    # Render's logs) from re-allocating and re-sending the full
    # multi-megabyte body every single time the same comic/photo
    # story page is viewed again: the browser serves it from its
    # own cache instead of asking the server at all once it's
    # fetched once, and even a conditional re-check from the
    # browser gets a tiny 304 instead of the full body.
    etag = f'"{media_id}"'

    if_none_match = request.headers.get("if-none-match")

    if if_none_match and etag in if_none_match:

        return Response(
            status_code=304,
            headers={
                "Cache-Control": "public, max-age=31536000, immutable",
                "ETag": etag,
            },
        )

    duration_ms = round(
        (time.monotonic() - start_time) * 1000,
        1,
    )

    # Deliberately logs only the id, type, size and timing — never
    # the binary content or anything identifying who requested it.
    print(
        f"GET /api/media/{media_id} "
        f"type={asset.asset_type} "
        f"bytes={len(asset.data)} "
        f"db_ms={duration_ms}"
    )

    data = asset.data
    total_length = len(data)

    # Teacher uploads keep whatever type the browser claimed, so an
    # uploaded HTML/SVG/JS file must never render inline from this
    # origin — anything that isn't plain image/audio/video/PDF is
    # forced to download instead.
    mime = (asset.mime_type or "").lower()

    inline_safe = (
        (mime.startswith(("image/", "audio/", "video/")) and "svg" not in mime)
        or mime == "application/pdf"
    )

    if not inline_safe:
        disposition = "attachment"

    # HTTP headers must be latin-1, so a filename in Hindi/CJK/emoji
    # used to crash this endpoint with a 500. Send an ASCII fallback
    # plus the RFC 5987 UTF-8 form that browsers actually use.
    raw_filename = asset.filename or f"media_{media_id}"

    ascii_filename = (
        raw_filename.encode("ascii", "ignore").decode("ascii")
        .replace('"', "").replace("\\", "").replace("\r", "").replace("\n", "")
        .strip()
        or f"media_{media_id}"
    )

    base_headers = {
        "Content-Disposition": (
            f'{disposition}; '
            f'filename="{ascii_filename}"; '
            f"filename*=UTF-8''{quote(raw_filename, safe='')}"
        ),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "public, max-age=31536000, immutable",
        "ETag": etag,
        # Without this, the browser's <video> element has no way
        # to know it CAN ask for a byte range at all, which is
        # what was making narrated/explanation videos fail or
        # refuse to play — Chrome and Safari both expect to be
        # able to range-request video (and large audio) instead of
        # always receiving the entire file in one response.
        "Accept-Ranges": "bytes",
    }

    range_header = request.headers.get("range")

    if range_header and range_header.startswith("bytes="):

        try:

            range_spec = range_header.removeprefix(
                "bytes="
            ).split(",")[0].strip()

            start_str, _, end_str = range_spec.partition("-")

            range_start = (
                int(start_str) if start_str else 0
            )

            range_end = (
                int(end_str)
                if end_str
                else total_length - 1
            )

            range_end = min(
                range_end,
                total_length - 1,
            )

            if (
                0 <= range_start <= range_end < total_length
            ):

                chunk = data[range_start:range_end + 1]

                return Response(
                    content=chunk,
                    status_code=206,
                    media_type=asset.mime_type,
                    headers={
                        **base_headers,
                        "Content-Range": (
                            f"bytes {range_start}-{range_end}"
                            f"/{total_length}"
                        ),
                        "Content-Length": str(len(chunk)),
                    },
                )

        except (ValueError, IndexError):

            # Malformed Range header — fall through and serve the
            # full file instead of erroring out.
            pass

    return Response(
        content=data,
        media_type=asset.mime_type,
        headers=base_headers,
    )


# ============================================================
# COLLABORATIVE LEARNING ROOMS
#
# Built entirely on three new tables (learning_rooms,
# room_members, room_messages) plus pointers into the EXISTING
# Project / MediaAsset / Comic / Quiz tables. AMIVI, AMICO and
# Quiz content shared in a room is generated by calling the
# normal, already-existing /api/amivi/generate, /api/amico/generate
# and /api/quiz/generate endpoints — this section never
# regenerates or duplicates that logic, it only remembers which
# existing Project a room is pointing at.
#
# There's no authentication in this app yet, so a room
# "membership" is a lightweight token handed back on join/create
# and kept client-side — enough to know who's who inside one
# room, without building a real login system.
# ============================================================

ROOM_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L


def generate_room_code(length: int = 6) -> str:

    return "".join(
        secrets.choice(ROOM_CODE_ALPHABET)
        for _ in range(length)
    )


def get_room_member_by_token(db, room_id: int, member_token: str):

    member = (
        db.query(RoomMember)
        .filter(
            RoomMember.room_id == room_id,
            RoomMember.token == member_token,
        )
        .first()
    )

    if not member:

        raise HTTPException(
            status_code=403,
            detail="You are not a member of this room.",
        )

    return member


def serialize_member(member) -> dict:

    return {
        "id": member.id,
        "display_name": member.display_name,
        "is_host": member.is_host,
        "quiz_score": member.quiz_score,
        "quiz_total": member.quiz_total,
        "joined_at": (
            member.joined_at.isoformat()
            if member.joined_at
            else None
        ),
    }


def serialize_room(room, members=None) -> dict:

    return {
        "id": room.id,
        "name": room.name,
        "topic": room.topic,
        "description": room.description,
        "room_code": room.room_code,
        "shared_material": room.shared_material,
        "created_by_name": room.created_by_name,
        "amivi_project_id": room.amivi_project_id,
        "amico_project_id": room.amico_project_id,
        "quiz_project_id": room.quiz_project_id,
        "created_at": (
            room.created_at.isoformat()
            if room.created_at
            else None
        ),
        "members": (
            [serialize_member(m) for m in members]
            if members is not None
            else []
        ),
    }


def room_project_summary(project_id):

    if not project_id:
        return None

    db = SessionLocal()

    try:

        row = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )

        if not row:
            return None

        data = row.data or {}
        thumbnail_media_id = data.get("thumbnail_media_id")

        return {
            "project_id": row.id,
            "title": row.title,
            "type": row.project_type,
            "thumbnail_url": (
                f"/api/media/{thumbnail_media_id}"
                if thumbnail_media_id
                else None
            ),
        }

    finally:
        db.close()


def get_room_or_404(db, room_code: str):

    room = (
        db.query(LearningRoom)
        .filter(
            LearningRoom.room_code == room_code.strip().upper()
        )
        .first()
    )

    if not room:

        raise HTTPException(
            status_code=404,
            detail="No room found with that code.",
        )

    return room


@app.post("/api/rooms")
def create_room(payload: RoomCreateRequest):

    name = payload.name.strip()
    display_name = payload.display_name.strip()

    if not name:
        raise HTTPException(status_code=400, detail="Room name is required.")

    if not display_name:
        raise HTTPException(status_code=400, detail="Your name is required.")

    db = SessionLocal()

    try:

        room_code = None

        for _ in range(10):

            candidate = generate_room_code()

            clash = (
                db.query(LearningRoom)
                .filter(LearningRoom.room_code == candidate)
                .first()
            )

            if not clash:
                room_code = candidate
                break

        if not room_code:

            raise HTTPException(
                status_code=500,
                detail="Could not generate a unique room code. Please try again.",
            )

        room = LearningRoom(
            name=name,
            topic=payload.topic.strip() or None,
            description=payload.description.strip() or None,
            room_code=room_code,
            created_by_name=display_name,
        )

        db.add(room)
        db.flush()  # assigns room.id before the member row needs it

        member = RoomMember(
            room_id=room.id,
            display_name=display_name,
            token=secrets.token_urlsafe(24),
            is_host=True,
        )

        db.add(member)
        db.commit()
        db.refresh(room)
        db.refresh(member)

        return {
            "status": "success",
            "room": serialize_room(room, members=[member]),
            "member": {**serialize_member(member), "token": member.token},
        }

    finally:
        db.close()


@app.post("/api/rooms/join")
def join_room(payload: RoomJoinRequest):

    display_name = payload.display_name.strip()

    if not display_name:
        raise HTTPException(status_code=400, detail="Your name is required.")

    if not payload.room_code.strip():
        raise HTTPException(status_code=400, detail="Room code is required.")

    db = SessionLocal()

    try:

        room = get_room_or_404(db, payload.room_code)

        member = RoomMember(
            room_id=room.id,
            display_name=display_name,
            token=secrets.token_urlsafe(24),
            is_host=False,
        )

        db.add(member)
        db.commit()
        db.refresh(member)

        members = (
            db.query(RoomMember)
            .filter(RoomMember.room_id == room.id)
            .order_by(RoomMember.joined_at.asc())
            .all()
        )

        return {
            "status": "success",
            "room": serialize_room(room, members=members),
            "member": {**serialize_member(member), "token": member.token},
        }

    finally:
        db.close()


@app.get("/api/rooms/{room_code}")
def room_detail(room_code: str):

    db = SessionLocal()

    try:

        room = get_room_or_404(db, room_code)

        members = (
            db.query(RoomMember)
            .filter(RoomMember.room_id == room.id)
            .order_by(RoomMember.joined_at.asc())
            .all()
        )

        message_count = (
            db.query(RoomMessage)
            .filter(RoomMessage.room_id == room.id)
            .count()
        )

        payload = serialize_room(room, members=members)
        payload["message_count"] = message_count

        amivi_id = room.amivi_project_id
        amico_id = room.amico_project_id
        quiz_id = room.quiz_project_id

    finally:
        db.close()

    payload["amivi"] = room_project_summary(amivi_id)
    payload["amico"] = room_project_summary(amico_id)
    payload["quiz"] = room_project_summary(quiz_id)

    return payload


@app.get("/api/rooms/{room_code}/messages")
def room_messages(room_code: str):

    db = SessionLocal()

    try:

        room = get_room_or_404(db, room_code)

        rows = (
            db.query(RoomMessage)
            .filter(RoomMessage.room_id == room.id)
            .order_by(RoomMessage.created_at.asc())
            .limit(300)
            .all()
        )

        return {
            "messages": [
                {
                    "id": m.id,
                    "sender_name": m.sender_name,
                    "message": m.message,
                    "created_at": (
                        m.created_at.isoformat()
                        if m.created_at
                        else None
                    ),
                }
                for m in rows
            ]
        }

    finally:
        db.close()


@app.post("/api/rooms/{room_code}/messages")
def room_send_message(room_code: str, payload: RoomMessageRequest):

    text = payload.message.strip()

    if not text:
        raise HTTPException(status_code=400, detail="Message can't be empty.")

    db = SessionLocal()

    try:

        room = get_room_or_404(db, room_code)
        member = get_room_member_by_token(db, room.id, payload.member_token)

        msg = RoomMessage(
            room_id=room.id,
            sender_name=member.display_name,
            message=text,
        )

        db.add(msg)
        db.commit()
        db.refresh(msg)

        return {
            "status": "success",
            "message": {
                "id": msg.id,
                "sender_name": msg.sender_name,
                "message": msg.message,
                "created_at": (
                    msg.created_at.isoformat()
                    if msg.created_at
                    else None
                ),
            },
        }

    finally:
        db.close()


@app.post("/api/rooms/{room_code}/material")
def room_update_material(room_code: str, payload: RoomMaterialRequest):

    db = SessionLocal()

    try:

        room = get_room_or_404(db, room_code)
        get_room_member_by_token(db, room.id, payload.member_token)

        room.shared_material = payload.shared_material
        db.add(room)
        db.commit()
        db.refresh(room)

        return {
            "status": "success",
            "shared_material": room.shared_material,
        }

    finally:
        db.close()


@app.post("/api/rooms/{room_code}/link")
def room_link_project(room_code: str, payload: RoomLinkRequest):

    if payload.kind not in ("amivi", "amico", "quiz"):

        raise HTTPException(
            status_code=400,
            detail="kind must be amivi, amico or quiz.",
        )

    db = SessionLocal()

    try:

        room = get_room_or_404(db, room_code)
        get_room_member_by_token(db, room.id, payload.member_token)

        project = (
            db.query(Project)
            .filter(Project.id == payload.project_id)
            .first()
        )

        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")

        if project.project_type != payload.kind:

            raise HTTPException(
                status_code=400,
                detail=f"That project isn't a {payload.kind} project.",
            )

        setattr(room, f"{payload.kind}_project_id", project.id)

        db.add(room)
        db.commit()
        db.refresh(room)

        amivi_id = room.amivi_project_id
        amico_id = room.amico_project_id
        quiz_id = room.quiz_project_id

    finally:
        db.close()

    return {
        "status": "success",
        "amivi": room_project_summary(amivi_id),
        "amico": room_project_summary(amico_id),
        "quiz": room_project_summary(quiz_id),
    }


@app.post("/api/rooms/{room_code}/score")
def room_submit_score(room_code: str, payload: RoomScoreRequest):

    db = SessionLocal()

    try:

        room = get_room_or_404(db, room_code)
        member = get_room_member_by_token(db, room.id, payload.member_token)

        member.quiz_score = max(0, payload.score)
        member.quiz_total = max(0, payload.total)

        db.add(member)
        db.commit()

        members = (
            db.query(RoomMember)
            .filter(RoomMember.room_id == room.id)
            .order_by(RoomMember.joined_at.asc())
            .all()
        )

        return {
            "status": "success",
            "members": [serialize_member(m) for m in members],
        }

    finally:
        db.close()


@app.post("/api/rooms/{room_code}/leave")
def room_leave(room_code: str, payload: RoomLeaveRequest):

    db = SessionLocal()

    try:

        room = get_room_or_404(db, room_code)
        member = get_room_member_by_token(db, room.id, payload.member_token)

        db.delete(member)
        db.commit()

        return {"status": "success"}

    finally:
        db.close()


# ============================================================
# TEACHER/STUDENT CLASSROOMS
#
# A separate concept from the peer-to-peer LearningRoom above:
# one teacher, any number of students, homework assignments and
# a gradebook. Reuses the same lightweight token-based
# "membership" pattern (no passwords), and reuses the existing
# AMIVI / AMICO / Quiz generation endpoints + the Project table
# for all generated content — Assignment only ever stores
# pointers (project_id), never a copy of the content itself.
# ============================================================

def get_classroom_or_404(db, class_code: str):

    classroom = (
        db.query(Classroom)
        .filter(
            Classroom.class_code == class_code.strip().upper()
        )
        .first()
    )

    if not classroom:

        raise HTTPException(
            status_code=404,
            detail="No classroom found with that code.",
        )

    return classroom


def get_classroom_member_by_token(db, classroom_id: int, member_token: str):

    member = (
        db.query(ClassroomMember)
        .filter(
            ClassroomMember.classroom_id == classroom_id,
            ClassroomMember.token == member_token,
        )
        .first()
    )

    if not member:

        raise HTTPException(
            status_code=403,
            detail="You are not a member of this classroom.",
        )

    return member


def validate_attachments(db, attachments):
    """
    Attachment lists are stored as JSON (no foreign key), so make
    sure every referenced media_asset_id actually exists before
    saving — otherwise a typo'd or stale id becomes an attachment
    that can never be opened.
    """

    ids = {a.media_asset_id for a in attachments}

    if not ids:
        return

    found = {
        row_id
        for (row_id,) in db.query(MediaAsset.id).filter(MediaAsset.id.in_(ids)).all()
    }

    missing = ids - found

    if missing:

        raise HTTPException(
            status_code=400,
            detail="One or more attached files no longer exist. Please re-upload them.",
        )


def teacher_account_id(member, current_user=None):
    """
    The account a teacher's classroom membership belongs to, used
    to decide which Library projects they may present or assign.
    A membership created before accounts existed has no user_id;
    if the teacher is now signed in, it's linked to their account
    (the same thing teacher-login already does).
    """

    if member.user_id is None and current_user is not None:
        member.user_id = current_user.id

    return member.user_id


def require_teacher_owns_project(project, account_id):
    """
    A teacher may only present/assign their own Library projects,
    plus legacy ownerless ones. A teacher membership with no linked
    account can therefore only use legacy projects — previously it
    could push ANY user's project to its class by id.
    """

    if project.user_id is not None and project.user_id != account_id:

        raise HTTPException(status_code=404, detail="Project not found.")


def require_teacher(member):

    if member.role != "teacher":

        raise HTTPException(
            status_code=403,
            detail="Only the teacher can do that.",
        )

    return member


def serialize_classroom_member(member) -> dict:

    return {
        "id": member.id,
        "display_name": member.display_name,
        "role": member.role,
        "joined_at": (
            member.joined_at.isoformat()
            if member.joined_at
            else None
        ),
    }


def serialize_assignment(db, assignment, student_count: int) -> dict:

    submitted_member_ids = {
        row[0]
        for row in (
            db.query(AssignmentSubmission.member_id)
            .filter(
                AssignmentSubmission.assignment_id == assignment.id,
                AssignmentSubmission.status == "completed",
            )
            .distinct()
            .all()
        )
    }

    return {
        "id": assignment.id,
        "title": assignment.title,
        "instructions": assignment.instructions,
        "quiz_project_id": assignment.quiz_project_id,
        "amivi_project_id": assignment.amivi_project_id,
        "amico_project_id": assignment.amico_project_id,
        "amico_mode": assignment.amico_mode,
        "lesson_id": assignment.lesson_id,
        "attachments": assignment.attachments or [],
        "due_at": serialize_due_at(assignment.due_at),
        "created_at": (
            assignment.created_at.isoformat()
            if assignment.created_at
            else None
        ),
        "submitted_count": len(submitted_member_ids),
        "student_count": student_count,
    }


def serialize_lesson(lesson) -> dict:

    return {
        "id": lesson.id,
        "classroom_id": lesson.classroom_id,
        "title": lesson.title,
        "topic": lesson.topic,
        "description": lesson.description,
        "content": lesson.content,
        "status": lesson.status,
        "attachments": lesson.attachments or [],
        "created_at": lesson.created_at.isoformat() if lesson.created_at else None,
        "updated_at": lesson.updated_at.isoformat() if lesson.updated_at else None,
    }


def serialize_material(material) -> dict:

    return {
        "id": material.id,
        "classroom_id": material.classroom_id,
        "title": material.title,
        "description": material.description,
        "attachments": material.attachments or [],
        "created_at": material.created_at.isoformat() if material.created_at else None,
    }


def serialize_creative_learning_item(item) -> dict:

    return {
        "id": item.id,
        "classroom_id": item.classroom_id,
        "title": item.title,
        "url": item.url,
        "blurb": item.blurb,
        "image_media_id": item.image_media_id,
        "image_url": f"/api/media/{item.image_media_id}" if item.image_media_id else None,
        "card_shape": item.card_shape or "square",
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


def build_manual_quiz_data(title, description, duration_minutes, status, questions) -> dict:
    """
    Builds a Quiz/Project.data dict for a Teacher Workspace manual
    quiz in the exact shape process_quiz_question() produces for an
    AI-generated one (see quiz_generate above): question_id, q,
    options, correct, explanation, image_id/image_url, video_id/
    video_url — plus one extra "marks" key. video_id/video_url are
    always None here; manual quizzes never get an AI explainer
    video. Matching the AI shape exactly is what lets a manual quiz
    flow through the existing, unmodified classroom assignment-
    taking pipeline (serialize_library_project / assignment_project_
    view / Quiz.jsx) with no new student-facing UI at all.
    """

    processed_questions = []

    for index, q in enumerate(questions):

        q_text = (q.question or "").strip()
        options = list(q.options or [])

        if not q_text:
            raise HTTPException(
                status_code=400,
                detail=f"Question {index + 1} needs question text.",
            )

        if len(options) < 2:
            raise HTTPException(
                status_code=400,
                detail=f"Question {index + 1} needs at least 2 options.",
            )

        if not (0 <= q.correct < len(options)):
            raise HTTPException(
                status_code=400,
                detail=f"Question {index + 1}'s correct answer is out of range.",
            )

        processed_questions.append({
            "question_id": index,
            "q": q_text,
            "options": options,
            "correct": q.correct,
            "explanation": (q.explanation or "").strip(),
            "marks": q.marks if q.marks and q.marks > 0 else 1,
            "image_id": q.image_media_id,
            "image_url": (
                f"/api/media/{q.image_media_id}" if q.image_media_id else None
            ),
            "video_id": None,
            "video_url": None,
            "microbit_reference": (q.microbit_reference or "").strip() or None,
        })

    return {
        "title": title,
        "description": description or "",
        "duration_minutes": duration_minutes,
        "status": status,
        "source": "manual",
        "questions": processed_questions,
    }


def parse_due_at(raw: str | None):

    if not raw:
        return None

    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:

        raise HTTPException(
            status_code=400,
            detail="due_at must be an ISO 8601 date/time.",
        )

    # The column is a plain (timezone-less) TIMESTAMP — always store
    # UTC explicitly instead of relying on the database session's
    # TimeZone setting to convert it. serialize_due_at marks it as
    # UTC again on the way out.
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)

    return parsed


def serialize_due_at(value):
    """
    due_at is stored as naive UTC. Without a trailing "Z" the
    browser's `new Date(...)` reads it as LOCAL time, so a teacher
    in India who set "10:00" would see "04:30".
    """

    if not value:
        return None

    return value.isoformat() + "Z"


def serialize_assignment_for_member(db, assignment, member_id: int) -> dict:
    """
    Same shape as serialize_assignment, but scoped to one member's
    own status/score/history on this assignment instead of the
    whole-class tally — used by the student's own assignment list
    and by the read-only parent view.
    """

    latest = (
        db.query(AssignmentSubmission)
        .filter(
            AssignmentSubmission.assignment_id == assignment.id,
            AssignmentSubmission.member_id == member_id,
        )
        .order_by(AssignmentSubmission.submitted_at.desc())
        .first()
    )

    attempt_count = (
        db.query(AssignmentSubmission)
        .filter(
            AssignmentSubmission.assignment_id == assignment.id,
            AssignmentSubmission.member_id == member_id,
        )
        .count()
    )

    return {
        "id": assignment.id,
        "title": assignment.title,
        "instructions": assignment.instructions,
        "due_at": serialize_due_at(assignment.due_at),
        "created_at": (
            assignment.created_at.isoformat()
            if assignment.created_at
            else None
        ),
        "status": (
            "not_started"
            if not latest
            else "incomplete"
            if latest.status == "in_progress"
            else "submitted"
        ),
        "answered": len(latest.answers or []) if latest else 0,
        "score": latest.score if latest else None,
        "total": latest.total if latest else None,
        "attempts": attempt_count,
        "last_submitted_at": (
            latest.submitted_at.isoformat() if latest else None
        ),
    }


@app.post("/api/classrooms")
def create_classroom(payload: ClassroomCreateRequest, current_user=Depends(get_current_user_optional)):

    name = payload.name.strip()
    display_name = payload.display_name.strip()

    if not name:
        raise HTTPException(status_code=400, detail="Classroom name is required.")

    if not display_name:
        raise HTTPException(status_code=400, detail="Your name is required.")

    db = SessionLocal()

    try:

        class_code = None

        for _ in range(10):

            candidate = generate_room_code()

            clash = (
                db.query(Classroom)
                .filter(Classroom.class_code == candidate)
                .first()
            )

            if not clash:
                class_code = candidate
                break

        if not class_code:

            raise HTTPException(
                status_code=500,
                detail="Could not generate a unique class code. Please try again.",
            )

        teacher_code = None

        for _ in range(10):

            candidate = generate_room_code(length=10)

            clash = (
                db.query(Classroom)
                .filter(Classroom.teacher_code == candidate)
                .first()
            )

            if not clash:
                teacher_code = candidate
                break

        if not teacher_code:

            raise HTTPException(
                status_code=500,
                detail="Could not generate a unique teacher code. Please try again.",
            )

        classroom = Classroom(
            name=name,
            subject=payload.subject.strip() or None,
            description=payload.description.strip() or None,
            grade_level=payload.grade_level.strip() or None,
            topic=payload.topic.strip() or None,
            class_code=class_code,
            teacher_code=teacher_code,
            teacher_name=display_name,
        )

        db.add(classroom)
        db.flush()

        member = ClassroomMember(
            classroom_id=classroom.id,
            display_name=display_name,
            token=secrets.token_urlsafe(24),
            role="teacher",
            # Auto-link to the real account when the browser is
            # logged in — lets the Teacher Dashboard show this
            # classroom without the teacher having to do anything
            # extra. Classroom creation still works fine when no
            # one's logged into a real account (current_user is
            # None), unchanged from before.
            user_id=current_user.id if current_user else None,
        )

        db.add(member)
        db.commit()
        db.refresh(classroom)
        db.refresh(member)

        return {
            "status": "success",
            "classroom": {
                "id": classroom.id,
                "name": classroom.name,
                "subject": classroom.subject,
                "description": classroom.description,
                "grade_level": classroom.grade_level,
                "topic": classroom.topic,
                "class_code": classroom.class_code,
                "teacher_name": classroom.teacher_name,
                "created_at": classroom.created_at.isoformat(),
                "members": [serialize_classroom_member(member)],
                "assignments": [],
            },
            "member": {**serialize_classroom_member(member), "token": member.token},
            "teacher_code": classroom.teacher_code,
        }

    finally:
        db.close()


@app.post("/api/classrooms/join")
def join_classroom(payload: ClassroomJoinRequest, current_user=Depends(get_current_user_optional)):

    display_name = payload.display_name.strip()

    if not display_name:
        raise HTTPException(status_code=400, detail="Your name is required.")

    if not payload.class_code.strip():
        raise HTTPException(status_code=400, detail="Class code is required.")

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, payload.class_code)

        # A signed-in student who joins a class they're already in
        # (new device, cleared browser, clicked the link twice) gets
        # their existing membership back instead of a duplicate row
        # — duplicates split their homework history and showed them
        # twice on the teacher's roster. Only student rows are
        # matched, so a teacher can still join their own class as a
        # student to test it.
        if current_user:

            existing = (
                db.query(ClassroomMember)
                .filter(
                    ClassroomMember.classroom_id == classroom.id,
                    ClassroomMember.user_id == current_user.id,
                    ClassroomMember.role == "student",
                )
                .order_by(ClassroomMember.id.asc())
                .first()
            )

            if existing:

                return {
                    "status": "success",
                    "member": {**serialize_classroom_member(existing), "token": existing.token},
                    "student_code": existing.student_code,
                }

        student_code = None

        for _ in range(10):

            candidate = generate_room_code(length=10)

            clash = (
                db.query(ClassroomMember)
                .filter(ClassroomMember.student_code == candidate)
                .first()
            )

            if not clash:
                student_code = candidate
                break

        if not student_code:

            raise HTTPException(
                status_code=500,
                detail="Could not generate a unique login code. Please try again.",
            )

        member = ClassroomMember(
            classroom_id=classroom.id,
            display_name=display_name,
            token=secrets.token_urlsafe(24),
            role="student",
            student_code=student_code,
            # Same auto-link as the teacher side above — safe no-op
            # when nobody's logged into a real account.
            user_id=current_user.id if current_user else None,
        )

        db.add(member)
        db.commit()
        db.refresh(member)

        return {
            "status": "success",
            "member": {**serialize_classroom_member(member), "token": member.token},
            "student_code": member.student_code,
        }

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}")
def classroom_detail(class_code: str, current_user=Depends(get_current_user_optional)):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)

        members = (
            db.query(ClassroomMember)
            .filter(ClassroomMember.classroom_id == classroom.id)
            .order_by(ClassroomMember.joined_at.asc())
            .all()
        )

        # Opportunistically link the teacher's membership to whoever's
        # logged in right now — same idea as create_classroom and
        # classroom_teacher_login. This is the page every teacher
        # naturally loads just by opening their classroom, so it heals
        # a never-linked membership (one created, or normally used,
        # without being logged into a real account) automatically,
        # instead of relying on the teacher knowing to re-enter their
        # teacher code to trigger the link.
        if current_user:
            teacher_member = next((m for m in members if m.role == "teacher"), None)
            if teacher_member and not teacher_member.user_id:
                teacher_member.user_id = current_user.id
                db.commit()

        student_count = sum(1 for m in members if m.role == "student")

        assignments = (
            db.query(Assignment)
            .filter(Assignment.classroom_id == classroom.id)
            .order_by(Assignment.created_at.desc())
            .all()
        )

        return {
            "id": classroom.id,
            "name": classroom.name,
            "subject": classroom.subject,
            "description": classroom.description,
            "grade_level": classroom.grade_level,
            "topic": classroom.topic,
            "class_code": classroom.class_code,
            "teacher_name": classroom.teacher_name,
            "created_at": (
                classroom.created_at.isoformat()
                if classroom.created_at
                else None
            ),
            "members": [serialize_classroom_member(m) for m in members],
            "assignments": [
                serialize_assignment(db, a, student_count) for a in assignments
            ],
        }

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/assignments")
def create_assignment(
    class_code: str,
    payload: AssignmentCreateRequest,
    current_user=Depends(get_current_user_optional),
):

    title = payload.title.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Assignment title is required.")

    due_at = parse_due_at(payload.due_at)

    amico_mode = payload.amico_mode if payload.amico_mode == "student" else None

    if (
        not payload.quiz_project_id
        and not payload.amivi_project_id
        and not payload.amico_project_id
        and not amico_mode
        and not payload.lesson_id
        and not payload.attachments
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Add at least a quiz, AMIVI visuals, an AMICO comic, a "
                "lesson, or a file attachment to this homework."
            ),
        )

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        if payload.quiz_project_id:

            quiz_project = (
                db.query(Project)
                .filter(Project.id == payload.quiz_project_id)
                .first()
            )

            if not quiz_project or quiz_project.project_type != "quiz":

                raise HTTPException(
                    status_code=400,
                    detail="quiz_project_id must point at an existing quiz project.",
                )

        # AMIVI/AMICO/quiz projects attached to homework become
        # viewable by every student in the class (see the
        # assignment project endpoint), so they must be the
        # teacher's own — previously any project id was accepted.
        account_id = teacher_account_id(member, current_user)

        for attached_id, kind in (
            (payload.quiz_project_id, "quiz"),
            (payload.amivi_project_id, "amivi"),
            (payload.amico_project_id, "amico"),
        ):

            if not attached_id:
                continue

            attached = (
                db.query(Project)
                .filter(Project.id == attached_id)
                .first()
            )

            if not attached or attached.project_type != kind:

                raise HTTPException(
                    status_code=400,
                    detail=f"The attached {kind.upper()} project no longer exists.",
                )

            require_teacher_owns_project(attached, account_id)

        validate_attachments(db, payload.attachments)

        if payload.lesson_id:

            lesson = (
                db.query(Lesson)
                .filter(Lesson.id == payload.lesson_id, Lesson.classroom_id == classroom.id)
                .first()
            )

            if not lesson:

                raise HTTPException(
                    status_code=400,
                    detail="lesson_id must point at an existing lesson in this class.",
                )

        assignment = Assignment(
            classroom_id=classroom.id,
            title=title,
            instructions=payload.instructions.strip() or None,
            quiz_project_id=payload.quiz_project_id,
            amivi_project_id=payload.amivi_project_id,
            amico_project_id=payload.amico_project_id,
            amico_mode=amico_mode,
            lesson_id=payload.lesson_id,
            attachments=[a.dict() for a in payload.attachments] or None,
            due_at=due_at,
        )

        db.add(assignment)
        db.commit()
        db.refresh(assignment)

        student_count = (
            db.query(ClassroomMember)
            .filter(
                ClassroomMember.classroom_id == classroom.id,
                ClassroomMember.role == "student",
            )
            .count()
        )

        return {
            "status": "success",
            "assignment": serialize_assignment(db, assignment, student_count),
        }

    finally:
        db.close()


# ============================================================
# TEACHER WORKSPACE — Teaching Materials, Manual Quiz Builder,
# Students/roster
#
# Everything here reuses the existing classroom membership/auth
# pattern (member_token -> get_classroom_member_by_token ->
# require_teacher, same as create_assignment above), the existing
# MediaAsset/save_media/GET /api/media/{id} storage for every file
# upload, and — for manual quizzes — the existing Project/Quiz
# tables with the exact same data shape the AI quiz pipeline
# produces, tagged created_via="manual" and scoped to this one
# classroom via Project.classroom_id. See TEACHER_WORKSPACE_PLAN.md.
# ============================================================

MAX_CLASSROOM_UPLOAD_BYTES = 25 * 1024 * 1024


@app.post("/api/classrooms/{class_code}/media/upload")
def classroom_media_upload(
    class_code: str,
    member_token: str = Form(...),
    file: UploadFile = File(...),
):
    """
    Generic teacher-scoped file upload for Teacher Workspace —
    lesson/material/assignment attachments and quiz question
    images all go through this one endpoint and the existing
    MediaAsset table, rather than separate storage per feature.
    """

    data = file.file.read(MAX_CLASSROOM_UPLOAD_BYTES + 1)

    if len(data) > MAX_CLASSROOM_UPLOAD_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Files must be 25MB or smaller.",
        )

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)
    finally:
        db.close()

    mime_type = file.content_type or "application/octet-stream"

    if mime_type.startswith("image/"):
        asset_type = "image"
    elif mime_type.startswith("video/"):
        asset_type = "video"
    elif mime_type.startswith("audio/"):
        asset_type = "audio"
    else:
        asset_type = "document"

    media_asset_id = save_media(
        data=data,
        filename=file.filename or "upload",
        mime_type=mime_type,
        asset_type=asset_type,
        project_id=None,
    )

    return {
        "status": "success",
        "media_asset_id": media_asset_id,
        "filename": file.filename or "upload",
        "mime_type": mime_type,
        "url": f"/api/media/{media_asset_id}",
    }


# ---- Teaching Materials -------------------------------------

@app.post("/api/classrooms/{class_code}/materials")
def create_material(class_code: str, payload: MaterialCreateRequest):

    title = payload.title.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Material title is required.")

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        validate_attachments(db, payload.attachments)

        material = TeachingMaterial(
            classroom_id=classroom.id,
            title=title,
            description=payload.description.strip() or None,
            attachments=[a.dict() for a in payload.attachments] or None,
            created_by_member_id=member.id,
        )

        db.add(material)
        db.commit()
        db.refresh(material)

        return {"status": "success", "material": serialize_material(material)}

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/materials")
def list_materials(class_code: str, member_token: str):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        # Open to any classroom member — teacher or student — same
        # as a published Lesson; materials carry no answer-key-style
        # content that needs hiding.
        get_classroom_member_by_token(db, classroom.id, member_token)

        materials = (
            db.query(TeachingMaterial)
            .filter(TeachingMaterial.classroom_id == classroom.id)
            .order_by(TeachingMaterial.created_at.desc())
            .all()
        )

        return {"materials": [serialize_material(m) for m in materials]}

    finally:
        db.close()


@app.delete("/api/classrooms/{class_code}/materials/{material_id}")
def delete_material(class_code: str, material_id: int, member_token: str):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        material = (
            db.query(TeachingMaterial)
            .filter(
                TeachingMaterial.id == material_id,
                TeachingMaterial.classroom_id == classroom.id,
            )
            .first()
        )

        if not material:
            raise HTTPException(status_code=404, detail="Material not found.")

        db.delete(material)
        db.commit()

        return {"status": "success"}

    finally:
        db.close()


# ---- Creative Learning ---------------------------------------
# A teacher shares a link to material outside the normal curriculum
# (e.g. a comparative study, an overview of a topic the syllabus
# doesn't cover) as a "Creative Learning" card. Same teacher-scoped
# member_token + require_teacher() pattern as Teaching Materials
# above; reads are open to any classroom member. Reachable from the
# top-level nav rather than nested in one classroom's tabs, so
# /api/me/creative-learning (below) aggregates across every
# classroom a logged-in user belongs to.

@app.post("/api/classrooms/{class_code}/creative-learning")
def create_creative_learning_item(class_code: str, payload: CreativeLearningItemCreateRequest):

    title = payload.title.strip()
    url = payload.url.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Title is required.")

    if not url:
        raise HTTPException(status_code=400, detail="Link is required.")

    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="Link must start with http:// or https://")

    card_shape = (payload.card_shape or "square").strip().lower()

    if card_shape not in CREATIVE_LEARNING_SHAPES:
        raise HTTPException(
            status_code=400,
            detail=f"card_shape must be one of {sorted(CREATIVE_LEARNING_SHAPES)}.",
        )

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        if payload.image_media_id is not None:
            validate_attachments(db, [AttachmentRef(media_asset_id=payload.image_media_id, filename="", mime_type="")])

        item = CreativeLearningItem(
            classroom_id=classroom.id,
            title=title,
            url=url,
            blurb=payload.blurb.strip() or None,
            image_media_id=payload.image_media_id,
            card_shape=card_shape,
            created_by_member_id=member.id,
        )

        db.add(item)
        db.commit()
        db.refresh(item)

        return {"status": "success", "item": serialize_creative_learning_item(item)}

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/creative-learning")
def list_creative_learning_items(class_code: str, member_token: str):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        # Open to any classroom member — teacher or student.
        get_classroom_member_by_token(db, classroom.id, member_token)

        items = (
            db.query(CreativeLearningItem)
            .filter(CreativeLearningItem.classroom_id == classroom.id)
            .order_by(CreativeLearningItem.created_at.desc())
            .all()
        )

        return {"items": [serialize_creative_learning_item(i) for i in items]}

    finally:
        db.close()


@app.put("/api/classrooms/{class_code}/creative-learning/{item_id}")
def update_creative_learning_item(
    class_code: str, item_id: int, payload: CreativeLearningItemUpdateRequest
):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        item = (
            db.query(CreativeLearningItem)
            .filter(
                CreativeLearningItem.id == item_id,
                CreativeLearningItem.classroom_id == classroom.id,
            )
            .first()
        )

        if not item:
            raise HTTPException(status_code=404, detail="Creative Learning item not found.")

        if payload.title is not None:
            title = payload.title.strip()
            if not title:
                raise HTTPException(status_code=400, detail="Title is required.")
            item.title = title

        if payload.url is not None:
            url = payload.url.strip()
            if not (url.startswith("http://") or url.startswith("https://")):
                raise HTTPException(status_code=400, detail="Link must start with http:// or https://")
            item.url = url

        if payload.blurb is not None:
            item.blurb = payload.blurb.strip() or None

        if payload.image_media_id is not None:
            validate_attachments(db, [AttachmentRef(media_asset_id=payload.image_media_id, filename="", mime_type="")])
            item.image_media_id = payload.image_media_id

        if payload.card_shape is not None:
            card_shape = payload.card_shape.strip().lower()
            if card_shape not in CREATIVE_LEARNING_SHAPES:
                raise HTTPException(
                    status_code=400,
                    detail=f"card_shape must be one of {sorted(CREATIVE_LEARNING_SHAPES)}.",
                )
            item.card_shape = card_shape

        db.commit()
        db.refresh(item)

        return {"status": "success", "item": serialize_creative_learning_item(item)}

    finally:
        db.close()


@app.delete("/api/classrooms/{class_code}/creative-learning/{item_id}")
def delete_creative_learning_item(class_code: str, item_id: int, member_token: str):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        item = (
            db.query(CreativeLearningItem)
            .filter(
                CreativeLearningItem.id == item_id,
                CreativeLearningItem.classroom_id == classroom.id,
            )
            .first()
        )

        if not item:
            raise HTTPException(status_code=404, detail="Creative Learning item not found.")

        db.delete(item)
        db.commit()

        return {"status": "success"}

    finally:
        db.close()


@app.get("/api/me/creative-learning")
def my_creative_learning(current_user=Depends(get_current_user)):
    """
    Aggregates Creative Learning cards across every classroom the
    logged-in user belongs to, so the top-level nav page doesn't
    need the user to pick a class first. Each item carries its
    classroom's name/class_code and the caller's role/member_token
    in that classroom, so the frontend can show "Add" / edit /
    delete controls only where the caller is the teacher.
    """

    db = SessionLocal()

    try:
        memberships = (
            db.query(ClassroomMember)
            .filter(ClassroomMember.user_id == current_user.id)
            .all()
        )

        results = []

        for member in memberships:

            classroom = (
                db.query(Classroom)
                .filter(Classroom.id == member.classroom_id)
                .first()
            )

            if not classroom:
                continue

            items = (
                db.query(CreativeLearningItem)
                .filter(CreativeLearningItem.classroom_id == classroom.id)
                .order_by(CreativeLearningItem.created_at.desc())
                .all()
            )

            results.append(
                {
                    "classroom_id": classroom.id,
                    "class_code": classroom.class_code,
                    "classroom_name": classroom.name,
                    "role": member.role,
                    "member_token": member.token,
                    "items": [serialize_creative_learning_item(i) for i in items],
                }
            )

        return {"classrooms": results}

    finally:
        db.close()


# ---- Teacher Quiz Workflow: Generate from Lesson --------------
# Phase 1 — a teacher-only draft generator that grounds every
# question strictly in one AMIVI lesson's own Microbits (never the
# raw uploaded/pasted source), so nothing the lesson didn't actually
# teach can show up in a question. Nothing is saved here: the
# response is a plain draft for the SAME QuizForm review screen
# (keep/edit/remove/add) that "Start Blank" already uses, and it
# only becomes a real, assignable quiz once the teacher reviews it
# and hits Save — which goes through the existing, unmodified
# create_manual_quiz endpoint below (now tagged created_via=
# "generated" instead of "manual").

@app.post("/api/classrooms/{class_code}/quizzes/generate_draft", dependencies=[Depends(limit_heavy_generation)])
def generate_quiz_draft(
    class_code: str,
    payload: GenerateQuizDraftRequest,
    current_user=Depends(get_current_user),
):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        source_project = get_project(payload.source_project_id)

        # Must be an AMIVI lesson, and must actually belong to the
        # teacher who's asking — current_user is always a real,
        # logged-in platform account here (Teacher Workspace sits
        # entirely behind the normal JWT login, unlike the classroom-
        # code-only login on the older standalone Classroom page), so
        # this is a real ownership check, not just a type check.
        if (
            not source_project
            or source_project.project_type != "amivi"
            or source_project.user_id != current_user.id
        ):

            raise HTTPException(
                status_code=404,
                detail="AMIVI lesson not found in your Library.",
            )

        chunks = list_amivi_chunks_for_project(payload.source_project_id)

        microbit_blocks = []

        for index, chunk in enumerate(chunks):

            headline = (chunk.key_point or chunk.text or "").strip()
            block_lines = [headline] if headline else []

            if chunk.slogan and chunk.slogan.strip():
                block_lines.append(chunk.slogan.strip())

            if chunk.description and chunk.description.strip():
                block_lines.append(chunk.description.strip())

            if block_lines:
                microbit_blocks.append(
                    f"Microbit {index + 1}:\n" + "\n".join(block_lines)
                )

        if not microbit_blocks:

            raise HTTPException(
                status_code=400,
                detail=(
                    "This lesson doesn't have any Microbits yet to "
                    "generate a quiz from — open it in AMIVI first."
                ),
            )

        source_text = "\n\n".join(microbit_blocks)

        # Always generate in the LESSON's own saved language, not
        # whatever the request happened to send (the frontend doesn't
        # even know this lesson's language at the point it calls this
        # endpoint) — this is what makes a Spanish lesson reliably
        # produce a Spanish quiz regardless of the caller. payload.
        # language is only a fallback for the unexpected case where
        # the source project somehow has no language on it at all.
        language = getattr(source_project, "language", None) or payload.language or "en"
        if language not in ("en", "es"):
            language = "en"

        # Exactly five questions, grounded strictly in the Microbits
        # above, each tagged with the Microbit it came from.
        result = generate_quiz_from_source(
            source_text,
            "",
            language,
            5,
            require_microbit_reference=True,
        )

        quiz = result.get("quiz", result)
        questions = quiz.get("questions", [])

        for question in questions:
            _ensure_four_quiz_options(question, language)

        return {
            "status": "success",
            "source_project_id": payload.source_project_id,
            "source_title": source_project.title,
            "title": quiz.get("title") or f"{source_project.title} Quiz",
            # Handed back so the review screen can save the quiz with
            # this SAME language rather than silently defaulting to
            # English — see create_manual_quiz below.
            "language": language,
            "questions": [
                {
                    "question": q.get("q", ""),
                    "options": q.get("options", []),
                    "correct": q.get("correct", 0),
                    "explanation": q.get("explanation", ""),
                    "microbit_reference": q.get("microbit_reference", ""),
                    "marks": 1,
                }
                for q in questions
            ],
        }

    except HTTPException:
        raise

    except Exception as exc:

        import traceback
        traceback.print_exc()

        raise HTTPException(status_code=500, detail=friendly_error_detail(exc))

    finally:
        db.close()


# ---- Manual Quiz Builder -------------------------------------

@app.post("/api/classrooms/{class_code}/quizzes/manual")
def create_manual_quiz(class_code: str, payload: ManualQuizCreateRequest):

    title = payload.title.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Quiz title is required.")

    if not payload.questions:
        raise HTTPException(status_code=400, detail="Add at least one question.")

    quiz_data = build_manual_quiz_data(
        title=title,
        description=payload.description.strip(),
        duration_minutes=payload.duration_minutes,
        status=payload.status,
        questions=payload.questions,
    )

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        project = Project(
            user_id=member.user_id,
            project_type="quiz",
            title=title,
            data=quiz_data,
            created_via=(
                payload.created_via
                if payload.created_via in ("manual", "generated")
                else "manual"
            ),
            language=(
                payload.language
                if payload.language in ("en", "es")
                else "en"
            ),
            classroom_id=classroom.id,
        )

        db.add(project)
        db.commit()
        db.refresh(project)

        save_quiz(project.id, title, quiz_data)

        return {"status": "success", "project_id": project.id, "quiz": quiz_data}

    finally:
        db.close()


@app.put("/api/classrooms/{class_code}/quizzes/manual/{project_id}")
def update_manual_quiz(class_code: str, project_id: int, payload: ManualQuizUpdateRequest):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        project = (
            db.query(Project)
            .filter(
                Project.id == project_id,
                Project.classroom_id == classroom.id,
                Project.project_type == "quiz",
                # Both "Start Blank" quizzes and a saved,
                # teacher-reviewed "Generate from Lesson" draft are
                # editable the same way from here on — only an
                # import/legacy quiz type would be excluded.
                Project.created_via.in_(["manual", "generated"]),
            )
            .first()
        )

        if not project:
            raise HTTPException(
                status_code=404,
                detail="Manual quiz not found in this class.",
            )

        if payload.questions is None:
            raise HTTPException(
                status_code=400,
                detail="Send the full list of questions when saving a quiz edit.",
            )

        existing = dict(project.data or {})

        title = (
            payload.title.strip()
            if payload.title is not None
            else (project.title or "")
        ) or (project.title or "Untitled Quiz")

        description = (
            payload.description
            if payload.description is not None
            else existing.get("description", "")
        )

        duration_minutes = (
            payload.duration_minutes
            if payload.duration_minutes is not None
            else existing.get("duration_minutes")
        )

        status = (
            payload.status
            if payload.status is not None
            else existing.get("status", "draft")
        )

        quiz_data = build_manual_quiz_data(
            title=title,
            description=description,
            duration_minutes=duration_minutes,
            status=status,
            questions=payload.questions,
        )

        project.title = title
        project.data = quiz_data

        db.add(project)
        db.commit()

        # Append-only versioning — same convention as
        # latest_quiz_for_project()/latest_comic_for_project() used
        # everywhere else in the app: the newest Quiz row for this
        # project id wins, nothing is overwritten in place.
        save_quiz(project.id, title, quiz_data)

        return {"status": "success", "project_id": project.id, "quiz": quiz_data}

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/quizzes/manual")
def list_manual_quizzes(class_code: str, member_token: str):
    """
    Teacher-only — a manual quiz's data carries its correct answers
    in plain sight (same as the AI quiz pipeline always has, see
    serialize_library_project), so this list must never be reachable
    by a student. Students see a quiz only through the existing
    per-assignment assignment_project_view endpoint.

    Despite the name/route (kept as-is so nothing that already calls
    it needs to change), this also returns "generated" quizzes — a
    saved, teacher-reviewed draft from "Generate from Lesson" is a
    normal quiz by the time it's here, same as one built by hand via
    Start Blank, and belongs in the same list/picker as either.
    """

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        projects = (
            db.query(Project)
            .filter(
                Project.classroom_id == classroom.id,
                Project.project_type == "quiz",
                Project.created_via.in_(["manual", "generated"]),
            )
            .order_by(Project.created_at.desc())
            .all()
        )

        return {
            "quizzes": [
                {
                    "project_id": p.id,
                    "title": p.title,
                    "created_at": p.created_at.isoformat() if p.created_at else None,
                    "created_via": p.created_via,
                    "language": p.language,
                    "data": dict(p.data or {}),
                }
                for p in projects
            ]
        }

    finally:
        db.close()


@app.delete("/api/classrooms/{class_code}/quizzes/manual/{project_id}")
def delete_manual_quiz(class_code: str, project_id: int, member_token: str):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        project = (
            db.query(Project)
            .filter(
                Project.id == project_id,
                Project.classroom_id == classroom.id,
                Project.project_type == "quiz",
                Project.created_via.in_(["manual", "generated"]),
            )
            .first()
        )

        if not project:
            raise HTTPException(
                status_code=404,
                detail="Manual quiz not found in this class.",
            )

        # An assignment may already point at this quiz —
        # Assignment.quiz_project_id is ON DELETE SET NULL, so
        # deleting the quiz just clears that pointer rather than
        # failing or cascading into the assignment itself.
        db.delete(project)
        db.commit()

        return {"status": "success"}

    finally:
        db.close()


# ---- Students / roster ---------------------------------------

@app.get("/api/classrooms/{class_code}/students")
def classroom_students(class_code: str, member_token: str):
    """
    Teacher's roster view: every enrolled student plus, per
    student, how many of this class's assignments they've
    completed (submitted at least once) and their average quiz
    score across all attempts — built from the existing
    ClassroomMember/Assignment/AssignmentSubmission tables, no new
    tracking table needed.
    """

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        students = (
            db.query(ClassroomMember)
            .filter(
                ClassroomMember.classroom_id == classroom.id,
                ClassroomMember.role == "student",
            )
            .order_by(ClassroomMember.joined_at.asc())
            .all()
        )

        total_assignments = (
            db.query(Assignment)
            .filter(Assignment.classroom_id == classroom.id)
            .count()
        )

        roster = []

        for student in students:

            submissions = (
                db.query(AssignmentSubmission)
                .filter(AssignmentSubmission.member_id == student.id)
                .all()
            )

            finished = [s for s in submissions if s.status != "in_progress"]

            completed_assignment_ids = {s.assignment_id for s in finished}

            scored = [s for s in finished if s.total]

            average_score_percent = (
                round(
                    sum(s.score / s.total for s in scored) / len(scored) * 100,
                    1,
                )
                if scored
                else None
            )

            roster.append({
                **serialize_classroom_member(student),
                "assignments_completed": len(completed_assignment_ids),
                "assignments_total": total_assignments,
                "quiz_attempts": len(submissions),
                "average_score_percent": average_score_percent,
            })

        return {"students": roster}

    finally:
        db.close()


# Lets a teacher, while building an assignment, pick an AMIVI/AMICO/
# quiz they already generated and saved to their Library instead of
# generating a new one from scratch — "Or use something I already
# saved" in the Assign Homework form.
@app.get("/api/classrooms/{class_code}/library-projects")
def classroom_library_projects(
    class_code: str,
    member_token: str,
    type: str,
):

    if type not in LIBRARY_PROJECT_TYPES:

        raise HTTPException(
            status_code=400,
            detail='type must be "quiz", "amivi", or "amico".',
        )

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        query = db.query(Project).filter(Project.project_type == type)

        # A teacher sees their own saved projects, plus legacy ones
        # with no owner (created before accounts existed) — same
        # visibility rule the main Library uses.
        if member.user_id is not None:
            query = query.filter(
                (Project.user_id == member.user_id) | (Project.user_id.is_(None))
            )

        projects = query.order_by(Project.id.desc()).all()

        return {
            "projects": [
                {
                    "id": p.id,
                    "title": p.title or f"Untitled {type}",
                }
                for p in projects
            ]
        }

    finally:
        db.close()


# ============================================================
# LIVE PRESENT
#
# The teacher's current slide is stored on ClassroomLiveSession.
# Students long-poll GET .../live?since=<version>: the request
# waits (without holding a worker thread) until the version moves
# past what they already have, or ~25s pass, so a slide change
# reaches every student within about half a second while an idle
# class costs one tiny request per student every 25 seconds.
# ============================================================

LIVE_KINDS = ("amivi", "amico", "quiz", "design")
LIVE_POLL_SECONDS = 25

# classroom_id -> latest version, so waiting students can check
# for a change without hitting the database every half second.
# The database stays the source of truth (re-read periodically
# below), so this still works if more than one worker is running.
LIVE_VERSIONS: dict[int, int] = {}


def serialize_live_session(live) -> dict:

    if not live:
        return {
            "is_live": False,
            "kind": None,
            "project_id": None,
            "position": 0,
            "reveal": False,
            "version": 0,
        }

    return {
        "is_live": bool(live.is_live),
        "kind": live.kind,
        "project_id": live.project_id,
        "position": live.position or 0,
        "reveal": bool(live.reveal),
        "version": live.version or 0,
    }


def get_live_session(db, classroom_id: int):

    return (
        db.query(ClassroomLiveSession)
        .filter(ClassroomLiveSession.classroom_id == classroom_id)
        .first()
    )


def _bump_live(db, live) -> dict:

    live.version = (live.version or 0) + 1
    db.commit()
    db.refresh(live)
    LIVE_VERSIONS[live.classroom_id] = live.version

    return serialize_live_session(live)


@app.post("/api/classrooms/{class_code}/live/start")
def live_start(
    class_code: str,
    payload: LiveStartRequest,
    current_user=Depends(get_current_user_optional),
):

    if payload.kind not in LIVE_KINDS:

        raise HTTPException(
            status_code=400,
            detail='kind must be "amivi", "amico", "quiz", or "design".',
        )

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        # Classroom designs belong to one class — never present
        # another class's design here.
        if payload.kind == "design":
            design = (
                db.query(Project)
                .filter(Project.id == payload.project_id, Project.project_type == "design")
                .first()
            )
            if not design or design.classroom_id != classroom.id:
                raise HTTPException(status_code=404, detail="Design not found.")

        project = (
            db.query(Project)
            .filter(
                Project.id == payload.project_id,
                Project.project_type == payload.kind,
            )
            .first()
        )

        # Same visibility rule as the teacher's Library picker:
        # their own projects plus legacy ones with no owner.
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")

        require_teacher_owns_project(
            project, teacher_account_id(member, current_user)
        )

        live = get_live_session(db, classroom.id)

        if not live:
            live = ClassroomLiveSession(classroom_id=classroom.id, version=0)
            db.add(live)

        live.is_live = True
        live.kind = payload.kind
        live.project_id = project.id
        live.position = 0
        live.reveal = False

        return _bump_live(db, live)

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/live/update")
def live_update(class_code: str, payload: LiveUpdateRequest):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        live = get_live_session(db, classroom.id)

        if not live or not live.is_live:
            raise HTTPException(status_code=409, detail="You are not presenting live right now.")

        live.position = max(0, payload.position)
        live.reveal = bool(payload.reveal)

        return _bump_live(db, live)

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/live/stop")
def live_stop(class_code: str, payload: LiveStopRequest):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        live = get_live_session(db, classroom.id)

        if not live:
            return serialize_live_session(None)

        live.is_live = False
        live.reveal = False

        return _bump_live(db, live)

    finally:
        db.close()


def _live_classroom_id_for_member(class_code: str, member_token: str) -> int:

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        get_classroom_member_by_token(db, classroom.id, member_token)
        return classroom.id

    finally:
        db.close()


def _read_live_state(classroom_id: int) -> dict:

    db = SessionLocal()

    try:
        state = serialize_live_session(get_live_session(db, classroom_id))
        LIVE_VERSIONS[classroom_id] = state["version"]
        return state

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/live")
async def live_state(class_code: str, member_token: str, since: int | None = None):

    classroom_id = await run_in_threadpool(
        _live_classroom_id_for_member, class_code, member_token
    )

    state = await run_in_threadpool(_read_live_state, classroom_id)

    if since is None or state["version"] != since:
        return state

    # Nothing new yet — wait for the teacher's next change.
    ticks = int(LIVE_POLL_SECONDS / 0.5)

    for tick in range(1, ticks + 1):

        await asyncio.sleep(0.5)

        cached = LIVE_VERSIONS.get(classroom_id)
        recheck_db = tick % 6 == 0  # every 3s, in case another worker changed it

        if (cached is not None and cached != since) or recheck_db:

            state = await run_in_threadpool(_read_live_state, classroom_id)

            if state["version"] != since:
                return state

    return state


@app.get("/api/classrooms/{class_code}/live/project")
def live_project(class_code: str, member_token: str):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        get_classroom_member_by_token(db, classroom.id, member_token)

        live = get_live_session(db, classroom.id)

        # Only ever the one project the teacher is presenting right
        # now, to members of this class — never an arbitrary id.
        if not live or not live.is_live or not live.project_id:
            raise HTTPException(status_code=404, detail="Nothing is being presented right now.")

        project = db.query(Project).filter(Project.id == live.project_id).first()

        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")

        return serialize_library_project(project)

    finally:
        db.close()


# ============================================================
# CLASSROOM DESIGNER
#
# A teacher-built presentation board: up to five image cards in
# a chosen layout, with background colour, text colour and text
# size. Stored as a Project (project_type "design") tied to one
# classroom, so Live Present can show it with no new storage.
# ============================================================

DESIGN_LAYOUTS = ("row5", "3-2", "2-3", "spotlight")
DESIGN_MAX_CARDS = 5
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_design_data(raw: dict) -> dict:

    raw = raw or {}

    layout = raw.get("layout")
    if layout not in DESIGN_LAYOUTS:
        layout = "row5"

    def color(value, fallback):
        return value if isinstance(value, str) and HEX_COLOR_RE.match(value) else fallback

    try:
        text_size = int(raw.get("textSize", 24))
    except (TypeError, ValueError):
        text_size = 24
    text_size = max(12, min(text_size, 72))

    cards = []
    for card in (raw.get("cards") or [])[:DESIGN_MAX_CARDS]:
        card = card if isinstance(card, dict) else {}
        image_url = card.get("image_url") or ""
        # Only images this app serves (uploaded media or bundled
        # files) — never arbitrary external URLs.
        if not isinstance(image_url, str) or not (
            image_url.startswith("/api/media/") or image_url.startswith("/")
        ) or image_url.startswith("//"):
            image_url = ""
        cards.append(
            {
                "image_url": image_url[:500],
                "caption": str(card.get("caption") or "")[:200],
            }
        )
    while len(cards) < DESIGN_MAX_CARDS:
        cards.append({"image_url": "", "caption": ""})

    return {
        "layout": layout,
        "background": color(raw.get("background"), "#0f172a"),
        "textColor": color(raw.get("textColor"), "#ffffff"),
        "textSize": text_size,
        "heading": str(raw.get("heading") or "")[:200],
        "cards": cards,
    }


def serialize_design(project) -> dict:

    return {
        "id": project.id,
        "title": project.title or "Untitled design",
        "data": clean_design_data(project.data),
        "created_at": project.created_at.isoformat() if project.created_at else None,
    }


@app.get("/api/classrooms/{class_code}/designs")
def list_designs(class_code: str, member_token: str):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        designs = (
            db.query(Project)
            .filter(Project.project_type == "design", Project.classroom_id == classroom.id)
            .order_by(Project.id.desc())
            .all()
        )

        return {"designs": [serialize_design(d) for d in designs]}

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/designs")
def save_design(class_code: str, payload: DesignSaveRequest):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        title = (payload.title or "").strip()[:255] or "Untitled design"
        data = clean_design_data(payload.data)

        if payload.design_id:
            design = (
                db.query(Project)
                .filter(
                    Project.id == payload.design_id,
                    Project.project_type == "design",
                    Project.classroom_id == classroom.id,
                )
                .first()
            )
            if not design:
                raise HTTPException(status_code=404, detail="Design not found.")
        else:
            design = Project(
                project_type="design",
                user_id=member.user_id,
                classroom_id=classroom.id,
                created_via="designer",
            )
            db.add(design)

        design.title = title
        design.data = data
        db.commit()
        db.refresh(design)

        return serialize_design(design)

    finally:
        db.close()


@app.delete("/api/classrooms/{class_code}/designs/{design_id}")
def delete_design(class_code: str, design_id: int, member_token: str):

    db = SessionLocal()

    try:
        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(member)

        design = (
            db.query(Project)
            .filter(
                Project.id == design_id,
                Project.project_type == "design",
                Project.classroom_id == classroom.id,
            )
            .first()
        )
        if not design:
            raise HTTPException(status_code=404, detail="Design not found.")

        live = get_live_session(db, classroom.id)
        if live and live.project_id == design.id:
            live.is_live = False
            live.project_id = None
            live.version = (live.version or 0) + 1
            LIVE_VERSIONS[classroom.id] = live.version

        db.delete(design)
        db.commit()

        return {"status": "success"}

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/assignments/{assignment_id}")
def assignment_detail(class_code: str, assignment_id: int):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)

        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == assignment_id,
                Assignment.classroom_id == classroom.id,
            )
            .first()
        )

        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found.")

        student_count = (
            db.query(ClassroomMember)
            .filter(
                ClassroomMember.classroom_id == classroom.id,
                ClassroomMember.role == "student",
            )
            .count()
        )

        return serialize_assignment(db, assignment, student_count)

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/assignments/{assignment_id}/submit")
def submit_assignment(class_code: str, assignment_id: int, payload: SubmissionCreateRequest):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)

        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == assignment_id,
                Assignment.classroom_id == classroom.id,
            )
            .first()
        )

        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found.")

        # Never negative, and never more than the total (a
        # tampered request used to be able to submit 100/5).
        total = max(0, payload.total)
        score = min(max(0, payload.score), total)
        answers = [a.model_dump() for a in payload.answers] if payload.answers else None
        status = "completed" if payload.completed else "in_progress"

        if payload.submission_id is not None:

            # Continuing an attempt already saved by an earlier answer.
            # Only this student's own, still-unfinished attempt on this
            # assignment can be updated, so a finished result can never
            # be rewritten afterwards.
            submission = (
                db.query(AssignmentSubmission)
                .filter(
                    AssignmentSubmission.id == payload.submission_id,
                    AssignmentSubmission.assignment_id == assignment.id,
                    AssignmentSubmission.member_id == member.id,
                )
                .first()
            )

            if not submission:
                raise HTTPException(status_code=404, detail="Quiz attempt not found.")

            if submission.status == "completed":
                raise HTTPException(
                    status_code=409,
                    detail="This quiz attempt has already been submitted.",
                )

            submission.total = total
            submission.score = score
            submission.answers = answers
            submission.status = status
            # Last activity: for an abandoned attempt, this is when
            # the student answered their last question.
            submission.submitted_at = datetime.utcnow()

        else:

            submission = AssignmentSubmission(
                assignment_id=assignment.id,
                member_id=member.id,
                total=total,
                score=score,
                answers=answers,
                status=status,
            )

            db.add(submission)

        db.commit()
        db.refresh(submission)

        return {
            "status": "success",
            "submission": {
                "id": submission.id,
                "score": submission.score,
                "total": submission.total,
                "status": submission.status,
                "answered": len(submission.answers or []),
                "submitted_at": submission.submitted_at.isoformat(),
            },
        }

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/assignments/{assignment_id}/submit-comic")
def submit_assignment_comic(class_code: str, assignment_id: int, payload: ComicSubmissionCreateRequest):
    """
    Marks this homework's AMICO comic as handed in for this student.
    Two different cases land here:

    - "Create your own comic" homework (Assignment.amico_mode ==
      "student"): the student's own AMICO comic, generated the normal
      way (so it's already a Project they own), handed in against the
      assignment.
    - A teacher-provided comic (Assignment.amico_project_id set,
      amico_mode left unset): the comic is the teacher's, read-only for
      the student, so there's nothing of their own to hand in — this
      just records that they've read it.

    Kept append-only like quiz attempts, via the same AssignmentSubmission
    table — just with comic_project_id set instead of a score.
    """

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)

        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == assignment_id,
                Assignment.classroom_id == classroom.id,
            )
            .first()
        )

        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found.")

        if assignment.amico_mode == "student":

            project = (
                db.query(Project)
                .filter(Project.id == payload.project_id)
                .first()
            )

            if not project or project.project_type != "amico":
                raise HTTPException(
                    status_code=400,
                    detail="project_id must point at an existing AMICO comic.",
                )

            # The submitted comic must be this same student's own — not
            # the teacher's, not another classmate's.
            if project.user_id is not None and project.user_id != member.user_id:
                raise HTTPException(status_code=404, detail="Project not found.")

            comic_project_id = project.id

        elif assignment.amico_project_id and payload.project_id == assignment.amico_project_id:

            # A teacher-made comic attached to this homework — there's
            # nothing of the student's own to hand in, so this just
            # marks the teacher's comic read for this student.
            comic_project_id = assignment.amico_project_id

        else:
            raise HTTPException(
                status_code=400,
                detail="This homework doesn't take a comic submission for that project.",
            )

        submission = AssignmentSubmission(
            assignment_id=assignment.id,
            member_id=member.id,
            comic_project_id=comic_project_id,
            status="completed",
        )

        db.add(submission)
        db.commit()
        db.refresh(submission)

        return {
            "status": "success",
            "submission": {
                "id": submission.id,
                "comic_project_id": submission.comic_project_id,
                "submitted_at": submission.submitted_at.isoformat(),
            },
        }

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/assignments/{assignment_id}/submissions/{member_id}/comic")
def assignment_submission_comic(class_code: str, assignment_id: int, member_id: int, member_token: str):
    """
    Teacher-only: the given student's latest submitted comic for a
    "Create your own comic" homework, serialized the same way the
    normal Library/AMICO view does — so it opens in Amico.jsx exactly
    like any other saved comic.
    """

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        teacher = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(teacher)

        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == assignment_id,
                Assignment.classroom_id == classroom.id,
            )
            .first()
        )

        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found.")

        student = (
            db.query(ClassroomMember)
            .filter(
                ClassroomMember.id == member_id,
                ClassroomMember.classroom_id == classroom.id,
            )
            .first()
        )

        if not student:
            raise HTTPException(status_code=404, detail="Student not found in this classroom.")

        submission = (
            db.query(AssignmentSubmission)
            .filter(
                AssignmentSubmission.assignment_id == assignment.id,
                AssignmentSubmission.member_id == member_id,
                AssignmentSubmission.comic_project_id.isnot(None),
            )
            .order_by(AssignmentSubmission.submitted_at.desc())
            .first()
        )

        if not submission:
            raise HTTPException(status_code=404, detail="This student hasn't submitted a comic yet.")

        project = (
            db.query(Project)
            .filter(Project.id == submission.comic_project_id)
            .first()
        )

        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")

        return serialize_library_project(project)

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/assignments/{assignment_id}/results")
def assignment_results(class_code: str, assignment_id: int, member_token: str):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        teacher = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(teacher)

        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == assignment_id,
                Assignment.classroom_id == classroom.id,
            )
            .first()
        )

        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found.")

        students = (
            db.query(ClassroomMember)
            .filter(
                ClassroomMember.classroom_id == classroom.id,
                ClassroomMember.role == "student",
            )
            .order_by(ClassroomMember.joined_at.asc())
            .all()
        )

        results = []

        for student in students:

            latest = (
                db.query(AssignmentSubmission)
                .filter(
                    AssignmentSubmission.assignment_id == assignment.id,
                    AssignmentSubmission.member_id == student.id,
                )
                .order_by(AssignmentSubmission.submitted_at.desc())
                .first()
            )

            attempt_count = (
                db.query(AssignmentSubmission)
                .filter(
                    AssignmentSubmission.assignment_id == assignment.id,
                    AssignmentSubmission.member_id == student.id,
                )
                .count()
            )

            results.append(
                {
                    "member_id": student.id,
                    "display_name": student.display_name,
                    "score": latest.score if latest else None,
                    "total": latest.total if latest else None,
                    "status": latest.status if latest else None,
                    "answered": len(latest.answers or []) if latest else 0,
                    "attempts": attempt_count,
                    "comic_project_id": latest.comic_project_id if latest else None,
                    "last_submitted_at": (
                        latest.submitted_at.isoformat() if latest else None
                    ),
                }
            )

        return {"assignment_id": assignment.id, "results": results}

    finally:
        db.close()


# Classroom-wide submissions log — one row per (assignment, student)
# pair that has at least one completed submission, across every
# assignment in the class. Powers the teacher's "Submissions" tab:
# a flat, dated table instead of having to open each assignment one
# at a time. "quiz" / "story" reflect the two kinds of submission
# AssignmentSubmission actually stores today (a graded quiz attempt,
# or a student's own AMICO comic/photo-story) — "other" is reserved
# for a future homework type (e.g. a Lesson a student marks done)
# that isn't tracked yet, so it's always false for now rather than
# silently misrepresenting something that was never submitted.
@app.get("/api/classrooms/{class_code}/submissions-log")
def classroom_submissions_log(class_code: str, member_token: str):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        teacher = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(teacher)

        assignments = (
            db.query(Assignment)
            .filter(Assignment.classroom_id == classroom.id)
            .all()
        )

        assignment_by_id = {a.id: a for a in assignments}

        if not assignment_by_id:
            return {"class_name": classroom.name, "rows": []}

        submissions = (
            db.query(AssignmentSubmission)
            .filter(
                AssignmentSubmission.assignment_id.in_(assignment_by_id.keys()),
                AssignmentSubmission.status == "completed",
            )
            .all()
        )

        member_ids = {s.member_id for s in submissions}

        members = (
            db.query(ClassroomMember)
            .filter(ClassroomMember.id.in_(member_ids))
            .all()
            if member_ids
            else []
        )

        member_by_id = {m.id: m for m in members}

        grouped: dict = {}

        for sub in submissions:

            key = (sub.assignment_id, sub.member_id)
            row = grouped.setdefault(
                key,
                {"quiz": False, "story": False, "other": False, "last_submitted_at": sub.submitted_at},
            )

            if sub.comic_project_id:
                row["story"] = True
            else:
                row["quiz"] = True

            if sub.submitted_at and (
                not row["last_submitted_at"] or sub.submitted_at > row["last_submitted_at"]
            ):
                row["last_submitted_at"] = sub.submitted_at

        rows = []

        for (assignment_id, member_id), row in grouped.items():

            assignment = assignment_by_id.get(assignment_id)
            member = member_by_id.get(member_id)

            rows.append(
                {
                    "assignment_id": assignment_id,
                    "assignment_title": assignment.title if assignment else None,
                    "member_id": member_id,
                    "student_name": member.display_name if member else "—",
                    "class_name": classroom.name,
                    "date": (
                        row["last_submitted_at"].isoformat()
                        if row["last_submitted_at"]
                        else None
                    ),
                    "quiz": row["quiz"],
                    "story": row["story"],
                    "other": row["other"],
                }
            )

        rows.sort(key=lambda r: r["date"] or "", reverse=True)

        for i, row in enumerate(rows, start=1):
            row["no"] = i

        return {"class_name": classroom.name, "rows": rows}

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/assignments/{assignment_id}/submissions/{member_id}")
def assignment_submission_detail(class_code: str, assignment_id: int, member_id: int, member_token: str):
    """
    Teacher-only, question-by-question view of one student's latest
    attempt: what they picked, what was correct, and (when available)
    the explanation — pulled from the quiz's own question bank and
    overlaid with what AssignmentSubmission.answers recorded.
    """

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        teacher = get_classroom_member_by_token(db, classroom.id, member_token)
        require_teacher(teacher)

        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == assignment_id,
                Assignment.classroom_id == classroom.id,
            )
            .first()
        )

        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found.")

        student = (
            db.query(ClassroomMember)
            .filter(
                ClassroomMember.id == member_id,
                ClassroomMember.classroom_id == classroom.id,
            )
            .first()
        )

        if not student:
            raise HTTPException(status_code=404, detail="Student not found in this classroom.")

        submission = (
            db.query(AssignmentSubmission)
            .filter(
                AssignmentSubmission.assignment_id == assignment.id,
                AssignmentSubmission.member_id == member_id,
            )
            .order_by(AssignmentSubmission.submitted_at.desc())
            .first()
        )

        if not submission:
            return {
                "display_name": student.display_name,
                "assignment_title": assignment.title,
                "submitted": False,
                "questions": [],
            }

        # The submission only recorded which option index was picked
        # per question — the question text/options/explanation still
        # live on the quiz's own Project row, so pull that back in.
        # A deleted quiz project shouldn't break this view; just show
        # the score with no question detail underneath it.
        questions_bank = []

        if assignment.quiz_project_id:

            try:
                quiz_project = get_project(assignment.quiz_project_id)
                questions_bank = (quiz_project.data or {}).get("questions", [])
            except HTTPException:
                questions_bank = []

        answers_by_index = {
            a.get("question_index"): a
            for a in (submission.answers or [])
        }

        questions = []

        for idx, q in enumerate(questions_bank):

            a = answers_by_index.get(idx)

            questions.append(
                {
                    "question_index": idx,
                    "question": q.get("q", ""),
                    "options": q.get("options", []),
                    "correct": q.get("correct"),
                    "explanation": q.get("explanation"),
                    "image_url": q.get("image_url"),
                    "selected": a.get("selected") if a else None,
                    "is_correct": a.get("is_correct") if a else None,
                }
            )

        return {
            "display_name": student.display_name,
            "assignment_title": assignment.title,
            "submitted": True,
            "status": submission.status,
            "answered": len(submission.answers or []),
            "score": submission.score,
            "total": submission.total,
            "submitted_at": submission.submitted_at.isoformat(),
            "questions": questions,
        }

    finally:
        db.close()


@app.get("/api/classrooms/{class_code}/history")
def classroom_history(class_code: str, member_token: str):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, member_token)

        rows = (
            db.query(AssignmentSubmission, Assignment)
            .join(Assignment, AssignmentSubmission.assignment_id == Assignment.id)
            .filter(AssignmentSubmission.member_id == member.id)
            .order_by(AssignmentSubmission.submitted_at.desc())
            .all()
        )

        return {
            "history": [
                {
                    "submission_id": submission.id,
                    "assignment_id": assignment.id,
                    "assignment_title": assignment.title,
                    "status": submission.status,
                    "answered": len(submission.answers or []),
                    "score": submission.score,
                    "total": submission.total,
                    "submitted_at": (
                        submission.submitted_at.isoformat()
                        if submission.submitted_at
                        else None
                    ),
                }
                for submission, assignment in rows
            ]
        }

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/leave")
def leave_classroom(class_code: str, payload: ClassroomLeaveRequest):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)

        db.delete(member)
        db.commit()

        return {"status": "success"}

    finally:
        db.close()


# ------------------------------------------------------------
# Parent access — a student can generate their own read-only
# "parent code" and hand it to a parent. The code alone is
# enough to view that one student's assignments/scores/history
# in this classroom; it carries no class code and no password,
# and it can't write anything.
# ------------------------------------------------------------

@app.post("/api/classrooms/{class_code}/parent-code")
def classroom_parent_code(class_code: str, payload: ParentCodeRequest):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)

        if member.parent_code and not payload.regenerate:

            return {
                "status": "success",
                "parent_code": member.parent_code,
            }

        parent_code = None

        for _ in range(10):

            candidate = generate_room_code(length=10)

            clash = (
                db.query(ClassroomMember)
                .filter(ClassroomMember.parent_code == candidate)
                .first()
            )

            if not clash:
                parent_code = candidate
                break

        if not parent_code:

            raise HTTPException(
                status_code=500,
                detail="Could not generate a unique parent code. Please try again.",
            )

        member.parent_code = parent_code
        db.commit()

        return {
            "status": "success",
            "parent_code": parent_code,
        }

    finally:
        db.close()


@app.get("/api/parents/{parent_code}")
def parent_view(parent_code: str):

    db = SessionLocal()

    try:

        member = (
            db.query(ClassroomMember)
            .filter(ClassroomMember.parent_code == parent_code.strip())
            .first()
        )

        if not member:

            raise HTTPException(
                status_code=404,
                detail="That parent code isn't recognized. Double-check it with your student.",
            )

        classroom = (
            db.query(Classroom)
            .filter(Classroom.id == member.classroom_id)
            .first()
        )

        if not classroom:
            raise HTTPException(status_code=404, detail="Classroom not found.")

        assignments = (
            db.query(Assignment)
            .filter(Assignment.classroom_id == classroom.id)
            .order_by(Assignment.created_at.desc())
            .all()
        )

        history_rows = (
            db.query(AssignmentSubmission, Assignment)
            .join(Assignment, AssignmentSubmission.assignment_id == Assignment.id)
            .filter(AssignmentSubmission.member_id == member.id)
            .order_by(AssignmentSubmission.submitted_at.desc())
            .all()
        )

        return {
            "classroom": {
                "name": classroom.name,
                "subject": classroom.subject,
                "description": classroom.description,
                "teacher_name": classroom.teacher_name,
            },
            "student": {
                "display_name": member.display_name,
                "joined_at": (
                    member.joined_at.isoformat()
                    if member.joined_at
                    else None
                ),
            },
            "assignments": [
                serialize_assignment_for_member(db, a, member.id)
                for a in assignments
            ],
            "history": [
                {
                    "submission_id": submission.id,
                    "assignment_id": assignment.id,
                    "assignment_title": assignment.title,
                    "status": submission.status,
                    "answered": len(submission.answers or []),
                    "score": submission.score,
                    "total": submission.total,
                    "submitted_at": (
                        submission.submitted_at.isoformat()
                        if submission.submitted_at
                        else None
                    ),
                }
                for submission, assignment in history_rows
            ],
        }

    finally:
        db.close()


# ------------------------------------------------------------
# Teacher login — recovers teacher access to an EXISTING
# classroom from a new device/browser (the browser-stored
# session is the only thing that normally keeps a teacher
# "logged in", so losing it with no recovery path would lock
# them out of their own classroom). The teacher_code is private
# — never shown to students — and is distinct from class_code,
# which anyone with it can use to join as a student.
# ------------------------------------------------------------

@app.post("/api/classrooms/{class_code}/teacher-code")
def classroom_teacher_code(class_code: str, payload: TeacherCodeRequest):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)
        require_teacher(member)

        if classroom.teacher_code and not payload.regenerate:

            return {
                "status": "success",
                "teacher_code": classroom.teacher_code,
            }

        teacher_code = None

        for _ in range(10):
                                         
            candidate = generate_room_code(length=10)

            clash = (                
                db.query(Classroom)
                .filter(Classroom.teacher_code == candidate)
                .first()
            )

            if not clash:
                teacher_code = candidate
                break

        if not teacher_code:

            raise HTTPException(
                status_code=500,
                detail="Could not generate a unique teacher code. Please try again.",
            )

        classroom.teacher_code = teacher_code
        db.commit()

        return {
            "status": "success",
            "teacher_code": teacher_code,
        }

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/teacher-login")
def classroom_teacher_login(class_code: str, payload: TeacherLoginRequest, current_user=Depends(get_current_user_optional)):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)

        code = payload.teacher_code.strip()

        if not code or not classroom.teacher_code or not secrets.compare_digest(classroom.teacher_code, code):

            raise HTTPException(status_code=403, detail="Invalid teacher code.")

        teacher = (
            db.query(ClassroomMember)
            .filter(
                ClassroomMember.classroom_id == classroom.id,
                ClassroomMember.role == "teacher",
            )
            .first()
        )

        if not teacher:
            raise HTTPException(status_code=404, detail="No teacher found for this classroom.")

        # Opportunistically link this (possibly pre-existing, from
        # before real accounts existed) membership to whoever's
        # logged in right now, so it starts showing up on their
        # Teacher Dashboard too.
        if current_user and not teacher.user_id:
            teacher.user_id = current_user.id
            db.commit()

        return {
            "status": "success",
            "member": {**serialize_classroom_member(teacher), "token": teacher.token},
        }

    finally:
        db.close()


# ------------------------------------------------------------
# Student login — the same recovery idea as teacher login, for
# a student's own membership. A student_code is issued the
# moment they register (join), so this is available to them
# from the start, not something they have to think to set up.
# ------------------------------------------------------------

@app.post("/api/classrooms/{class_code}/student-code")
def classroom_student_code(class_code: str, payload: StudentCodeRequest):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)
        member = get_classroom_member_by_token(db, classroom.id, payload.member_token)

        if member.student_code and not payload.regenerate:

            return {
                "status": "success",
                "student_code": member.student_code,
            }

        student_code = None

        for _ in range(10):

            candidate = generate_room_code(length=10)

            clash = (
                db.query(ClassroomMember)
                .filter(ClassroomMember.student_code == candidate)
                .first()
            )

            if not clash:
                student_code = candidate
                break

        if not student_code:

            raise HTTPException(
                status_code=500,
                detail="Could not generate a unique login code. Please try again.",
            )

        member.student_code = student_code
        db.commit()

        return {
            "status": "success",
            "student_code": student_code,
        }

    finally:
        db.close()


@app.post("/api/classrooms/{class_code}/student-login")
def classroom_student_login(class_code: str, payload: StudentLoginRequest, current_user=Depends(get_current_user_optional)):

    db = SessionLocal()

    try:

        classroom = get_classroom_or_404(db, class_code)

        code = payload.student_code.strip()

        member = None

        if code:
            member = (
                db.query(ClassroomMember)
                .filter(
                    ClassroomMember.classroom_id == classroom.id,
                    ClassroomMember.role == "student",
                    ClassroomMember.student_code == code,
                )
                .first()
            )

        if not member:

            raise HTTPException(status_code=403, detail="Invalid login code.")

        # Same opportunistic link as teacher-login above.
        if current_user and not member.user_id:
            member.user_id = current_user.id
            db.commit()

        return {
            "status": "success",
            "member": {**serialize_classroom_member(member), "token": member.token},
        }

    finally:
        db.close()


# ============================================================
# MY CLASSROOMS (real account — Teacher/Student Dashboard)
#
# Lists every classroom a logged-in User's account has been
# linked to (see the auto-link at classroom create/join/
# teacher-login/student-login above). Each entry carries the
# ClassroomMember's own token, so the frontend can drop straight
# into the existing token-scoped Classroom endpoints without any  
# of them needing to change.
# ============================================================

@app.get("/api/me/classrooms")
def my_classrooms(current_user=Depends(get_current_user)):

    db = SessionLocal()

    try:

        memberships = (
            db.query(ClassroomMember)
            .filter(ClassroomMember.user_id == current_user.id)
            .order_by(ClassroomMember.joined_at.desc())
            .all()
        )

        classrooms = []

        for member in memberships:

            classroom = (
                db.query(Classroom)
                .filter(Classroom.id == member.classroom_id)
                .first()
            )

            if not classroom:
                continue

            assignment_count = (
                db.query(Assignment)
                .filter(Assignment.classroom_id == classroom.id)
                .count()
            )

            student_count = None

            if member.role == "teacher":

                student_count = (
                    db.query(ClassroomMember)
                    .filter(
                        ClassroomMember.classroom_id == classroom.id,
                        ClassroomMember.role == "student",
                    )
                    .count()
                )

            classrooms.append(
                {
                    "classroom_id": classroom.id,
                    "class_code": classroom.class_code,
                    "name": classroom.name,
                    "subject": classroom.subject,
                    "grade_level": classroom.grade_level,
                    "topic": classroom.topic,
                    "role": member.role,
                    "member_id": member.id,
                    "member_token": member.token,
                    "display_name": member.display_name,
                    "assignment_count": assignment_count,
                    "student_count": student_count,
                }
            )

        return {"classrooms": classrooms}

    finally:
        db.close()


@app.get("/api/me/teacher-workspace/summary")
def teacher_workspace_summary(current_user=Depends(get_current_user)):
    """
    The four summary cards on the Teacher Workspace dashboard, in
    one round trip instead of the frontend stitching them together
    from several calls. Scoped entirely to classrooms where this
    account is the teacher — a teacher viewing a class they joined
    as a student (if that ever happens) never inflates these counts.
    """

    db = SessionLocal()

    try:

        teacher_classroom_ids = [
            row[0]
            for row in (
                db.query(ClassroomMember.classroom_id)
                .filter(
                    ClassroomMember.user_id == current_user.id,
                    ClassroomMember.role == "teacher",
                )
                .all()
            )
        ]

        total_classes = len(teacher_classroom_ids)
        total_students = 0
        pending_assignments = 0

        if teacher_classroom_ids:

            total_students = (
                db.query(ClassroomMember)
                .filter(
                    ClassroomMember.classroom_id.in_(teacher_classroom_ids),
                    ClassroomMember.role == "student",
                )
                .count()
            )

            student_counts_by_classroom = {
                cid: (
                    db.query(ClassroomMember)
                    .filter(
                        ClassroomMember.classroom_id == cid,
                        ClassroomMember.role == "student",
                    )
                    .count()
                )
                for cid in teacher_classroom_ids
            }

            assignments = (
                db.query(Assignment)
                .filter(Assignment.classroom_id.in_(teacher_classroom_ids))
                .all()
            )

            # "Pending" = at least one enrolled student hasn't
            # submitted yet. A class with no students yet never
            # counts an assignment as pending.
            for assignment in assignments:

                class_student_count = student_counts_by_classroom.get(
                    assignment.classroom_id, 0
                )

                if class_student_count == 0:
                    continue

                submitted_count = (
                    db.query(AssignmentSubmission.member_id)
                    .filter(AssignmentSubmission.assignment_id == assignment.id)
                    .distinct()
                    .count()
                )

                if submitted_count < class_student_count:
                    pending_assignments += 1

        total_quizzes = (
            db.query(Project)
            .filter(
                Project.user_id == current_user.id,
                Project.project_type == "quiz",
                Project.created_via.in_(["manual", "generated"]),
            )
            .count()
        )

        return {
            "total_classes": total_classes,
            "total_students": total_students,
            "total_quizzes": total_quizzes,
            "pending_assignments": pending_assignments,
        }

    finally:
        db.close()


# ============================================================
# REQUEST LOGGING
# ============================================================

@app.middleware("http")
async def log_requests(
    request,
    call_next,
):

    print(
        f"REQUEST: "
        f"{request.method} "
        f"{request.url.path} "
        f"FROM: "
        f"{request.client.host}"
    )

    response = await call_next(
        request
    )

    return response


# ============================================================
# RUN DIRECTLY
# ============================================================

if __name__ == "__main__":

    import uvicorn
 
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(
            os.getenv(
                "PORT",
                "8000",
            )
        ),
        reload=False,
    )