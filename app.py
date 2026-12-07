"""AstroSalute prototype: birth date, time and place in -> Vedic chart out.

Run locally:  streamlit run app.py
"""

from __future__ import annotations

import hmac
import json
import os
from datetime import date, datetime, time, timedelta, timezone

import anthropic
import groq
import streamlit as st
from geopy.exc import GeopyError

from jyotish.chart import (
    AYANAMSAS, NODE_TYPES, SIGNS, VARGAS, Chart, compute_chart, format_dms, nakshatra_of, sign_label,
)
from jyotish.location import Place, local_to_utc, search_places, timezone_for
from jyotish.reading import (
    GROQ_DEFAULT_MODEL, LANGUAGES, PROVIDERS, TOPICS, ReadingRefused, stream_groq_reading, stream_reading,
)
from jyotish.render import north_indian_svg

MISSING_KEY_HELP = {
    "claude": "No Claude API key found. Put it in `ANTHROPIC_API_KEY` in `.streamlit/secrets.toml` "
              "(or the app's Secrets on Streamlit Cloud), then restart the app.",
    "groq": "No Groq API key found. Get a free key at console.groq.com, put it in `GROQ_API_KEY` in "
            "`.streamlit/secrets.toml` (or the app's Secrets on Streamlit Cloud), then restart the app.",
}

st.set_page_config(page_title="AstroSalute", layout="wide")


@st.cache_data(show_spinner="Looking up place...", ttl=24 * 3600)
def cached_place_search(query: str) -> list[Place]:
    return search_places(query)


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
def groq_client(api_key: str) -> groq.Groq:
    return groq.Groq(api_key=api_key)


def reading_section(chart: Chart) -> None:
    st.markdown("#### AI reading")
    st.caption("Written by AI from the chart data above, following the rules in rules/jyotish_rules.md.")

    groq_key, claude_key = secret("GROQ_API_KEY"), secret("ANTHROPIC_API_KEY")
    providers = list(PROVIDERS)
    default = providers.index("claude") if claude_key and not groq_key else providers.index("groq")
    provider = st.radio("AI model", providers, index=default, format_func=PROVIDERS.get, horizontal=True)

    left, right = st.columns([2, 1])
    topic = left.selectbox("Topic", list(TOPICS), format_func=TOPICS.get)
    language = right.radio("Language", list(LANGUAGES), horizontal=True)
    question = ""
    if topic == "question":
        question = st.text_area("Your question", placeholder="e.g. Is business or a job better suited to me?")

    # A saved reading is shown again only if nothing it depends on has changed.
    key = (chart.birth_utc, chart.latitude, chart.longitude, chart.ayanamsa_name,
           chart.node_type, provider, topic, language, question.strip())
    clicked = st.button("Generate reading", disabled=topic == "question" and not question.strip())

    if not clicked:
        saved = st.session_state.get("reading")
        if saved and saved["key"] == key:
            st.markdown(saved["text"])
        return
    if provider == "groq" and not groq_key:
        st.error(MISSING_KEY_HELP["groq"])
        return

    try:
        with st.spinner("The AI is studying the chart..."):
            if provider == "groq":
                stream = stream_groq_reading(
                    groq_client(groq_key), chart.to_dict(), topic, language, question,
                    model=secret("GROQ_MODEL") or GROQ_DEFAULT_MODEL,
                )
            else:
                stream = stream_reading(claude_client(claude_key), chart.to_dict(), topic, language, question)
            first = next(stream, "")  # wait for the first words inside the spinner
        text = st.write_stream(_prepend(first, stream))
        st.session_state.reading = {"key": key, "text": text}
    except ReadingRefused as exc:
        st.warning(str(exc))
    except (anthropic.AuthenticationError, groq.AuthenticationError):
        env_name = "GROQ_API_KEY" if provider == "groq" else "ANTHROPIC_API_KEY"
        st.error(f"The API key was rejected. Check {env_name} in .streamlit/secrets.toml.")
    except (anthropic.RateLimitError, groq.RateLimitError):
        st.error("The AI's usage limit was reached (on Groq's free tier this resets every minute "
                 "and every day). Wait a minute and try again.")
    except (anthropic.APIConnectionError, groq.APIConnectionError):
        st.error("Could not reach the AI service. Check the internet connection and try again.")
    except (anthropic.APIStatusError, groq.APIStatusError) as exc:
        if exc.status_code == 413:
            st.error("The request was too large for this model's limit. Try again in a minute, or use Claude.")
        else:
            st.error(f"The AI service returned an error ({exc.status_code}). Try again shortly.")
    except TypeError as exc:  # the Claude SDK raises this when it finds no credential at all
        if "authentication method" not in str(exc):
            raise
        st.error(MISSING_KEY_HELP["claude"])


def _prepend(first: str, rest):
    yield first
    yield from rest


def password_ok() -> bool:
    """Gate the app behind APP_PASSWORD if one is set in Streamlit secrets."""
    try:
        expected = st.secrets.get("APP_PASSWORD")
    except Exception:  # no secrets file at all
        expected = None
    if not expected or st.session_state.get("authenticated"):
        return True
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, str(expected)):
            st.session_state.authenticated = True
            st.rerun()
        st.error("Wrong password.")
    return False


