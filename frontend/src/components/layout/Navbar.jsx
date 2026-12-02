import { useState } from 'react';
import { Menu, X, User, Globe, ChevronDown, GraduationCap, Video, LogOut, Home, Compass, CreditCard, Lightbulb, Info, Sparkles, Repeat, LayoutDashboard, Palette, HelpCircle, Link2, LayoutGrid } from 'lucide-react';
import { Link, NavLink, useNavigate, useLocation } from 'react-router-dom';
import { useLanguage, SUPPORTED_LANGUAGES } from '../../contexts/LanguageContext';
import { useAuth } from '../../contexts/AuthContext';

// Only rendered once signed in (see the early-return below for the
// signed-out header), so it's safe for this to include the actual
// app home — unlike "Home" below, which always points at the public
// Landing page even for a signed-in visitor.
const navLinks = [
  { name: 'Dashboard',     path: '/dashboard',     icon: LayoutDashboard },
  { name: 'Home',          path: '/',               icon: Home },
  { name: 'Introduction',  path: '/introduction',  icon: Info },
  { name: 'Explore',       path: '/explore',       icon: Compass },
  { name: 'How We Do It',  path: '/how-we-do-it',  icon: Lightbulb },
  { name: 'VLQ - VISION', path: '/vlq-vision', icon: Sparkles },
  { name: 'Plans',          path: '/plans',         icon: CreditCard },
];

// Grouped under the single "VLQ Content" dropdown in the main nav,
// instead of each being its own top-level item — keeps the navbar
// from running out of room as more content types are added. "More…"
// points at Library, the catch-all for everything a learner has
// generated or saved.
const contentLinks = [
  { name: 'Videos',             path: '/tutorials',         icon: Video },
  { name: 'AMIVI',               path: '/amivi',              icon: Sparkles },
  { name: 'AMICO',               path: '/amico',              icon: Palette },
  { name: 'Quizzes',             path: '/quiz',                icon: HelpCircle },
  { name: 'Essential Learning',  path: '/courses',            icon: GraduationCap },
  { name: 'Creative Learning',   path: '/creative-learning',  icon: Link2 },
  { name: 'More…',               path: '/library',            icon: LayoutGrid },
];

function LanguageSwitcher() {
  // English (default) and Spanish, per the MVP language scope — see
  // SUPPORTED_LANGUAGES in LanguageContext for the full list; this
  // just renders whatever's there, so a later addition needs no
  // change here.
  const { language, setLanguage } = useLanguage();

  return (
    <div className="flex items-center gap-1.5 pl-3 pr-2 py-2 rounded-xl text-white font-bold text-lg hover:bg-white/10 transition-colors">
      <Globe className="w-5 h-5 flex-shrink-0" />
      <select
        value={language}
        onChange={(e) => setLanguage(e.target.value)}
        aria-label="Language"
        className="bg-transparent text-white font-bold text-lg focus:outline-none cursor-pointer [&>option]:text-slate-900"
      >
        {SUPPORTED_LANGUAGES.map((lang) => (
          <option key={lang.code} value={lang.code}>
            {lang.label}
          </option>
        ))}
      </select>
    </div>
  );
}

