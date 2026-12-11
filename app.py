"""AstroSalute prototype: birth date, time and place in -> Vedic chart and AI reading out.

The page is a step-by-step flow:
  1. Details  ->  2. "See your charts?"  ->  charts (optional)  ->  3. AI reading

Run locally:  streamlit run app.py
"""

from __future__ import annotations

import hmac
import html
import json
import os
from pathlib import Path
import time as clock
from datetime import date, datetime, time, timedelta, timezone

import anthropic
import groq
import streamlit as st
from google import genai
from google.genai import errors as genai_errors
from geopy.exc import GeopyError

from jyotish.chart import (
    AYANAMSAS, NODE_TYPES, SIGNS, VARGAS, Chart, compute_chart, format_dms, sign_label,
)
from jyotish.analysis import Analysis, analyse, reading_data
from jyotish import places
from jyotish.location import Place, local_to_utc, search_places, timezone_for
from jyotish.reading import (
    GEMINI_DEFAULT_MODEL, GROQ_DEFAULT_MODEL, LANGUAGES, PROVIDERS, TOPICS, ReadingRefused, groq_wait_seconds,
    stream_gemini_reading, stream_groq_reading, stream_groq_simple, stream_reading,
)
from jyotish.guide import (
    COLUMN_HELP, GLOSSARY, HOUSE_SHORT, HOW_TO_READ, big_three_html, color_planets, explain_house, lesson_cards,
)
from jyotish.render import house_map_svg, north_indian_svg

GROQ_ATTEMPTS = 3  # first try + up to two automatic waits when the free tier is busy

MISSING_KEY_HELP = {
    "claude": "No Claude API key found. Put it in `ANTHROPIC_API_KEY` in `.streamlit/secrets.toml` "
              "(or the app's Secrets on Streamlit Cloud), then restart the app.",
    "groq": "No Groq API key found. Get a free key at console.groq.com, put it in `GROQ_API_KEY` in "
            "`.streamlit/secrets.toml` (or the app's Secrets on Streamlit Cloud), then restart the app.",
}

GUIDE_NAME = "Jyoti"  # "light", the root of jyotish
STEPS = ["welcome", "details", "choice", "charts", "learn", "reading"]
PROGRESS = [("Details", {"details"}), ("Charts", {"choice", "charts"}), ("How to read", {"learn"}),
            ("AI reading", {"reading"})]
NAV_TARGETS = ["details", "charts", "learn", "reading"]  # where clicking each progress circle goes

# Birth-detail form fields and their starting values.
FORM_DEFAULTS = {
    "f_name": "",
    "f_date": date(1990, 1, 1),
    "f_time": time(12, 0),
    "f_manual": False,
    "f_lat": 28.6139,
    "f_lon": 77.2090,
    "f_place_query": "",
    "f_place_wide": False,  # True after "Search OpenStreetMap": small villages are not in the built-in list
    "f_override": False,
    "f_offset": 5.5,
}