def format_offset(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    h, m = divmod(abs(minutes), 60)
    return f"UTC{sign}{h:02d}:{m:02d}"


def input_form() -> None:
    with st.sidebar:
        st.header("Settings")
        ayanamsa = st.selectbox("Ayanamsa", list(AYANAMSAS))
        node_type = st.selectbox("Rahu / Ketu", list(NODE_TYPES))

    left, right = st.columns(2)
    with left:
        name = st.text_input("Name", help="Only a label. It is not used in the calculation.")
        birth_date = st.date_input(
            "Birth date", value=date(1990, 1, 1), min_value=date(1900, 1, 1),
            max_value=date.today(), format="DD/MM/YYYY",
        )
        birth_time = st.time_input("Birth time (local, 24-hour)", value=time(12, 0), step=60)
    with right:
        manual = st.toggle("Enter coordinates manually")
        latitude = longitude = None
        place_label = ""
        if manual:
            latitude = st.number_input("Latitude (north +)", -90.0, 90.0, 28.6139, format="%.4f")
            longitude = st.number_input("Longitude (east +)", -180.0, 180.0, 77.2090, format="%.4f")
            place_label = f"{latitude:.4f}, {longitude:.4f}"
        else:
            query = st.text_input("Birth place", placeholder="e.g. Varanasi, Uttar Pradesh")
            if query.strip():
                try:
                    matches = cached_place_search(query.strip())
                except GeopyError as exc:
                    matches = []
                    st.error(f"Place lookup failed ({exc}). Try again or enter coordinates manually.")
                if matches:
                    choice = st.selectbox(
                        "Matching places", range(len(matches)), format_func=lambda i: matches[i].name
                    )
                    place = matches[choice]
                    latitude, longitude, place_label = place.latitude, place.longitude, place.name
                elif query.strip():
                    st.warning("No place found. Add the district or state, or enter coordinates manually.")

        with st.expander("Timezone override (for old or unusual birth records)"):
            override = st.checkbox("Use a fixed UTC offset instead of the automatic timezone")
            offset_hours = st.number_input("UTC offset in hours", -12.0, 14.0, 5.5, step=0.25)

    if st.button("Calculate chart", type="primary", disabled=latitude is None):
        st.session_state.inputs = {
            "name": name.strip(),
            "local": datetime.combine(birth_date, birth_time),
            "latitude": latitude,
            "longitude": longitude,
            "place_label": place_label,
            "offset_hours": offset_hours if override else None,
            "ayanamsa": ayanamsa,
            "node_type": node_type,
        }


def show_chart(inputs: dict) -> None:
    local: datetime = inputs["local"]
    if inputs["offset_hours"] is not None:
        offset = timedelta(hours=inputs["offset_hours"])
        tz_label = "manual offset"
        birth_utc = (local - offset).replace(tzinfo=timezone.utc)
    else:
        tz_label = timezone_for(inputs["latitude"], inputs["longitude"])
        birth_utc = local_to_utc(local, tz_label)
        offset = local - birth_utc.replace(tzinfo=None)

    chart = compute_chart(
        birth_utc, inputs["latitude"], inputs["longitude"],
        ayanamsa=inputs["ayanamsa"], node_type=inputs["node_type"],
    )

    st.divider()
    st.subheader(f"Chart for {inputs['name'] or 'unnamed person'}")
    st.caption(
        f"{local:%d %b %Y, %H:%M} local time · {tz_label} ({format_offset(offset)}) · "
        f"{birth_utc:%d %b %Y, %H:%M} UTC · {inputs['place_label']}"
    )

    moon = chart.planet("Moon")
    current = chart.current_dasha()
    asc_nak, asc_pada, _ = nakshatra_of(chart.ascendant)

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
    with info_col:
        summary = [
            f"**Lagna (ascendant)**  \n{sign_label(chart.ascendant_sign)} {format_dms(chart.ascendant % 30)}"
            f" · {asc_nak} pada {asc_pada}",
            f"**Rashi (Moon sign)**  \n{sign_label(moon.sign_index)} {format_dms(moon.degree_in_sign)}"
            f" · {moon.nakshatra[0]} pada {moon.nakshatra[1]}",
        ]
        if current:
            maha, antar = current
            summary.append(
                f"**Current dasha (today)**  \n{maha.lord} mahadasha, {antar.lord} antardasha"
                f" (until {antar.end:%d %b %Y})"
            )
        summary.append(
            f"**Settings**  \n{chart.ayanamsa_name} ayanamsa {format_dms(chart.ayanamsa_value)}"
            f" · Rahu: {chart.node_type.lower()}"
        )
        st.markdown("\n\n".join(summary))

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
            }
            for p in chart.planets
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
    st.dataframe(rows, hide_index=True)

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
            )

    st.markdown("#### Chart data for the AI reading (step 2)")
    st.caption("This is exactly what the LLM will receive. It holds no name, only the chart.")
    data = chart.to_dict()
    st.download_button(
        "Download chart JSON", json.dumps(data, indent=2, ensure_ascii=False),
        file_name="chart.json", mime="application/json",
    )
    with st.expander("Show JSON"):
        st.json(data)

    st.divider()
    reading_section(chart)


def main() -> None:
    st.title("AstroSalute")
    st.caption("Prototype · Vedic birth chart from date, time and place of birth")
    if not password_ok():
        return
    input_form()
    if "inputs" in st.session_state:
        show_chart(st.session_state.inputs)
    st.divider()
    st.caption(
        "Astrology is a traditional belief system. It is not scientifically shown to predict "
        "personality or events, so treat readings as guidance, not fact. This prototype does not "
        "save birth details; the place name is sent to OpenStreetMap to find its coordinates."
    )


main()