// The "VLQ Content" nav dropdown — desktop only (mobile lists these
// links inline instead, see the mobile menu below). Highlights itself
// when the current route is one of its own links, the same way a
// plain NavLink would.
function ContentDropdown() {
  const [open, setOpen] = useState(false);
  const { t } = useLanguage();
  const location = useLocation();
  const isActive = contentLinks.some((link) => location.pathname === link.path);

  return (
    <div className="relative flex-shrink-0">
      <button
        onClick={() => setOpen(!open)}
        className={`flex items-center gap-1.5 px-3 lg:px-4 py-2.5 rounded-xl font-bold text-xl transition-all flex-shrink-0 border-2 ${
          isActive
            ? 'bg-white text-indigo-700 shadow-md border-white'
            : 'text-white border-white/20 hover:bg-white/15 hover:border-white/40'
        }`}
      >
        <LayoutGrid className="w-6 h-6" />
        <span>{t('VLQ Content')}</span>
        <ChevronDown className={`w-4 h-4 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <>
          {/* Click-away catcher, same pattern as the user menu below */}
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <div className="absolute left-0 mt-2 w-60 bg-white rounded-xl shadow-lg border border-slate-200 overflow-hidden z-50">
            <div className="px-4 py-2.5 border-b border-slate-100">
              <p className="text-xs font-bold text-slate-400 uppercase tracking-wide">{t('Click to view content')}</p>
            </div>
            {contentLinks.map((link) => {
              const Icon = link.icon;
              return (
                <NavLink
                  key={link.name}
                  to={link.path}
                  onClick={() => setOpen(false)}
                  className={({ isActive: linkActive }) =>
                    `flex items-center gap-2.5 px-4 py-3 text-sm font-bold transition-colors ${
                      linkActive ? 'text-indigo-700 bg-indigo-50' : 'text-black hover:bg-slate-50'
                    }`
                  }
                >
                  <Icon className="w-4 h-4" /> {t(link.name)}
                </NavLink>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}

export default function Navbar() {
  const [isOpen, setIsOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const { t } = useLanguage();
  const { user, isAuthenticated, logout, switchRole } = useAuth();
  const navigate = useNavigate();
  const [switchingRole, setSwitchingRole] = useState(false);

  const handleLogout = async () => {
    setUserMenuOpen(false);
    setIsOpen(false);
    await logout();
    navigate('/login');
  };

  // Lets one person flip between the Teacher and Student views of the
  // same account — same saved Library content, no re-registering.
  // Mainly for testing/demoing both experiences.
  const handleSwitchRole = async () => {
    const nextRole = user?.role === 'teacher' ? 'student' : 'teacher';
    setSwitchingRole(true);
    try {
      await switchRole(nextRole);
    } catch (err) {
      console.error('Failed to switch role:', err);
    } finally {
      setSwitchingRole(false);
      setUserMenuOpen(false);
      setIsOpen(false);
    }
  };

  // Public / signed-out header — no app nav links (they'd only bounce
  // back to /login), just the brand and a way to log in or register.
  if (!isAuthenticated) {
    return (
      <header className="sticky top-0 z-50 bg-slate-950 border-b border-white/10 shadow-lg">
        <div className="w-full px-6 lg:px-12 flex items-center justify-between" style={{ height: 124 }}>
          <Link to="/" className="flex items-center flex-shrink-0 py-2">
            {/* Logo artwork's tagline ("Learn at the Speed of Sight")
                was enlarged on a taller canvas while the VLQ mark's own
                pixel size stayed the same — so the rendered height here
                is scaled up by the same ratio (105 = 98 * newCanvasH/oldCanvasH)
                to keep the mark's on-screen size (and position) unchanged. */}
            <img src="/vlq-logo-navbar.webp" alt="VLQ — Learn at the Speed of Sight" className="h-[105px] w-auto object-contain" onError={(e) => { e.currentTarget.src = '/vlq-logo-clean.webp'; }} />
          </Link>

          {/* Desktop actions */}
          <div className="hidden md:flex items-center gap-3">
            <LanguageSwitcher />
            <Link
              to="/login"
              className="px-5 py-2.5 rounded-xl font-bold text-base text-white hover:bg-white/15 transition-all"
            >
              Log in
            </Link>
            <Link
              to="/register"
              className="px-5 py-2.5 bg-white text-indigo-700 rounded-xl font-extrabold text-base shadow-md hover:bg-indigo-50 hover:-translate-y-0.5 transition-all"
            >
              Sign up
            </Link>
          </div>

          {/* Mobile toggle */}
          <button
            onClick={() => setIsOpen(!isOpen)}
            className="md:hidden p-2.5 text-white hover:bg-white/15 rounded-xl transition-colors"
          >
            {isOpen ? <X className="h-7 w-7" /> : <Menu className="h-7 w-7" />}
          </button>
        </div>

        {isOpen && (
          <div className="md:hidden absolute top-full left-0 w-full bg-white border-t border-slate-200 shadow-lg px-4 py-4 space-y-3 z-50">
            <Link
              to="/login"
              onClick={() => setIsOpen(false)}
              className="flex items-center justify-center px-4 py-3 bg-slate-50 text-slate-700 rounded-xl font-bold w-full"
            >
              Log in
            </Link>
            <Link
              to="/register"
              onClick={() => setIsOpen(false)}
              className="flex items-center justify-center px-4 py-3 bg-indigo-600 text-white rounded-xl font-bold w-full"
            >
              Sign up
            </Link>
          </div>
        )}
      </header>
    );
  }

  return (
    <header className="sticky top-0 z-50 bg-slate-950 border-b border-white/10 shadow-lg">
      <div className="w-full px-6 lg:px-12 flex items-center gap-4" style={{ height: 124 }}>

        <Link to="/" className="flex items-center flex-shrink-0 py-2">
          {/* See matching comment in the signed-out header above re: sizing. */}
          <img src="/vlq-logo-navbar.webp" alt="VLQ — Learn at the Speed of Sight" className="h-[105px] w-auto object-contain" onError={(e) => { e.currentTarget.src = '/vlq-logo-clean.webp'; }} />
        </Link>

        {/* Desktop Nav */}
        <nav className="hidden md:flex flex-1 items-center justify-center gap-1.5 flex-wrap">
          {navLinks.map((link) => {
            const Icon = link.icon;
            return (
              <NavLink
                key={link.name}
                to={link.path}
                end={link.path === '/'}
                className={({ isActive }) =>
                  `flex items-center gap-1.5 px-3 lg:px-4 py-2.5 rounded-xl font-bold text-xl transition-all flex-shrink-0 border-2 ${
                    isActive
                      ? 'bg-white text-indigo-700 shadow-md border-white'
                      : 'text-white border-white/20 hover:bg-white/15 hover:border-white/40'
                  }`
                }
              >
                <Icon className="w-6 h-6" />
                <span>{t(link.name)}</span>
              </NavLink>
            );
          })}
          <ContentDropdown />
        </nav>

        {/* Right actions */}
        <div className="hidden md:flex items-center gap-3">
          <LanguageSwitcher />
          <div className="relative">
            <button
              onClick={() => setUserMenuOpen(!userMenuOpen)}
              className="flex items-center gap-2 px-5 py-2.5 bg-white text-indigo-700 rounded-xl font-extrabold text-lg shadow-md hover:bg-indigo-50 hover:-translate-y-0.5 transition-all"
            >
              <User className="w-5 h-5" />
              <span>{user?.name ? user.name.split(' ')[0] : t(user?.role === 'teacher' ? 'Teacher' : 'Student')}</span>
              <ChevronDown className="w-4 h-4" />
            </button>
            {userMenuOpen && (
              <div className="absolute right-0 mt-2 w-52 bg-white rounded-xl shadow-lg border border-slate-200 overflow-hidden z-50">
                <div className="px-4 py-3 border-b border-slate-100">
                  <p className="text-sm font-bold text-slate-800 truncate">{user?.name}</p>
                  <p className="text-xs text-slate-400 font-semibold truncate">{user?.email}</p>
                </div>
                <Link
                  to="/profile"
                  onClick={() => setUserMenuOpen(false)}
                  className="flex items-center gap-2 px-4 py-3 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <User className="w-4 h-4" /> Profile
                </Link>
                <button
                  onClick={handleSwitchRole}
                  disabled={switchingRole}
                  className="flex items-center gap-2 w-full text-left px-4 py-3 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  <Repeat className="w-4 h-4" />
                  {switchingRole
                    ? 'Switching…'
                    : `Switch to ${user?.role === 'teacher' ? 'Student' : 'Teacher'} view`}
                </button>
                <button
                  onClick={handleLogout}
                  className="flex items-center gap-2 w-full text-left px-4 py-3 text-sm font-semibold text-red-500 hover:bg-red-50"
                >
                  <LogOut className="w-4 h-4" /> Log out
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Mobile toggle */}
        <button
          onClick={() => setIsOpen(!isOpen)}
          className="md:hidden ml-auto p-2.5 text-white hover:bg-white/15 rounded-xl transition-colors"
        >
          {isOpen ? <X className="h-7 w-7" /> : <Menu className="h-7 w-7" />}
        </button>
      </div>

      {/* Mobile menu */}
      {isOpen && (
        <div className="md:hidden absolute top-full left-0 w-full bg-white border-t border-slate-200 shadow-lg px-4 py-4 space-y-1 z-50">
          {navLinks.map((link) => {
            const Icon = link.icon;
            return (
              <NavLink
                key={link.name}
                to={link.path}
                end={link.path === '/'}
                onClick={() => setIsOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 w-full px-4 py-3.5 rounded-xl font-bold text-lg transition-colors ${
                    isActive ? 'text-indigo-700 bg-indigo-50' : 'text-slate-600 hover:bg-slate-50'
                  }`
                }
              >
                <Icon className="w-6 h-6" />
                <span>{t(link.name)}</span>
              </NavLink>
            );
          })}

          <p className="px-4 pt-3 pb-1 text-xs font-bold text-slate-400 uppercase tracking-wide">{t('VLQ Content')}</p>
          {contentLinks.map((link) => {
            const Icon = link.icon;
            return (
              <NavLink
                key={link.name}
                to={link.path}
                onClick={() => setIsOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 w-full px-4 py-3.5 rounded-xl font-bold text-lg transition-colors ${
                    isActive ? 'text-indigo-700 bg-indigo-50' : 'text-black hover:bg-slate-50'
                  }`
                }
              >
                <Icon className="w-6 h-6" />
                <span>{t(link.name)}</span>
              </NavLink>
            );
          })}

          <div className="pt-3 mt-2 border-t border-slate-200 flex flex-col gap-3">
            <div className="px-1">
              <p className="text-sm font-bold text-slate-800 truncate">{user?.name}</p>
              <p className="text-xs text-slate-400 font-semibold truncate">{user?.email}</p>
            </div>
            <Link to="/profile" onClick={() => setIsOpen(false)} className="flex items-center gap-2 px-4 py-3 bg-indigo-600 text-white rounded-xl font-bold w-full justify-center">
              <User className="w-5 h-5" />
              <span>Profile</span>
            </Link>
            <button onClick={handleSwitchRole} disabled={switchingRole} className="flex items-center gap-2 px-4 py-3 bg-slate-100 text-slate-700 rounded-xl font-bold w-full justify-center disabled:opacity-60">
              <Repeat className="w-5 h-5" />
              <span>
                {switchingRole
                  ? 'Switching…'
                  : `Switch to ${user?.role === 'teacher' ? 'Student' : 'Teacher'} view`}
              </span>
            </button>
            <button onClick={handleLogout} className="flex items-center gap-2 px-4 py-3 bg-red-50 text-red-500 rounded-xl font-bold w-full justify-center">
              <LogOut className="w-5 h-5" />
              <span>Log out</span>
            </button>
          </div>
        </div>
      )}
    </header>
  );
}