PAGE_CSS = """
<style>
@keyframes as-slide-fwd  { from { opacity: 0; transform: translateX(48px); }  to { opacity: 1; transform: none; } }
@keyframes as-slide-back { from { opacity: 0; transform: translateX(-48px); } to { opacity: 1; transform: none; } }
[class*="st-key-step-"][class*="-fwd"]  { animation: as-slide-fwd 0.45s cubic-bezier(.2,.7,.2,1) both; }
[class*="st-key-step-"][class*="-back"] { animation: as-slide-back 0.45s cubic-bezier(.2,.7,.2,1) both; }
@media (prefers-reduced-motion: reduce) { [class*="st-key-step-"] { animation: none !important; } }

/* "How to read" lesson: the chart draws itself, labels float in, houses glow. */
@keyframes lsn-draw  { to { stroke-dashoffset: 0; } }
@keyframes lsn-pop   { from { opacity: 0; transform: translateY(14px) scale(0.85); } to { opacity: 1; transform: none; } }
@keyframes lsn-fade  { from { opacity: 0; } }
@keyframes lsn-glow  { 0%, 100% { opacity: 0.12; } 50% { opacity: 0.38; } }
.lsn-draw > * { stroke-dasharray: 1; stroke-dashoffset: 1; animation: lsn-draw 1.6s ease-out forwards; }
.lsn-draw > :nth-child(2) { animation-delay: 0.35s; }
.lsn-draw > :nth-child(3) { animation-delay: 0.7s; }
.lsn-draw > :nth-child(4) { animation-delay: 1.05s; }
.lsn-pop  { opacity: 0; transform-box: fill-box; transform-origin: center;
            animation: lsn-pop 0.55s cubic-bezier(.2,.8,.2,1.2) forwards; }
.lsn-fade { animation: lsn-fade 0.6s ease-out both; }
.lsn-glow { opacity: 0.12; animation: lsn-glow 1.8s ease-in-out infinite; }
.lsn-arrow { stroke-dasharray: 1; stroke-dashoffset: 1; animation: lsn-draw 1.1s ease-in-out 0.4s forwards; }
[class*="st-key-lesson-card-"] { animation: as-slide-fwd 0.4s cubic-bezier(.2,.7,.2,1) both; }
/* Keep the lesson one compact card on wide screens instead of spreading edge to edge. */
[class*="st-key-step-learn-"] { max-width: 1000px; margin-left: auto; margin-right: auto; }
/* The chart and text sit on a soft plum panel so the background sparkles don't land inside the lesson. */
[class*="st-key-lesson-card-"] { background: rgba(24, 5, 27, 0.6); border: 1px solid #5A2A5E; border-radius: 16px;
                                 padding: 22px 26px; }
@media (max-width: 640px) { [class*="st-key-lesson-card-"] { padding: 14px 12px; } }
.lsn-svg { display: block; margin: 0 auto; max-width: 400px !important; }
.as-dots { display: flex; gap: 7px; align-items: center; }
.as-dots span { width: 9px; height: 9px; border-radius: 50%; background: currentColor; opacity: 0.25;
                transition: all 0.3s; }
.as-dots span.on { width: 22px; border-radius: 5px; background: #E8A33D; opacity: 1; }
@media (prefers-reduced-motion: reduce) {
  .lsn-draw > *, .lsn-pop, .lsn-fade, .lsn-glow, .lsn-arrow, [class*="st-key-lesson-card-"] {
    animation: none !important; opacity: 1; stroke-dashoffset: 0; transform: none; }
  .lsn-glow { opacity: 0.25; }
}
[data-testid="stMain"] { overflow-x: hidden; }

/* Mystic plum background: gold sparkles (dots and four-point stars) over a soft magenta glow.
   Two sparkle tiles of different sizes overlap so the pattern doesn't look repeated. */
[data-testid="stApp"] {
  background-color: #2A0B2E;
  background-image:
    url("app/static/sparkles-small.svg"),
    url("app/static/sparkles-large.svg"),
    radial-gradient(ellipse 120% 60% at 50% -12%, rgba(190, 60, 150, .40), transparent 62%);
  background-size: 360px 360px, 530px 530px, 100% 100%;
  background-attachment: fixed;
}
[data-testid="stHeader"] { background: transparent; }

/* Gentle twinkle: two extra star layers fade in and out slowly, out of step, behind all content.
   "isolation" keeps the layers (z-index -1) above the plum background but under the page. */
@keyframes bg-twinkle { 0%, 100% { opacity: 0.12; } 50% { opacity: 1; } }
[data-testid="stApp"] { isolation: isolate; }
[data-testid="stApp"]::before, [data-testid="stApp"]::after {
  content: ""; position: fixed; inset: 0; z-index: -1; pointer-events: none; will-change: opacity; }
[data-testid="stApp"]::before { background: url("app/static/twinkle-a.svg") 0 0 / 410px 410px repeat;
                                animation: bg-twinkle 4.4s ease-in-out infinite; }
[data-testid="stApp"]::after  { background: url("app/static/twinkle-b.svg") 0 0 / 590px 590px repeat;
                                animation: bg-twinkle 6.1s ease-in-out -2.3s infinite; }
@media (prefers-reduced-motion: reduce) {
  [data-testid="stApp"]::before, [data-testid="stApp"]::after { animation: none; opacity: 0.6; }
}
/* Less empty space above the title (Streamlit's default is 6rem); the corner bar needs ~60px. */
[data-testid="stMainBlockContainer"] { padding-top: 3rem; }
[data-testid="stSidebarUserContent"] h2 { padding-top: 0; }

/* Welcome screen */
.as-hero { text-align: center; margin: 6px 0 22px; }
.as-hero h2 { font-size: 2.1rem; margin-bottom: 0.4rem; }
.as-hero p { color: #E4D8EA; max-width: 560px; margin: 0 auto; }
.as-cards { display: flex; gap: 14px; flex-wrap: wrap; justify-content: center; margin: 6px 0 18px; }
.as-card { flex: 1 1 200px; max-width: 260px; padding: 18px 16px; text-align: center; border-radius: 14px;
           background: rgba(62, 20, 66, 0.72); border: 1px solid #5A2A5E;
           animation: lsn-pop 0.6s cubic-bezier(.2,.8,.2,1.1) both; }
.as-card:nth-child(2) { animation-delay: 0.15s; }
.as-card:nth-child(3) { animation-delay: 0.3s; }
.as-card .icon { font-size: 2rem; line-height: 1.2; }
.as-card h4 { margin: 6px 0 4px; color: #E8A33D; }
.as-card p { font-size: 0.9rem; color: #E4D8EA; margin: 0; }
.as-trust { text-align: center; font-size: 0.85rem; color: #D9CBE3; margin: 4px 0 16px; }
.st-key-welcome-start button { font-size: 1.1rem; padding: 0.55rem 2.4rem; }

/* Small text (captions, hints) in soft lilac instead of faded cream, which looks muddy on plum. */
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { color: #D9CBE3 !important; }
[data-testid="stCaptionContainer"] { opacity: 1 !important; }  /* Streamlit also fades captions to 60% */

/* AI reading on a soft, darker plum panel so the sparkles don't sit behind the words. */
.st-key-reading-text { background: rgba(24, 5, 27, 0.5); border: 1px solid #5A2A5E; border-radius: 14px;
                       padding: 20px 24px; margin-top: 8px; }
@media (max-width: 640px) { .st-key-reading-text { padding: 14px 14px; } }

/* Guided setup: one question per card, popping in, with the lotus guide in a speech bubble. */
@keyframes setup-pop { from { opacity: 0; transform: translateY(22px) scale(0.93); } to { opacity: 1; transform: none; } }
@keyframes star-twinkle { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.55; transform: scale(0.85); } }
[class*="st-key-setup-card-"] { max-width: 540px; margin: 4px auto 0; padding: 22px 22px 18px; border-radius: 18px;
                                background: rgba(62, 20, 66, 0.8); border: 1px solid #5A2A5E;
                                animation: setup-pop 0.5s cubic-bezier(.2,.9,.3,1.25) both; }
.st-key-setup-classic { max-width: 540px; margin: 6px auto 0; display: flex; justify-content: center; }
/* Switched-off buttons already look faded; show the normal arrow, not the "not allowed" cross.
   A hover hint says why each one is off. */
button:disabled, button:disabled * { cursor: default !important; }
/* First-visit tour: a game-style window. */
/* Centred on screen (Streamlit puts dialogs near the top). */
[data-testid="stDialog"]:has([class*="st-key-tour-card-"]) { background: rgba(14, 3, 17, 0.45) !important;
                                                              align-items: center !important; }
/* The window itself is 50% see-through; a light blur keeps the text easy to read. */
[data-testid="stDialog"] > div:has([class*="st-key-tour-card-"]) {
  background: radial-gradient(120% 90% at 50% 0%, rgba(74, 26, 80, 0.5) 0%, rgba(42, 11, 46, 0.5) 70%) !important;
  backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
  border: 1px solid rgba(232, 163, 61, 0.55) !important; border-radius: 22px !important;
  box-shadow: 0 0 0 4px rgba(232, 163, 61, 0.08), 0 18px 60px rgba(0, 0, 0, 0.55), 0 0 40px rgba(232, 163, 61, 0.18) !important;
}
[class*="st-key-tour-card-"] { animation: setup-pop 0.45s cubic-bezier(.2,.9,.3,1.25) both; }
.as-tour-icon { text-align: center; font-size: 2.6rem; line-height: 1; margin: 2px 0 6px; }
.as-tour-title { text-align: center; font-family: Marcellus, serif; font-size: 1.45rem; color: #E8A33D; margin-bottom: 12px; }
.as-tour-dots { display: flex; justify-content: center; gap: 8px; margin: 10px 0 2px; }
.as-tour-dots span { width: 9px; height: 9px; border-radius: 50%; background: #6A3A70; transition: all .3s; }
.as-tour-dots span.on { width: 24px; border-radius: 6px; background: #E8A33D; }
.st-key-tour-buttons { justify-content: flex-end; align-items: center; gap: 8px; }
.st-key-tour-skip { margin-right: auto; }
.as-guide { display: flex; gap: 12px; align-items: flex-start; margin-bottom: 6px; }
.as-guide svg { width: 46px; height: 46px; flex: none; }
.as-guide .bubble { background: #F5EEDF; color: #3A1240; border-radius: 4px 16px 16px 16px; padding: 11px 15px;
                    line-height: 1.55; animation: lsn-pop 0.45s 0.12s cubic-bezier(.2,.8,.2,1.2) both; }
.as-guide .bubble b { color: #3A1240; font-weight: 700; }
.as-stars { display: flex; justify-content: center; gap: 12px; font-size: 1.35rem; margin-bottom: 14px; }
.as-stars .on { color: #E8A33D; }
.as-stars .off { color: #7A5A82; }
.as-stars.done .on { animation: star-twinkle 1.6s ease-in-out infinite; display: inline-block; }
.as-stars.done .on:nth-child(2) { animation-delay: 0.2s; }
.as-stars.done .on:nth-child(3) { animation-delay: 0.4s; }
.as-stars.done .on:nth-child(4) { animation-delay: 0.6s; }
.st-key-setup-reveal button { font-size: 1.1rem; padding: 0.55rem 2rem; }
@media (prefers-reduced-motion: reduce) {
  [class*="st-key-setup-card-"], [class*="st-key-tour-card-"], .as-guide .bubble, .as-stars.done .on { animation: none !important; }
}

/* "Big Three" cards on the charts page */
.as-big3 { display: flex; gap: 12px; flex-wrap: wrap; margin: 6px 0 18px; }
.as-big3 > div { flex: 1 1 180px; padding: 14px 16px; border-radius: 14px; background: rgba(62, 20, 66, 0.72);
                 border: 1px solid #5A2A5E; border-top: 3px solid #E8A33D;
                 animation: lsn-pop 0.5s cubic-bezier(.2,.8,.2,1.1) both; }
.as-big3 > div:nth-child(2) { animation-delay: 0.1s; }
.as-big3 > div:nth-child(3) { animation-delay: 0.2s; }
.as-big3 .label { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em; color: #D9CBE3; }
.as-big3 .main { font-size: 1.35rem; margin: 4px 0 2px; }
.as-big3 .glyph { color: #E8A33D; font-size: 1.6rem; margin-right: 6px; }
.as-big3 .small { font-size: 0.8rem; color: #D9CBE3; }
.as-big3 .meaning { font-size: 0.9rem; color: #E4D8EA; margin-top: 6px; }
[data-testid="stSidebar"] { background: rgba(34, 8, 38, 0.95); }
h1 { letter-spacing: 0.02em; }
/* Brand: lotus star logo beside the name */
.as-brand { display: flex; align-items: center; gap: 14px; margin-bottom: 2px; }
.as-brand svg { width: 54px; height: 54px; flex: none; }
.as-brand h1 { margin: 0; padding: 0; }
@media (max-width: 640px) { .as-brand svg { width: 40px; height: 40px; } }
/* With the sidebar folded, Streamlit repeats the logo in the corner, right above ours: hide that copy. */
[data-testid="stHeaderLogoContainer"] { display: none; }

/* Progress bar: three clickable steps joined by lines. */
.st-key-as-progress { margin: 4px 0 18px; }
.as-line { height: 2px; background: currentColor; opacity: 0.25; border-radius: 1px; }
.st-key-as-progress [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
[class*="st-key-nav-"] button { padding: 4px 8px; min-height: 0; border-radius: 8px; }
[class*="st-key-nav-"] button p { font-size: 1rem; }
[class*="st-key-nav-"] button:not(:disabled) { cursor: pointer; }
[class*="st-key-nav-"] button:not(:disabled):hover { background: rgba(232, 163, 61, 0.14); }
[class*="st-key-nav-"][class*="-now"] button p { color: #E8A33D; font-weight: 700; }
[class*="st-key-nav-"][class*="-done"] button p { color: #E4D8EA; }
[class*="st-key-nav-"][class*="-todo"] button p { color: #C7B6D3; }
</style>
"""

