import FileUpload from '../components/ui/FileUpload';
import ProcessingAnimation from '../components/ui/ProcessingAnimation';
import { useState, useEffect } from 'react';
import { useNavigate, useParams, useLocation } from 'react-router-dom';

import {
  generateAmivi,
  regenerateAmiviImage,
  editAmiviChunk,
  generateAmiviCompleteVisual,
  generateAmiviVideo,
  getLibraryProject,
  getAssignmentProject,
  categorizeLibraryProject,
  API_URL,
  authHeaders,
} from '../services/api';

import {
  Sparkles,
  RefreshCw,
  Pencil,
  CheckCircle2,
  ArrowLeft,
  ArrowRight,
  Video,
  Maximize,
  X,
  Download,
  FileText,
  UploadCloud,
  Loader2,
  LayoutGrid,
  List,
  Compass,
  FolderOpen,
  Copy,
  Check,
  Quote,
  AlertTriangle,
} from 'lucide-react';

import { useLanguage } from '../contexts/LanguageContext';
import { useAuth } from '../contexts/AuthContext';
import PresentLiveButton from '../components/live/PresentLiveButton';
import LibraryCategoryPicker from '../components/ui/LibraryCategoryPicker';
import RecentProjectsDropdown from '../components/ui/RecentProjectsDropdown';

// Shared pager for the Microbit grids (Box 1 / Box 2) — 6 Microbits
// per page, 3 per row x 2 rows; only rendered when there's more
// than one page.
function MicrobitPager({ page, totalPages, onChange }) {
  if (totalPages <= 1) return null;

  return (
    <div className="flex items-center justify-center gap-3 mt-6">
      <button
        type="button"
        onClick={() => onChange(page - 1)}
        disabled={page === 0}
        className="px-4 py-2 bg-white border-2 border-slate-200 text-black font-bold rounded-xl disabled:opacity-40 disabled:cursor-not-allowed hover:border-indigo-300 transition-colors"
      >
        ← Previous
      </button>

      <div className="flex items-center gap-2">
        {Array.from({ length: totalPages }).map((_, i) => (
          <button
            key={i}
            type="button"
            onClick={() => onChange(i)}
            className={`w-9 h-9 rounded-full font-bold text-base border-2 transition-colors ${
              i === page
                ? 'bg-indigo-500 border-indigo-500 text-white'
                : 'bg-white border-slate-200 text-black hover:border-indigo-300'
            }`}
          >
            {i + 1}
          </button>
        ))}
      </div>

      <button
        type="button"
        onClick={() => onChange(page + 1)}
        disabled={page === totalPages - 1}
        className="px-4 py-2 bg-white border-2 border-slate-200 text-black font-bold rounded-xl disabled:opacity-40 disabled:cursor-not-allowed hover:border-indigo-300 transition-colors"
      >
        Next →
      </button>
    </div>
  );
}

// Three copy actions shown below every generated Microbit card (both
// Box 1 and Box 2): the image alone, the image with its slogan baked
// in, and the image with its full explanation baked in. `state` is
// this card's current status for each variant — 'loading' | 'success'
// | 'error' | undefined — keyed by variant, so each button's own icon
// and label reflect only that button's own last action.
function CardCopyActions({ onCopy, state = {}, t }) {
  const BUTTONS = [
    { variant: 'image', icon: Copy, label: t('Copy Image') },
    { variant: 'slogan', icon: Quote, label: t('Copy Image + Slogan') },
    { variant: 'explanation', icon: FileText, label: t('Copy Image + Explanation') },
  ];

  return (
    <div
      className="w-full mt-2 pt-2 border-t grid grid-cols-3 gap-1.5"
      style={{ borderColor: 'rgba(0,0,0,0.08)' }}
      // Clicks here shouldn't also trigger the card's own
      // open-the-slogan-lightbox handler on the panel around it.
      onClick={(e) => e.stopPropagation()}
    >
      {BUTTONS.map(({ variant, icon: Icon, label }) => {
        const status = state[variant];
        const StatusIcon = status === 'success' ? Check : status === 'error' ? AlertTriangle : status === 'loading' ? Loader2 : Icon;
        const text = status === 'success' ? t('Copied!') : status === 'error' ? t('Copy failed') : label;
        return (
          <button
            key={variant}
            type="button"
            title={label}
            disabled={status === 'loading'}
            onClick={() => onCopy(variant)}
            className={`flex flex-col items-center justify-center gap-1 px-1.5 py-2 rounded-xl border text-[11px] sm:text-xs font-bold leading-tight text-center transition-colors disabled:cursor-wait ${
              status === 'success'
                ? 'bg-green-50 border-green-300 text-green-700'
                : status === 'error'
                ? 'bg-red-50 border-red-300 text-red-700'
                : 'bg-white border-slate-200 text-black hover:border-indigo-300 hover:bg-indigo-50'
            }`}
          >
            <StatusIcon className={`w-4 h-4 shrink-0 ${status === 'loading' ? 'animate-spin' : ''}`} />
            <span>{text}</span>
          </button>
        );
      })}
    </div>
  );
}

