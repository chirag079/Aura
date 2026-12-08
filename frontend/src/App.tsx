import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, ReactNode } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Activity, ArrowDownToLine, ArrowLeft, ArrowRight, AudioLines, CheckCircle2, Clock3, FileAudio, FileText, Film, FolderOpen, LayoutDashboard, ListChecks, LoaderCircle, LogOut, Menu, MessageCircle, Moon, Plus, Search, Send, Settings2, Sparkles, Sun, Upload, WandSparkles, X, Youtube } from 'lucide-react';
import { AnalysisJob, AnalysisResult, askAura, createFileAnalysis, downloadAnalysisPdf, getAnalysis, listAnalyses } from './api';
import { supabase } from './supabase';

type Page = 'overview' | 'recordings' | 'actions' | 'search' | 'settings';
type DetailTab = 'summary' | 'transcript' | 'decisions' | 'questions' | 'ask';

const navItems: { id: Page; label: string; icon: typeof Activity }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'recordings', label: 'Recordings', icon: FolderOpen },
  { id: 'actions', label: 'Action items', icon: ListChecks },
  { id: 'search', label: 'Search', icon: Search },
  { id: 'settings', label: 'Settings', icon: Settings2 },
];

function lines(value?: string) {
  return (value || '').split(/\n+/).map(s => s.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean);
}
function dateLabel(value?: string) {
  if (!value) return 'Date unavailable';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? 'Date unavailable' : d.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}
function statusLabel(status: AnalysisJob['status']) {
  return status === 'completed' ? 'Ready' : status === 'failed' ? 'Needs attention' : status === 'processing' ? 'Processing' : 'Queued';
}
function saveText(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' }));
  const a = document.createElement('a'); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
}