LOGO_FILE = Path(__file__).resolve().parent / "static" / "logo.svg"  # the lotus star
LOGO_SVG = LOGO_FILE.read_text(encoding="utf-8").strip()

st.set_page_config(page_title="AstroSalute", page_icon=str(LOGO_FILE), layout="wide")


# ---------------------------------------------------------------- helpers

@st.cache_data(show_spinner="Searching OpenStreetMap...", ttl=24 * 3600)
def cached_osm_search(query: str) -> list[Place]:
    return search_places(query)


def find_places(query: str, wide: bool) -> list[Place]:
    """The built-in list (instant, no limits), or OpenStreetMap when the user asks for a wider search.

    Raises GeopyError if OpenStreetMap cannot be reached."""
    return cached_osm_search(query) if wide else places.search(query)


def secret(name: str) -> str | None:
    """A value from .streamlit/secrets.toml, else from the environment. Empty counts as missing."""
    try:
        value = st.secrets.get(name)
    except Exception:  # no secrets file at all
        value = None
    return (value or os.environ.get(name) or "").strip() or None


@st.cache_resource
def claude_client(api_key: str | None) -> anthropic.Anthropic:
    # Without a key the SDK falls back to its own lookup (e.g. an `ant auth login` profile).
    return anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()


@st.cache_resource
def gemini_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


@st.cache_resource
def groq_client(api_key: str) -> groq.Groq:
    # Free tier: when the per-minute budget is briefly used up, Groq says "try again in N ms";
    # extra retries wait for that instead of showing an error.
    return groq.Groq(api_key=api_key, max_retries=5)


def format_offset(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    h, m = divmod(abs(minutes), 60)
    return f"UTC{sign}{h:02d}:{m:02d}"


def password_ok() -> bool:
    """Gate the app behind APP_PASSWORD if one is set in Streamlit secrets."""
    expected = secret("APP_PASSWORD")
    if not expected or st.session_state.get("authenticated"):
        return True
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, expected):
            st.session_state.authenticated = True
            st.rerun()
        st.error("Wrong password.")
    return False


# ---------------------------------------------------------------- navigation

def go(step: str) -> None:
    """Button callback: move to another step, sliding forward or back."""
    current = st.session_state.get("step", "welcome")
    st.session_state.anim = "back" if STEPS.index(step) < STEPS.index(current) else "fwd"
    st.session_state.step = step
    st.session_state.scroll_top = True
    if step == "charts":
        st.session_state.seen_charts = True
    if step == "learn":
        st.session_state.seen_learn = True
        if current != "learn":
            st.session_state.lesson = 0  # the lesson starts from its first card
    if step == "details" and current != "details":
        # Coming back to edit: open the review card; a fresh start opens the first question.
        st.session_state.setup_card = QUESTIONS if st.session_state.get("inputs") else 0


def start_over() -> None:
    for key in [*FORM_DEFAULTS, "f_place_choice", "inputs", "reading", "seen_charts", "seen_learn", "lesson",
                "setup_card", "time_unknown"]:
        st.session_state.pop(key, None)
    go("details")


def keep_form_values() -> None:
    # Streamlit forgets a widget's value while that widget is off screen.
    # Re-saving the values each run keeps what the user typed on step 1.
    for key, default in FORM_DEFAULTS.items():
        st.session_state[key] = st.session_state.get(key, default)
    if "f_place_choice" in st.session_state:
        st.session_state.f_place_choice = st.session_state.f_place_choice


def inputs_from_form() -> dict | None:
    """Birth details as typed on step 1 (works while step 1 is off screen). None if no place yet."""
    s = st.session_state
    if s.get("f_manual"):
        latitude, longitude = s.f_lat, s.f_lon
        place_label = f"{latitude:.4f}, {longitude:.4f}"
    else:
        query = (s.get("f_place_query") or "").strip()
        if not query:
            return None
        try:
            matches = find_places(query, s.get("f_place_wide", False))
        except GeopyError:
            return None
        if not matches:
            return None
        index = s.get("f_place_choice", 0)
        place = matches[index if index < len(matches) else 0]
        latitude, longitude, place_label = place.latitude, place.longitude, place.name
    return {
        "name": s.f_name.strip(),
        "local": datetime.combine(s.f_date, s.f_time),
        "latitude": latitude,
        "longitude": longitude,
        "place_label": place_label,
        "offset_hours": s.f_offset if s.f_override else None,
        "time_unknown": bool(s.get("time_unknown")),
    }


def jump_to(target: str) -> None:
    """Progress-circle callback. Leaving step 1 uses the details as currently typed."""
    if st.session_state.get("step", "details") == "details" and target != "details":
        collected = inputs_from_form()
        if collected is None:
            return
        st.session_state.inputs = collected
    go(target)


def progress_bar(step: str) -> None:
    """Clickable steps: ① Details ── ② Charts ── ③ AI reading."""
    current = next(i for i, (_, steps) in enumerate(PROGRESS) if step in steps)
    # Charts and reading need birth details: from the form on step 1, already saved elsewhere.
    can_go_on = step != "details" or inputs_from_form() is not None
    with st.container(key="as-progress", horizontal=True, vertical_alignment="center", gap="small"):
        for i, (label, _) in enumerate(PROGRESS):
            if i:
                st.markdown('<div class="as-line"></div>', unsafe_allow_html=True, width=22)
            state = "now" if i == current else ("done" if i < current else "todo")
            target = NAV_TARGETS[i]
            mark = "✓" if state == "done" else "①②③④"[i]
            action = {"on_click": jump_to, "args": (target,)} if step != target else {}
            st.button(
                f"{mark} {label}", key=f"nav-{target}-{state}", type="tertiary",
                disabled=i > 0 and not can_go_on,
                help=None if i == 0 or can_go_on else "Finish your birth details first",
                **action,
            )


def scroll_to_top() -> None:
    """After a step change, jump back to the top of the page (Streamlit keeps the old scroll position)."""
    st.session_state.scroll_count = st.session_state.get("scroll_count", 0) + 1
    # Fixed script written here (no user input), so running it in an iframe is safe.
    st.iframe(
        f"""<script>/* {st.session_state.scroll_count} */
        const doc = window.parent.document;
        const main = doc.querySelector('[data-testid="stMain"]') || doc.querySelector('section.main');
        if (main) main.scrollTo({{top: 0, behavior: 'smooth'}});
        window.parent.scrollTo({{top: 0, behavior: 'smooth'}});
        </script>""",
        height=1,
    )