export default function Amivi() {
  const [isProcessing, setIsProcessing] = useState(false);

  const [result, setResult] = useState(null);
  const [textInput, setTextInput] = useState('');
  const [error, setError] = useState(null);

  const [videoUrl, setVideoUrl] = useState('');

  // "Click here to see the video" used to be a plain <a target="_blank">
  // straight to the raw .mp4 file — that opened a brand-new browser tab
  // with nothing but the native video player in it, no app UI at all,
  // so there was no way back into AMIVI short of closing the tab. This
  // plays the video in an in-app modal instead, with its own visible
  // close button, the same pattern as the image lightbox below.
  const [showVideoModal, setShowVideoModal] = useState(false);

  // UPLOADS box, option 2: paste a website URL (e.g. a Wikipedia
  // article) instead of uploading a file. AMIVI fetches the page,
  // pulls out the readable text, and fills it into the same
  // textInput a file upload or typed text would — so it flows
  // through the normal INSERT -> INTRODUCE -> EXPLAIN pipeline
  // unchanged from there.
  const [webUrlInput, setWebUrlInput] = useState('');
  const [isExtractingUrl, setIsExtractingUrl] = useState(false);

  // UPLOADS box, option 1: upload a PDF/DOCX/TXT file. Tracked the
  // same way as the URL path above (isExtractingUrl) — previously
  // this had no loading state at all, so between FileUpload's own
  // (fixed-timer, not tied to the real request) "Upload complete"
  // checkmark and the text actually landing in Insert Subject there
  // was a silent gap with zero feedback, and no clear sign if the
  // real extraction had failed.
  const [isUploadingFile, setIsUploadingFile] = useState(false);

  const [processingChunkId, setProcessingChunkId] = useState(null);
  const [editingChunk, setEditingChunk] = useState(null);
  const [selectedChunks, setSelectedChunks] = useState(new Set());

  // Full-screen image preview — an index into result.chunks (not the
  // current page), so Next/Prev glide across every generated Microbit
  // regardless of which page of Box 1/Box 2 you opened it from. null
  // means the lightbox is closed.
  const [lightboxIndex, setLightboxIndex] = useState(null);

  // Click-to-enlarge for a Microbit's slogan or description text —
  // separate from the image lightbox above. null means closed;
  // otherwise { label, text } for whichever line was clicked.
  const [textLightbox, setTextLightbox] = useState(null);

  // Classroom / Present Mode — a full-screen, one-Microbit-at-a-time
  // view a teacher steps through with a manual Next/Previous control
  // (never auto-advancing), for either the INTRODUCE or the EXPLAIN
  // stage. null means closed; otherwise { stage: 'introduce' |
  // 'explain', index } — index is the Microbit's absolute position
  // in result.chunks, same convention as lightboxIndex above.
  const [presentMode, setPresentMode] = useState(null);

  // Save Modal State
  const [showSaveModal, setShowSaveModal] = useState(false);
  const [saveSpace, setSaveSpace] = useState('personal');
  const [saveCategory, setSaveCategory] = useState('Science');
  const [saveGroup, setSaveGroup] = useState('');
  const [saveTopic, setSaveTopic] = useState('');
  const [savingCategory, setSavingCategory] = useState(false);
  const [saveCategoryError, setSaveCategoryError] = useState('');

  // Per-slot regenerate tracking, e.g. "42:1" or "42:2"
  const [regeneratingKey, setRegeneratingKey] = useState(null);

  // Per-card, per-variant status for the three "Copy ..." buttons below
  // each Microbit card — { [chunk_id]: { image|slogan|explanation:
  // 'loading'|'success'|'error' } }. Box 1 and Box 2 render the same
  // chunk_id for the same Microbit, so this is shared across both
  // boxes on purpose: copying from either box shows the same feedback.
  const [cardCopyState, setCardCopyState] = useState({});

  // { [chunk_id]: 'a' | 'b' } — which option the learner picked
  // for each chunk's inline "check yourself" question.
  const [mcqAnswers, setMcqAnswers] = useState({});

  const [isGeneratingVideo, setIsGeneratingVideo] = useState(false);
  const [videoError, setVideoError] = useState(null);

  // Microbit pages — 6 cards per page (3 per row x 2 rows), shared by
  // Box 1 and Box 2 so a teacher moves through the same Microbits
  // together in both. Resets to page 1 whenever a different
  // project's results load (see useEffect below).
  const [chunkPage, setChunkPage] = useState(0);
  const CHUNKS_PER_PAGE = 6;

  // ---- AMIVI ACTIONS: Generations + Displays (display-only
  // preferences — they never change what AMIVI generated, only how
  // Box 1 / Box 2 render it; not persisted with the project). ----
  // 'slogan' = Box 1 only (Image + Slogan). 'full' = Box 1 + Box 2
  // (Image + Slogan + Description) — the existing default behaviour.
  // 'other' = placeholder, not yet defined; falls back to 'full'.
  const [cardGeneration, setCardGeneration] = useState('full');
  const [displayStyle, setDisplayStyle] = useState('horizontal'); // 'horizontal' | 'vertical'
  const [cardShape, setCardShape] = useState('rectangle'); // 'square' | 'rectangle' | 'circle'
  const [cardSize, setCardSize] = useState('medium'); // 'small' | 'medium' | 'large'
  const [cardColor, setCardColor] = useState('blue');
  const [cardFont, setCardFont] = useState('default');

  // objectFit matters here: with 'contain' (the app's original default),
  // the photo is letterboxed to fit inside whatever box shape is set, so
  // it rarely reaches the corners — which makes square vs. circle nearly
  // indistinguishable. Square/circle use 'cover' so the image actually
  // fills the shape edge-to-edge and the rounding is unmistakable;
  // rectangle keeps 'contain' so it still matches the original framing.
  const CARD_SHAPE_STYLE = {
    square: { aspectRatio: '1/1', borderRadius: '0.75rem', objectFit: 'cover' },
    rectangle: { aspectRatio: '11.7/14.7', borderRadius: '0.75rem', objectFit: 'contain' },
    circle: { aspectRatio: '1/1', borderRadius: '9999px', objectFit: 'cover' },
  };
  const CARD_SIZE_MAXWIDTH = { small: 220, medium: 320, large: 400 };
  // Same five swatches as the approved preview — picking one here also
  // recolors every active control in the settings panel below (pills,
  // shape boxes, badges), not just the card accent.
  const CARD_COLOR_PALETTE = {
    blue: { badge: '#1d4ed8', panelBg: '#eff6ff', panelBorder: '#bfdbfe' },
    magenta: { badge: '#be185d', panelBg: '#fdf2f8', panelBorder: '#fbcfe8' },
    purple: { badge: '#7c3aed', panelBg: '#f5f3ff', panelBorder: '#ddd6fe' },
    green: { badge: '#16a34a', panelBg: '#f0fdf4', panelBorder: '#bbf7d0' },
    orange: { badge: '#ea580c', panelBg: '#fff7ed', panelBorder: '#fed7aa' },
  };
  const accent = CARD_COLOR_PALETTE[cardColor];
  // Shared active-state style for the settings panel's own pills/boxes —
  // driven by the chosen Color swatch, same as the approved preview.
  const activeControlStyle = { borderColor: accent.badge, background: accent.panelBg, color: accent.badge };
  const CARD_FONT_STACK = {
    default: undefined,
    rounded: '"Comic Sans MS", "Segoe UI Rounded", "Trebuchet MS", sans-serif',
    serif: 'Georgia, "Times New Roman", serif',
    mono: '"Courier New", Courier, monospace',
  };
  const microbitGridClass = `grid gap-6 ${
    displayStyle === 'vertical'
      ? 'grid-cols-1 max-w-md mx-auto'
      : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3'
  }`;

  // Complete Visual — optional Stage 3, one new connected illustration
  // generated from the already-saved Microbits.
  const [completeVisualUrl, setCompleteVisualUrl] = useState(null);
  const [isGeneratingCompleteVisual, setIsGeneratingCompleteVisual] = useState(false);
  const [completeVisualError, setCompleteVisualError] = useState(null);

  const navigate = useNavigate();
  const { projectId } = useParams();
  const location = useLocation();
  const { language, t } = useLanguage();
  const { role } = useAuth();
  // Classroom Mode is a teacher-facing presentation tool (it's how
  // a teacher runs the class from the front of the room) — students
  // and anyone else logged in shouldn't see or be able to open it.
  const isTeacher = role === 'teacher';

  // ============================================================
  // OPEN FROM LIBRARY (load a previously saved AMIVI project
  // instead of running the generator again)
  // ============================================================

  // Arriving here from a classroom homework row (Classroom.jsx) carries
  // classroom-view context in route state: a student who only joined via
  // class code doesn't own this project on the main account system, so
  // the normal getLibraryProject call would 404 for them. Fetch through
  // the classroom-scoped endpoint instead whenever that context is
  // present; it's authorized by the student's own member_token and only
  // ever returns the specific project their teacher attached to this
  // exact assignment.
  const classroomView = location.state?.classroomView || null;

  useEffect(() => {
    if (!projectId) return;

    let cancelled = false;

    setIsProcessing(true);
    setError(null);
    setResult(null);
    setMcqAnswers({});

    const fetchProject = classroomView
      ? getAssignmentProject(classroomView.classCode, classroomView.assignmentId, 'amivi', classroomView.memberToken)
      : getLibraryProject(projectId);

    fetchProject
      .then((project) => {
        if (cancelled) return;
        setResult({ ...project.data, project_id: project.id });
        // Restore a previously generated Complete Visual so its
        // view/download buttons show again on reopen.
        setCompleteVisualUrl(project.data?.complete_visual_image_url || null);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err?.message || 'Unable to load this AMIVI project.');
      })
      .finally(() => {
        if (!cancelled) setIsProcessing(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  // Start back at Microbit page 1 whenever a different project's
  // results load (a fresh generation, or opening one from the
  // Library) — but not on every small in-place update (an image
  // regenerate, an edit) to the same project's result.
  useEffect(() => {
    setChunkPage(0);
  }, [result?.project_id]);

  // ============================================================
  // HELPERS
  // ============================================================

  const getMediaUrl = (path) => {
    if (!path) return '';

    if (
      path.startsWith('http://') ||
      path.startsWith('https://')
    ) {
      return path;
    }

    return `${API_URL}${path}`;
  };

  // Clicking a visual card opens its photo full-size in an in-app
  // lightbox (overlaying this page, not a separate browser tab), with
  // Next/Prev arrows so a teacher can step through every generated
  // Microbit's photo without closing and reopening each one. Opens to
  // that Microbit's absolute position in result.chunks (not its
  // position on the current page), so Next/Prev glides across every
  // page's photos in order.
  const openImageLightbox = (index) => {
    setLightboxIndex(index);
  };

  const closeLightbox = () => setLightboxIndex(null);

  const openTextLightbox = (label, text, title = null) => {
    if (!text) return;
    setTextLightbox({ label, text, title });
  };

  const closeTextLightbox = () => setTextLightbox(null);

  const showPrevImage = () => {
    const total = result?.chunks?.length || 0;
    if (!total) return;
    setLightboxIndex((i) => (i - 1 + total) % total);
  };

  const showNextImage = () => {
    const total = result?.chunks?.length || 0;
    if (!total) return;
    setLightboxIndex((i) => (i + 1) % total);
  };

  // Left/Right arrow keys mirror the on-screen Prev/Next buttons;
  // Escape closes, same as clicking the backdrop or the X.
  useEffect(() => {
    if (lightboxIndex === null) return;

    const handleKeyDown = (e) => {
      if (e.key === 'ArrowRight') showNextImage();
      else if (e.key === 'ArrowLeft') showPrevImage();
      else if (e.key === 'Escape') closeLightbox();
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [lightboxIndex, result?.chunks?.length]);

  // Escape also closes the enlarged slogan/description text popup.
  useEffect(() => {
    if (!textLightbox) return;

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') closeTextLightbox();
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [textLightbox]);

  // Classroom / Present Mode — opened from either Box 1 (INTRODUCE)
  // or Box 2 (EXPLAIN) so a teacher always presents the stage they
  // were just looking at. Always starts from the first Microbit so
  // a class sees the full sequence in order.
  const openPresentMode = (stage) => {
    // Teacher-only, even if something ever calls this besides the
    // Classroom Mode buttons themselves (which are already hidden
    // from non-teachers) — belt and suspenders.
    if (!isTeacher) return;
    if (!result?.chunks?.length) return;
    setPresentMode({ stage, index: 0 });
  };

  const closePresentMode = () => setPresentMode(null);

  // Deliberately clamped, not wrapped — unlike the casual photo
  // lightbox above, Present Mode is a structured walkthrough a
  // teacher steps forward through, so it stops at the last Microbit
  // instead of silently cycling back to the first one.
  const presentNext = () => {
    setPresentMode((p) => {
      if (!p || !result?.chunks?.length) return p;
      return { ...p, index: Math.min(p.index + 1, result.chunks.length - 1) };
    });
  };

  const presentPrev = () => {
    setPresentMode((p) => {
      if (!p) return p;
      return { ...p, index: Math.max(p.index - 1, 0) };
    });
  };

  useEffect(() => {
    if (!presentMode) return;

    const handleKeyDown = (e) => {
      if (e.key === 'ArrowRight') presentNext();
      else if (e.key === 'ArrowLeft') presentPrev();
      else if (e.key === 'Escape') closePresentMode();
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [presentMode, result?.chunks?.length]);

  const handleDownload = async (url, filename) => {
    try {
      const response = await fetch(url);
      if (!response.ok) throw new Error('Network response was not ok');
      const blob = await response.blob();
      const blobUrl = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.style.display = 'none';
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(blobUrl);
      document.body.removeChild(a);
    } catch (error) {
      console.error('Download failed:', error);
      // Fallback to opening in new tab
      window.open(url, '_blank');
    }
  };

  // ============================================================
  // COPY IMAGE (3 variants) — image alone, image + slogan, or
  // image + explanation, all copied as a single flattened picture
  // onto the system clipboard. Reuses the same chunk.image_url /
  // chunk.slogan / chunk.description already generated for Box 1 /
  // Box 2 — nothing new is generated server-side for this.
  // ============================================================

  // Fetching the image first (same approach handleDownload already
  // uses above) and decoding the blob locally, rather than loading it
  // into an <img> and drawing that onto a canvas, means the canvas is
  // never "tainted" by a cross-origin source — it never touches the
  // image as a cross-origin <img>, only as bytes this page already
  // fetched itself.
  //
  // { cache: 'no-store' } matters here more than it looks: by the time
  // someone clicks a Copy button, the card's own <img> has almost
  // always already loaded this exact URL, so the browser's HTTP cache
  // holds it with an ETag. A plain fetch() of the same URL then goes
  // out as a conditional request (If-None-Match), and the backend's
  // /api/media/{id} route answers *that* with a bare 304 that — unlike
  // its normal 200 response — carries no CORS headers, so the browser
  // blocks it ("No 'Access-Control-Allow-Origin' header is present").
  // Forcing a fresh, non-conditional request sidesteps the 304 path
  // entirely and always gets the properly-CORS'd 200 response.
  const loadImageBitmap = async (url) => {
    const response = await fetch(url, { cache: 'no-store' });
    if (!response.ok) throw new Error('Network response was not ok');
    const blob = await response.blob();
    return createImageBitmap(blob);
  };

  const wrapCanvasText = (ctx, text, maxWidth) => {
    const words = String(text).split(/\s+/).filter(Boolean);
    const lines = [];
    let line = '';
    words.forEach((word) => {
      const next = line ? `${line} ${word}` : word;
      if (line && ctx.measureText(next).width > maxWidth) {
        lines.push(line);
        line = word;
      } else {
        line = next;
      }
    });
    if (line) lines.push(line);
    return lines;
  };

  // Builds the flattened PNG blob for one card. variant 'image' is the
  // photo alone, at its original pixel dimensions, re-encoded as PNG
  // (lossless, so no extra quality is lost beyond the source file's
  // own); 'slogan' and 'explanation' add a text panel underneath, sized
  // to the image's own width so text always matches the resolution of
  // the photo it's attached to.
  const composeMicrobitImageBlob = async (imageUrl, variant, { keyPoint, slogan, description, accentColor }) => {
    const bitmap = await loadImageBitmap(imageUrl);

    if (variant === 'image') {
      const canvas = document.createElement('canvas');
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      canvas.getContext('2d').drawImage(bitmap, 0, 0);
      return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
    }

    const width = bitmap.width;
    const pad = Math.max(16, Math.round(width * 0.04));
    const maxTextWidth = width - pad * 2;
    const measure = document.createElement('canvas').getContext('2d');

    const sloganSize = Math.max(20, Math.round(width * 0.042));
    const bodySize = Math.max(15, Math.round(width * 0.024));
    const lineGap = Math.round(bodySize * 0.55);

    // Each entry: { text, size, weight, italic }
    const panelLines = [];
    if (variant === 'slogan') {
      panelLines.push({ text: (slogan || keyPoint || '').toUpperCase(), size: sloganSize, weight: 800 });
    } else {
      if (keyPoint) panelLines.push({ text: keyPoint, size: sloganSize, weight: 800 });
      if (slogan) panelLines.push({ text: slogan.toUpperCase(), size: Math.round(sloganSize * 0.62), weight: 700 });
      measure.font = `500 ${bodySize}px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;
      const explanationText = description || 'Explanation not available for this Microbit.';
      wrapCanvasText(measure, explanationText, maxTextWidth).forEach((text) => {
        panelLines.push({ text, size: bodySize, weight: 500, italic: !description });
      });
    }

    const accentBarHeight = Math.max(4, Math.round(width * 0.006));
    let panelHeight = pad * 2 + accentBarHeight;
    panelLines.forEach((l, i) => { panelHeight += l.size + (i > 0 ? lineGap : 0); });

    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = bitmap.height + panelHeight;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(bitmap, 0, 0);
    ctx.fillStyle = accentColor || '#1d4ed8';
    ctx.fillRect(0, bitmap.height, canvas.width, accentBarHeight);

    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    let y = bitmap.height + accentBarHeight + pad;
    panelLines.forEach((l) => {
      ctx.fillStyle = '#0f172a';
      ctx.font = `${l.italic ? 'italic ' : ''}${l.weight} ${l.size}px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;
      ctx.fillText(l.text, canvas.width / 2, y, maxTextWidth);
      y += l.size + lineGap;
    });

    return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
  };

  const setCardCopyStatus = (chunkId, variant, status) => {
    setCardCopyState((prev) => ({
      ...prev,
      [chunkId]: { ...prev[chunkId], [variant]: status },
    }));
    // Clear back to the idle icon/label a couple seconds after any
    // success or error, same timing convention as the "Copied" class
    // code buttons elsewhere in the app.
    if (status === 'success' || status === 'error') {
      window.setTimeout(() => {
        setCardCopyState((prev) => {
          if (prev[chunkId]?.[variant] !== status) return prev; // a newer click already overwrote this
          const nextForChunk = { ...prev[chunkId] };
          delete nextForChunk[variant];
          return { ...prev, [chunkId]: nextForChunk };
        });
      }, 2000);
    }
  };

  const handleCopyCard = async (chunk, variant) => {
    const chunkId = chunk.chunk_id;
    setCardCopyStatus(chunkId, variant, 'loading');
    try {
      if (!navigator.clipboard || typeof window.ClipboardItem === 'undefined') {
        throw new Error('clipboard-unsupported');
      }
      const blob = await composeMicrobitImageBlob(getMediaUrl(chunk.image_url), variant, {
        keyPoint: chunk.key_point || chunk.text,
        slogan: chunk.slogan,
        description: chunk.description,
        accentColor: CARD_COLOR_PALETTE[cardColor]?.badge,
      });
      if (!blob) throw new Error('could not render image');
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
      setCardCopyStatus(chunkId, variant, 'success');
    } catch (err) {
      // Most common real-world cause here is the browser or OS denying
      // clipboard-write permission, or an older browser lacking
      // ClipboardItem entirely — either way there's nothing more this
      // page can do about it, so just surface the failure.
      console.error('AMIVI copy-to-clipboard failed:', err);
      setCardCopyStatus(chunkId, variant, 'error');
    }
  };

  const resetAmivi = () => {
    setResult(null);
    setTextInput('');
    setVideoUrl('');
    setWebUrlInput('');
    setError(null);
    setMcqAnswers({});
    setCompleteVisualUrl(null);
    setIsGeneratingCompleteVisual(false);
    setCompleteVisualError(null);
    setChunkPage(0);
  };

  // ============================================================
  // COMPLETE VISUAL — optional Stage 3. One new connected
  // illustration built from the already-generated Microbits.
  // ============================================================

  const handleGenerateCompleteVisual = async () => {
    if (!result?.project_id) return;

    setIsGeneratingCompleteVisual(true);
    setCompleteVisualError(null);

    try {
      const data = await generateAmiviCompleteVisual(result.project_id, language);
      setCompleteVisualUrl(data?.image_url || null);
    } catch (err) {
      console.error('AMIVI Complete Visual error:', err);
      setCompleteVisualError('Could not generate the Complete Visual.');
    } finally {
      setIsGeneratingCompleteVisual(false);
    }
  };

  const toggleChunkSelection = (chunkId) => {
    setSelectedChunks(prev => {
      const next = new Set(prev);
      if (next.has(chunkId)) next.delete(chunkId);
      else next.add(chunkId);
      return next;
    });
  };

  const toggleSelectAll = () => {
    if (!result?.chunks) return;
    if (selectedChunks.size === result.chunks.length) {
      setSelectedChunks(new Set());
    } else {
      setSelectedChunks(new Set(result.chunks.map(c => c.chunk_id)));
    }
  };

  // Microbit paging for Box 1 / Box 2 — 6 per page (3 per row, 2
  // rows); a 7th Microbit starts page 2, and so on. Select All /
  // Deselect All still applies to every Microbit, not just the
  // current page.
  const totalChunkPages = result?.chunks?.length
    ? Math.ceil(result.chunks.length / CHUNKS_PER_PAGE)
    : 0;

  const pagedChunks = result?.chunks
    ? result.chunks.slice(
        chunkPage * CHUNKS_PER_PAGE,
        chunkPage * CHUNKS_PER_PAGE + CHUNKS_PER_PAGE
      )
    : [];

  const goToChunkPage = (page) => {
    setChunkPage(
      Math.max(0, Math.min(page, totalChunkPages - 1))
    );
  };

  // ============================================================
  // GENERATE AMIVI
  // ============================================================

  const handleGenerate = async () => {
    const text = textInput.trim();
    const url = videoUrl.trim();

    // Require either text or video URL
    if (!text && !url) {
      setError(
        'Please paste learning material or enter a video URL.'
      );
      return;
    }

    setIsProcessing(true);
    setError(null);
    setResult(null);

    try {
      const data = await generateAmivi(
        text,
        language,
        false,
        url || null
      );

      setResult(data);

    } catch (err) {
      console.error(
        'AMIVI generation error:',
        err
      );

      setError(
        err?.message ||
          'Failed to generate AMIVI content.'
      );

    } finally {
      setIsProcessing(false);
    }
  };

  const handleRegenerate = async (chunk, slot = 1) => {
    const key = `${chunk.chunk_id}:${slot}`;
    setRegeneratingKey(key);
    try {
      // Slot 2 regenerates from the chunk's second ("alternate
      // angle") image prompt instead of its primary one.
      const chunkForRequest =
        slot === 2
          ? { ...chunk, image_prompt: chunk.image_prompt_2 || chunk.slogan || chunk.text }
          : chunk;

      const data = await regenerateAmiviImage(chunkForRequest, language, result?.project_id);

      // Update result state with new image
      setResult(prev => ({
        ...prev,
        chunks: prev.chunks.map(c => {
          if (c.chunk_id !== chunk.chunk_id) return c;

          return slot === 2
            ? { ...c, image2_id: data.image_id, image2_url: data.image_url }
            : { ...c, image_id: data.image_id, image_url: data.image_url };
        })
      }));
    } catch (err) {
      console.error('Regenerate image error:', err);
      alert('Failed to regenerate image.');
    } finally {
      setRegeneratingKey(null);
    }
  };

  // ============================================================
  // VIDEO (build the narrated lesson video on demand, from the
  // already-generated chunks — Photo Story's old slot on this page;
  // Photo Story itself now lives in AMICO, sourced from an AMIVI
  // lesson there)
  // ============================================================

  const handleGenerateVideo = async () => {
    if (!result?.project_id) return;

    setIsGeneratingVideo(true);
    setVideoError(null);

    try {
      const data = await generateAmiviVideo(result.project_id);

      setResult(prev => ({
        ...prev,
        video_id: data.video_id,
        video_url: data.video_url,
      }));
    } catch (err) {
      console.error('Video generation error:', err);
      setVideoError(err?.message || 'Failed to generate the video.');
    } finally {
      setIsGeneratingVideo(false);
    }
  };

  const handleEditSubmit = async (e) => {
    e.preventDefault();
    if (!editingChunk) return;
    
    setProcessingChunkId(editingChunk.chunk_id);
    const chunkToEdit = editingChunk;
    setEditingChunk(null); // close modal immediately
    
    try {
      const data = await editAmiviChunk(chunkToEdit, language, result?.project_id);
      
      // Update result state with edited text and new audio
      setResult(prev => ({
        ...prev,
        chunks: prev.chunks.map(c => 
          c.chunk_id === chunkToEdit.chunk_id 
            ? { 
                ...c, 
                text: chunkToEdit.text, 
                slogan: chunkToEdit.slogan, 
                description: chunkToEdit.description,
                audio_id: data.audio_id,
                audio_url: data.audio_url
              } 
            : c
        )
      }));
    } catch (err) {
      console.error('Edit chunk error:', err);
      alert('Failed to update chunk.');
    } finally {
      setProcessingChunkId(null);
    }
  };

  // ============================================================
  // FILE UPLOAD / EXTRACTION
  // ============================================================

  const handleUpload = async (file) => {
    if (!file) return;

    setError(null);
    setIsUploadingFile(true);

    try {
      const formData = new FormData();

      formData.append('file', file);

      const response = await fetch(
        `${API_URL}/api/amivi/extract`,
        {
          method: 'POST',
          headers: { ...authHeaders() },
          body: formData,
        }
      );

      if (!response.ok) {
        const message = await response.text();

        throw new Error(
          message ||
            'Failed to extract content from file.'
        );
      }

      const data = await response.json();

      setTextInput(data?.text || '');

      // If file is uploaded, clear video URL
      setVideoUrl('');

    } catch (err) {
      console.error(
        'File extraction error:',
        err
      );

      setError(
        err?.message ||
          'Failed to extract content from file.'
      );
    } finally {
      setIsUploadingFile(false);
    }
  };

  // UPLOADS box, option 2: paste a website URL — mirrors
  // handleUpload above, just sourced from a pasted link instead
  // of an uploaded file. AMIVI opens the link server-side,
  // extracts its educational content, and fills textInput with
  // it, exactly like a file upload would.
  const handleUrlExtract = async () => {
    const url = webUrlInput.trim();

    if (!url) return;

    setError(null);
    setIsExtractingUrl(true);

    try {
      const response = await fetch(
        `${API_URL}/api/amivi/extract_url`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...authHeaders(),
          },
          body: JSON.stringify({
            url,
            language,
          }),
        }
      );

      if (!response.ok) {
        const message = await response.text();

        throw new Error(
          message ||
            'Failed to extract content from that URL.'
        );
      }

      const data = await response.json();

      setTextInput(data?.text || '');

    } catch (err) {
      console.error(
        'URL extraction error:',
        err
      );

      setError(
        err?.message ||
          'Failed to extract content from that URL.'
      );
    } finally {
      setIsExtractingUrl(false);
    }
  };

  // ============================================================
  // RENDER
  // ============================================================

  // "Back" doesn't have one fixed destination — editing a saved
  // project goes back to the Library it was opened from, while a
  // fresh/new lesson goes back to Explore (where AMIVI is reached
  // from). Everything else here is a normal fixed route, same set
  // as the main navbar's links, so this one dropdown can replace
  // both of the separate "Back" / "Back to Home" buttons that used
  // to sit side by side above the page.
  const whereToGoOptions = [
    { value: projectId ? '/library' : '/explore', label: projectId ? t('Back to Library') : t('Back') },
    { value: '/', label: t('Back to Home') },
    { value: '/dashboard', label: t('Dashboard') },
    { value: '/introduction', label: t('Introduction') },
    { value: '/explore', label: t('Explore') },
    { value: '/how-we-do-it', label: t('How We Do It') },
    { value: '/vlq-vision', label: t('VLQ - VISION') },
    { value: '/courses', label: t('Essential Learning') },
    { value: '/tutorials', label: t('Video Tutorials') },
    { value: '/plans', label: t('Plans') },
  ];

  return (
    <div className="space-y-8 py-6 px-3 sm:px-5 -mx-3 sm:-mx-5 rounded-3xl bg-gradient-to-br from-blue-50 via-white to-purple-50 animate-in fade-in slide-in-from-bottom-4 duration-500">

      <div className="flex items-center gap-2">
        <Compass className="w-4 h-4 text-black flex-shrink-0" />
        <select
          value=""
          onChange={(e) => { if (e.target.value) navigate(e.target.value); }}
          aria-label={t('Where to go')}
          className="text-base font-bold text-black bg-transparent border-2 border-slate-200 rounded-xl px-3 py-2 hover:border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-200 cursor-pointer"
        >
          <option value="">{t('Where to go?')}</option>
          {whereToGoOptions.map((opt) => (
            <option key={opt.value + opt.label} value={opt.value}>{opt.label}</option>
          ))}
        </select>
      </div>

      {/* ======================================================
          JOURNEY STRIP — the 5-panel "So much information... /
          1/4 AMIVI creates the learning chunks / 2/4 AMICO puts
          them in order / 3/4 AMICO turns the ordered chunks into
          a story / 4/4 Learner understands and remembers!" comic
          strip, shown as supplied — a single wide image so its
          speech bubbles, captions and layout render exactly as
          designed rather than being rebuilt in code.
      ======================================================= */}

      <div className="rounded-2xl overflow-hidden border border-slate-200 shadow-sm">
        <img
          src="/amivi-journey/amivi-journey-strip.webp"
          alt="The AMIVI-AMICO learning journey: a learner overwhelmed by information, AMIVI breaking it into learning chunks (seed, stem, leaf, flower), AMICO putting them in order, AMICO turning them into 'The Journey of a Plant' story, and the learner understanding and remembering."
          className="w-full h-auto block"
        />
      </div>

      {/* ======================================================
          HEADER
      ======================================================= */}

      <div className="rounded-2xl overflow-hidden border border-slate-200 shadow-sm bg-gradient-to-br from-blue-50 via-white to-purple-50">

        <div className="p-6 sm:p-10">

          <div className="flex flex-col sm:flex-row items-start gap-6">

            <img
              src="/ecosystems/amivi-logo-badge.png"
              alt="AMIVI — turn complexity into clarity"
              className="w-24 h-24 sm:w-32 sm:h-32 object-contain flex-shrink-0 mx-auto sm:mx-0"
            />

            <div className="flex-1 min-w-0">

              <div className="text-xl sm:text-2xl font-extrabold mb-2" style={{ color: '#991b1b' }}>
                AMIVI
              </div>

              <p className="text-black font-bold max-w-xl text-lg">
                AMIVI&ndash;AMICO Ecosystems: Flightpath to the continuous learning journey.
              </p>
              <p className="text-black max-w-xl text-lg mt-2">
                <span className="font-bold">AMIVI &rarr; turns complex information into clear visual learning.</span>
                <br />
                AMICO &rarr; transforms that learning into creative engagement.
              </p>
              <div className="flex flex-col sm:flex-row items-center sm:items-stretch gap-2 sm:gap-3 mt-4">
                <div className="px-4 py-2 bg-slate-200 rounded-xl shadow-sm border border-slate-300 font-bold text-black">Complexity</div>
                <ArrowRight className="w-5 h-5 text-black rotate-90 sm:rotate-0 self-center flex-shrink-0" />
                <div className="px-4 py-2 bg-blue-100 rounded-xl shadow-sm border border-blue-200 font-bold text-black">Clarity</div>
                <ArrowRight className="w-5 h-5 text-black rotate-90 sm:rotate-0 self-center flex-shrink-0" />
                <div className="px-4 py-2 bg-pink-100 rounded-xl shadow-sm border border-pink-200 font-bold text-black">Creativity</div>
                <ArrowRight className="w-5 h-5 text-black rotate-90 sm:rotate-0 self-center flex-shrink-0" />
                <div className="px-4 py-2 bg-purple-600 rounded-xl shadow-sm border border-purple-600 font-bold text-white">Mastery</div>
              </div>

            </div>

          </div>

        </div>

      </div>

      {/* ======================================================
          RECENT AMIVI LESSONS — quick access to anything already
          generated, without a trip through the Library.
      ======================================================= */}

      <RecentProjectsDropdown
        projectType="amivi"
        basePath="/amivi"
        label={t('Your Recent AMIVI Lessons')}
        emptyLabel={t("You haven't created any AMIVI lessons yet.")}
      />

      {/* ======================================================
          INSERT SUBJECT  +  UPLOAD FILE / PROMPT TYPE
      ======================================================= */}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">

        {/* INSERT SUBJECT — heading/paragraph text, video option, other, generate */}

        <div className="bg-gradient-to-br from-blue-50/70 via-white to-white rounded-2xl border border-blue-100 border-t-4 border-t-blue-400 shadow-sm p-6 sm:p-8 flex flex-col">

          <div className="flex items-center gap-3 mb-2">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-cyan-500 flex items-center justify-center flex-shrink-0 shadow-sm">
              <FileText className="w-5 h-5 text-white" />
            </div>
            <h2 className="text-2xl font-bold text-black">
              Insert Subject
            </h2>
          </div>

          <p className="text-black font-medium mb-6 text-lg">
            Add a heading or paragraph of your learning material below.
          </p>

          <textarea
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            readOnly={isProcessing || !!result}
            placeholder={t(
              'Paste your educational text here... AMIVI will break it into the key points the subject naturally calls for, each with its own picture.'
            )}
            className={`w-full flex-1 min-h-[220px] p-5 bg-blue-50/60 border border-blue-200 rounded-2xl text-black font-medium resize-none focus:ring-4 focus:ring-blue-100 focus:border-blue-400 focus:outline-none mb-5 text-xl transition-all ${(isProcessing || !!result) ? 'bg-blue-100/70 cursor-not-allowed' : ''}`}
          />

          {!isProcessing && !result && (
            <>
              <button
                onClick={handleGenerate}
                disabled={
                  !textInput.trim() &&
                  !videoUrl.trim()
                }
                className="w-full py-4 bg-green-600 hover:bg-green-700 disabled:opacity-50 disabled:cursor-not-allowed text-white font-extrabold uppercase tracking-wide rounded-2xl transition-all text-lg hover:-translate-y-0.5 flex items-center justify-center gap-3 shadow-sm"
              >

                <Sparkles className="w-5 h-5" />

                {t('Generate')}

              </button>

              {error && (
                <p className="text-red-500 mt-4 font-bold text-center whitespace-pre-wrap">
                  {error}
                </p>
              )}

            </>
          )}

          {result && !isProcessing && (
            <p className="text-lg text-black font-bold text-center mt-auto pt-2">
              ✅ Done! Click "Create Again" below to make another.
            </p>
          )}

        </div>


        {/* UPLOADS (document or website URL)  +  PROMPT TYPE */}

        <div className="bg-gradient-to-br from-indigo-50/70 via-white to-white rounded-2xl border border-indigo-100 border-t-4 border-t-indigo-400 shadow-sm p-6 sm:p-8 flex flex-col">

          <div className="flex items-center gap-3 mb-2">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-purple-500 flex items-center justify-center flex-shrink-0 shadow-sm">
              <UploadCloud className="w-5 h-5 text-white" />
            </div>
            <h2 className="text-2xl font-bold text-black">
              {t('Uploads')}
            </h2>
          </div>

          <p className="text-black font-medium mb-6 text-lg">
            {t('Upload a document, or paste a website URL — either fills in your subject automatically.')}
          </p>

          {!isProcessing && !result ? (
            <>
              <p className="text-sm font-extrabold uppercase tracking-wide text-black mb-2">
                {t('1. Upload a document')}
              </p>
              <div
                className={`bg-cyan-50 border-2 border-dashed border-cyan-200 rounded-2xl p-6 mb-2 flex flex-col justify-center transition-opacity ${
                  isExtractingUrl ? 'opacity-50 pointer-events-none' : ''
                }`}
              >
                <FileUpload
                  accept=".pdf,.docx,.txt"
                  onUpload={handleUpload}
                />
                <p className="text-base text-black font-semibold mt-3 text-center">
                  {t('Supported formats: PDF · DOCX · TXT')}
                </p>
              </div>

              {/* Real status for the file upload — FileUpload's own
                  progress bar is a fixed-length animation, not tied
                  to this actual network request, so its "Upload
                  complete" checkmark can show well before (or
                  regardless of whether) extraction has actually
                  finished. This line reflects the real request. */}
              {isUploadingFile && (
                <p className="flex items-center gap-2 text-base font-semibold text-black mb-3">
                  <Loader2 className="w-4 h-4 animate-spin flex-shrink-0" />
                  {t('Reading your file and extracting the text…')}
                </p>
              )}

              <div className="flex items-center gap-3 mb-5 mt-3">
                <div className="flex-1 h-px bg-indigo-100" />
                <span className="text-sm font-extrabold uppercase tracking-wide text-black">{t('or')}</span>
                <div className="flex-1 h-px bg-indigo-100" />
              </div>

              <p className="text-sm font-extrabold uppercase tracking-wide text-black mb-2">
                {t('2. Paste a website URL')}
              </p>
              <div
                className={`bg-cyan-50 border-2 border-dashed border-cyan-200 rounded-2xl p-5 mb-3 transition-opacity ${
                  isUploadingFile ? 'opacity-50 pointer-events-none' : ''
                }`}
              >
                <p className="text-base text-black font-semibold mb-3">
                  {t('Paste a link to an article with educational material (e.g. a Wikipedia page) and AMIVI will pull out the key content for you.')}
                </p>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="url"
                    value={webUrlInput}
                    onChange={(e) => setWebUrlInput(e.target.value)}
                    placeholder="https://en.wikipedia.org/wiki/Water_cycle"
                    disabled={isExtractingUrl || isUploadingFile}
                    className="flex-1 px-4 py-3 bg-white border border-cyan-200 rounded-xl text-black font-medium focus:ring-4 focus:ring-cyan-100 focus:border-cyan-400 focus:outline-none disabled:opacity-60"
                  />
                  <button
                    type="button"
                    onClick={handleUrlExtract}
                    disabled={!webUrlInput.trim() || isExtractingUrl || isUploadingFile}
                    className="px-5 py-3 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed text-white font-bold rounded-xl flex items-center justify-center gap-2 transition-colors whitespace-nowrap"
                  >
                    {isExtractingUrl ? (
                      <>
                        <Loader2 className="w-4 h-4 animate-spin" />
                        {t('Fetching...')}
                      </>
                    ) : (
                      t('Extract')
                    )}
                  </button>
                </div>
              </div>

              {/* Shown right here too (not just near Generate,
                  which can be a column away on desktop and a whole
                  scroll away on mobile) so a failed upload/extract
                  is impossible to miss right where it happened. */}
              {error && (
                <p className="text-red-600 font-bold text-base mb-3 whitespace-pre-wrap">
                  {error}
                </p>
              )}
            </>
          ) : (
            <div className="bg-cyan-50/50 border-2 border-dashed border-cyan-100 rounded-2xl p-6 mb-6 flex-1 flex items-center justify-center text-black font-bold text-center">
              {t('Uploads locked while generating')}
            </div>
          )}

          {/* PROMPT TYPE */}

          <div className="bg-white border-2 border-indigo-100 rounded-2xl p-5 sm:p-6">

            <div className="flex items-center justify-center gap-2 mb-1">
              <Sparkles className="w-4 h-4 text-indigo-500" />
              <p className="text-center text-base font-extrabold uppercase tracking-widest text-black">
                Prompt Type
              </p>
            </div>
            <p className="text-center text-base font-semibold text-black mb-5">
              System / User
            </p>

            <div className="space-y-3">
              {[
                {
                  n: 1,
                  name: 'INTRODUCE',
                  description: 'Create individual visual Microbits with key points, images and short slogans.',
                },
                {
                  n: 2,
                  name: 'AMIVI EXPLAIN',
                  description: 'Automatically explains each Microbit using its own key point and slogan — no extra step needed.',
                },
              ].map((p) => (
                <div key={p.n} className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-4">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="w-6 h-6 rounded-full bg-indigo-600 text-white text-sm font-extrabold flex items-center justify-center flex-shrink-0">
                      {p.n}
                    </span>
                    <span className="text-lg font-extrabold text-black">{p.name}</span>
                    <span className="text-sm font-bold uppercase tracking-wide text-black bg-white border border-indigo-200 rounded-full px-2 py-0.5">
                      System Generated
                    </span>
                  </div>
                  <p className="text-base font-semibold text-black pl-8 leading-relaxed">
                    {p.description}
                  </p>
                </div>
              ))}
            </div>

          </div>

        </div>

      </div>


      {/* ======================================================
          AMIVI ACTIONS — GENERATIONS + DISPLAYS
          "Generations" (how much detail each Microbit card shows)
          and "Displays" (layout/shape/size/color/font). Purely a
          display preference for Box 1 / Box 2 below — it never
          changes what AMIVI generated. Always visible, even before
          you generate anything, so it's never hidden behind a step.
      ======================================================= */}

      <div className="grid grid-cols-1">

          {/* Displays */}
          <div
            className="rounded-2xl border-2 shadow-sm p-5 sm:p-6 border-t-4 transition-colors"
            style={{ background: `linear-gradient(to bottom right, ${accent.panelBg}, #ffffff 60%)`, borderColor: accent.panelBorder, borderTopColor: accent.badge }}
          >
            <p className="text-base font-extrabold uppercase tracking-wide text-black mb-1">{t('Displays')}</p>
            <p className="text-sm text-black font-semibold mb-4">
              {t('Layout & styling of the generated cards')}
            </p>

            <div className="space-y-4">

              <div>
                <p className="text-sm font-bold text-black mb-2">{t('Display style')}</p>
                <div className="flex flex-wrap gap-2">
                  {[
                    { key: 'horizontal', label: t('Horizontal (3/row)'), Icon: LayoutGrid },
                    { key: 'vertical', label: t('Vertical'), Icon: List },
                  ].map(({ key, label, Icon }) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setDisplayStyle(key)}
                      className="px-4 py-2 rounded-xl text-sm font-bold border-2 flex items-center gap-2 transition-colors text-black hover:border-slate-300"
                      style={displayStyle === key ? activeControlStyle : { borderColor: '#e2e8f0' }}
                    >
                      <Icon size={16} /> {label}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <p className="text-sm font-bold text-black mb-2">{t('Shape')}</p>
                <div className="flex gap-2">
                  {[
                    { key: 'square', label: t('Square') },
                    { key: 'rectangle', label: t('Rectangle') },
                    { key: 'circle', label: t('Circle') },
                  ].map(({ key: shape, label }) => (
                    <button
                      key={shape}
                      type="button"
                      onClick={() => setCardShape(shape)}
                      className="flex-1 flex flex-col items-center gap-1.5 py-2.5 border-2 transition-colors rounded-xl hover:border-slate-300"
                      style={cardShape === shape ? activeControlStyle : { borderColor: '#e2e8f0' }}
                    >
                      <span
                        className={`block bg-slate-400 ${shape === 'circle' ? 'w-6 h-6 rounded-full' : shape === 'square' ? 'w-6 h-6 rounded-sm' : 'w-5 h-7 rounded-sm'}`}
                      />
                      <span className="text-xs font-bold" style={{ color: cardShape === shape ? accent.badge : '#000000' }}>{label}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <p className="text-sm font-bold text-black mb-2">{t('Size')}</p>
                <div className="flex gap-2">
                  {['small', 'medium', 'large'].map((size) => (
                    <button
                      key={size}
                      type="button"
                      onClick={() => setCardSize(size)}
                      className="px-3 py-2 rounded-xl text-sm font-bold border-2 capitalize transition-colors text-black hover:border-slate-300"
                      style={cardSize === size ? activeControlStyle : { borderColor: '#e2e8f0' }}
                    >
                      {size}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <p className="text-sm font-bold text-black mb-2">{t('Color')}</p>
                <div className="flex gap-2">
                  {Object.entries(CARD_COLOR_PALETTE).map(([key, pal]) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setCardColor(key)}
                      title={key}
                      className="w-8 h-8 rounded-full"
                      style={{
                        background: pal.badge,
                        boxShadow: cardColor === key ? '0 0 0 2px #fff, 0 0 0 4px #0f172a' : 'none',
                      }}
                    />
                  ))}
                </div>
              </div>

              <div>
                <p className="text-sm font-bold text-black mb-2">{t('Text font')}</p>
                <select
                  value={cardFont}
                  onChange={(e) => setCardFont(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border-2 border-slate-200 text-black font-bold text-sm"
                >
                  <option value="default">{t('Modern (default)')}</option>
                </select>
              </div>

            </div>
          </div>

      </div>

      {/* ======================================================
          SUBJECT HEADING / TITLE — the short subject title AMIVI
          generates alongside the Key Points (e.g. "Photosynthesis"),
          plus a one-sentence subject_description it also generates
          automatically in the same request (e.g. "Photosynthesis is
          the process by which green plants transform light energy
          into chemical energy."). Both are generated, never typed in
          manually — there is no "insert heading" control here.
          Sits directly above Box 1 so the subject is identified at a
          glance right before the cards; not shown before generation.
      ======================================================= */}

      {result?.title && (
        <div className="relative bg-gradient-to-br from-indigo-50 via-white to-white rounded-2xl border border-indigo-200 shadow-sm p-6 sm:p-8 text-center">
          <button
            type="button"
            onClick={resetAmivi}
            className="absolute top-4 right-4 sm:top-6 sm:right-6 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white font-bold rounded-xl flex items-center gap-2 transition-colors shadow-sm text-sm sm:text-base"
          >
            <RefreshCw size={16} />
            {t('Create Again')}
          </button>
          <div
            className="inline-flex items-center gap-2 px-5 py-2 rounded-full text-base sm:text-lg font-bold uppercase tracking-[0.25em] mb-3 text-black"
            style={{ background: '#eef2ff', border: '1px solid #c7d2fe' }}
          >
            {t('Subject Heading / Title')}
          </div>
          <h2 className="text-4xl sm:text-5xl font-extrabold text-black">{result.title}</h2>
          {result.subject_description && (
            <div className="mt-4 mx-auto max-w-2xl bg-slate-50 border border-slate-200 rounded-xl px-5 py-4">
              <p className="text-black font-bold text-lg sm:text-xl">{result.subject_description}</p>
            </div>
          )}
        </div>
      )}

      {/* ======================================================
          BOX 1 — INTRODUCE (Image + Key Point + Slogan)
          Never replaced or overwritten by EXPLAIN below.
      ======================================================= */}

      <div className="bg-gradient-to-br from-slate-50 via-white to-white rounded-2xl border border-slate-200 shadow-sm p-6 sm:p-8">

        <div className="text-center mb-8">
          <div className="inline-flex items-center gap-2 px-5 py-2 rounded-full text-base sm:text-lg font-bold uppercase tracking-[0.25em] mb-3 text-black" style={{ background: '#fffbeb', border: '1px solid #fde68a' }}>
            {t('Box 1 · INTRODUCE')}
          </div>
          <h2 className="text-4xl sm:text-5xl font-extrabold text-black mb-2">Image</h2>
          <p className="text-black font-semibold text-xl sm:text-2xl">
            {isProcessing
              ? 'Sit tight — your images are being generated.'
              : result
              ? 'Your images are ready!'
              : 'Your images appear here'}
          </p>
          {!isProcessing && !result && (
            <p className="text-base font-bold uppercase tracking-widest text-black mt-1">
              Example: Prompt 1
            </p>
          )}
        </div>

        {isProcessing ? (
          <div className="py-10 flex items-center justify-center">
            <ProcessingAnimation title={`✨ ${t('Generating Images')}...`} />
          </div>
        ) : result && (result.chunks?.length > 0 || result.video_url) ? (
          <div className="flex flex-col w-full">

            {result.chunks?.length > 0 && (
              <>
                <div className="flex items-center justify-between mb-4 px-2 flex-wrap gap-2">
                  <p className="text-black font-bold text-lg">Select cards to use below:</p>
                  <div className="flex items-center gap-2">
                  {isTeacher && (
                    <button
                      type="button"
                      onClick={() => openPresentMode('introduce')}
                      className="px-3 py-1.5 bg-red-600 hover:bg-red-700 text-white text-base font-bold rounded-lg flex items-center gap-2 transition-colors"
                    >
                      <Maximize size={16} />
                      {t('Classroom Mode')}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={toggleSelectAll}
                    className="px-3 py-1.5 bg-white border-2 border-indigo-200 text-black text-base font-bold rounded-lg hover:bg-indigo-50 transition-colors"
                  >
                    {selectedChunks.size === result.chunks.length ? 'Deselect All' : 'Select All'}
                  </button>
                  </div>
                </div>

                <div className={microbitGridClass}>
                  {pagedChunks.map((chunk, pageIndex) => {
                    const index = chunkPage * CHUNKS_PER_PAGE + pageIndex;
                    return (
                    <div
                      key={chunk.chunk_id || index}
                      className={`bg-white rounded-2xl border-2 shadow-sm relative flex flex-col overflow-hidden ${
                        selectedChunks.has(chunk.chunk_id) ? 'ring-2 ring-indigo-100' : 'hover:border-indigo-300'
                      }`}
                      style={{
                        maxWidth: CARD_SIZE_MAXWIDTH[cardSize],
                        width: '100%',
                        margin: '0 auto',
                        borderColor: CARD_COLOR_PALETTE[cardColor].badge,
                        fontFamily: CARD_FONT_STACK[cardFont],
                      }}
                    >
                      <div className="absolute top-3 left-3 z-20">
                        <div
                          onClick={(e) => { e.stopPropagation(); toggleChunkSelection(chunk.chunk_id); }}
                          className={`w-7 h-7 rounded-lg border-2 flex items-center justify-center cursor-pointer shadow-sm transition-colors ${
                            selectedChunks.has(chunk.chunk_id) ? 'bg-indigo-500 border-indigo-500' : 'bg-white border-gray-300'
                          }`}
                        >
                          {selectedChunks.has(chunk.chunk_id) && <CheckCircle2 className="w-5 h-5 text-white" />}
                        </div>
                      </div>

                      <div className="relative bg-gray-100">
                        <div
                          className="absolute -bottom-2 -left-2 z-20 w-10 h-10 text-white font-extrabold flex items-center justify-center shadow-md drop-shadow-md"
                          style={{
                            background: CARD_COLOR_PALETTE[cardColor].badge,
                            clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)',
                          }}
                        >
                          {index + 1}
                        </div>
                        <img
                          src={getMediaUrl(chunk.image_url)}
                          alt={chunk.text || `Chunk ${index + 1}`}
                          loading="lazy"
                          className="w-full object-contain cursor-pointer"
                          style={{
                            aspectRatio: CARD_SHAPE_STYLE[cardShape].aspectRatio,
                            borderRadius: CARD_SHAPE_STYLE[cardShape].borderRadius,
                            objectFit: CARD_SHAPE_STYLE[cardShape].objectFit,
                          }}
                          onClick={() => openImageLightbox(index)}
                        />
                      </div>
                      <div
                        className="p-4 flex-1 flex flex-col items-center justify-center text-center border-t-2 gap-1 cursor-pointer rounded-b-2xl hover:bg-black/5 transition-colors"
                        style={{ background: CARD_COLOR_PALETTE[cardColor].panelBg, borderColor: CARD_COLOR_PALETTE[cardColor].panelBorder }}
                        onClick={() => openTextLightbox(t('Slogan'), chunk.slogan, chunk.key_point || chunk.text || `Chunk ${index + 1}`)}
                      >
                        <p className="text-2xl sm:text-3xl font-extrabold text-black leading-tight">
                          {chunk.key_point || chunk.text || `Chunk ${index + 1}`}
                        </p>
                        {chunk.slogan && (
                          <p className="text-lg sm:text-xl font-bold text-black uppercase tracking-wide">
                            {chunk.slogan}
                          </p>
                        )}
                        <CardCopyActions
                          state={cardCopyState[chunk.chunk_id]}
                          onCopy={(variant) => handleCopyCard(chunk, variant)}
                          t={t}
                        />
                      </div>
                    </div>
                    );
                  })}
                </div>

                <MicrobitPager
                  page={chunkPage}
                  totalPages={totalChunkPages}
                  onChange={goToChunkPage}
                />
              </>
            )}

            {result.video_url && (
              <div className="w-full mt-6 pt-6 border-t-2 border-indigo-100 flex flex-col items-center justify-center text-center">
                <div className="flex flex-wrap items-center justify-center gap-3">
                  <button
                    type="button"
                    onClick={() => setShowVideoModal(true)}
                    className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-slate-900 hover:bg-slate-800 text-white font-bold rounded-2xl transition-colors shadow-lg flex-1 min-w-[200px]"
                  >
                    <Video size={18} />
                    {t('Click here to see the video')}
                  </button>
                  <button
                    onClick={() => handleDownload(getMediaUrl(result.video_url), 'amivi-video.mp4')}
                    className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-indigo-100 hover:bg-indigo-200 text-black font-bold rounded-2xl transition-colors shadow-lg flex-1 min-w-[200px]"
                  >
                    <Download size={18} />
                    {t('Download')}
                  </button>
                </div>
              </div>
            )}

          </div>
        ) : (
          <div className={microbitGridClass}>
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <div
                key={n}
                className="rounded-2xl border-2 flex flex-col overflow-hidden"
                style={{
                  maxWidth: CARD_SIZE_MAXWIDTH[cardSize],
                  width: '100%',
                  margin: '0 auto',
                  borderColor: CARD_COLOR_PALETTE[cardColor].badge,
                  fontFamily: CARD_FONT_STACK[cardFont],
                }}
              >
                <div
                  className="flex items-center justify-center text-black font-extrabold text-4xl bg-gray-100"
                  style={{
                    aspectRatio: CARD_SHAPE_STYLE[cardShape].aspectRatio,
                    borderRadius: CARD_SHAPE_STYLE[cardShape].borderRadius,
                  }}
                >
                  {n}
                </div>
                <div
                  className="py-3 border-t-2 text-center"
                  style={{ background: CARD_COLOR_PALETTE[cardColor].panelBg, borderColor: CARD_COLOR_PALETTE[cardColor].panelBorder }}
                >
                  <p className="text-base font-extrabold uppercase tracking-wide text-black">Slogan</p>
                </div>
              </div>
            ))}
          </div>
        )}

      </div>

      {/* ======================================================
          BOX 2 — EXPLAIN (Same Image + Same Key Point + Same
          Slogan + Brief Explanation). A completely separate
          section — it never replaces or hides Box 1 above; both
          stay visible. Every Microbit's explanation is generated
          automatically (from its own Key Point + Slogan) as part
          of generation itself — there's no separate "AMIVI
          Explain" click any more.
      ======================================================= */}

      {result && !isProcessing && result.chunks?.length > 0 && cardGeneration !== 'slogan' && (
        <div className="bg-gradient-to-br from-amber-50/60 via-white to-white rounded-2xl border border-amber-200 shadow-sm p-6 sm:p-8">

          <div className="text-center mb-8">
            <div className="inline-flex items-center gap-2 px-5 py-2 rounded-full text-base sm:text-lg font-bold uppercase tracking-[0.25em] mb-3 text-black" style={{ background: '#fffbeb', border: '1px solid #fde68a' }}>
              {t('Box 2 · AMIVI EXPLAIN')}
            </div>
            <h2 className="text-4xl sm:text-5xl font-extrabold text-black mb-2">{t('Understand Each Microbit')}</h2>
            <p className="text-black font-semibold text-xl sm:text-2xl">
              {t('Same image, same slogan — now explained, ready to present one at a time.')}
            </p>
            {isTeacher && (
              <button
                type="button"
                onClick={() => openPresentMode('explain')}
                className="mt-4 px-5 py-2.5 bg-red-600 hover:bg-red-700 text-white font-bold rounded-xl flex items-center gap-2 mx-auto transition-colors"
              >
                <Maximize size={18} />
                {t('Classroom Mode')}
              </button>
            )}
          </div>

          <div className={microbitGridClass}>
            {pagedChunks.map((chunk, pageIndex) => {
              const index = chunkPage * CHUNKS_PER_PAGE + pageIndex;
              return (
              <div
                key={chunk.chunk_id || index}
                className="bg-white rounded-2xl border-2 shadow-sm relative flex flex-col overflow-hidden"
                style={{
                  maxWidth: CARD_SIZE_MAXWIDTH[cardSize],
                  width: '100%',
                  margin: '0 auto',
                  borderColor: CARD_COLOR_PALETTE[cardColor].badge,
                  fontFamily: CARD_FONT_STACK[cardFont],
                }}
              >
                <div className="relative bg-gray-100">
                  <div
                    className="absolute -bottom-2 -left-2 z-20 w-10 h-10 text-white font-extrabold flex items-center justify-center shadow-md drop-shadow-md"
                    style={{
                      background: CARD_COLOR_PALETTE[cardColor].badge,
                      clipPath: 'polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%)',
                    }}
                  >
                    {index + 1}
                  </div>
                  <img
                    src={getMediaUrl(chunk.image_url)}
                    alt={chunk.text || `Chunk ${index + 1}`}
                    loading="lazy"
                    className="w-full object-contain cursor-pointer"
                    style={{
                      aspectRatio: CARD_SHAPE_STYLE[cardShape].aspectRatio,
                      borderRadius: CARD_SHAPE_STYLE[cardShape].borderRadius,
                      objectFit: CARD_SHAPE_STYLE[cardShape].objectFit,
                    }}
                    onClick={() => openImageLightbox(index)}
                  />
                </div>

                <div
                  className="p-4 flex flex-col items-center text-center border-t-2 gap-1"
                  style={{ background: CARD_COLOR_PALETTE[cardColor].panelBg, borderColor: CARD_COLOR_PALETTE[cardColor].panelBorder }}
                >
                  <div
                    className="w-full cursor-pointer rounded-xl hover:bg-black/5 transition-colors py-1"
                    onClick={() => openTextLightbox(t('Slogan'), chunk.slogan, chunk.key_point || chunk.text || `Chunk ${index + 1}`)}
                  >
                    <p className="text-2xl sm:text-3xl font-extrabold text-black leading-tight">
                      {chunk.key_point || chunk.text || `Chunk ${index + 1}`}
                    </p>
                    {chunk.slogan && (
                      <p className="text-lg sm:text-xl font-bold text-black uppercase tracking-wide">
                        {chunk.slogan}
                      </p>
                    )}
                  </div>

                  <div className="w-full mt-2">
                    {chunk.description ? (
                      <p
                        className="text-xl sm:text-2xl text-black font-medium text-left w-full bg-white border border-amber-200 rounded-xl p-3 cursor-pointer hover:bg-amber-50 hover:border-amber-400 transition-colors"
                        onClick={(e) => { e.stopPropagation(); openTextLightbox(t('Description'), chunk.description); }}
                      >
                        {chunk.description}
                      </p>
                    ) : (
                      <p className="text-lg text-black italic w-full bg-white border border-amber-100 rounded-xl p-3">
                        {t('Explanation not available for this Microbit.')}
                      </p>
                    )}
                  </div>

                  <CardCopyActions
                    state={cardCopyState[chunk.chunk_id]}
                    onCopy={(variant) => handleCopyCard(chunk, variant)}
                    t={t}
                  />
                </div>
              </div>
              );
            })}
          </div>

          <MicrobitPager
            page={chunkPage}
            totalPages={totalChunkPages}
            onChange={goToChunkPage}
          />

        </div>
      )}

      {/* ======================================================
          BOX 3 — COMPLETE VISUAL (optional)
          One new connected illustration, generated after the
          individual Microbits. Shows the relationship between
          Key Points — never a replacement for Box 1 or Box 2.
      ======================================================= */}

      {result && !isProcessing && result.chunks?.length > 0 && (
        <div className="bg-gradient-to-br from-purple-50/60 via-white to-white rounded-2xl border border-purple-200 shadow-sm p-6 sm:p-8">

          <div className="flex flex-col sm:flex-row items-center justify-between gap-4 mb-6">
            <div className="text-center sm:text-left">
              <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[14px] font-bold uppercase tracking-widest mb-2 text-black" style={{ background: '#faf5ff', border: '1px solid #e9d5ff' }}>
                {t('Optional')}
              </div>
              <h2 className="text-3xl font-extrabold text-black mb-1">{t('Complete Visual')}</h2>
              <p className="text-black font-semibold text-lg">
                {t('One connected illustration that brings every Microbit together.')}
              </p>
            </div>

            <div className="flex flex-col items-center sm:items-end gap-2 flex-shrink-0">
              <button
                type="button"
                onClick={handleGenerateCompleteVisual}
                disabled={isGeneratingCompleteVisual}
                className="px-5 py-3 bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white font-bold rounded-2xl flex items-center gap-2 transition-all"
              >
                {isGeneratingCompleteVisual ? (
                  <>
                    <Loader2 className="w-5 h-5 animate-spin" /> {t('Generating...')}
                  </>
                ) : (
                  <>
                    <Sparkles className="w-5 h-5" />
                    {completeVisualUrl ? t('Regenerate Complete Visual') : t('Generate Complete Visual')}
                  </>
                )}
              </button>
              {/* This image is actually saved automatically with the
                  project (complete_visual_image_url on the AMIVI
                  project record) — this badge just surfaces that. */}
              <button
                type="button"
                title={t('This image is saved automatically with this AMIVI lesson.')}
                className="px-3 py-1.5 bg-purple-50 text-purple-700 text-xs font-bold rounded-full flex items-center gap-1.5 border border-purple-200"
              >
                <FolderOpen className="w-3.5 h-3.5" />
                {t('Saved with this lesson')}
              </button>
            </div>
          </div>

          {completeVisualError && (
            <p className="text-red-500 font-bold text-base text-center mb-4">{completeVisualError}</p>
          )}

          {completeVisualUrl ? (
            <div className="flex flex-col items-center gap-5">
              <div className="rounded-2xl overflow-hidden border-2 border-purple-200 shadow-sm w-full">
                <img loading="lazy"
                  src={getMediaUrl(completeVisualUrl)}
                  alt={t('Complete Visual')}
                  className="w-full object-contain bg-white"
                />
              </div>
              <div className="flex flex-wrap items-center justify-center gap-3">
                <a
                  href={getMediaUrl(completeVisualUrl)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-purple-600 hover:bg-purple-700 text-white font-bold rounded-2xl transition-colors shadow-lg"
                >
                  <Sparkles size={18} />
                  {t('Click here to see the complete visual')}
                </a>
                <button
                  type="button"
                  onClick={() => handleDownload(getMediaUrl(completeVisualUrl), 'amivi-complete-visual.png')}
                  className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-indigo-100 hover:bg-indigo-200 text-black font-bold rounded-2xl transition-colors shadow-lg"
                >
                  <Download size={18} />
                  {t('Download')}
                </button>
              </div>
            </div>
          ) : (
            <div className="rounded-2xl border-2 border-dashed border-purple-200 bg-purple-50/40 py-10 flex flex-col items-center justify-center text-center gap-1">
              <p className="text-black font-bold text-lg">
                {t('Generate a single connected illustration showing how all Microbits relate.')}
              </p>
            </div>
          )}

        </div>
      )}

      {/* ======================================================
          RESULTS
      ======================================================= */}

      {result && !isProcessing && (

        <div className="space-y-8 animate-in fade-in zoom-in-95 duration-500">

          {/* SUCCESS */}

          <div className="bg-gradient-to-r from-green-500 to-teal-500 text-white rounded-2xl p-6 flex flex-col md:flex-row justify-between items-center gap-4 shadow-sm">

            <div className="flex items-center gap-4">

              <span className="text-4xl">
                🎉
              </span>

              <div>

                <p className="font-bold text-xl">
                  {t('Generation Complete!')}
                </p>

                <p className="text-green-100 font-bold">
                  Your visual micro-bits
                  {result.video_url
                    ? ' and video'
                    : ''}{' '}
                  are ready to view!
                </p>

              </div>

            </div>

            <div className="flex flex-wrap items-center justify-center gap-4">

              <button
                onClick={() => navigate('/quiz', { state: { sourceProjectId: result?.project_id, sourceTitle: result?.title } })}
                className="px-6 py-3 bg-white text-green-700 font-bold rounded-2xl hover:bg-gray-50 transition-colors flex items-center gap-2 shadow-lg"
              >
                🧩 {t('Go to Quiz')}
              </button>

            </div>

          </div>




          {/* VIDEO */}

          <div className="bg-gradient-to-br from-purple-50/60 via-white to-white rounded-2xl border border-purple-100 border-t-4 border-t-purple-300 shadow-sm p-5 sm:p-7">

            <div className="flex items-center justify-between gap-4 flex-wrap mb-5">

              <div>
                <h3 className="text-3xl font-bold text-black flex items-center gap-2">
                  🎬 {t('Video')}
                </h3>
                <p className="text-lg text-black font-semibold mt-1">
                  {t('Turn this lesson into one narrated video, built from its chunks.')}
                </p>
              </div>

              <div className="flex flex-col items-center sm:items-end gap-2">
                <button
                  type="button"
                  onClick={handleGenerateVideo}
                  disabled={isGeneratingVideo || !result?.project_id}
                  className="px-5 py-3 bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white font-bold rounded-2xl flex items-center gap-2 transition-all"
                >
                  <Video className={`w-5 h-5 ${isGeneratingVideo ? 'animate-pulse' : ''}`} />
                  {isGeneratingVideo
                    ? t('Generating...')
                    : (result?.video_url
                        ? t('Regenerate Video')
                        : t('Generate Video'))}
                </button>
                {/* The video itself saves to this device when you use
                    the Download button below — this badge just makes
                    that clear up front. */}
                <button
                  type="button"
                  title={t('This video saves to your own computer when you download it.')}
                  className="px-3 py-1.5 bg-purple-50 text-purple-700 text-xs font-bold rounded-full flex items-center gap-1.5 border border-purple-200"
                >
                  <Download className="w-3.5 h-3.5" />
                  {t('Saves to your local system')}
                </button>
              </div>

            </div>

            {videoError && (
              <p className="text-red-500 font-bold mb-4">{videoError}</p>
            )}

            {!result?.video_url && !isGeneratingVideo && !videoError && (
              <p className="text-base text-black/60 font-semibold">
                {t('Not generated yet — click Generate Video above. It uses the images and narration already on this lesson, so it only takes a moment.')}
              </p>
            )}

            {/* Shown right here, next to the button that made it —
                previously the only link to the finished video lived
                far above in the image-cards panel, so right after
                clicking Generate Video a teacher saw nothing change
                in this box and had no way to tell the video was
                actually ready, or where to go look for it. */}
            {/* Always rendered so a teacher can see where the video
                will appear; disabled until one has been generated. */}
            {(() => {
              const videoReady = !!result?.video_url && !isGeneratingVideo;

              return (
                <div className="flex flex-wrap items-center gap-3 mt-4">
                  <button
                    type="button"
                    disabled={!videoReady}
                    onClick={() => { if (videoReady) setShowVideoModal(true); }}
                    className={`inline-flex items-center justify-center gap-2 px-6 py-3 bg-slate-900 text-white font-bold rounded-2xl transition-colors shadow-lg ${
                      videoReady ? 'hover:bg-slate-800' : 'opacity-40 cursor-not-allowed'
                    }`}
                  >
                    <Video size={18} />
                    {t('Click here to see the video')}
                  </button>
                  <button
                    type="button"
                    disabled={!videoReady}
                    onClick={() => handleDownload(getMediaUrl(result.video_url), 'amivi-video.mp4')}
                    className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-indigo-100 hover:bg-indigo-200 disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-indigo-100 text-black font-bold rounded-2xl transition-colors shadow-lg"
                  >
                    <Download size={18} />
                    {t('Download')}
                  </button>
                </div>
              );
            })()}

          </div>


          {/* BOTTOM ACTIONS */}

          <div className="bg-slate-50 border border-slate-200 rounded-3xl p-6 sm:p-8 mt-8 shadow-sm">
            
            <div className="flex items-center justify-between mb-6 flex-wrap gap-4">
              <div>
                <h3 className="text-3xl font-bold text-black mb-1">What Next?</h3>
                <p className="text-black font-medium text-lg">
                  {selectedChunks.size > 0
                    ? `${selectedChunks.size} card(s) selected.`
                    : 'Select visual cards above to use them in other activities.'}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <PresentLiveButton kind="amivi" projectId={result?.project_id} />
                <button
                  type="button"
                  onClick={resetAmivi}
                  className="px-4 py-2 border-2 border-slate-300 hover:border-black text-black rounded-xl font-bold text-base flex items-center gap-2 transition-colors"
                >
                  <RefreshCw size={16} />
                  Create Again
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">

              <button
                type="button"
                className="py-4 bg-emerald-50 hover:bg-emerald-100 border-2 border-emerald-200 text-black rounded-2xl font-bold text-lg flex flex-col items-center justify-center gap-2 transition"
                onClick={() => setShowSaveModal(true)}
              >
                <CheckCircle2 size={24} className="text-emerald-500" />
                Save
              </button>

              <button
                type="button"
                className="py-4 bg-blue-50 hover:bg-blue-100 border-2 border-blue-200 text-black rounded-2xl font-bold text-lg flex flex-col items-center justify-center gap-2 transition"
                onClick={() => alert(`Sharing ${selectedChunks.size || result?.chunks?.length || 0} items...`)}
              >
                <div className="w-6 h-6 rounded-full border-2 border-current flex items-center justify-center">
                  <span className="sr-only">Share</span>
                  ↗
                </div>
                Share
              </button>

              <button
                type="button"
                onClick={() => navigate('/quiz', { state: { sourceProjectId: result?.project_id, sourceTitle: result?.title } })}
                className="py-4 bg-amber-50 hover:bg-amber-100 border-2 border-amber-200 text-black rounded-2xl font-bold text-lg flex flex-col items-center justify-center gap-2 transition"
              >
                <span className="text-2xl">🧩</span>
                Quiz
              </button>

              <button
                type="button"
                onClick={() => navigate('/amico', { state: { sourceProjectId: result.project_id, sourceTitle: result.title } })}
                disabled={!result?.project_id}
                title="Sends this completed AMIVI package (Key Points, slogans, visuals and explanations) straight to AMICO — nothing needs retyping."
                className="py-4 bg-indigo-50 hover:bg-indigo-100 border-2 border-indigo-200 text-black disabled:opacity-50 disabled:cursor-not-allowed rounded-2xl font-bold text-lg flex flex-col items-center justify-center gap-2 transition"
              >
                <span className="text-2xl">🎨</span>
                Send to AMICO
              </button>

              <button
                type="button"
                onClick={() => navigate('/analytics')}
                className="py-4 bg-purple-50 hover:bg-purple-100 border-2 border-purple-200 text-black rounded-2xl font-bold text-lg flex flex-col items-center justify-center gap-2 transition"
              >
                <span className="text-2xl">📈</span>
                Analytics
              </button>

            </div>

          </div>

        </div>

      )}


      {/* ======================================================
          EDIT MODAL
      ======================================================= */}
      {editingChunk && (
        <div className="fixed inset-0 z-[9999] bg-black/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl p-6 w-full max-w-2xl shadow-lg">
            <h2 className="text-3xl font-bold text-black mb-4">Edit Micro-Bit</h2>
            <form onSubmit={handleEditSubmit} className="space-y-4">
              <div>
                <label className="block text-lg font-bold text-black mb-1">Text / Key Point</label>
                <textarea
                  value={editingChunk.text || ''}
                  onChange={(e) => setEditingChunk({...editingChunk, text: e.target.value})}
                  className="w-full p-3 border-2 border-gray-200 rounded-xl text-black text-lg"
                  rows={2}
                />
              </div>
              <div>
                <label className="block text-lg font-bold text-black mb-1">Slogan (Optional)</label>
                <input
                  type="text"
                  value={editingChunk.slogan || ''}
                  onChange={(e) => setEditingChunk({...editingChunk, slogan: e.target.value})}
                  className="w-full p-3 border-2 border-gray-200 rounded-xl text-black text-lg"
                />
              </div>
              <div>
                <label className="block text-lg font-bold text-black mb-1">Description (Optional)</label>
                <textarea
                  value={editingChunk.description || ''}
                  onChange={(e) => setEditingChunk({...editingChunk, description: e.target.value})}
                  className="w-full p-3 border-2 border-gray-200 rounded-xl text-black text-lg"
                  rows={3}
                />
              </div>
              <div className="flex justify-end gap-3 mt-6">
                <button
                  type="button"
                  onClick={() => setEditingChunk(null)}
                  className="px-5 py-2.5 rounded-xl font-bold text-black bg-gray-100 hover:bg-gray-200"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2.5 rounded-xl font-bold text-white bg-blue-600 hover:bg-blue-700"
                >
                  Save Changes
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ======================================================
          SAVE MODAL
      ======================================================= */}
      {showSaveModal && (
        <div className="fixed inset-0 z-[9999] bg-slate-900/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl shadow-xl w-full max-w-md overflow-hidden animate-in zoom-in-95 duration-200">
            <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
              <h3 className="text-2xl font-extrabold text-black">Save to Library</h3>
              <button onClick={() => setShowSaveModal(false)} className="text-black hover:text-black">
                <X size={24} />
              </button>
            </div>
            
            <div className="p-6 space-y-6">
              <div>
                <label className="block text-lg font-bold text-black mb-2">1. Choose Library Space</label>
                <div className="grid grid-cols-3 gap-2">
                  {['personal', 'group', 'class'].map(space => (
                    <button
                      key={space}
                      onClick={() => setSaveSpace(space)}
                      className={`py-2 rounded-xl text-base font-bold capitalize border-2 transition-colors ${
                        saveSpace === space ? 'border-emerald-500 bg-emerald-50 text-emerald-700' : 'border-slate-200 text-black hover:border-emerald-300'
                      }`}
                    >
                      {space}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-lg font-bold text-black mb-2">2. Choose Category</label>
                <LibraryCategoryPicker
                  category={saveCategory}
                  onCategoryChange={setSaveCategory}
                  group={saveGroup}
                  onGroupChange={setSaveGroup}
                  topic={saveTopic}
                  onTopicChange={setSaveTopic}
                  t={t}
                />
              </div>
              {saveCategoryError && (
                <p className="text-sm font-bold text-red-600">{saveCategoryError}</p>
              )}
            </div>

            <div className="px-6 py-4 border-t border-slate-100 bg-slate-50 flex justify-end gap-3">
              <button
                onClick={() => setShowSaveModal(false)}
                className="px-5 py-2.5 rounded-xl font-bold text-black hover:bg-slate-200 transition-colors"
              >
                Cancel
              </button>
              <button
                disabled={savingCategory}
                onClick={async () => {
                  const pid = result?.project_id || projectId;
                  if (!pid) {
                    setShowSaveModal(false);
                    return;
                  }
                  setSavingCategory(true);
                  setSaveCategoryError('');
                  try {
                    await categorizeLibraryProject(pid, {
                      category: saveCategory,
                      group: saveGroup,
                      topic: saveTopic,
                    });
                    setShowSaveModal(false);
                  } catch (err) {
                    setSaveCategoryError(err.message || 'Unable to save the category.');
                  } finally {
                    setSavingCategory(false);
                  }
                }}
                className="px-5 py-2.5 rounded-xl font-bold text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 transition-colors flex items-center gap-2"
              >
                {savingCategory ? <Loader2 size={18} className="animate-spin" /> : <CheckCircle2 size={18} />}
                Confirm Save
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ======================================================
          IMAGE LIGHTBOX — full-screen preview of a generated
          Microbit photo, opened by clicking any card's image in
          Box 1 or Box 2. Prev/Next step through every photo in
          result.chunks in order (not just the current page), via
          the on-screen arrow buttons, the left/right arrow keys,
          or (closing) the Escape key / clicking the backdrop.
      ======================================================= */}
      {lightboxIndex !== null && result?.chunks?.[lightboxIndex] && (
        <div
          className="fixed inset-0 z-[9999] bg-black flex flex-col items-center justify-center p-4"
          onClick={closeLightbox}
        >
          <button
            type="button"
            onClick={closeLightbox}
            className="absolute top-4 right-4 sm:top-6 sm:right-6 w-11 h-11 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition-colors"
            aria-label="Close"
          >
            <X size={22} />
          </button>

          {result.chunks.length > 1 && (
            <button
              type="button"
              onClick={(e) => { e.stopPropagation(); showPrevImage(); }}
              className="absolute left-2 sm:left-6 top-1/2 -translate-y-1/2 w-12 h-12 sm:w-14 sm:h-14 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition-colors"
              aria-label="Previous photo"
            >
              <ArrowLeft size={26} />
            </button>
          )}

          {result.chunks.length > 1 && (
            <button
              type="button"
              onClick={(e) => { e.stopPropagation(); showNextImage(); }}
              className="absolute right-2 sm:right-6 top-1/2 -translate-y-1/2 w-12 h-12 sm:w-14 sm:h-14 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition-colors"
              aria-label="Next photo"
            >
              <ArrowRight size={26} />
            </button>
          )}

          <img loading="lazy"
            src={getMediaUrl(result.chunks[lightboxIndex].image_url)}
            alt={result.chunks[lightboxIndex].text || `Chunk ${lightboxIndex + 1}`}
            className="max-w-full max-h-[85vh] object-contain"
            onClick={(e) => e.stopPropagation()}
          />

          {result.chunks[lightboxIndex].slogan && (
            <div className="mt-6 px-8 text-center text-amber-300 font-extrabold uppercase tracking-wide text-2xl sm:text-4xl">
              {result.chunks[lightboxIndex].slogan}
            </div>
          )}

          {result.chunks.length > 1 && (
            <div className="mt-4 text-white/50 font-bold text-sm">
              {lightboxIndex + 1} / {result.chunks.length}
            </div>
          )}
        </div>
      )}

      {/* Video modal — plays the generated narrated video in-app with
          its own visible close button, instead of opening the raw
          file in a new browser tab with no way back into AMIVI. */}
      {showVideoModal && result?.video_url && (
        <div
          className="fixed inset-0 z-[9999] bg-black flex flex-col items-center justify-center p-4"
          onClick={() => setShowVideoModal(false)}
        >
          <button
            type="button"
            onClick={() => setShowVideoModal(false)}
            className="absolute top-4 right-4 sm:top-6 sm:right-6 w-11 h-11 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition-colors"
            aria-label="Close"
          >
            <X size={22} />
          </button>

          <video
            src={getMediaUrl(result.video_url)}
            controls
            autoPlay
            className="max-w-full max-h-[85vh] rounded-xl"
            onClick={(e) => e.stopPropagation()}
          />
        </div>
      )}

      {/* Enlarged slogan / description popup — opened by clicking
          either line on a Microbit card, separate from the photo
          lightbox above. */}
      {textLightbox && (
        <div
          className="fixed inset-0 z-[9999] bg-black/80 flex items-center justify-center p-4 sm:p-8"
          onClick={closeTextLightbox}
        >
          <button
            type="button"
            onClick={closeTextLightbox}
            className="absolute top-4 right-4 sm:top-6 sm:right-6 w-11 h-11 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition-colors"
            aria-label="Close"
          >
            <X size={22} />
          </button>

          <div
            className="bg-white rounded-2xl shadow-2xl p-10 sm:p-16 max-w-6xl w-full max-h-[92vh] overflow-y-auto text-center"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="inline-flex items-center gap-2 px-5 py-2 rounded-full text-base font-bold uppercase tracking-widest mb-6 text-black bg-amber-50 border border-amber-200">
              {textLightbox.label}
            </div>
            {textLightbox.title && (
              <p className="text-5xl sm:text-7xl font-extrabold text-black leading-snug mb-4">
                {textLightbox.title}
              </p>
            )}
            <p
              className={
                textLightbox.title
                  ? 'text-3xl sm:text-6xl font-bold text-black uppercase tracking-wide leading-snug'
                  : 'text-4xl sm:text-6xl font-extrabold text-black leading-snug text-left'
              }
            >
              {textLightbox.text}
            </p>
          </div>
        </div>
      )}

      {/* ======================================================
          CLASSROOM / PRESENT MODE — full-screen, one Microbit at
          a time, advanced only by the teacher's own manual
          Previous/NEXT click (or the arrow keys) — it never
          auto-advances. Shared between INTRODUCE (image + Key
          Point + Slogan) and EXPLAIN (+ the explanation), opened
          from each box's own "Classroom Mode" button so a teacher
          always presents the stage they were just looking at.
      ======================================================= */}
      {isTeacher && presentMode && result?.chunks?.[presentMode.index] && (() => {
        const total = result.chunks.length;
        const chunk = result.chunks[presentMode.index];
        const isExplain = presentMode.stage === 'explain';
        const isFirst = presentMode.index === 0;
        const isLast = presentMode.index >= total - 1;

        return (
          <div className="fixed inset-0 z-[9999] bg-black flex flex-col items-center justify-center p-4 sm:p-10">

            <button
              type="button"
              onClick={closePresentMode}
              className="absolute top-4 right-4 sm:top-6 sm:right-6 w-11 h-11 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition-colors"
              aria-label="Exit Classroom Mode"
            >
              <X size={22} />
            </button>

            <div className="absolute top-4 left-4 sm:top-6 sm:left-6 inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm sm:text-base font-bold uppercase tracking-widest text-black bg-amber-300">
              {isExplain ? t('Box 2 · EXPLAIN') : t('Box 1 · INTRODUCE')}
            </div>

            {/* "Projected on screen" treatment: a soft blurred glow
                simulating light spilling off the beam, behind a
                bright white screen panel the image sits on — so the
                image reads as being projected onto a screen in a
                darkened classroom rather than floating on bare black. */}
            <div className="relative">
              <div
                className="absolute -inset-5 sm:-inset-8 bg-white/30 blur-3xl rounded-[2.5rem]"
                aria-hidden="true"
              />
              <div className="relative bg-white p-3 sm:p-5 rounded-xl shadow-[0_0_90px_20px_rgba(255,255,255,0.18)] ring-1 ring-white/50">
                <img loading="lazy"
                  src={getMediaUrl(chunk.image_url)}
                  alt={chunk.key_point || chunk.text || `Chunk ${presentMode.index + 1}`}
                  className="max-w-[92vw] max-h-[60vh] sm:max-h-[72vh] object-contain rounded-sm"
                />
              </div>
            </div>

            <p className="mt-4 px-6 text-center text-white font-extrabold text-3xl sm:text-5xl leading-tight">
              {chunk.key_point || chunk.text}
            </p>

            {chunk.slogan && (
              <p className="mt-2 px-6 text-center text-amber-300 font-extrabold uppercase tracking-wide text-xl sm:text-3xl">
                {chunk.slogan}
              </p>
            )}

            {isExplain && (
              <p className="mt-5 px-6 max-w-3xl text-center text-white/90 font-medium text-lg sm:text-2xl">
                {chunk.description || t('Explanation not available for this Microbit.')}
              </p>
            )}

            <div className="mt-8 flex items-center gap-4">
              <button
                type="button"
                onClick={presentPrev}
                disabled={isFirst}
                className="px-6 py-3 bg-white/10 hover:bg-white/20 disabled:opacity-30 disabled:cursor-not-allowed text-white font-bold text-lg rounded-2xl flex items-center gap-2 transition-colors"
              >
                <ArrowLeft size={20} />
                {t('Previous')}
              </button>

              <div className="text-white/60 font-bold text-sm px-2">
                {presentMode.index + 1} / {total}
              </div>

              <button
                type="button"
                onClick={presentNext}
                disabled={isLast}
                className="px-8 py-3 bg-white hover:bg-white/90 disabled:opacity-30 disabled:cursor-not-allowed text-black font-extrabold text-lg rounded-2xl flex items-center gap-2 transition-colors"
              >
                {isLast ? t('End') : t('NEXT')}
                <ArrowRight size={20} />
              </button>
            </div>

          </div>
        );
      })()}

    </div>
  );
}