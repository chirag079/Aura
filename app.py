import html
import os
import re
import tempfile

import streamlit as st
from dotenv import load_dotenv

from utils.audio_processor import process_input
from core.export import build_transcript_pdf
from core.transcriber import transcribe_all
from core.summarizer import summarize, generate_title
from core.extractor import (
    extract_action_items,
    extract_key_decisions,
    extract_questions,
)
from core.rag_engine import build_rag_chain, ask_question


# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

st.set_page_config(
    page_title="Aura | Meeting & Video Intelligence",
    page_icon=":material/graphic_eq:",
    layout="wide",
    initial_sidebar_state="expanded",
)

LANGUAGES = {"English": "english", "Hinglish": "hinglish"}

SUGGESTED_PROMPTS = [
    "What are the most important takeaways?",
    "What decisions were made?",
    "What action items are pending?",
]

USER_AVATAR = ":material/person:"
AI_AVATAR = ":material/auto_awesome:"


# ============================================================
# SESSION STATE
# ============================================================

def initialize_session_state():
    defaults = {
        "theme": "light",
        "result": None,
        "chat_history": [],
        "uploaded_temp_path": None,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


# ============================================================
# THEMES
# ============================================================

THEMES = {
    "light": {
        "bg": "#F5F6F8",
        "sidebar": "#FFFFFF",
        "surface": "#FFFFFF",
        "surface_alt": "#EEF0F4",
        "input": "#FFFFFF",
        "text": "#111827",
        "muted": "#5F6B7A",
        "border": "#E1E4EA",
        "accent": "#1E3A5F",
        "on_accent": "#FFFFFF",
        "brass": "#9A7A2E",
        "focus": "rgba(30,58,95,0.18)",
    },
    "dark": {
        "bg": "#0D1015",
        "sidebar": "#11151B",
        "surface": "#151A21",
        "surface_alt": "#1C222B",
        "input": "#11151B",
        "text": "#E8EAEE",
        "muted": "#8E98A6",
        "border": "#262D38",
        "accent": "#9DB8DE",
        "on_accent": "#0D1015",
        "brass": "#C8A55A",
        "focus": "rgba(157,184,222,0.25)",
    },
}

BASE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&display=swap');

html, body, .stApp, [data-testid="stAppViewContainer"] {
    font-family: 'IBM Plex Sans', sans-serif;
    background: var(--bg);
    color: var(--text);
}
[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }

.block-container { max-width: 1180px; padding-top: 2.2rem; padding-bottom: 4rem; }
[data-testid="stMain"] .block-container { animation: fadeIn .5s ease both; }

/* Text colours follow the chosen theme */
.stMarkdown, .stMarkdown p, .stMarkdown li, .stMarkdown span,
[data-testid="stWidgetLabel"] p, label, .stRadio label { color: var(--text); }
[data-testid="stCaptionContainer"], .stCaption, small { color: var(--muted) !important; }
h1, h2, h3, h4 {
    font-family: 'Source Serif 4', Georgia, serif !important;
    color: var(--text) !important;
    letter-spacing: -0.01em;
}
hr { border-color: var(--border) !important; }

/* ---------- Sidebar ---------- */
[data-testid="stSidebar"] { background: var(--sidebar); border-right: 1px solid var(--border); }
[data-testid="stSidebar"] h4 {
    font-family: 'IBM Plex Sans', sans-serif !important;
    font-size: .8rem; font-weight: 600; color: var(--muted) !important;
    letter-spacing: .02em; margin-bottom: .2rem;
}
.brand {
    font-family: 'Source Serif 4', Georgia, serif;
    font-size: 1.7rem; font-weight: 700; letter-spacing: -0.02em;
    color: var(--text); line-height: 1;
}
.brand i { color: var(--brass); font-style: normal; }
.brand-sub { color: var(--muted); font-size: .8rem; margin-top: 6px; }

/* ---------- Page header ---------- */
.kicker { color: var(--brass); font-size: .85rem; font-weight: 600; margin-bottom: .5rem; }
.page-title {
    font-family: 'Source Serif 4', Georgia, serif;
    font-size: clamp(1.9rem, 3.4vw, 2.7rem);
    line-height: 1.15; font-weight: 700; letter-spacing: -0.02em;
    color: var(--text); margin: 0; max-width: 860px;
}
.page-sub { color: var(--muted); font-size: 1.02rem; line-height: 1.7; margin-top: .9rem; max-width: 640px; }

.stat-strip {
    display: flex; flex-wrap: wrap; gap: 0;
    margin: 1.6rem 0 1.4rem;
    border-top: 1px solid var(--border); border-bottom: 1px solid var(--border);
}
.stat { padding: .9rem 2.2rem .9rem 0; margin-right: 2.2rem; border-right: 1px solid var(--border); }
.stat:last-child { border-right: none; }
.stat-value { font-family: 'Source Serif 4', Georgia, serif; font-size: 1.45rem; font-weight: 600; color: var(--text); }
.stat-label { color: var(--muted); font-size: .8rem; margin-top: 2px; }

/* ---------- Landing steps ---------- */
.step { border-top: 2px solid var(--text); padding-top: .9rem; margin-top: 1rem; }
.step-num { font-family: 'Source Serif 4', Georgia, serif; color: var(--brass); font-size: 1.1rem; font-weight: 600; }
.step-title { font-family: 'Source Serif 4', Georgia, serif; font-size: 1.2rem; font-weight: 600; margin: .2rem 0 .4rem; color: var(--text); }
.step-text { color: var(--muted); font-size: .94rem; line-height: 1.7; }

/* ---------- Content cards ---------- */
[class*="st-key-card-"] {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 1.3rem 1.5rem 1.1rem;
    margin-bottom: 1rem;
}
.card-title {
    font-family: 'Source Serif 4', Georgia, serif;
    font-size: 1.15rem; font-weight: 600; color: var(--text);
    padding-bottom: .6rem; margin-bottom: .7rem;
    border-bottom: 1px solid var(--border);
}
[class*="st-key-card-"] p, [class*="st-key-card-"] li { font-size: .96rem; line-height: 1.75; }
.st-key-card-summary p { font-family: 'Source Serif 4', Georgia, serif; font-size: 1.08rem; line-height: 1.85; }

/* ---------- Buttons ---------- */
.stButton > button, .stDownloadButton > button {
    border-radius: 8px !important; font-weight: 500 !important;
    transition: background .2s ease, border-color .2s ease !important;
}
.stButton > button:not([kind="primary"]), .stDownloadButton > button {
    background: var(--surface) !important; color: var(--text) !important;
    border: 1px solid var(--border) !important;
}
.stButton > button:not([kind="primary"]) *, .stDownloadButton > button * { color: var(--text) !important; }
.stButton > button:not([kind="primary"]):hover, .stDownloadButton > button:hover {
    border-color: var(--accent) !important; background: var(--surface-alt) !important;
}
.stButton > button[kind="primary"] {
    background: var(--accent) !important; border: 1px solid var(--accent) !important;
    color: var(--on-accent) !important;
}
.stButton > button[kind="primary"] * { color: var(--on-accent) !important; }
.stButton > button[kind="primary"]:hover { filter: brightness(1.12); }
.stButton > button:disabled { opacity: .45; }
button:focus-visible { outline: 2px solid var(--accent) !important; outline-offset: 2px; }

/* ---------- Inputs ---------- */
div[data-baseweb="input"] > div, div[data-baseweb="select"] > div,
[data-testid="stFileUploaderDropzone"], .stTextArea textarea {
    background-color: var(--input) !important;
    border-color: var(--border) !important;
    border-radius: 8px !important;
    color: var(--text) !important;
}
div[data-baseweb="input"] > div:focus-within, div[data-baseweb="select"] > div:focus-within {
    border-color: var(--accent) !important; box-shadow: 0 0 0 3px var(--focus) !important;
}
div[data-baseweb="input"] input, textarea { color: var(--text) !important; -webkit-text-fill-color: var(--text) !important; }
input::placeholder, textarea::placeholder { color: var(--muted) !important; opacity: .8; }
[data-testid="stFileUploaderDropzone"] * { color: var(--text); }

/* ---------- Tabs ---------- */
.stTabs [data-baseweb="tab-list"] { gap: 1.6rem; border-bottom: 1px solid var(--border); }
.stTabs [data-baseweb="tab"] {
    height: 44px; padding: 0; background: transparent; color: var(--muted); font-weight: 500;
}
.stTabs [aria-selected="true"] { color: var(--text) !important; }
.stTabs [data-baseweb="tab-highlight"] { background-color: var(--accent) !important; height: 2px; }
.stTabs [data-baseweb="tab-border"] { display: none; }
.stTabs [data-baseweb="tab-panel"] { padding-top: 1.4rem; }

/* ---------- Chat ---------- */
[data-testid="stChatMessage"] {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 10px; padding: 1rem 1.1rem; margin-bottom: .7rem;
}
[data-testid="stChatMessage"] [data-testid*="Avatar"] {
    background: var(--accent) !important; color: var(--on-accent) !important; border-radius: 8px !important;
}
[data-testid="stChatInput"] { border-radius: 10px !important; border: 1px solid var(--border) !important; background: var(--input) !important; }
.skeleton {
    height: 12px; border-radius: 6px; margin: 10px 0;
    background: linear-gradient(90deg, var(--surface-alt) 25%, var(--border) 50%, var(--surface-alt) 75%);
    background-size: 200% 100%; animation: shimmer 1.4s linear infinite;
}

/* ---------- Transcript ---------- */
.transcript-box {
    height: 460px; overflow-y: auto; padding: 1.2rem 1.4rem;
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    color: var(--text); white-space: pre-wrap; overflow-wrap: anywhere;
    font-size: .95rem; line-height: 1.85;
}
.transcript-box mark { background: #F2D675; color: #171717; border-radius: 3px; padding: 1px 2px; }

/* ---------- Misc ---------- */
[data-testid="stExpander"], [data-testid="stStatusWidget"], details {
    background: var(--surface) !important; border: 1px solid var(--border) !important; border-radius: 10px !important;
}
[data-testid="stAlert"] { border-radius: 10px; }
.status-ok { display: inline-flex; align-items: center; gap: 8px; color: var(--text); font-size: .85rem; font-weight: 500; }
.status-ok::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: #2E9E6B; }

@keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
@keyframes shimmer { from { background-position: 200% 0; } to { background-position: -50% 0; } }
@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation-duration: .01ms !important; transition-duration: .01ms !important; }
}
"""


def inject_styles():
    t = THEMES[st.session_state.theme]
    variables = (
        ":root{"
        f"--bg:{t['bg']};--sidebar:{t['sidebar']};--surface:{t['surface']};"
        f"--surface-alt:{t['surface_alt']};--input:{t['input']};--text:{t['text']};"
        f"--muted:{t['muted']};--border:{t['border']};--accent:{t['accent']};"
        f"--on-accent:{t['on_accent']};--brass:{t['brass']};--focus:{t['focus']};"
        "}"
    )
    css = "\n".join(line.strip() for line in (variables + BASE_CSS).splitlines() if line.strip())
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


# ============================================================
# UI HELPERS
# ============================================================

def render_page_header(title: str, subtitle: str = "", kicker: str = ""):
    kicker_html = f'<div class="kicker">{html.escape(kicker)}</div>' if kicker else ""
    sub_html = f'<p class="page-sub">{html.escape(subtitle)}</p>' if subtitle else ""
    st.markdown(
        f'{kicker_html}<h1 class="page-title">{html.escape(title)}</h1>{sub_html}',
        unsafe_allow_html=True,
    )


def render_stat_strip(stats):
    items = "".join(
        f'<div class="stat"><div class="stat-value">{html.escape(value)}</div>'
        f'<div class="stat-label">{html.escape(label)}</div></div>'
        for label, value in stats
    )
    st.markdown(f'<div class="stat-strip">{items}</div>', unsafe_allow_html=True)


def render_card(title: str, content, key: str):
    """A bordered section; content is rendered as markdown so lists display properly."""
    text = str(content).strip() if content else ""
    with st.container(key=f"card-{key}"):
        st.markdown(f'<div class="card-title">{html.escape(title)}</div>', unsafe_allow_html=True)
        st.markdown(text or "_Nothing identified in this recording._")


def render_step(number: str, title: str, text: str):
    st.markdown(
        f"""
        <div class="step">
            <div class="step-num">{html.escape(number)}</div>
            <div class="step-title">{html.escape(title)}</div>
            <div class="step-text">{html.escape(text)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def save_uploaded_file(uploaded_file) -> str:
    suffix = os.path.splitext(uploaded_file.name)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
        temp_file.write(uploaded_file.getbuffer())
        return temp_file.name


def safe_filename(name: str, fallback: str = "transcript") -> str:
    cleaned = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:50].strip("_")
    return cleaned or fallback