export default function App({ userEmail = '' }: { userEmail?: string }) {
  const [page, setPage] = useState<Page>('overview');
  const [jobs, setJobs] = useState<AnalysisJob[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detailTab, setDetailTab] = useState<DetailTab>('summary');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [modal, setModal] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [language, setLanguage] = useState('english');
  const [submitting, setSubmitting] = useState(false);
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<{role:'assistant'|'user';text:string}[]>([]);
  const [chatBusy, setChatBusy] = useState(false);
  const [dark, setDark] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [toast, setToast] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const current = jobs.find(j => j.id === selectedId) || null;
  const result: AnalysisResult | null = current?.result || null;

  const notify = (message: string) => { setToast(message); window.setTimeout(() => setToast(''), 2800); };
  const refresh = useCallback(async (quiet = false) => {
    if (!quiet) setRefreshing(true);
    try {
      const data = await listAnalyses();
      setJobs(data.items || []);
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load your recordings.');
    } finally { setLoading(false); setRefreshing(false); }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!jobs.some(j => j.status === 'queued' || j.status === 'processing')) return;
    const timer = window.setInterval(() => { void refresh(true); }, 4000);
    return () => window.clearInterval(timer);
  }, [jobs, refresh]);

  useEffect(() => {
    if (!selectedId) return;
    const selected = jobs.find(j => j.id === selectedId);
    if (!selected || selected.status !== 'completed' || selected.result) return;
    getAnalysis(selectedId).then(updated => setJobs(old => old.map(j => j.id === updated.id ? updated : j))).catch(() => undefined);
  }, [selectedId, jobs]);

  const completed = jobs.filter(j => j.status === 'completed');
  const processing = jobs.filter(j => j.status === 'queued' || j.status === 'processing');
  const actionItems = useMemo(() => completed.flatMap(job => lines(job.result?.action_items).map((text, index) => ({ id: job.id + ':' + index, text, title: job.result?.title || 'Untitled recording', jobId: job.id }))), [completed]);
  const searchable = useMemo(() => jobs.filter(job => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    const r = job.result;
    return [r?.title, r?.summary, r?.transcript, r?.action_items, r?.key_decisions, r?.open_questions, job.status].some(v => (v || '').toLowerCase().includes(q));
  }), [jobs, query]);

  const openJob = async (job: AnalysisJob) => {
    setSelectedId(job.id); setDetailTab('summary'); setPage('recordings'); setChatMessages([]);
    if (job.status === 'completed' && !job.result) {
      try { const full = await getAnalysis(job.id); setJobs(old => old.map(j => j.id === full.id ? full : j)); }
      catch (e) { notify(e instanceof Error ? e.message : 'Could not open this recording'); }
    }
  };

  const analyze = async () => {
    if (!file) { fileRef.current?.click(); return; }
    setSubmitting(true);
    try {
      const job = await createFileAnalysis(file, language);
      setModal(false); setFile(null); setDragActive(false); setPage('recordings');
      await refresh(true);
      setSelectedId(job.id);
      notify('Your recording is in the processing queue.');
    } catch (e) { notify(e instanceof Error ? e.message : 'Could not start analysis.'); }
    finally { setSubmitting(false); }
  };

  const ask = async (question = chatInput) => {
    if (!question.trim() || !current) return;
    const prompt = question.trim();
    setChatMessages(old => [...old, { role: 'user', text: prompt }]); setChatInput(''); setChatBusy(true);
    try {
      const response = await askAura(current.id, prompt);
      setChatMessages(old => [...old, { role: 'assistant', text: response.answer }]);
    } catch (e) {
      setChatMessages(old => [...old, { role: 'assistant', text: e instanceof Error ? e.message : 'Could not answer this question.' }]);
    } finally { setChatBusy(false); }
  };

  const exportReport = async () => {
    if (!current?.id || !result) return;
    try { await downloadAnalysisPdf(current.id); notify('Your formatted PDF report is ready.'); }
    catch (e) { notify(e instanceof Error ? e.message : 'Could not download the PDF report.'); }
  };

  const navigate = (id: Page) => { setPage(id); setSelectedId(null); setMobileNav(false); };
  

  return <div className={'aura-app ' + (dark ? 'dark' : '')}>
    <aside className={'aura-sidebar ' + (mobileNav ? 'show' : '')}>
      <button className="aura-brand" onClick={() => navigate('overview')}><span><AudioLines/></span>aura<span className="brand-period">.</span></button>
      <div className="aura-workspace-chip"><span className="workspace-letter">A</span><span><b>Personal workspace</b><small>Private workspace</small></span><span className="workspace-chevron">⌄</span></div>
      <button className="aura-create" onClick={() => { setModal(true); setMobileNav(false); }}><Plus size={17}/> New analysis <kbd>⌘ K</kbd></button>
      <div className="aura-nav-label">WORKSPACE</div>
      <nav className="aura-nav">{navItems.map(item => { const Icon = item.icon; return <button key={item.id} className={page === item.id ? 'active' : ''} onClick={() => navigate(item.id)}><Icon size={17}/><span>{item.label}</span>{item.id === 'recordings' && <small>{jobs.length}</small>}{item.id === 'actions' && <small>{actionItems.length}</small>}</button>; })}</nav>
      <div className="aura-sidebar-bottom">
        <div className="aura-storage-note"><span><Sparkles size={14}/> Your workspace</span><b>{jobs.length} {jobs.length === 1 ? 'recording' : 'recordings'}</b><small>Only your authenticated analyses appear here.</small></div>
        <button className="aura-profile" onClick={() => navigate('settings')}><span className="profile-avatar">A</span><span><b>Account & settings</b><small>Manage your session</small></span><Settings2 size={16}/></button>
      </div>
    </aside>
    {mobileNav && <button className="aura-scrim" aria-label="Close navigation" onClick={() => setMobileNav(false)}/>}
    <main className="aura-main">
      <header className="aura-topbar">
        <div className="aura-breadcrumb"><button className="aura-mobile-menu" onClick={() => setMobileNav(true)}><Menu/></button><span>Workspace</span><i>/</i><b>{navItems.find(n => n.id === page)?.label || 'Recording'}</b></div>
        <div className="aura-top-actions"><span className="aura-live"><i/> Workspace</span><div className="aura-session-chip" title={userEmail}><span className="aura-session-dot"/> <span>{userEmail || "Your workspace"}</span></div><button className="aura-theme-control" onClick={() => setDark(v => !v)} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"} title={dark ? "Switch to light theme" : "Switch to dark theme"}>{dark ? <Sun/> : <Moon/>}<span>{dark ? "Light" : "Dark"}</span></button><button className="aura-user-pill" onClick={() => navigate('settings')}>Account <span>A</span></button></div>
      </header>
      <div className="aura-content">
        <AnimatePresence mode="wait">
          {page === 'overview' && <motion.section key="overview" className="aura-page" initial={{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-8}}>
            <div className="aura-page-heading"><div><div className="aura-eyebrow"><span/> YOUR INTELLIGENCE WORKSPACE</div><h1>Your conversations.<br/><em>Your next move.</em></h1><p>One clear place for every recording, decision and follow-up.</p></div><button className="aura-primary" onClick={() => setModal(true)}><Plus/> New analysis</button></div>
            <section className="aura-hero">
              <div className="aura-hero-orb orb-one"/><div className="aura-hero-orb orb-two"/>
              <div className="aura-hero-copy"><span className="aura-hero-kicker"><WandSparkles size={14}/> MEETING INTELLIGENCE, IN MOTION</span><h2>Less replaying.<br/><em>More moving forward.</em></h2><p>Upload a recording. Aura turns the conversation into a searchable source of truth.</p><button onClick={() => setModal(true)}>Start with a recording <ArrowRight size={16}/></button><div className="aura-hero-tags"><span>01 · Transcribe</span><span>02 · Understand</span><span>03 · Act</span></div></div>
              <div className="aura-hero-art" aria-hidden="true"><div className="aura-ring ring-a"/><div className="aura-ring ring-b"/><div className="aura-art-core"><AudioLines/></div><div className="aura-wave">{Array.from({length:34},(_,i)=><i key={i} style={{'--bar':(10+Math.abs(Math.sin(i*.52))*40)+'px'} as CSSProperties}/>)}</div><div className="aura-art-label"><Sparkles size={14}/> Conversation → clarity</div></div>
            </section>
            {error && <div className="aura-error"><span>{error}</span><button onClick={() => void refresh()}>Retry</button></div>}
            <div className="aura-section-heading"><div><span>YOUR ACTIVITY</span><h2>A pulse on your workspace</h2></div><button onClick={() => void refresh()}>{refreshing ? <LoaderCircle className="aura-spin"/> : 'Refresh'} <ArrowRight size={14}/></button></div>
            <div className="aura-metrics">
              <article><span className="metric-icon purple"><FolderOpen/></span><small>Total recordings</small><strong>{jobs.length}</strong><p>Created in this workspace</p></article>
              <article><span className="metric-icon blue"><CheckCircle2/></span><small>Completed analyses</small><strong>{completed.length}</strong><p>Ready to explore</p></article>
              <article><span className="metric-icon orange"><Clock3/></span><small>In progress</small><strong>{processing.length}</strong><p>Queued or processing</p></article>
              <article><span className="metric-icon green"><ListChecks/></span><small>Extracted action items</small><strong>{actionItems.length}</strong><p>From completed analyses</p></article>
            </div>
            <div className="aura-home-grid">
              <section className="aura-surface aura-recent"><div className="aura-surface-heading"><div><h3>Recent recordings</h3><p>Your actual analysis history</p></div><button onClick={() => navigate('recordings')}>View library <ArrowRight/></button></div>
                {loading ? <div className="aura-empty"><LoaderCircle className="aura-spin"/> Loading your workspace…</div> : jobs.length === 0 ? <EmptyState icon={<AudioLines/>} title="Your workspace is ready" copy="Your recordings will appear here after your first analysis." action="Analyze your first recording" onAction={() => setModal(true)}/> : <div className="aura-job-list">{jobs.slice(0,5).map(job => <JobRow key={job.id} job={job} onClick={() => void openJob(job)}/>)}</div>}
              </section>
              <section className="aura-surface aura-next"><div className="aura-surface-heading"><div><h3>Signals to follow up</h3><p>Action items extracted by Aura</p></div><button onClick={() => navigate('actions')}>Explore <ArrowRight/></button></div>
                {actionItems.length ? actionItems.slice(0,5).map(item => <button className="aura-action-preview" key={item.id} onClick={() => { const j=jobs.find(x=>x.id===item.jobId); if(j) void openJob(j); }}><span><CheckCircle2/></span><span><b>{item.text}</b><small>{item.title}</small></span><ArrowRight/></button>) : <div className="aura-mini-empty"><ListChecks/><b>No action items yet</b><span>Once Aura analyzes a recording, extracted follow-ups will appear here.</span></div>}
              </section>
            </div>
            <div className="aura-footnote"><Sparkles size={14}/> Every number and item above comes from your authenticated analysis history.</div>
          </motion.section>}

          {page === 'recordings' && <motion.section key="recordings" className="aura-page" initial={{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-8}}>
            {selectedId && current ? <RecordingDetail job={current} tab={detailTab} setTab={setDetailTab} onBack={() => setSelectedId(null)} onExport={exportReport} chatMessages={chatMessages} chatInput={chatInput} setChatInput={setChatInput} ask={ask} chatBusy={chatBusy}/> :
            <><div className="aura-page-heading compact"><div><div className="aura-eyebrow"><span/> YOUR LIBRARY</div><h1>Recordings <em>library.</em></h1><p>Every analysis you've created, with its current processing status.</p></div><button className="aura-primary" onClick={() => setModal(true)}><Plus/> New analysis</button></div>
              <div className="aura-toolbar"><div className="aura-searchbox"><Search/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search titles, summaries and transcripts…"/></div><button className="aura-secondary" onClick={() => void refresh()}>{refreshing ? <LoaderCircle className="aura-spin"/> : 'Refresh history'}</button></div>
              <div className="aura-surface aura-library">{loading ? <div className="aura-empty"><LoaderCircle className="aura-spin"/> Loading analyses…</div> : searchable.length ? searchable.map(job=><JobRow key={job.id} job={job} onClick={() => void openJob(job)} large/>) : <EmptyState icon={<FolderOpen/>} title={query ? 'No matching recordings' : 'No recordings yet'} copy={query ? 'Try another search term.' : 'Upload an audio or video file to create your first analysis.'} action={query ? undefined : 'Create an analysis'} onAction={() => setModal(true)}/>}</div>
            </>}
          </motion.section>}

          {page === 'actions' && <motion.section key="actions" className="aura-page" initial={{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-8}}>
            <div className="aura-page-heading compact"><div><div className="aura-eyebrow"><span/> FOLLOW-THROUGH</div><h1>Action items <em>from your meetings.</em></h1><p>Tasks below are extracted from completed analyses. Open a recording to see their full context.</p></div></div>
            <div className="aura-surface aura-library">{actionItems.length ? actionItems.map(item=><button className="aura-action-row" key={item.id} onClick={() => { const j=jobs.find(x=>x.id===item.jobId); if(j) void openJob(j); }}><span className="aura-action-check"><CheckCircle2/></span><span><b>{item.text}</b><small>{item.title}</small></span><ArrowRight/></button>) : <EmptyState icon={<ListChecks/>} title="No extracted action items" copy="When an analysis is complete, Aura's extracted follow-ups will be listed here." action="Analyze a recording" onAction={() => setModal(true)}/>}</div>
          </motion.section>}

          {page === 'search' && <motion.section key="search" className="aura-page" initial={{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-8}}>
            <div className="aura-page-heading compact"><div><div className="aura-eyebrow"><span/> FIND THE SIGNAL</div><h1>Search your <em>conversations.</em></h1><p>Find details across the titles, summaries, action items and transcripts Aura has processed.</p></div></div>
            <div className="aura-searchbox aura-search-large"><Search/><input autoFocus value={query} onChange={e=>setQuery(e.target.value)} placeholder="Try “launch date”, “customer feedback” or a name…"/></div>
            <div className="aura-search-results">{query.trim() ? searchable.map(job=><JobRow key={job.id} job={job} onClick={() => void openJob(job)} large/>) : <div className="aura-search-hint"><Search/><b>Search across your own workspace</b><span>Type a phrase to find matching recordings and transcript content.</span></div>}{query.trim() && !searchable.length && <EmptyState icon={<Search/>} title="No matches found" copy="Try a different keyword or phrase."/>}</div>
          </motion.section>}

          {page === 'settings' && <motion.section key="settings" className="aura-page" initial={{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-8}}>
            <div className="aura-page-heading compact"><div><div className="aura-eyebrow"><span/> PREFERENCES</div><h1>Workspace <em>settings.</em></h1><p>Account and session controls for your Aura workspace.</p></div></div>
            <div className="aura-settings-grid"><section className="aura-surface"><div className="aura-settings-icon"><Settings2/></div><h3>Account session</h3><p>Your workspace is protected by Supabase authentication. Only analyses associated with your signed-in account are listed.</p><div className="aura-setting-line"><span>Authentication</span><b className="aura-status-good">Connected</b></div><div className="aura-setting-line"><span>Workspace recordings</span><b>{jobs.length}</b></div><div className="aura-setting-line"><span>Theme</span><button onClick={() => setDark(v=>!v)}>{dark ? 'Dark' : 'Light'} · Change</button></div><button className="aura-danger-button" onClick={() => void supabase?.auth.signOut()}><LogOut size={16}/> Sign out</button></section>
              <section className="aura-surface"><div className="aura-settings-icon"><Activity/></div><h3>Data & availability</h3><p>Current deployment stores analysis jobs in the API process memory. This means history can disappear when the free Render service restarts or sleeps.</p><div className="aura-setting-line"><span>History in current API process</span><b>{jobs.length} records</b></div><div className="aura-setting-line"><span>Persistent database history</span><b className="aura-status-warn">Not configured</b></div><div className="aura-setting-note">A persistent Supabase-backed analysis table is the next infrastructure step for durable history and saved task status.</div></section></div>
          </motion.section>}
        </AnimatePresence>
      </div>
    </main>

    <AnimatePresence>{modal && <motion.div className="aura-modal-backdrop" initial={{opacity:0}} animate={{opacity:1}} exit={{opacity:0}} onMouseDown={e=>{if(e.target===e.currentTarget)setModal(false);}}><motion.div className="aura-modal" initial={{opacity:0,y:18,scale:.98}} animate={{opacity:1,y:0,scale:1}} exit={{opacity:0,y:12}}><div className="aura-modal-head"><div><div className="aura-eyebrow"><span/> NEW ANALYSIS · STEP 1 OF 2</div><h2>Start with a recording.</h2><p>Upload a conversation and Aura will turn it into clear, searchable insights.</p></div><button className="aura-icon-button" onClick={()=>setModal(false)}><X/></button></div><div className={'aura-upload-zone ' + (dragActive ? 'drag-active' : '') + (file ? ' has-file' : '')}
        role="button" tabIndex={0}
        onClick={()=>fileRef.current?.click()}
        onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();fileRef.current?.click();}}}
        onDragOver={e=>{e.preventDefault();setDragActive(true);}}
        onDragLeave={e=>{e.preventDefault();setDragActive(false);}}
        onDrop={e=>{e.preventDefault();setDragActive(false);const dropped=e.dataTransfer.files?.[0];if(dropped)setFile(dropped);}}>
        <input ref={fileRef} type="file" hidden accept=".mp3,.mp4,.wav,.m4a,.mov,.mkv,.webm" onChange={e=>setFile(e.target.files?.[0] || null)}/>
        <span className="aura-upload-icon">{file ? <CheckCircle2/> : <Upload/>}</span>
        <b>{file ? file.name : dragActive ? 'Drop your recording here' : 'Drop your recording here'}</b>
        <span>{file ? (file.size/1048576).toFixed(1)+' MB · Ready to analyze' : 'or click to browse your device'}</span>
        {!file && <small>MP3 · MP4 · WAV · M4A · MOV · MKV · WEBM</small>}
        {file && <button type="button" className="aura-file-change" onClick={e=>{e.stopPropagation();setFile(null);if(fileRef.current)fileRef.current.value='';}}>Choose a different file</button>}
      </div>
      <div className="aura-upload-step-note"><span>01</span><div><b>Choose your source</b><small>Your original file stays on the analysis server only while it is being processed.</small></div></div><label className="aura-field">TRANSCRIPTION LANGUAGE<select value={language} onChange={e=>setLanguage(e.target.value)}><option value="english">English</option><option value="hinglish">Hinglish</option></select></label>
      <div className="aura-modal-footer"><span><Clock3/> Analysis runs on your Aura API</span><button className="aura-primary" disabled={submitting} onClick={()=>void analyze()}>{submitting ? <LoaderCircle className="aura-spin"/> : <Sparkles/>} {submitting ? 'Starting…' : 'Start analysis'} <ArrowRight/></button></div></motion.div></motion.div>}</AnimatePresence>
    <AnimatePresence>{toast && <motion.div className="aura-toast" initial={{opacity:0,y:10}} animate={{opacity:1,y:0}} exit={{opacity:0}}><CheckCircle2/>{toast}</motion.div>}</AnimatePresence>
  </div>;
}