def details_summary(inputs: dict, step: str) -> None:
    with st.container(border=True, horizontal=True, vertical_alignment="center", gap="medium"):
        st.markdown(
            f"**{inputs['name'] or 'Unnamed'}** · {inputs['local']:%d %b %Y, %H:%M}"
            f"{' (time unknown)' if inputs.get('time_unknown') else ''} · {inputs['place_label']}",
            width="stretch",
        )
        st.button("Edit", key=f"edit-{step}", on_click=go, args=("details",))


# ---------------------------------------------------------------- welcome

WELCOME_CARDS = [
    ("📜", "Your Vedic chart", "Exact planet positions from the Swiss Ephemeris: the D1, D2, D4, D9 and D10 charts, "
                               "yogas, doshas and your dasha periods."),
    ("🔭", "Learn to read it", "A short animated lesson, made from your own chart, shows what the houses, signs "
                               "and planets mean."),
    ("✨", "AI reading", "A personal reading on personality, career, marriage or your current period, in English "
                        "or Hindi."),
]


# The first-visit tour: Jyoti explains how to use the app. It only explains; nothing is typed in it.
TOUR_STEPS = [
    ("🪷", "Welcome!",
     f"Namaste! I'm <b>{GUIDE_NAME}</b>, your guide. Let me show you how AstroSalute works. "
     "It takes about 30 seconds."),
    ("📝", "1 · Your birth details",
     "First you tell me your <b>name, birth date, time and place</b>, one question at a time. "
     "Not sure of your birth time? Just tap <b>I don't know</b>."),
    ("📜", "2 · Your birth charts",
     "Then you see your <b>charts</b> (the main D1 chart, D9, D10 and more), your <b>yogas and doshas</b> "
     "and your <b>dasha periods</b>. New word? Open <b>What do these words mean?</b>"),
    ("🔭", "3 · Learn to read it",
     "A short animated lesson, made from <b>your own chart</b>, shows what the houses, signs and planets mean. "
     "You can skip it if you like."),
    ("✨", "4 · Your AI reading",
     "Pick a <b>topic</b> (personality, career, marriage, your current period or your own question) and "
     "<b>English or Hindi</b>. The AI writes a personal reading in simple words."),
    ("🧭", "Find your way",
     "The <b>circles at the top</b> show where you are; tap one to go back. Settings such as the ayanamsa "
     "are in the <b>side menu</b> (the <b>»</b> at the top left). Ready?"),
]


def open_tour() -> None:
    st.session_state.update(tour_open=True, tour_step=0)


def close_tour() -> None:
    st.session_state.tour_open = False


def tour_move(delta: int) -> None:
    st.session_state.tour_step = min(max(st.session_state.get("tour_step", 0) + delta, 0), len(TOUR_STEPS) - 1)


@st.dialog("A quick tour", width="medium", on_dismiss=close_tour)
def tour() -> None:
    i = st.session_state.get("tour_step", 0)
    icon, title, text = TOUR_STEPS[i]
    with st.container(key=f"tour-card-{i}"):  # a new key each step replays the pop-in animation
        st.markdown(f'<div class="as-tour-icon">{icon}</div><div class="as-tour-title">{title}</div>',
                    unsafe_allow_html=True)
        guide_says(text)
        dots = "".join(f'<span class="{"on" if n == i else ""}"></span>' for n in range(len(TOUR_STEPS)))
        st.markdown(f'<div class="as-tour-dots" aria-label="Step {i + 1} of {len(TOUR_STEPS)}">{dots}</div>',
                    unsafe_allow_html=True)
    last = i == len(TOUR_STEPS) - 1
    with st.container(horizontal=True, key="tour-buttons"):
        if not last and st.button("Skip tour", key="tour-skip", type="tertiary"):
            close_tour()
            st.rerun()
        if i > 0:
            st.button("← Back", key="tour-back", on_click=tour_move, args=(-1,))
        if last:
            # Only closes the tour: the user stays on the welcome page and presses Start when ready.
            if st.button("Let's begin ✦", key="tour-begin", type="primary"):
                close_tour()
                st.rerun()
        else:
            st.button("Next →", key="tour-next", type="primary", on_click=tour_move, args=(1,))


def welcome_step() -> None:
    cards = "".join(
        f'<div class="as-card"><div class="icon">{icon}</div><h4>{title}</h4><p>{text}</p></div>'
        for icon, title, text in WELCOME_CARDS
    )
    st.markdown(
        '<div class="as-hero"><h2>Discover your Vedic birth chart</h2>'
        "<p>Enter your date, time and place of birth. In about two minutes you get your chart, learn how to "
        "read it, and receive a personal reading.</p></div>"
        f'<div class="as-cards">{cards}</div>'
        '<div class="as-trust">Swiss Ephemeris calculations · Classical Parashari rules · '
        "Your birth details are not saved</div>",
        unsafe_allow_html=True,
    )
    with st.container(horizontal=True, horizontal_alignment="center"):
        st.button("Start →", type="primary", key="welcome-start", on_click=go, args=("details",))
    with st.container(horizontal=True, horizontal_alignment="center"):
        st.button("New here? Take the tour", key="welcome-tour", type="tertiary", icon=":material/explore:",
                  on_click=open_tour)

    # The tour opens by itself on the first visit (once per browser session; nothing is stored).
    if st.session_state.setdefault("tour_open", True):
        tour()


# ---------------------------------------------------------------- step 1: details

def submit_details(collected: dict) -> None:
    st.session_state.inputs = collected
    go("choice")


def place_fields() -> bool:
    """Birth place search (or coordinates). Returns True once a place is chosen."""
    if st.toggle("Enter coordinates manually", key="f_manual"):
        st.number_input("Latitude (north +)", -90.0, 90.0, key="f_lat", format="%.4f")
        st.number_input("Longitude (east +)", -180.0, 180.0, key="f_lon", format="%.4f")
        return True
    query = st.text_input(
        "Birth place", key="f_place_query", placeholder="e.g. Varanasi, Uttar Pradesh",
        live=True,  # suggestions while typing; the built-in list answers instantly
        on_change=new_place_query,
    ).strip()
    if not query:
        return False
    wide = st.session_state.get("f_place_wide", False)
    if len(query) < places.MIN_QUERY and not wide:
        return False
    try:
        matches = find_places(query, wide)
    except GeopyError as exc:
        st.error(f"Place lookup failed ({exc}). Try again or enter coordinates manually.")
        return False
    if not matches:
        if wide:
            st.warning("No place found on OpenStreetMap either. Try another spelling, a nearby town, "
                       "or enter coordinates manually.")
        else:
            st.caption("Not in the built-in list of towns and cities. Small villages are found on OpenStreetMap.")
            st.button("Search OpenStreetMap", key="place-wide", icon=":material/travel_explore:",
                      on_click=lambda: st.session_state.update(f_place_wide=True, f_place_choice=0))
        return False
    if st.session_state.get("f_place_choice", 0) >= len(matches):
        st.session_state.f_place_choice = 0
    st.selectbox("Matching places", range(len(matches)), key="f_place_choice", format_func=lambda i: matches[i].name)
    if wide:
        st.caption("Results from OpenStreetMap.")
    else:
        st.button("Not in this list? Search OpenStreetMap", key="place-wide", type="tertiary",
                  on_click=lambda: st.session_state.update(f_place_wide=True, f_place_choice=0))
    return True


def new_place_query() -> None:
    st.session_state.pop("f_place_choice", None)
    st.session_state.f_place_wide = False  # each new search starts with the built-in list