def clear_session():
    temp_path = st.session_state.get("uploaded_temp_path")
    if temp_path and os.path.exists(temp_path):
        try:
            os.remove(temp_path)
        except OSError:
            pass
    st.session_state.result = None
    st.session_state.chat_history = []
    st.session_state.uploaded_temp_path = None


# ============================================================
# SIDEBAR
# ============================================================

def render_sidebar():
    with st.sidebar:
        top_left, top_right = st.columns([4, 1], vertical_alignment="center")

        with top_left:
            st.markdown(
                '<div class="brand">Aura<i>.</i></div>'
                '<div class="brand-sub">Meeting &amp; video intelligence</div>',
                unsafe_allow_html=True,
            )

        with top_right:
            theme_icon = ":material/light_mode:" if st.session_state.theme == "dark" else ":material/dark_mode:"
            if st.button("", icon=theme_icon, key="theme_toggle", help="Switch theme"):
                st.session_state.theme = "light" if st.session_state.theme == "dark" else "dark"
                st.rerun()

        st.divider()
        st.markdown("#### Source")

        source_type = st.segmented_control(
            "Source type",
            ["YouTube", "Local file"],
            default="YouTube",
            label_visibility="collapsed",
        ) or "YouTube"

        source = None

        if source_type == "YouTube":
            youtube_url = st.text_input(
                "YouTube video URL",
                placeholder="https://www.youtube.com/watch?v=...",
            ).strip()
            source = youtube_url or None
        else:
            uploaded_file = st.file_uploader(
                "Upload audio or video",
                type=["mp3", "mp4", "wav", "m4a", "mov", "mkv", "webm"],
            )
            if uploaded_file is not None:
                st.caption(f"{uploaded_file.name} ({uploaded_file.size / (1024 * 1024):.1f} MB)")
                if st.button("Use this file", icon=":material/check_circle:", use_container_width=True):
                    old_path = st.session_state.get("uploaded_temp_path")
                    if old_path and os.path.exists(old_path):
                        os.remove(old_path)
                    st.session_state.uploaded_temp_path = save_uploaded_file(uploaded_file)
                source = st.session_state.get("uploaded_temp_path")

        language_label = st.selectbox("Transcription language", list(LANGUAGES.keys()))
        language = LANGUAGES[language_label]

        st.write("")
        run_clicked = st.button(
            "Analyze recording",
            icon=":material/bolt:",
            type="primary",
            use_container_width=True,
            disabled=not bool(source),
        )

        if st.session_state.result is not None:
            st.divider()
            st.markdown('<span class="status-ok">Analysis ready</span>', unsafe_allow_html=True)
            st.write("")
            if st.button("Start new analysis", icon=":material/add:", use_container_width=True):
                clear_session()
                st.rerun()

        st.divider()
        st.caption(
            "Turn recordings into summaries, decisions, action items "
            "and a searchable knowledge base."
        )

    return source, language, run_clicked