function EmptyState({icon,title,copy,action,onAction}:{icon:ReactNode;title:string;copy:string;action?:string;onAction?:()=>void}) {
  return <div className="aura-empty-state"><span>{icon}</span><h3>{title}</h3><p>{copy}</p>{action && <button onClick={onAction}>{action} <ArrowRight size={15}/></button>}</div>;
}
function JobRow({job,onClick,large=false}:{job:AnalysisJob;onClick:()=>void;large?:boolean}) {
  const Icon = job.source_type === 'youtube' ? Youtube : FileAudio;
  return <button className={'aura-job-row ' + (large?'large':'')} onClick={onClick}><span className="aura-job-icon"><Icon/></span><span className="aura-job-copy"><b>{job.result?.title || (job.source_type === 'youtube' ? 'YouTube recording' : 'Uploaded recording')}</b><small>{dateLabel(job.created_at)} <i>·</i> {(job.language || 'English').toUpperCase()} <i>·</i> {job.source_type === 'youtube' ? 'YouTube' : 'File upload'}</small>{job.status === 'failed' && <small className="aura-job-error">{job.error || 'Analysis failed'}</small>}</span><span className={'aura-job-status ' + job.status}>{job.status === 'processing' || job.status === 'queued' ? <LoaderCircle className="aura-spin"/> : <i/>}{statusLabel(job.status)}</span><ArrowRight className="aura-row-arrow"/></button>;
}
function RecordingDetail({job,tab,setTab,onBack,onExport,chatMessages,chatInput,setChatInput,ask,chatBusy}:{job:AnalysisJob;tab:DetailTab;setTab:(t:DetailTab)=>void;onBack:()=>void;onExport:()=>void;chatMessages:{role:'assistant'|'user';text:string}[];chatInput:string;setChatInput:(s:string)=>void;ask:(q?:string)=>void;chatBusy:boolean}) {
  const r=job.result;
  const tabs: {id:DetailTab;label:string;icon:typeof FileText}[]=[{id:'summary',label:'Summary',icon:FileText},{id:'transcript',label:'Transcript',icon:AudioLines},{id:'decisions',label:'Decisions',icon:CheckCircle2},{id:'questions',label:'Open questions',icon:MessageCircle},{id:'ask',label:'Ask Aura',icon:Sparkles}];
  return <div className="aura-detail"><button className="aura-back-link" onClick={onBack}><ArrowLeft/> Back to recordings</button><div className="aura-detail-heading"><div><div className="aura-eyebrow"><span/> RECORDING INTELLIGENCE</div><h1>{r?.title || (job.source_type==='youtube'?'YouTube recording':'Uploaded recording')}</h1><p>{dateLabel(job.created_at)} · {(job.language || 'English').toUpperCase()} · {statusLabel(job.status)}</p></div>{r && <button className="aura-primary aura-pdf-button" onClick={onExport}><ArrowDownToLine/> Download PDF report</button>}</div>
    {job.status !== 'completed' ? <div className="aura-surface aura-processing-state"><LoaderCircle className="aura-spin"/><h3>{job.status==='failed'?'This analysis needs attention':job.status==='queued'?'Your recording is queued':'Aura is analyzing your recording'}</h3><p>{job.error || job.stage || 'Your recording will appear here when processing is complete.'}</p></div> : !r ? <div className="aura-surface aura-empty">Loading analysis details…</div> : <>
      <div className="aura-detail-tabs">{tabs.map(t=>{const Icon=t.icon;return <button key={t.id} className={tab===t.id?'active':''} onClick={()=>setTab(t.id)}><Icon/>{t.label}</button>;})}</div>
      <div className="aura-detail-content">
        {tab==='summary' && <div className="aura-surface aura-summary"><div className="aura-content-eyebrow"><Sparkles/> EXECUTIVE SUMMARY</div><FormattedContent value={r.summary || 'No summary was returned for this recording.'}/><div className="aura-insight-grid"><article><span><ListChecks/></span><small>ACTION ITEMS</small><b>{lines(r.action_items).length}</b><p>{lines(r.action_items).slice(0,3).join(' · ') || 'No action items extracted'}</p></article><article><span><CheckCircle2/></span><small>KEY DECISIONS</small><b>{lines(r.key_decisions).length}</b><p>{lines(r.key_decisions).slice(0,3).join(' · ') || 'No decisions extracted'}</p></article><article><span><MessageCircle/></span><small>OPEN QUESTIONS</small><b>{lines(r.open_questions).length}</b><p>{lines(r.open_questions).slice(0,3).join(' · ') || 'No open questions extracted'}</p></article></div></div>}
        {tab==='transcript' && <div className="aura-surface"><div className="aura-surface-heading"><div><h3>Full transcript</h3><p>{r.word_count?.toLocaleString() || r.transcript.split(/\s+/).filter(Boolean).length.toLocaleString()} words · {r.character_count?.toLocaleString() || r.transcript.length.toLocaleString()} characters</p></div><button onClick={()=>saveText('aura-transcript.txt',r.transcript)}><ArrowDownToLine/> Download</button></div><div className="aura-transcript aura-transcript-formatted">{(r.transcript || 'No transcript available.').split('\n\n').filter(Boolean).map((paragraph,i)=><p key={i}>{paragraph.trim()}</p>)}</div></div>}
        {tab==='decisions' && <ContentList title="Key decisions" value={r.key_decisions} icon={<CheckCircle2/>}/>}
        {tab==='questions' && <ContentList title="Open questions" value={r.open_questions} icon={<MessageCircle/>}/>}
        {tab==='ask' && <div className="aura-surface aura-chat"><div className="aura-chat-intro"><span><Sparkles/></span><h3>Ask this recording anything.</h3><p>Answers are generated from this recording's retrieval pipeline.</p></div><div className="aura-chat-suggestions">{['What were the key decisions?','Summarize the risks discussed','List owners and deadlines'].map(q=><button key={q} onClick={()=>ask(q)}>{q}<ArrowRight/></button>)}</div><div className="aura-chat-messages">{chatMessages.map((m,i)=><div key={i} className={'aura-chat-message '+m.role}><span>{m.role==='assistant'?<Sparkles/>:'You'}</span><p>{m.text}</p></div>)}{chatBusy&&<div className="aura-chat-message assistant"><span><Sparkles/></span><p><LoaderCircle className="aura-spin"/> Thinking…</p></div>}</div><form className="aura-chat-form" onSubmit={e=>{e.preventDefault();ask();}}><input value={chatInput} onChange={e=>setChatInput(e.target.value)} placeholder="Ask a question about this recording…"/><button disabled={!chatInput.trim()||chatBusy}><Send/></button></form></div>}
      </div>
    </>}
  </div>;
}
function FormattedContent({value}:{value:string}) {
  const normalized = (value || '')
    .replace(/\r/g, '')
    .replace(/\s+\*\*(?=[^*]+\*\*\s*(?:[:—–-]))/g, '\n**')
    .replace(/\s+(?=(?:[-•]\s+|\d+[.)]\s+))/g, '\n')
    .replace(/\s+(?=\*\*(?:Meeting Summary|Problem Statement|Proposed Solution|Key Capabilities|Performance & Cost Impact|Best-Practice Recommendations|Strategic Takeaway|Action Items|Key Decisions|Open Questions)\*\*)/gi, '\n');
  const blocks = normalized.split(/\n+/).map(line => line.trim()).filter(Boolean);
  const inline = (text:string) => text.split(/(\*\*[^*]+\*\*)/g).map((part,index) =>
    part.startsWith('**') && part.endsWith('**')
      ? <strong key={index}>{part.slice(2,-2)}</strong> : part
  );
  return <div className="aura-formatted-content">{blocks.map((raw,i)=>{
    const heading = raw.match(/^#{1,3}\s+(.+)/);
    const bullet = raw.match(/^(?:[-*•]|\d+[.)])\s+(.+)/);
    const label = !heading && !bullet ? raw.match(/^\*\*([^*]+)\*\*\s*[:—–-]\s*(.*)$/) : null;
    if (heading) return <h3 key={i}>{inline(heading[1])}</h3>;
    if (label) return <section className="aura-formatted-section" key={i}><h3>{label[1]}</h3>{label[2] && <p>{inline(label[2])}</p>}</section>;
    if (bullet) return <div className="aura-formatted-bullet" key={i}><span/><p>{inline(bullet[1])}</p></div>;
    return <p key={i}>{inline(raw.replace(/^\*\*(.*?)\*\*$/, '$1'))}</p>;
  })}</div>;
}
function ContentList({title,value,icon}:{title:string;value?:string;icon:ReactNode}) {
  const items=lines(value);
  return <div className="aura-surface"><div className="aura-surface-heading"><div><h3>{title}</h3><p>Extracted from this recording</p></div></div>{items.length ? <div className="aura-content-list">{items.map((item,i)=><article key={i}><span className="aura-list-index">{String(i+1).padStart(2,'0')}</span><span className="aura-list-icon">{icon}</span><p>{item.replace(/^\*\*(.*?)\*\*:?\s*/, '')}</p></article>)}</div> : <EmptyState icon={icon} title={'No '+title.toLowerCase()+' extracted'} copy="Aura did not identify any items in this recording."/>}</div>;
}