def timezone_fields() -> None:
    with st.expander("Timezone override (for old or unusual birth records)"):
        st.checkbox("Use a fixed UTC offset instead of the automatic timezone", key="f_override")
        st.number_input("UTC offset in hours", -12.0, 14.0, key="f_offset", step=0.25)


def details_step() -> None:
    st.subheader("Step 1 · Birth details")
    if st.session_state.get("classic_form"):
        classic_details()
    else:
        guided_setup()


def classic_details() -> None:
    """Everything on one page, for people who prefer a plain form."""
    left, right = st.columns(2)
    with left:
        st.text_input("Name", key="f_name", help="Only a label. It is not used in the calculation.")
        st.date_input(
            "Birth date", key="f_date", min_value=date(1900, 1, 1), max_value=date.today(), format="DD/MM/YYYY",
        )
        st.time_input("Birth time (local, 24-hour)", key="f_time", step=60)
    with right:
        found = place_fields()
        timezone_fields()

    collected = inputs_from_form() if found else None
    st.button(
        "Next →", type="primary", key="next-details", disabled=collected is None,
        help="Enter a birth place (or coordinates) first" if collected is None else None,
        on_click=submit_details, args=(collected,),
    )
    if collected is None:
        st.caption("Enter a birth place (or coordinates) to continue.")
    st.button("✦ Try the guided setup instead", key="classic-to-guided", type="tertiary",
              on_click=lambda: st.session_state.update(classic_form=False))


# ---------------------------------------------------------------- step 1: guided setup ("Jyoti" asks one thing at a time)

TIME_UNKNOWN_NOTE = ("12:00 noon. The Lagna, the houses and anything based on them may be wrong, and the "
                     "Moon's nakshatra and dasha dates can shift. Planets' signs are usually right.")
QUESTIONS = 4         # name, date, time, place; card 4 is the review


def set_card(card: int) -> None:
    st.session_state.setup_card = card
    st.session_state.scroll_top = True  # so the new card's question is in view, not scrolled past


def time_known() -> None:
    st.session_state.time_unknown = False
    set_card(3)


def time_not_known() -> None:
    st.session_state.f_time = time(12, 0)
    st.session_state.time_unknown = True
    set_card(3)


def reveal_chart() -> None:
    collected = inputs_from_form()
    if collected:
        submit_details(collected)


def guide_says(text_html: str) -> None:
    """The lotus guide with a speech bubble. Callers escape any user text they put in."""
    st.markdown(f'<div class="as-guide">{LOGO_SVG}<div class="bubble">{text_html}</div></div>',
                unsafe_allow_html=True)


def progress_stars(done: int) -> None:
    stars = "".join(f'<span class="{"on" if i < done else "off"}">{"★" if i < done else "☆"}</span>'
                    for i in range(QUESTIONS))
    finished = " done" if done >= QUESTIONS else ""
    st.markdown(f'<div class="as-stars{finished}" aria-label="{done} of {QUESTIONS} answered">{stars}</div>',
                unsafe_allow_html=True)


def guided_setup() -> None:
    s = st.session_state
    card = max(0, min(s.get("setup_card", 0), QUESTIONS))
    name = html.escape(s.f_name.strip())
    hello = f", {name}" if name else ""

    # A new key per card makes Streamlit rebuild it, which replays the pop-in.
    with st.container(key=f"setup-card-{card}"):
        progress_stars(card)
        if card == 0:
            guide_says(f"Namaste! I'm <b>{GUIDE_NAME}</b>, your guide. To draw your birth chart I need four "
                       "small things. First, <b>what should I call you?</b>")
            with st.form("setup-form-0", border=False):
                st.text_input("Your name", key="f_name", placeholder="Your name or a nickname",
                              label_visibility="collapsed")
                st.caption("Only used to greet you. It isn't needed for the chart, so you can leave it empty.")
                st.form_submit_button("Continue →", type="primary", key="setup-next-0", on_click=set_card, args=(1,))
        elif card == 1:
            guide_says(f"Lovely to meet you{hello}! <b>When were you born?</b>")
            with st.form("setup-form-1", border=False):
                st.date_input("Birth date", key="f_date", min_value=date(1900, 1, 1), max_value=date.today(),
                              format="DD/MM/YYYY", label_visibility="collapsed")
                st.caption("Day / month / year.")
                with st.container(horizontal=True, horizontal_alignment="distribute"):
                    st.form_submit_button("← Back", key="setup-back-1", on_click=set_card, args=(0,))
                    st.form_submit_button("Continue →", type="primary", key="setup-next-1", on_click=set_card,
                                          args=(2,))
        elif card == 2:
            guide_says("<b>What time were you born?</b> Your rising sign changes about every two hours, so "
                       "the closer, the better.")
            with st.form("setup-form-2", border=False):
                st.time_input("Birth time", key="f_time", step=60, label_visibility="collapsed")
                st.caption("24-hour clock: 6:15 in the morning is 06:15, 6:15 in the evening is 18:15. "
                           "A birth certificate or hospital record usually has it.")
                with st.container(horizontal=True, horizontal_alignment="distribute"):
                    st.form_submit_button("← Back", key="setup-back-2", on_click=set_card, args=(1,))
                    st.form_submit_button("I don't know", key="setup-time-unknown", type="tertiary",
                                          on_click=time_not_known)
                    st.form_submit_button("Continue →", type="primary", key="setup-next-2", on_click=time_known)
        elif card == 3:
            guide_says("Last one! <b>Where were you born?</b> Start typing your town or city, then pick it "
                       "from the list. Hindi names work too.")
            found = place_fields()
            with st.container(horizontal=True, horizontal_alignment="distribute"):
                st.button("← Back", key="setup-back-3", on_click=set_card, args=(2,))
                st.button("Continue →", type="primary", key="setup-next-3", disabled=not found,
                          help=None if found else "Type your birth place and pick it from the list first",
                          on_click=set_card, args=(4,))
        else:
            collected = inputs_from_form()
            guide_says(f"Here's your sky{hello}! Check your details, then reveal your chart. ✦")
            when = s.f_time.strftime("%H:%M")
            rows = [
                ("Name", s.f_name.strip() or "—", 0),
                ("Born", s.f_date.strftime("%d %b %Y"), 1),
                ("Time", "Unknown (using 12:00 noon)" if s.get("time_unknown") else when, 2),
                ("Place", collected["place_label"] if collected else "Not chosen yet", 3),
            ]
            for label, value, target in rows:
                with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
                    st.markdown(f"**{label}** · {value}")
                    st.button("Edit", key=f"setup-edit-{target}", type="tertiary", on_click=set_card, args=(target,))
            timezone_fields()
            with st.container(horizontal=True, horizontal_alignment="center"):
                st.button("Reveal my chart ✦", type="primary", key="setup-reveal", disabled=collected is None,
                          help="Add your birth place first" if collected is None else None, on_click=reveal_chart)
    st.button("Prefer one page? Use the classic form", key="setup-classic", type="tertiary",
              on_click=lambda: st.session_state.update(classic_form=True))


# ---------------------------------------------------------------- chart calculation

def build_chart(inputs: dict, ayanamsa: str, node_type: str) -> tuple[Chart, dict]:
    local: datetime = inputs["local"]
    if inputs["offset_hours"] is not None:
        offset = timedelta(hours=inputs["offset_hours"])
        tz_label = "manual offset"
        birth_utc = (local - offset).replace(tzinfo=timezone.utc)
    else:
        tz_label = timezone_for(inputs["latitude"], inputs["longitude"])
        birth_utc = local_to_utc(local, tz_label)
        offset = local - birth_utc.replace(tzinfo=None)
    chart = compute_chart(birth_utc, inputs["latitude"], inputs["longitude"], ayanamsa=ayanamsa, node_type=node_type)
    return chart, {"tz_label": tz_label, "offset": offset}


# ---------------------------------------------------------------- step 2: choice