# ============================================================
# PROCESSING
# ============================================================

def process_source(source: str, language: str):
    with st.status("Analyzing your recording...", expanded=True) as status:
        st.write(":material/graphic_eq: Processing audio / video input...")
        chunks = process_input(source)

        st.write(f":material/subtitles: Transcribing {len(chunks)} audio segment(s)...")
        transcript = transcribe_all(chunks, language)

        st.write(":material/auto_awesome: Generating title and executive summary...")
        title = generate_title(transcript)
        summary = summarize(transcript)

        st.write(":material/target: Extracting action items, decisions and questions...")
        action_items = extract_action_items(transcript)
        decisions = extract_key_decisions(transcript)
        questions = extract_questions(transcript)

        st.write(":material/psychology: Building the knowledge base...")
        rag_chain = build_rag_chain(transcript)

        status.update(label="Analysis completed", state="complete", expanded=False)

    st.session_state.result = {
        "title": title,
        "transcript": transcript,
        "summary": summary,
        "action_items": action_items,
        "key_decisions": decisions,
        "open_questions": questions,
        "rag_chain": rag_chain,
        "language": language,
        "chunk_count": len(chunks),
    }
    st.session_state.chat_history = []


# ============================================================
# RESULTS
# ============================================================

def render_overview(result: dict):
    left, right = st.columns([7, 5], gap="large")
    with left:
        render_card("Executive summary", result["summary"], "summary")
        render_card("Action items", result["action_items"], "actions")
    with right:
        render_card("Key decisions", result["key_decisions"], "decisions")
        render_card("Open questions", result["open_questions"], "questions")


