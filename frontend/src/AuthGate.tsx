import { FormEvent, useEffect, useState } from 'react';
import { Session } from '@supabase/supabase-js';
import { ArrowRight, AudioLines, Check, LockKeyhole, Mail, Sparkles } from 'lucide-react';
import App from './App';
import { supabase, supabaseConfigured } from './supabase';

export default function AuthGate() {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [mode, setMode] = useState<'signin' | 'signup' | 'reset'>('signin');
  const [authOpen, setAuthOpen] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!supabase) { setLoading(false); return; }
    supabase.auth.getSession().then(({ data }) => { setSession(data.session); setLoading(false); });
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!supabase) return;
    setBusy(true); setError(''); setNotice('');
    try {
      if (mode === 'signup') {
        const { data, error: e } = await supabase.auth.signUp({ email, password, options: { data: { full_name: name }, emailRedirectTo: window.location.origin } });
        if (e) throw e;
        setNotice(data.session ? 'Your account is ready.' : 'Check your inbox to confirm your email, then sign in.');
        setMode('signin');
      } else if (mode === 'reset') {
        const { error: e } = await supabase.auth.resetPasswordForEmail(email, { redirectTo: window.location.origin });
        if (e) throw e;
        setNotice('Password reset instructions have been sent if that email is registered.');
      } else {
        const { error: e } = await supabase.auth.signInWithPassword({ email, password });
        if (e) throw e;
      }
    } catch (e) { setError(e instanceof Error ? e.message : 'Authentication failed.'); }
    finally { setBusy(false); }
  };

  if (loading) return <div className="auth-loading">Loading Aura…</div>;
  if (session) return <App userEmail={session.user.email || ""} />;
  return <div className="public-site">
    <header className="public-nav"><a className="public-brand" href="#"><span><AudioLines/></span>aura<span className="brand-dot">.</span></a><nav><a href="#features">Features</a><a href="#how">How it works</a></nav><button className="public-nav-cta" onClick={() => { setMode('signin'); setAuthOpen(true); }}>Sign in <ArrowRight size={15}/></button></header>
    <main>
      <section className="public-hero">
      <div className="public-grid-glow"/>
      <div className="public-orbit orbit-one"/><div className="public-orbit orbit-two"/><div className="public-orbit orbit-three"/>
      <div className="public-copy">
        <div className="public-kicker"><Sparkles size={14}/> THE CONVERSATION INTELLIGENCE STUDIO</div>
        <h1>Turn the noise<br/>into <em>momentum.</em></h1>
        <p>Meetings are full of decisions, ideas and promises. Aura catches the signal, structures the details and gives every conversation a next step.</p>
        <div className="public-actions"><button onClick={() => { setMode('signup'); document.getElementById('auth-card')?.scrollIntoView({ behavior: 'smooth' }); }}>Enter your workspace <ArrowRight size={16}/></button><a href="#how">Explore the workflow <ArrowRight size={14}/></a></div>
        <div className="public-proof"><span><Check/> Structured meeting briefs</span><span><Check/> English + Hinglish</span><span><Check/> Ask across your recording</span></div>
      </div>
      <div className="public-preview">
        <div className="preview-top"><span className="preview-dot"/><span className="preview-dot"/><span className="preview-dot"/> <small>AURA / LIVE INTELLIGENCE</small></div>
        <div className="preview-signal-head"><span>CONVERSATION SIGNAL</span><b>01 <i/> 03</b></div>
        <div className="preview-wave"><AudioLines/><div>{Array.from({length:36},(_,i)=><i key={i} style={{height: 8 + Math.abs(Math.sin(i*.62))*39 + (i%4)*3}}/>)}</div></div>
        <div className="preview-insight"><span><Sparkles size={16}/></span><div><b>Executive brief generated</b><small>Context · themes · key takeaways</small></div><strong>READY</strong></div>
        <div className="preview-task"><span className="preview-check"><Check size={12}/></span><div><b>Follow-up captured</b><small>Owner and next step identified</small></div></div>
        <div className="preview-float preview-float-a"><span>✳</span><b>9</b><small>Decisions</small></div>
        <div className="preview-float preview-float-b"><span>↗</span><b>3</b><small>Next steps</small></div>
      </div>
      <div className="public-scroll-cue"><span/> SCROLL TO EXPLORE</div>
    </section>
      <section id="features" className="public-features"><div><small>LESS NOTE-TAKING. MORE MOMENTUM.</small><h2>From conversation to <em>clear next steps.</em></h2></div><div className="feature-grid"><article><span>01</span><h3>Understand the signal</h3><p>Turn long recordings into concise summaries, themes and key decisions.</p></article><article><span>02</span><h3>Know what happens next</h3><p>Surface action items, owners, deadlines and unanswered questions.</p></article><article><span>03</span><h3>Ask and explore</h3><p>Ask questions about your recording and find the context you need.</p></article></div></section>
      <section id="how" className="public-how"><div><small>THREE SIMPLE STEPS</small><h2>Clarity, from the first upload.</h2></div><div className="how-steps"><p><b>1</b><strong>Add a recording</strong><span>Paste a video link or upload an audio/video file.</span></p><p><b>2</b><strong>Let Aura process it</strong><span>Transcription and AI analysis bring the details together.</span></p><p><b>3</b><strong>Move forward</strong><span>Review decisions, follow-ups and ask your recording anything.</span></p></div></section>

    </main>
      {authOpen && <div className="auth-overlay" role="presentation" onMouseDown={event=>{if(event.target===event.currentTarget)setAuthOpen(false);}}><div className="auth-card auth-dialog" id="auth-card" role="dialog" aria-modal="true" aria-labelledby="auth-title"><button className="auth-close" aria-label="Close sign in" onClick={()=>setAuthOpen(false)}>×</button><div className="auth-card"><div className="auth-card-mark"><AudioLines/></div><small className="auth-eyebrow">{mode === 'signup' ? 'YOUR CLEARER WORKFLOW STARTS HERE' : mode === 'reset' ? 'ACCOUNT RECOVERY' : 'WELCOME BACK'}</small><h2 id="auth-title">{mode === 'signup' ? 'Create your Aura account' : mode === 'reset' ? 'Reset your password' : 'Sign in to Aura'}</h2><p>{mode === 'signup' ? 'Save your workspace and get more from every conversation.' : mode === 'reset' ? 'We’ll email you a secure password reset link.' : 'Your conversations, insights and next steps await.'}</p>
      {!supabaseConfigured ? <div className="auth-config-warning"><b>Authentication setup required</b><span>Add VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to your Vercel project environment variables. See the repository deployment guide.</span></div> : <form onSubmit={submit}>{mode === 'signup' && <label>Full name<input value={name} onChange={e=>setName(e.target.value)} placeholder="Your name" required/></label>}<label>Email address<span className="auth-input"><Mail/><input type="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="you@example.com" required/></span></label>{mode !== 'reset' && <label>Password<span className="auth-input"><LockKeyhole/><input type="password" value={password} onChange={e=>setPassword(e.target.value)} placeholder="At least 8 characters" minLength={8} required/></span></label>}{mode === 'signin' && <button type="button" className="forgot-link" onClick={()=>{setMode('reset');setNotice('');setError('');}}>Forgot password?</button>}{error&&<div className="auth-error">{error}</div>}{notice&&<div className="auth-notice">{notice}</div>}<button className="auth-submit" disabled={busy}>{busy?'Please wait…':mode==='signup'?'Create account':mode==='reset'?'Send reset link':'Sign in'} <ArrowRight size={16}/></button></form>}
      {supabaseConfigured&&<div className="auth-switch">{mode==='signup'?'Already have an account?':mode==='reset'?'Remembered your password?':"New to Aura?"} <button onClick={()=>{setMode(mode==='signup'||mode==='reset'?'signin':'signup');setError('');setNotice('');}}>{mode==='signup'||mode==='reset'?'Sign in':'Create an account'}</button></div>}</div></div></div>}
    <footer className="public-footer"><a className="public-brand" href="#"><span><AudioLines/></span>aura<span className="brand-dot">.</span></a><span>Make every conversation count.</span><span>© {new Date().getFullYear()} Aura</span></footer>
  </div>;
}