def choice_step(inputs: dict) -> None:
    st.subheader("Step 2 · Your charts")
    details_summary(inputs, "choice")
    st.markdown("### Would you like to see your birth charts?")
    st.caption(
        "The charts show your planets, houses, divisional charts (D1, D2, D4, D9, D10) and dasha periods. "
        "You can also go straight to the AI reading and look at the charts later."
    )
    with st.container(horizontal=True, gap="medium"):
        st.button("Yes, show my charts", type="primary", key="choice-yes", on_click=go, args=("charts",))
        st.button("No, go to AI reading", key="choice-no", on_click=go, args=("reading",))


# ---------------------------------------------------------------- step 2b: charts

def charts_step(inputs: dict, chart: Chart, meta: dict) -> None:
    st.subheader(f"Birth charts · {inputs['name'] or 'Unnamed'}")
    details_summary(inputs, "charts")
    st.caption(
        f"{inputs['local']:%d %b %Y, %H:%M} local time · {meta['tz_label']} ({format_offset(meta['offset'])}) · "
        f"{chart.birth_utc:%d %b %Y, %H:%M} UTC"
    )
    analysis = analyse(chart)
    if inputs.get("time_unknown"):
        st.info(f"**Birth time unknown:** I used {TIME_UNKNOWN_NOTE}")
    for caution in analysis.cautions:
        st.warning(f"**Check the birth time.** {caution}")
    show_chart_details(chart, analysis)

    st.divider()
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        st.button("← Back", key="charts-back", on_click=go, args=("choice",))
        st.button("Skip to AI reading", key="charts-skip", on_click=go, args=("reading",))
        st.button("Learn to read it →", type="primary", key="charts-next", on_click=go, args=("learn",))


STRENGTH_BADGES = {
    "strong": ":green-badge[Strong]",
    "medium": ":blue-badge[Medium]",
    "weak": ":orange-badge[Weak]",
    "cancelled": ":gray-badge[Cancelled]",
}


def show_findings(analysis: Analysis) -> None:
    st.markdown("#### Yogas and doshas in your chart")
    st.caption("Worked out by the app's code from the astrologers' rules (not guessed by the AI). "
               "The AI reading uses exactly these.")
    main = [f for f in analysis.findings if f.highlight]
    rest = [f for f in analysis.findings if not f.highlight]
    if main:
        cols = st.columns(2)
        for i, f in enumerate(main):
            with cols[i % 2].container(border=True):
                st.markdown(f"**{f.name}** {STRENGTH_BADGES[f.strength]}  \n{f.meaning}")
                st.caption("Why: " + "; ".join(f.reasons) + (f". {f.note}" if f.note else ""))
    else:
        st.info("No strong or medium yogas or doshas were found by the rules checked so far.")
    if rest:
        with st.expander(f"Weak or cancelled ({len(rest)})"):
            for f in rest:
                st.markdown(f"**{f.name}** {STRENGTH_BADGES[f.strength]}  \n{f.meaning}")
                st.caption("Why: " + "; ".join(f.reasons) + (f". {f.note}" if f.note else ""))
    st.caption("Checked and not found: " + ", ".join(analysis.not_present))


def sade_sati_text(info: dict) -> str:
    if info["in_sade_sati_now"]:
        period = info["current_period"]
        return (f"**Sade Sati**  \nRunning now, {info['phase'].split(' (')[0]}, "
                f"until {date.fromisoformat(period['to']):%b %Y}")
    nxt = info.get("next_period")
    when = f"next from {date.fromisoformat(nxt['from']):%b %Y}" if nxt else "none in the next 40 years"
    return f"**Sade Sati**  \nNot running now ({when})"


def column_hints(*columns: str) -> dict:
    """'?' hover hints for table column headers, explaining each term in plain words."""
    return {c: st.column_config.Column(help=COLUMN_HELP[c]) for c in columns if c in COLUMN_HELP}


def explore_chart(chart: Chart, analysis: Analysis) -> None:
    """Pick a house and get a short, personal explanation of it (fixed rules, no AI, free)."""
    st.markdown("#### Explore your chart")
    st.caption("Pick an area of life to see what your chart says about it, in plain words.")
    house = st.pills(
        "House", list(range(1, 13)), default=1, key="explore_house", label_visibility="collapsed",
        format_func=lambda h: f"{h} · {HOUSE_SHORT[h]}",
    )
    with st.container(border=True):
        if house:
            st.markdown(explain_house(chart, analysis, house))
        else:
            st.caption("Pick a house above.")


def show_chart_details(chart: Chart, analysis: Analysis) -> None:
    current = chart.current_dasha()
    st.markdown(big_three_html(chart), unsafe_allow_html=True)

    chart_col, info_col = st.columns([3, 2], gap="large")
    with chart_col:
        for tab, division in zip(st.tabs([f"D{n}" for n in VARGAS]), VARGAS):
            with tab:
                varga = chart.varga(division)
                st.markdown(north_indian_svg(varga), unsafe_allow_html=True)
                note = f"D{division} {varga.name}: read for {varga.used_for}. Lagna: {sign_label(varga.ascendant_sign)}."
                if division == 2:
                    note += " In the Parashari hora, every planet falls in Leo (Sun) or Cancer (Moon)."
                st.caption(note)
        st.caption("North Indian style. Small numbers are signs (1 = Aries ... 12 = Pisces). (R) = retrograde.")
        with st.expander("📖 How to read this chart"):
            st.markdown(house_map_svg(HOUSE_SHORT), unsafe_allow_html=True)
            st.caption("House map: house 1 (your Lagna) is the shaded diamond at the top; "
                       "the rest count anticlockwise.")
            st.markdown(HOW_TO_READ)
    with info_col:
        summary = []  # Lagna, Moon sign and nakshatra are in the cards above
        if current:
            maha, antar = current
            summary.append(
                f"**Current dasha (today)**  \n{maha.lord} mahadasha, {antar.lord} antardasha"
                f" (until {antar.end:%d %b %Y})"
            )
            if analysis.dasha:
                focus = [topic.split(": ", 1)[1] for topic in analysis.dasha["mahadasha"]["brings_up"]]
                summary[-1] += f"  \n{maha.lord} period brings up: " + "; ".join(focus)
        summary.append(sade_sati_text(analysis.sade_sati))
        summary.append(
            f"**Settings**  \n{chart.ayanamsa_name} ayanamsa {format_dms(chart.ayanamsa_value)}"
            f" · Rahu: {chart.node_type.lower()}"
        )
        st.markdown("\n\n".join(summary))
        with st.expander("❓ What do these words mean?"):
            st.markdown("\n\n".join(f"**{term}:** {meaning}" for term, meaning in GLOSSARY.items()))

    show_findings(analysis)
    explore_chart(chart, analysis)

    st.markdown("#### Planets")
    st.dataframe(
        [
            {
                "Planet": p.name,
                "Sign": sign_label(p.sign_index),
                "Degree": format_dms(p.degree_in_sign),
                "House": p.house,
                "Nakshatra": p.nakshatra[0],
                "Pada": p.nakshatra[1],
                "Nakshatra lord": p.nakshatra[2],
                "Retrograde": "Yes" if p.retrograde else "",
                "Dignity": p.dignity or "",
                "Lord of houses": ", ".join(map(str, chart.houses_ruled_by(p.name))),
                "Strength": analysis.strengths[p.name].label.capitalize(),
            }
            for p in chart.planets
        ],
        hide_index=True,
        column_config=column_hints("Sign", "Degree", "House", "Nakshatra", "Pada", "Nakshatra lord",
                                   "Retrograde", "Dignity", "Lord of houses", "Strength"),
    )
    with st.expander("How planet strength was worked out"):
        st.caption("Points system set by the astrologers' rules: Strong = 3 or more, Weak = below 0.")
        st.dataframe(
            [
                {"Planet": s.name, "Score": s.score, "Strength": s.label.capitalize(), "Why": "; ".join(s.reasons)}
                for s in analysis.strengths.values()
            ],
            hide_index=True,
        )

    st.markdown("#### Houses")
    st.dataframe(
        [
            {
                "House": h["house"],
                "Sign": h["sign"],
                "Lord": h["lord"],
                "Lord placed in house": h["lord_in_house"],
                "Planets in house": ", ".join(h["occupants"]),
            }
            for h in chart.houses()
        ],
        hide_index=True,
        height=13 * 35 + 3,  # header + 12 rows, no inner scrollbar
        column_config=column_hints("House", "Sign", "Lord", "Lord placed in house", "Planets in house"),
    )

    st.markdown("#### Divisional charts")
    st.caption("Sign and house in each chart. Vargottama = same sign in D1 and D9.")
    vargas = {n: chart.varga(n) for n in VARGAS}
    rows = [{"Planet": "Lagna", **{
        f"D{n}": SIGNS[v.ascendant_sign][0] for n, v in vargas.items()
    }}]
    for i, p in enumerate(chart.planets):
        row = {"Planet": p.name}
        for n, v in vargas.items():
            placed = v.placements[i]
            row[f"D{n}"] = f"{SIGNS[placed.sign_index][0]} ({placed.house})"
        row["D9 dignity"] = vargas[9].placements[i].dignity or ""
        row["Vargottama"] = "Yes" if vargas[9].placements[i].vargottama else ""
        rows.append(row)
    st.dataframe(rows, hide_index=True,
                 column_config=column_hints("D1", "D2", "D4", "D9", "D10", "D9 dignity", "Vargottama"))

    st.markdown("#### Vimshottari dasha")
    now = datetime.now(timezone.utc)
    st.dataframe(
        [
            {
                "Mahadasha": m.lord,
                "From": f"{m.start:%d %b %Y}",
                "To": f"{m.end:%d %b %Y}",
                "": "current" if m.contains(now) else ("before birth" if m.end < chart.birth_utc else ""),
            }
            for m in chart.mahadashas
        ],
        hide_index=True,
        column_config=column_hints("Mahadasha"),
    )
    if current:
        with st.expander(f"Antardashas of {current[0].lord} mahadasha"):
            st.dataframe(
                [
                    {
                        "Antardasha": a.lord,
                        "From": f"{a.start:%d %b %Y}",
                        "To": f"{a.end:%d %b %Y}",
                        "": "current" if a.contains(now) else "",
                    }
                    for a in current[0].sub_periods()
                ],
                hide_index=True,
                column_config=column_hints("Antardasha"),
            )

    with st.expander("Chart data sent to the AI (JSON)"):
        st.caption("The full chart plus the findings above. The AI receives exactly this information, "
                   "written as compact tables. It never receives the name.")
        data = chart.to_dict()
        data["findings"] = analysis.to_dict()
        st.download_button(
            "Download chart JSON", json.dumps(data, indent=2, ensure_ascii=False),
            file_name="chart.json", mime="application/json",
        )
        st.json(data)


