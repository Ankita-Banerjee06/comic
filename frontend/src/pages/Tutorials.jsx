import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Play, Clock, Star, ArrowRight, ArrowLeft, Video, Layers, Compass, GraduationCap, Palette, Lightbulb } from 'lucide-react';

// Tutorials without their own video/thumbnail used to render as a flat
// coloured box with a lone icon in it — a placeholder that never had
// real content behind it. Rather than keep showing that empty box,
// those six video-less entries (AMIVI/AMICO/Quiz/Getting-Started/Study
// Tips placeholders with no .mp4) were removed; every tutorial listed
// below has a real video file in public/videos. Categories are derived
// from whatever tutorials actually exist, so a tab never shows up with
// nothing behind it.
const tutorials = [
  {
    id: 7, icon: Compass, title: 'Introduction to Project VLQ', tag: 'The Concept',
    category: 'Getting Started', duration: '0:52', level: 'All Levels',
    tint: 'bg-indigo-50', iconColor: 'text-indigo-600',
    videoUrl: '/videos/vlq-intro-1.mp4', thumbnail: '/videos/vlq-intro-1-thumb.jpg',
    steps: ['Meet Project VLQ', 'See how visual learning works', 'Explore what you can build', 'Get started in minutes'],
    description: 'A short introduction to Project VLQ — what it is and how it turns learning material into visual, memorable lessons.'
  },
  {
    id: 8, icon: GraduationCap, title: 'VLQ — Benefits to Teachers', tag: 'Benefit to Teachers',
    category: 'For Teachers', duration: '0:27', level: 'All Levels',
    tint: 'bg-emerald-50', iconColor: 'text-emerald-600',
    videoUrl: '/videos/vlq-benefits-to-teachers.mp4', thumbnail: '/videos/vlq-benefits-to-teachers-thumb.jpg',
    steps: ['Cut lesson prep time with ready-made visuals', 'Reinforce learning with spaced-repetition quizzes', 'Auto-generate homework from any lesson', 'Track teacher-learner success with VLQ analytics'],
    description: 'See how VLQ helps teachers save prep time, reinforce learning through visuals and quizzes, and track student progress with built-in analytics.'
  },
  {
    id: 9, icon: Palette, title: 'Introduction to AMIVI', tag: 'What is AMIVI',
    category: 'AMIVI', duration: '0:53', level: 'All Levels',
    tint: 'bg-blue-50', iconColor: 'text-blue-600',
    videoUrl: '/videos/vlq-amivi-intro.mp4', thumbnail: '/videos/vlq-amivi-intro-thumb.jpg',
    steps: ['Feed in your source material', 'AMIVI extracts key ideas, concepts and relationships', 'Get back visual summaries and learning chunks', 'Carry that content straight into AMICO for comics, quizzes and activities'],
    description: 'A quick look at AMIVI, the Visual Engine Synthesizer that turns any source material into key ideas, visual summaries and learning chunks — ready to flow into AMICO.'
  },
  {
    id: 10,
    icon: Lightbulb,
    title: 'The Power of Visual Learning',
    tag: 'What is VLQ',
    category: 'Study Tips',
    duration: '1:00', // Update this if needed
    level: 'All Levels',
    tint: 'bg-yellow-50',
    iconColor: 'text-yellow-600',
    videoUrl: '/videos/the power of visual learning.mp4',
    thumbnail: '/videos/the power of visual learning-thumb.jpg',
    steps: ['Understand why visual learning works', 'See real examples', 'Apply it to your own studies', 'Retain more information'],
    description: 'Discover the science and impact behind visual learning, and how it can completely transform the way you study.'
  },
  {
    id: 11,
    icon: GraduationCap,
    title: 'The VLQ Learning Experience',
    tag: 'The Experience',
    category: 'Getting Started',
    duration: '2:30', // Approximate, update if needed
    level: 'All Levels',
    tint: 'bg-emerald-50',
    iconColor: 'text-emerald-600',
    videoUrl: '/videos/THE VLQ LEARNING EXPERIENCE.mp4',
    thumbnail: '/videos/THE VLQ LEARNING EXPERIENCE-thumb.jpg',
    steps: ['Discover personalized learning', 'Retain complex ideas easily', 'Use quizzes for active recall', 'Learn faster with visuals'],
    description: 'See how VLQ helps learners stay engaged, remember more, and master difficult subjects through interactive visual tools.'
  },
  {
    id: 12,
    icon: GraduationCap,
    title: 'Benefits to Learners',
    tag: 'Benefit to Learners',
    category: 'Getting Started',
    duration: '1:45', // Approximate, update if needed
    level: 'All Levels',
    tint: 'bg-blue-50',
    iconColor: 'text-blue-600',
    videoUrl: '/videos/BENEFITS TO LEARNERS.mp4',
    thumbnail: '/videos/BENEFITS TO LEARNERS-thumb.jpg',
    steps: ['Understand learning outcomes', 'Improve memory retention', 'Build confidence', 'Track your progress'],
    description: 'A deep dive into exactly how and why the VLQ methodology benefits every kind of learner.'
  },
];