def render_chat(result: dict):
    st.caption("Answers are grounded in the transcript of this recording.")

    prompt_cols = st.columns(len(SUGGESTED_PROMPTS))
    for i, (col, prompt) in enumerate(zip(prompt_cols, SUGGESTED_PROMPTS)):
        with col:
            if st.button(prompt, key=f"suggested_prompt_{i}", use_container_width=True):
                st.session_state.pending_question = prompt

    st.write("")

    for message in st.session_state.chat_history:
        avatar = USER_AVATAR if message["role"] == "user" else AI_AVATAR
        with st.chat_message(message["role"], avatar=avatar):
            st.markdown(message["content"])

    typed_question = st.chat_input("Ask anything about this recording...")
    question = typed_question or st.session_state.pop("pending_question", None)

    if question:
        st.session_state.chat_history.append({"role": "user", "content": question})
        with st.chat_message("user", avatar=USER_AVATAR):
            st.markdown(question)

        with st.chat_message("assistant", avatar=AI_AVATAR):
            placeholder = st.empty()
            placeholder.markdown(
                '<div class="skeleton" style="width:85%"></div>'
                '<div class="skeleton" style="width:65%"></div>'
                '<div class="skeleton" style="width:40%"></div>',
                unsafe_allow_html=True,
            )
            try:
                answer = ask_question(result["rag_chain"], question)
                placeholder.markdown(answer)
                st.session_state.chat_history.append({"role": "assistant", "content": str(answer)})
            except Exception as error:
                placeholder.empty()
                st.error(f"Unable to answer this question: {error}", icon=":material/error:")