# ---------------------------------------------------------------- step 3: how to read (animated lesson)

def set_lesson(card: int) -> None:
    st.session_state.lesson = card


def learn_step(chart: Chart) -> None:
    st.subheader("Step 3 · How to read your chart")
    cards = lesson_cards(chart, analyse(chart))
    n = max(0, min(st.session_state.get("lesson", 0), len(cards) - 1))
    card = cards[n]

    # A new key per card makes Streamlit rebuild it, which replays the animations.
    with st.container(key=f"lesson-card-{n}"):
        art, words = st.columns([5, 4], gap="large", vertical_alignment="center")
        art.markdown(card["svg"], unsafe_allow_html=True)
        with words:
            st.caption(f"Card {n + 1} of {len(cards)}")
            st.markdown(f"### {card['title']}")
            st.markdown(card["body"])
            # Back / dots / Next right under the text, where the reader's eyes already are.
            with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
                st.button("← Back", key="lesson-back", disabled=n == 0, on_click=set_lesson, args=(n - 1,))
                dots = "".join(f'<span class="{"on" if i == n else ""}"></span>' for i in range(len(cards)))
                st.markdown(f'<div class="as-dots" aria-label="Card {n + 1} of {len(cards)}">{dots}</div>',
                            unsafe_allow_html=True, width="content")
                if n < len(cards) - 1:
                    st.button("Next →", type="primary", key="lesson-next", on_click=set_lesson, args=(n + 1,))
                else:
                    st.button("Get my AI reading →", type="primary", key="lesson-done", on_click=go,
                              args=("reading",))

    st.divider()
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        st.button("← Back to charts", key="learn-back", on_click=go, args=("charts",))
        st.button("Skip to AI reading", key="learn-skip", on_click=go, args=("reading",))


# ---------------------------------------------------------------- step 4: AI reading

def reading_step(inputs: dict, chart: Chart) -> None:
    st.subheader("Step 4 · AI reading")
    details_summary(inputs, "reading")
    reading_section(chart, time_unknown=inputs.get("time_unknown", False))

    st.divider()
    if st.session_state.get("seen_learn"):
        back_to = "learn"
    else:
        back_to = "charts" if st.session_state.get("seen_charts") else "choice"
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        st.button("← Back", key="reading-back", on_click=go, args=(back_to,))
        if not st.session_state.get("seen_charts"):
            st.button("Show my charts", key="reading-charts", on_click=go, args=("charts",))
        st.button("Start over", key="reading-restart", on_click=start_over)