// Derived from the tutorials that actually exist, rather than a fixed
// list — so a category tab never shows up empty just because every
// tutorial under it was removed (as AMICO and Quiz were, above).
const categories = ['All', ...new Set(tutorials.map((t) => t.category))];

const levelBadge = {
  'Beginner': 'bg-green-100 text-green-700',
  'Intermediate': 'bg-yellow-100 text-yellow-700',
  'Advanced': 'bg-red-100 text-red-700',
  'All Levels': 'bg-indigo-100 text-indigo-700',
};

// Shared styling for the small level/category tags above every title —
// a filled pill with real contrast, not plain colored text.
const badgeClass = 'text-[11px] font-bold uppercase tracking-wide px-2.5 py-1 rounded-full';

// Short black "tab" label that sits just above-left of a video,
// overlapping its top edge slightly.
function Tag({ children }) {
  return (
    <div className="relative z-10 -mb-3.5 ml-3 inline-block">
      <span className="inline-block bg-black text-white text-xs font-extrabold uppercase tracking-wide px-3 py-1.5 rounded-sm shadow-md">
        {children}
      </span>
    </div>
  );
}

const PAGE_SIZE = 3;

export default function Tutorials() {
  const [activeCategory, setActiveCategory] = useState('All');
  const [featured, setFeatured] = useState(tutorials.find(t => t.id === 7) || tutorials[0]);
  const [page, setPage] = useState(0);

  // The featured video already gets the big card above, so it's left
  // out of the row below it to avoid showing the same video twice.
  const filtered = tutorials.filter(t =>
    (activeCategory === 'All' || t.category === activeCategory) && t.id !== featured.id
  );

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const currentPage = ((page % totalPages) + totalPages) % totalPages;
  const visible = filtered.slice(currentPage * PAGE_SIZE, currentPage * PAGE_SIZE + PAGE_SIZE);

  const handleCategory = (cat) => {
    setActiveCategory(cat);
    setPage(0);
  };

  return (
    <div className="space-y-8 py-6 animate-in fade-in slide-in-from-bottom-4 duration-500">

      {/* Header */}
      <div className="relative rounded-2xl overflow-hidden border border-slate-200 shadow-sm p-5 sm:p-8" style={{ minHeight: 190, background: '#eef2ff' }}>
        <img
          src="/vlq-see-tool.webp"
          alt=""
          aria-hidden="true"
          className="absolute inset-0 w-full h-full object-cover"
          onError={(e) => { e.currentTarget.style.display = 'none'; }}
        />
        <div
          className="absolute inset-0"
          style={{ background: 'rgba(30,27,75,0.62)' }}
        />
        <div className="relative z-10 flex flex-col md:flex-row justify-between items-start md:items-end gap-6 text-white">
          <div>
            <div className="inline-flex items-center gap-2 bg-white/15 border border-white/25 rounded-full px-4 py-1.5 text-xs font-bold mb-4">
              {tutorials.length} step-by-step tutorials
            </div>
            <h1 className="text-2xl md:text-3xl font-extrabold mb-2 tracking-tight">
              Tutorials
            </h1>
            <p className="text-white/90 font-medium max-w-lg">
              Short, clear video guides that show you exactly how to use VLQ's visual learning tools.
            </p>
          </div>
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2.5 bg-white/10 border border-white/20 rounded-xl px-4 py-2.5">
              <Video className="w-4 h-4 text-blue-200" />
              <span className="font-semibold text-sm">All tutorials are free</span>
            </div>
            <div className="flex items-center gap-2.5 bg-white/10 border border-white/20 rounded-xl px-4 py-2.5">
              <Layers className="w-4 h-4 text-blue-200" />
              <span className="font-semibold text-sm">Step-by-step guides</span>
            </div>
          </div>
        </div>
      </div>

      {/* Featured Tutorial */}
      <div>
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-lg font-bold text-slate-900">Featured tutorial</h2>
          <span className="text-xs text-slate-400 font-medium">Click any tutorial below to feature it</span>
        </div>
        {featured.tag && <Tag>{featured.tag}</Tag>}
        <div className="flex flex-col lg:flex-row gap-0 bg-white rounded-2xl overflow-hidden border border-slate-200 shadow-sm">
          {/* Video preview */}
          {featured.videoUrl ? (
            <div className="lg:w-1/2 h-56 lg:h-auto bg-black relative">
              <video
                key={featured.id}
                controls
                poster={featured.thumbnail}
                preload="none"
                className="w-full h-full object-cover"
              >
                <source src={featured.videoUrl} type="video/mp4" />
              </video>
            </div>
          ) : (
            <div className={`lg:w-1/2 h-56 lg:h-auto ${featured.tint} flex flex-col items-center justify-center relative cursor-pointer group`}>
              <featured.icon className={`w-16 h-16 mb-4 ${featured.iconColor}`} />
              <div className="w-16 h-16 bg-white rounded-full flex items-center justify-center shadow-md group-hover:scale-105 transition-transform">
                <Play className="w-7 h-7 text-slate-800 ml-0.5" fill="currentColor" />
              </div>
              <div className="absolute bottom-4 right-4 bg-black/50 text-white text-xs font-bold px-2.5 py-1 rounded-md">
                {featured.duration}
              </div>
            </div>
          )}
          {/* Info */}
          <div className="lg:w-1/2 p-5 sm:p-7 flex flex-col justify-center">
            <div className="flex gap-2 mb-3">
              <span className={`${badgeClass} ${levelBadge[featured.level]}`}>{featured.level}</span>
              <span className={`${badgeClass} bg-slate-200 text-slate-700`}>{featured.category}</span>
            </div>
            <h2 className="text-xl font-extrabold text-black mb-2.5 leading-tight">{featured.title}</h2>
            <p className="text-slate-500 font-medium mb-5 leading-relaxed text-sm">{featured.description}</p>
            {/* Steps */}
            <div className="space-y-2 mb-5">
              {featured.steps.map((step, i) => (
                <div key={i} className="flex items-center gap-3">
                  <div className="w-5 h-5 rounded-full bg-blue-50 text-blue-700 font-bold text-xs flex items-center justify-center flex-shrink-0">
                    {i + 1}
                  </div>
                  <span className="text-sm font-medium text-slate-600">{step}</span>
                </div>
              ))}
            </div>
            <div className="flex items-center gap-4 mb-5 text-xs text-slate-400 font-semibold">
              {featured.rating && (
                <span className="flex items-center gap-1.5"><Star className="w-3.5 h-3.5 fill-yellow-400 text-yellow-400" />{featured.rating}</span>
              )}
              {featured.views && (
                <span className="flex items-center gap-1.5"><Play className="w-3 h-3" />{featured.views} views</span>
              )}
              <span className="flex items-center gap-1.5"><Clock className="w-3 h-3" />{featured.duration}</span>
            </div>
            {!featured.videoUrl && (
              <button className="flex items-center gap-2 px-6 py-3 rounded-xl font-bold text-sm text-white w-max hover:-translate-y-0.5 transition-all bg-indigo-600 hover:bg-indigo-700">
                <Play className="w-4 h-4" fill="currentColor" /> Watch tutorial
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Category Filter */}
      <div className="flex flex-wrap gap-2">
        {categories.map(cat => (
          <button
            key={cat}
            onClick={() => handleCategory(cat)}
            className={`px-4 py-2 rounded-full font-semibold text-sm transition-colors ${
              activeCategory === cat
                ? 'bg-indigo-600 text-white'
                : 'bg-white border border-slate-200 text-slate-500 hover:border-indigo-300 hover:text-indigo-600'
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {/* Videos */}
      <div>
        <div className="flex items-center justify-between mb-5">
          <span className="inline-block bg-black text-white text-sm font-extrabold uppercase tracking-wide px-4 py-2 rounded-sm">Videos</span>
          <span className="text-xs text-slate-400 font-medium">Click a card to feature it</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-x-6 gap-y-8">
          {visible.map(tut => (
            <div key={tut.id}>
              {tut.tag && <Tag>{tut.tag}</Tag>}
              <div
                onClick={() => setFeatured(tut)}
                className={`bg-white overflow-hidden border shadow-sm hover:shadow-md group cursor-pointer transition-all flex flex-col h-full ${featured.id === tut.id ? 'border-indigo-300 ring-2 ring-indigo-100' : 'border-slate-200'}`}
              >
                {/* Thumbnail */}
                <div className={`h-40 relative overflow-hidden ${tut.thumbnail || tut.videoUrl ? '' : tut.tint}`}>
                  {tut.thumbnail ? (
                    <img
                      src={tut.thumbnail}
                      alt=""
                      className="absolute inset-0 w-full h-full object-cover"
                    />
                  ) : tut.videoUrl ? (
                    <video
                      src={tut.videoUrl}
                      className="absolute inset-0 w-full h-full object-cover"
                      preload="metadata"
                      muted
                      playsInline
                    />
                  ) : (
                    <div className="absolute inset-0 flex items-center justify-center">
                      <tut.icon className={`w-8 h-8 ${tut.iconColor}`} />
                    </div>
                  )}
                  <div className={`absolute inset-0 transition-colors flex items-center justify-center ${(tut.thumbnail || tut.videoUrl) ? 'bg-black/10 group-hover:bg-black/25' : 'bg-black/0 group-hover:bg-black/5'}`}>
                    <div className="w-10 h-10 bg-white rounded-full flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity shadow-md">
                      <Play className="w-4 h-4 text-slate-800 ml-0.5" fill="currentColor" />
                    </div>
                  </div>
                  <div className="absolute bottom-2 right-2 bg-black/50 text-white text-[11px] font-bold px-1.5 py-0.5 rounded">
                    {tut.duration}
                  </div>
                </div>
                {/* Content */}
                <div className="p-4 flex flex-col flex-1">
                  <div className="flex gap-2 mb-2">
                    <span className={`${badgeClass} ${levelBadge[tut.level]}`}>{tut.level}</span>
                    <span className={`${badgeClass} bg-slate-200 text-slate-700`}>{tut.category}</span>
                  </div>
                  <h3 className="font-extrabold text-black text-base mb-1.5 leading-snug">{tut.title}</h3>
                  <p className="text-xs text-slate-500 leading-relaxed mb-3 line-clamp-2">{tut.description}</p>
                  <div className="space-y-1.5 mb-3">
                    {tut.steps.slice(0, 4).map((step, i) => (
                      <div key={i} className="flex items-center gap-2">
                        <div className="w-4 h-4 rounded-full bg-blue-50 text-blue-700 font-bold text-[10px] flex items-center justify-center flex-shrink-0">
                          {i + 1}
                        </div>
                        <span className="text-xs text-slate-600 leading-snug">{step}</span>
                      </div>
                    ))}
                  </div>
                  <div className="flex items-center gap-1.5 text-xs text-slate-400 font-semibold mt-auto pt-2 border-t border-slate-100">
                    <Clock className="w-3 h-3" /> {tut.duration}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>

        {totalPages > 1 && (
          <div className="flex justify-end items-center gap-3 mt-6">
            <span className="text-xs text-slate-400 font-semibold mr-1">{currentPage + 1} / {totalPages}</span>
            <button
              onClick={() => setPage((p) => p - 1)}
              className="inline-flex items-center gap-2 bg-white border border-slate-300 text-slate-700 font-bold text-sm px-5 py-2.5 rounded-sm hover:bg-slate-50 transition-colors"
            >
              <ArrowLeft className="w-4 h-4" /> Prev
            </button>
            <button
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex items-center gap-2 bg-black text-white font-bold text-sm px-5 py-2.5 rounded-sm hover:bg-slate-800 transition-colors"
            >
              Next <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        )}
      </div>

      {/* CTA Banner */}
      <div className="bg-indigo-900 rounded-2xl p-6 sm:p-9 text-white text-center relative overflow-hidden">
        <div className="relative z-10">
          <h2 className="text-xl md:text-2xl font-extrabold mb-2.5">Ready to start learning visually?</h2>
          <p className="text-indigo-200 font-medium mb-6 max-w-lg mx-auto text-sm">
            Jump into AMIVI, AMICO or the Quiz — all tools are free and ready to use.
          </p>
          <div className="flex flex-col sm:flex-row gap-3 justify-center">
            <Link to="/amivi" className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-white text-indigo-800 rounded-xl font-bold text-sm hover:-translate-y-0.5 transition-all">
              Try AMIVI <ArrowRight className="w-4 h-4" />
            </Link>
            <Link to="/amico" className="inline-flex items-center justify-center gap-2 px-6 py-3 bg-white/10 border border-white/25 text-white rounded-xl font-bold text-sm hover:bg-white/20 transition-colors">
              Try AMICO <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