def get_transcript_pdf(result: dict) -> bytes:
    """Build the PDF once per analysis; Streamlit reruns on every interaction."""
    if "transcript_pdf" not in result:
        language_name = "Hinglish" if result["language"] == "hinglish" else "English"
        result["transcript_pdf"] = build_transcript_pdf(
            result["title"], result["transcript"], language_name
        )
    return result["transcript_pdf"]


def render_transcript(result: dict):
    transcript = result["transcript"]

    head_left, head_right = st.columns([3, 1], vertical_alignment="bottom")
    with head_left:
        search_term = st.text_input(
            "Search within transcript",
            placeholder="Type a word or phrase...",
            icon=":material/search:",
        )
    with head_right:
        st.download_button(
            "Download PDF",
            icon=":material/picture_as_pdf:",
            data=get_transcript_pdf(result),
            file_name=f"{safe_filename(result['title'])}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )

    if search_term:
        matches = list(re.finditer(re.escape(search_term), transcript, re.IGNORECASE))
        st.caption(f"{len(matches)} matching occurrence(s) found.")

        parts, last_end = [], 0
        for match in matches:
            parts.append(html.escape(transcript[last_end:match.start()]))
            parts.append(f"<mark>{html.escape(match.group())}</mark>")
            last_end = match.end()
        parts.append(html.escape(transcript[last_end:]))
        body = "".join(parts)
    else:
        st.caption(f"{len(transcript.split()):,} words, {len(transcript):,} characters")
        body = html.escape(transcript)

    st.markdown(f'<div class="transcript-box">{body}</div>', unsafe_allow_html=True)


def render_dashboard(result: dict):
    language_name = "Hinglish" if result["language"] == "hinglish" else "English"
    word_count = len(result["transcript"].split())

    head_left, head_right = st.columns([4, 1], vertical_alignment="bottom")
    with head_left:
        render_page_header(result["title"], kicker="Analysis complete")
    with head_right:
        report = (
            f"# {result['title']}\n\n"
            f"## Summary\n{result['summary']}\n\n"
            f"## Action Items\n{result['action_items']}\n\n"
            f"## Key Decisions\n{result['key_decisions']}\n\n"
            f"## Open Questions\n{result['open_questions']}\n\n"
            f"## Transcript\n{result['transcript']}\n"
        )
        st.download_button(
            "Download report",
            icon=":material/download:",
            data=report,
            file_name="aura_meeting_report.md",
            mime="text/markdown",
            use_container_width=True,
        )

    render_stat_strip(
        [
            ("Language", language_name),
            ("Audio segments", str(result["chunk_count"])),
            ("Transcript words", f"{word_count:,}"),
            ("Q&A index", "Ready"),
        ]
    )

    overview_tab, chat_tab, transcript_tab = st.tabs(
        [":material/insights: Insights", ":material/forum: Ask AI", ":material/article: Transcript"]
    )

    with overview_tab:
        render_overview(result)
    with chat_tab:
        render_chat(result)
    with transcript_tab:
        render_transcript(result)


def render_landing():
    render_page_header(
        "Turn conversations into clear, usable notes.",
        subtitle=(
            "Add a YouTube video or a meeting recording. Aura transcribes it, pulls out "
            "the decisions and action items, and lets you ask questions about what was said."
        ),
        kicker="Meeting & video intelligence",
    )
    st.write("")

    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        render_step(
            "1", "Transcribe",
            "Process YouTube links and local recordings in English or Hinglish.",
        )
    with c2:
        render_step(
            "2", "Extract",
            "Get a summary, action items, key decisions and unresolved questions.",
        )
    with c3:
        render_step(
            "3", "Ask",
            "Query the transcript in plain language and get answers grounded in it.",
        )

    st.write("")
    st.info(
        "Add a source in the sidebar, then select Analyze recording.",
        icon=":material/arrow_back:",
    )


# ============================================================
# MAIN
# ============================================================

def main():
    initialize_session_state()
    inject_styles()

    source, language, run_clicked = render_sidebar()

    if run_clicked and source:
        try:
            process_source(source, language)
            st.rerun()
        except Exception as error:
            st.error(f"Pipeline execution failed: {error}", icon=":material/error:")

    result = st.session_state.result

    if result is None:
        render_landing()
    else:
        render_dashboard(result)


if __name__ == "__main__":
    main()