def reading_section(chart: Chart, time_unknown: bool = False) -> None:
    st.caption("Written by AI from your chart, following the rules in rules/jyotish_rules.md.")

    groq_key, claude_key, gemini_key = secret("GROQ_API_KEY"), secret("ANTHROPIC_API_KEY"), secret("GEMINI_API_KEY")
    providers = list(PROVIDERS)
    default = providers.index("claude") if claude_key and not groq_key else providers.index("groq")
    provider = st.radio("AI model", providers, index=default, format_func=PROVIDERS.get, horizontal=True)
    simple = provider == "groq" and st.toggle(
        "Explain in simple words", value=True, key="simple-words",
        help="Two steps: a large AI model studies your chart and writes a detailed reading, then a second "
             "model rewrites it in everyday words with practical suggestions. Takes a little longer.",
    )

    if provider == "groq" and gemini_key:
        st.caption("To write the reading, your chart is sent to Google Gemini and to Groq. On free plans, "
                   "Google may use what is sent to improve its services.")

    left, right = st.columns([2, 1])
    topic = left.selectbox("Topic", list(TOPICS), format_func=TOPICS.get)
    language = right.radio("Language", list(LANGUAGES), horizontal=True)
    question = ""
    if topic == "question":
        question = st.text_area("Your question", placeholder="e.g. Is business or a job better suited to me?")

    # A saved reading is shown again only if nothing it depends on has changed.
    key = (chart.birth_utc, chart.latitude, chart.longitude, chart.ayanamsa_name,
           chart.node_type, provider, simple, topic, language, question.strip())
    needs_question = topic == "question" and not question.strip()
    clicked = st.button("Generate reading", type="primary", key="generate-reading", disabled=needs_question,
                        help="Type your question first" if needs_question else None)

    if not clicked:
        saved = st.session_state.get("reading")
        if saved and saved["key"] == key:
            panel = st.container(key="reading-text")
            panel.markdown(color_planets(saved["text"]))
            show_detailed(panel, saved.get("detailed", ""))
            made_by_caption(saved.get("made_by"))
        return
    if provider == "groq" and not groq_key:
        st.error(MISSING_KEY_HELP["groq"])
        return

    data = reading_data(chart)  # full chart + yogas, doshas, strength, Sade Sati, dasha findings
    if time_unknown:
        data["findings"]["cautions"].append(
            f"The person does not know their birth time, so the app used {TIME_UNKNOWN_NOTE} Base the reading "
            "mainly on planets in signs and say this clearly."
        )

    made_by = []  # which AI services wrote this reading, for the caption under it

    def start_stream():
        if provider == "groq":
            if gemini_key:
                # Step 1 by Gemini: in tests it invented far fewer chart facts than Groq's model.
                try:
                    stream = stream_gemini_reading(
                        gemini_client(gemini_key), data, topic, language, question,
                        model=secret("GEMINI_MODEL") or GEMINI_DEFAULT_MODEL,
                    )
                    first = next(stream, "")
                    if first:
                        made_by[:] = ["Google Gemini"]
                        return _prepend(first, stream)
                except genai_errors.APIError:
                    pass  # busy, daily limit used up, or key problem: Groq does step 1 instead
            made_by[:] = ["Groq"]
            return stream_groq_reading(
                groq_client(groq_key), data, topic, language, question,
                model=secret("GROQ_MODEL") or GROQ_DEFAULT_MODEL,
            )
        return stream_reading(claude_client(claude_key), data, topic, language, question)

    try:
        if not simple:
            stream = start_with_retries(start_stream, "The AI is studying the chart...")
            panel = st.container(key="reading-text")
            text = show_stream(stream, panel.empty())
            st.session_state.reading = {"key": key, "text": text, "made_by": made_by}
            made_by_caption(made_by)
            return

        # Step 1: the large model studies the chart. Step 2: a second model (its own limit) simplifies.
        step_one = "Step 1 of 2: the AI is studying your chart..."
        stream = start_with_retries(start_stream, step_one)
        with st.spinner(step_one):
            detailed = "".join(stream)
        panel = st.container(key="reading-text")
        box = panel.empty()
        try:
            simple_stream = start_with_retries(
                lambda: stream_groq_simple(groq_client(groq_key), detailed, language),
                "Step 2 of 2: putting it into simple words...",
            )
            text = show_stream(simple_stream, box)
            if "Groq" not in made_by:
                made_by.append("Groq")
        except groq.APIError:
            # The detailed reading is still good: show it rather than nothing.
            st.info("Could not make the simple version just now, so here is the detailed reading.")
            text, detailed = detailed, ""
            box.markdown(color_planets(text))
        st.session_state.reading = {"key": key, "text": text, "detailed": detailed, "made_by": made_by}
        show_detailed(panel, detailed)
        made_by_caption(made_by)
    except ReadingRefused as exc:
        st.warning(str(exc))
    except (anthropic.AuthenticationError, groq.AuthenticationError):
        env_name = "GROQ_API_KEY" if provider == "groq" else "ANTHROPIC_API_KEY"
        st.error(f"The API key was rejected. Check {env_name} in .streamlit/secrets.toml.")
    except (anthropic.RateLimitError, groq.RateLimitError) as exc:
        if "per day" in str(exc).lower():
            st.error("Today's free Groq limit is used up. It refills over the next 24 hours. "
                     "Try again later, or use Claude.")
        else:
            st.error("The AI service is still busy after waiting. Try again in a minute.")
    except genai_errors.APIError:  # Gemini failed after it had started writing
        st.error("The AI service stopped while writing. Try again in a minute.")
    except (anthropic.APIConnectionError, groq.APIConnectionError):
        st.error("Could not reach the AI service. Check the internet connection and try again.")
    except (anthropic.APIStatusError, groq.APIStatusError) as exc:
        if "credit balance" in str(exc).lower():
            st.error("Your Claude account has no credits left (the free evaluation plan starts at zero). "
                     "Buy credits at platform.claude.com under Billing, or choose Groq above.")
        elif exc.status_code == 413:
            st.error("The AI service is still busy after waiting (Groq's free tier allows about 8,000 tokens "
                     "per minute). Try again in a minute.")
        else:
            st.error(f"The AI service returned an error ({exc.status_code}). Try again shortly.")
    except TypeError as exc:  # the Claude SDK raises this when it finds no credential at all
        if "authentication method" not in str(exc):
            raise
        st.error(MISSING_KEY_HELP["claude"])


def start_with_retries(start, spinner_text: str):
    """Start a Groq or Claude stream and wait for its first words, retrying while Groq's free tier is busy."""
    for attempt in range(GROQ_ATTEMPTS):
        try:
            with st.spinner(spinner_text):
                stream = start()
                first = next(stream, "")  # wait for the first words inside the spinner
            return _prepend(first, stream)
        except groq.APIStatusError as exc:
            # Free tier busy this minute: wait for the budget to refill instead of failing.
            wait = groq_wait_seconds(exc) if attempt + 1 < GROQ_ATTEMPTS else None
            if wait is None:
                raise
            with st.spinner(f"The free AI service is busy with another reading. Waiting about {wait} "
                            "seconds, then trying again automatically..."):
                clock.sleep(wait)


def made_by_caption(made_by: list[str] | None) -> None:
    if made_by:
        st.caption("Written by AI: " + " and ".join(made_by) + ".")


def show_detailed(panel, detailed: str) -> None:
    if detailed:
        with panel.expander("Detailed reading, with the chart placements behind each point"):
            st.markdown(color_planets(detailed))


def show_stream(chunks, box) -> str:
    """Show the reading in `box` as it arrives, with planet names coloured. Returns the plain text.

    `box` is an st.empty() inside the reading panel (see PAGE_CSS)."""
    text, last = "", 0.0
    for chunk in chunks:
        text += chunk
        if clock.monotonic() - last > 0.12:  # redraw a few times a second, not on every tiny chunk
            box.markdown(color_planets(text) + " ▌")
            last = clock.monotonic()
    box.markdown(color_planets(text))
    return text


def _prepend(first: str, rest):
    yield first
    yield from rest


# ---------------------------------------------------------------- page

def main() -> None:
    st.html(PAGE_CSS)
    st.logo(str(LOGO_FILE), size="large")  # sidebar and collapsed-sidebar header
    st.markdown(f'<div class="as-brand">{LOGO_SVG}<h1>AstroSalute</h1></div>', unsafe_allow_html=True)
    st.caption("Prototype · Vedic birth chart and AI reading from date, time and place of birth")
    if not password_ok():
        return

    with st.sidebar:
        st.header("Settings")
        ayanamsa = st.selectbox("Ayanamsa", list(AYANAMSAS), key="s_ayanamsa")
        node_type = st.selectbox("Rahu / Ketu", list(NODE_TYPES), key="s_node")

    keep_form_values()
    step = st.session_state.get("step", "welcome")
    inputs = st.session_state.get("inputs")
    if inputs is None and step not in ("welcome", "details"):
        step = st.session_state.step = "details"

    if step != "welcome":
        progress_bar(step)
    # A new container key per step makes Streamlit build it fresh, which replays the slide-in.
    with st.container(key=f"step-{step}-{st.session_state.get('anim', 'fwd')}"):
        if step == "welcome":
            welcome_step()
        elif step == "details":
            details_step()
        else:
            chart, meta = build_chart(inputs, ayanamsa, node_type)
            if step == "choice":
                choice_step(inputs)
            elif step == "charts":
                charts_step(inputs, chart, meta)
            elif step == "learn":
                learn_step(chart)
            else:
                reading_step(inputs, chart)

    st.divider()
    st.caption(
        "Astrology is a traditional belief system. It is not scientifically shown to predict "
        "personality or events, so treat readings as guidance, not fact. This prototype does not "
        "save birth details. Places are found in a built-in list (place data from GeoNames, CC BY 4.0); "
        "only if you choose \"Search OpenStreetMap\" is the place name sent to OpenStreetMap."
    )
    if st.session_state.pop("scroll_top", False):
        scroll_to_top()


main()
