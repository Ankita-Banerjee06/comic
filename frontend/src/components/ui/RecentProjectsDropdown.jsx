import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FolderOpen, ChevronDown, Calendar, Loader2, AlertTriangle, ArrowRight } from 'lucide-react';
import { listProjects } from '../../services/api';
import { useLanguage } from '../../contexts/LanguageContext';

// A quick-access box for jumping straight back into something already
// generated, without a round trip through the Library. Sits near the
// top of the AMIVI / AMICO generation pages — open it, pick a title,
// and it navigates straight to `${basePath}/${project_id}`, the same
// route those pages already use to reopen a saved project (see the
// `useParams().projectId` load effect on each page).
//
// `projectType` is the backend's own project_type string ('amivi' /
// 'amico'), passed straight through to GET /api/projects?project_type=...
// — the same endpoint and shape Library's "import from AMIVI" picker
// already relies on, just scoped to one type and trimmed to the three
// fields this needs (title, date, id).
export default function RecentProjectsDropdown({ projectType, basePath, label, emptyLabel }) {
  const [open, setOpen] = useState(false);
  const [projects, setProjects] = useState(null); // null = not loaded yet
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const navigate = useNavigate();
  const { t } = useLanguage();

  const loadProjects = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listProjects(projectType);
      setProjects(data.projects || []);
    } catch (err) {
      console.error(`Failed to load recent ${projectType} projects:`, err);
      setError(t('Could not load your recent lessons.'));
    } finally {
      setLoading(false);
    }
  };

  const toggleOpen = () => {
    const next = !open;
    setOpen(next);
    // Fetch on first open only — re-opening the same visit reuses
    // what's already loaded rather than hitting the API again.
    if (next && projects === null && !loading) loadProjects();
  };

  const goToProject = (projectId) => {
    setOpen(false);
    navigate(`${basePath}/${projectId}`);
  };

  const formatDate = (iso) => {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 sm:p-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-50 border border-indigo-100 flex items-center justify-center flex-shrink-0">
            <FolderOpen className="w-5 h-5 text-indigo-600" />
          </div>
          <div>
            <p className="font-extrabold text-black text-lg leading-tight">{label}</p>
            <p className="text-black text-base">
              {t('Jump straight back into something you already made — no need to open the Library.')}
            </p>
          </div>
        </div>

        <div className="relative flex-shrink-0">
          <button
            type="button"
            onClick={toggleOpen}
            className={`w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-bold text-base border-2 transition-colors ${
              open
                ? 'bg-indigo-600 border-indigo-600 text-white'
                : 'bg-indigo-50 border-indigo-200 text-black hover:border-indigo-400 hover:bg-indigo-100'
            }`}
          >
            {t('View recent')}
            <ChevronDown className={`w-4 h-4 transition-transform ${open ? 'rotate-180' : ''}`} />
          </button>

          {open && (
            <>
              {/* Click-away catcher — same pattern as the main nav's dropdown */}
              <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
              <div className="absolute right-0 sm:right-0 left-0 sm:left-auto mt-2 w-full sm:w-96 max-w-[92vw] bg-white rounded-xl shadow-xl border border-slate-200 overflow-hidden z-50">
                <div className="px-4 py-2.5 border-b border-slate-100 bg-slate-50">
                  <p className="text-xs font-bold text-slate-500 uppercase tracking-wide">{label}</p>
                </div>

                <div className="max-h-80 overflow-y-auto">
                  {loading && (
                    <div className="px-4 py-6 flex items-center justify-center gap-2 text-black font-semibold">
                      <Loader2 className="w-4 h-4 animate-spin" />
                      {t('Loading…')}
                    </div>
                  )}

                  {!loading && error && (
                    <div className="px-4 py-5 flex items-start gap-2 text-red-600 font-semibold text-sm">
                      <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                      {error}
                    </div>
                  )}

                  {!loading && !error && projects?.length === 0 && (
                    <p className="px-4 py-6 text-black font-medium text-sm text-center">
                      {emptyLabel}
                    </p>
                  )}

                  {!loading && !error && projects?.map((p) => (
                    <button
                      key={p.project_id}
                      type="button"
                      onClick={() => goToProject(p.project_id)}
                      className="w-full text-left px-4 py-3 border-b border-slate-50 last:border-b-0 hover:bg-indigo-50 transition-colors flex items-center justify-between gap-3"
                    >
                      <span className="font-bold text-black text-sm truncate">
                        {p.title || t('Untitled')}
                      </span>
                      <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-500 flex-shrink-0">
                        <Calendar className="w-3.5 h-3.5" />
                        {formatDate(p.created_at)}
                      </span>
                    </button>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={() => { setOpen(false); navigate('/library'); }}
                  className="w-full flex items-center justify-center gap-1.5 px-4 py-2.5 text-sm font-bold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 transition-colors"
                >
                  {t('See everything in your Library')}
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
