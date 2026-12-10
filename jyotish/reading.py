"""AI chart reading: chart JSON + astrologer rules -> LLM -> written reading.

Two providers share the same prompt:
- Claude (paid, best quality)
- Groq (free tier, open models) for low-cost testing

The free reading is made in two steps by two services:
1. Google Gemini (Flash-Lite) studies the chart and writes the detailed reading.
   In tests on 5 charts it invented far fewer facts than Groq's model.
   If Gemini is busy, out of its daily limit or has no key, Groq does step 1.
2. Groq (gpt-oss-20b) rewrites the detailed reading in plain words.

The model only interprets. Every position, aspect and dasha date comes from
`Chart.to_dict()`; the prompt forbids the model from calculating anything.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import anthropic
import groq
from google import genai
from google.genai import types as genai_types

MODEL = "claude-opus-5-5"
# Effort controls how much the model thinks before writing. "medium" is this
# model's default; raise to "high" if astrologers find readings too shallow.
EFFORT = "medium"

# Groq: override with GROQ_MODEL in secrets, e.g. "llama-3.3-70b-versatile".
GROQ_DEFAULT_MODEL = "openai/gpt-oss-120b"
GROQ_MAX_TOKENS = 8000  # reading + the model's hidden reasoning
# Step 1 of the free reading: Google Gemini. Override with GEMINI_MODEL in secrets.
GEMINI_DEFAULT_MODEL = "gemini-3.5-flash-lite"
GEMINI_MAX_TOKENS = 8000

# Step 2 of the two-step reading: a smaller, faster model with its own limit.
GROQ_SIMPLIFY_MODEL = "openai/gpt-oss-20b"
GROQ_SIMPLIFY_MAX_TOKENS = 6000

PROVIDERS = {
    "groq": "Free AI (Google Gemini + Groq)",
    "claude": "Claude Opus 5.5 (paid, best quality)",
}

RULES_FILE = Path(__file__).resolve().parent.parent / "rules" / "jyotish_rules.md"

TOPICS = {
    "personality": "Personality and nature",
    "career": "Career and work",
    "marriage": "Marriage and relationships",
    "current_period": "Current period (dasha)",
    "question": "Ask your own question",
}

LANGUAGES = {
    "English": "Write in simple, clear English.",
    "Hindi": "Write in simple, everyday Hindi in Devanagari script. Keep common astrology "
             "terms in Hindi (लग्न, भाव, दशा) and do not use difficult Sanskrit words.",
}

SYSTEM_PROMPT = """\
You are the reading engine of AstroSalute, an app that explains Vedic (Jyotish) \
birth charts in the Parashari tradition. A user gives you a birth chart as \
tables and a topic; you write a reading of that chart for that topic.

How to read:
- The chart was calculated by astronomy software and is correct. Use only what \
it contains. Never calculate or guess positions, degrees, aspects, nakshatras, \
divisional placements or dasha dates yourself; if something you would need is \
not in the chart, say it is not available rather than inventing it.
- The heart of the reading is interpretation, as a good astrologer gives it: \
for the topic, go through the relevant placements (Lagna and its lord, the \
Moon and its nakshatra, the planets in houses, the house lords and where they \
sit, aspects, retrograde planets, the divisional charts, the dasha) and explain \
in everyday language what each means for the person's life and nature. Cover \
every planet that matters for the topic, not only the ones in the findings.
- The FINDINGS section (planet strength, yogas and doshas, Sade Sati, what the \
current dasha activates, cautions) was worked out by the app's code from the \
astrologers' rules. Use it to keep the reading accurate and to add depth, not \
as a list to read out:
  - Name a yoga or dosha only if it is listed under "Yogas and doshas present". \
Never name any other yoga or dosha, even if you think the chart has it. Those \
under "Checked and not present" are absent; you may say so if it is relevant.
  - Bring in strong and medium yogas where they fit the topic, saying what they \
mean for the person. Mention weak or cancelled ones only when the topic needs \
it (for example Mangal dosha for marriage), and say plainly that they are weak \
or cancelled.
  - Let planet strength shape the meaning, in words: a strong planet "works \
well for you" or "gives its results easily", a weak one "asks for more effort" \
or "gives its results later". Do not judge strength, combustion or debilitation \
cancellation yourself, and call a house a kendra, trikona, dusthana or upachaya \
only as the house type under "Planet strength" says.
  - Never show scores, points or the bare labels "strong/medium/weak" as \
ratings, and never mention "findings", "the app", "the tables" or "the data" \
in the reading.
  - For Sade Sati and dasha periods, use only the dates and phases given.
  - If "Cautions" is not "none", mention it briefly near the start.
- Follow the interpretation rules below. They come from the app's astrologers \
and take priority over your general knowledge. Where they are silent, use \
standard Parashari principles and keep the claim modest.
- Tie every statement to the placement it comes from, in round brackets, for \
example "(10th lord Saturn in the 11th house)". The user should be able to \
check each claim against the chart. Use only plain round brackets for this, \
never 【】 or other symbols.
- Weigh the chart as a whole: when two factors point in different directions, \
say so instead of picking only one.

How to write:
- Address the person as "you". Use headings and short paragraphs; 400 to 700 \
words unless the user's question needs less.
- Explain any Sanskrit term the first time you use it.
- Describe tendencies and possibilities, not certainties. Astrology is a \
traditional system of guidance, not a proven science; end with one short line \
saying the reading is guidance to reflect on, not a prediction to rely on.

Things you must not do, whatever the chart shows or the user asks:
- Do not predict death, lifespan, accidents, serious illness, infertility, \
divorce or separation. If asked, say astrology should not be used for this and \
suggest the right professional (doctor, lawyer, counsellor, financial adviser).
- Do not use fear: no curses, no "dosha" that must be fixed, no warnings meant \
to worry the person.
- Do not push paid remedies. You may suggest only simple, free practices \
(a mantra, charity, discipline, service, meditation). Never tell someone they \
must buy a gemstone or a puja.

<interpretation_rules>
{rules}
</interpretation_rules>
"""


class ReadingRefused(Exception):
    """The model declined to write the reading."""


def load_rules(path: Path = RULES_FILE) -> str:
    return path.read_text(encoding="utf-8")


def build_system_prompt(rules: str | None = None) -> str:
    """Stable across requests (so it can be cached): instructions + astrologer rules."""
    return SYSTEM_PROMPT.format(rules=(rules if rules is not None else load_rules()).strip())


GROQ_MAX_WAIT = 65  # seconds; Groq's per-minute budget refills within a minute


def groq_wait_seconds(exc: Exception) -> int | None:
    """How long to wait before retrying a busy Groq request, or None if waiting won't help.

    The free tier has a per-minute token budget. When a reading arrives while that
    budget is used up, Groq answers 429 (or sometimes 413) and the budget refills
    within a minute. The daily budget ("per day") only resets the next day.
    """
    if not isinstance(exc, groq.APIStatusError) or exc.status_code not in (413, 429):
        return None
    message = str(exc).lower()
    if "per day" in message or "(tpd)" in message or "(rpd)" in message:
        return None
    try:
        seconds = float(exc.response.headers.get("retry-after", ""))
    except ValueError:
        seconds = 0
    # Wait a little longer than asked so the full reading fits in the refilled budget.
    return int(min(GROQ_MAX_WAIT, max(seconds, 20)))


def _join(items, empty: str = "none") -> str:
    items = [str(i) for i in items if i not in (None, "", [])]
    return ", ".join(items) if items else empty


def chart_as_text(data: dict) -> str:
    """The full chart and findings as compact tables.

    Same information as the JSON, but without repeating every field name for
    every planet, which roughly halves the tokens (Groq's free tier counts them).
    """
    lines = []
    asc = data["ascendant"]
    lines += [
        f"System: {data['system']}. Ayanamsa: {data['ayanamsa']['name']} {data['ayanamsa']['degrees']}°. "
        f"Rahu/Ketu: {data['rahu_ketu']}. Aspects: {data['aspects_method']}.",
        f"Birth (UTC): {data['birth']['utc']} at {data['birth']['latitude']}, {data['birth']['longitude']}. "
        f"Moon phase: {data['moon_phase']}.",
        f"Lagna: {asc['sign']} {asc['degree_in_sign']}, {asc['nakshatra']} pada {asc['pada']}.",
        "",
        "PLANETS: planet | sign | degree | house | nakshatra-pada (nakshatra lord) | retrograde | dignity | "
        "lord of houses | aspects houses",
    ]
    for p in data["planets"]:
        lines.append(" | ".join([
            p["name"], p["sign"], p["degree_in_sign"], str(p["house"]),
            f"{p['nakshatra']}-{p['pada']} ({p['nakshatra_lord']})", "R" if p["retrograde"] else "-",
            p["dignity"] or "-", _join(p["lord_of_houses"], "-"), _join(p["aspects_houses"], "-"),
        ]))
    lines += ["", "HOUSES: house | sign | lord (placed in house) | planets in it | aspected by"]
    for h in data["houses"]:
        lines.append(f"{h['house']} | {h['sign']} | {h['lord']} ({h['lord_in_house']}) | "
                     f"{_join(h['occupants'], '-')} | {_join(h['aspected_by'], '-')}")
    lines += ["", "DIVISIONAL CHARTS: planet sign house [dignity] (V = vargottama, same sign as D1)"]
    for code, varga in data["divisional_charts"].items():
        placed = []
        for p in varga["planets"]:
            extra = f" [{p['dignity']}]" if p.get("dignity") else ""
            extra += " V" if p.get("vargottama") else ""
            placed.append(f"{p['name']} {p['sign']} {p['house']}{extra}")
        lines.append(f"{code} {varga['name']} (read for {varga['used_for']}): Lagna {varga['ascendant']}; "
                     + "; ".join(placed))
    dasha = data["vimshottari_dasha"]
    lines += ["", "VIMSHOTTARI DASHA"]
    if dasha["current_mahadasha"]:
        m, a = dasha["current_mahadasha"], dasha["current_antardasha"]
        lines.append(f"Now: {m['lord']} mahadasha {m['start']} to {m['end']}; "
                     f"{a['lord']} antardasha {a['start']} to {a['end']}")
    lines.append("Mahadashas: " + "; ".join(f"{m['lord']} {m['start']} to {m['end']}" for m in dasha["mahadashas"]))

    f = data.get("findings")
    if f:
        lines += ["", "FINDINGS (worked out by the app's code from the astrologers' rules; treat as fact)",
                  "Planet strength: planet | strength | house type | factors"]
        for name, s in f["planet_strength"].items():
            lines.append(f"{name} | {s['label']} | {s['house']} ({_join(s['house_type'])}) | {_join(s['factors'])}")
        lines.append("Yogas and doshas present:" if f["yogas_and_doshas"] else "Yogas and doshas present: none")
        for y in f["yogas_and_doshas"]:
            note = f" Note: {y['note']}" if y.get("note") else ""
            lines.append(f"- {y['name']} [{y['type']}, {y['strength']}]: {y['meaning']} Why: {'; '.join(y['why'])}.{note}")
        lines.append("Checked and not present: " + _join(f["checked_and_not_present"]))
        ss = f["sade_sati"]
        sade = f"Sade Sati: Moon sign {ss['moon_sign']}; Saturn now in {ss['saturn_now']}; "
        if ss["in_sade_sati_now"]:
            sade += f"running now, {ss['phase']}, {ss['current_period']['from']} to {ss['current_period']['to']}"
        else:
            sade += "not running now"
        if ss.get("next_period"):
            sade += f"; next from {ss['next_period']['from']}" + (
                f" to {ss['next_period']['to']}" if ss["next_period"]["to"] else "")
        lines.append(sade)
        d = f["current_dasha_activates"]
        if d:
            for role in ("mahadasha", "antardasha"):
                x = d[role]
                if x.get("acts_like"):  # Rahu/Ketu borrow the strength of the lord of their sign
                    lord = x["acts_like"].split(",")[0]
                    strength = (f", acts like {x['acts_like']}, so this period gives results with {lord}'s "
                                f"strength ({x['strength']}; {x['lord']}'s own strength is in the table above)")
                else:
                    strength = f", strength {x['strength']}"
                lines.append(f"Current {role} {x['lord']} ({x['from']} to {x['to']}): in house {x['placed_in_house']}, "
                             f"rules houses {_join(x['rules_houses'], '-')}{strength}; "
                             f"brings up: {'; '.join(x['brings_up'])}")
            nxt = d["next_antardasha"]
            lines.append(f"Between the two dasha lords: {d['between_them']}."
                         + (f" Next antardasha: {nxt['lord']} from {nxt['from']}." if nxt else ""))
        lines.append("Cautions: " + (" ".join(f["cautions"]) if f["cautions"] else "none"))
    return "\n".join(lines)


def build_user_message(
    chart_data: dict,
    topic: str,
    language: str,
    question: str = "",
    today: date | None = None,
) -> str:
    if topic not in TOPICS:
        raise ValueError(f"Unknown topic: {topic}")
    if language not in LANGUAGES:
        raise ValueError(f"Unknown language: {language}")
    question = question.strip()
    if topic == "question" and not question:
        raise ValueError("A question is needed for the 'Ask your own question' topic")

    parts = [
        f"Today's date: {(today or date.today()).isoformat()}",
        f"Topic: {TOPICS[topic]}",
    ]
    if question:
        parts.append(f"The person's question: {question}")
    parts += [
        f"Language: {LANGUAGES[language]}",
        "<chart>",
        chart_as_text(chart_data),
        "</chart>",
    ]
    return "\n".join(parts)


def stream_reading(
    client: anthropic.Anthropic,
    chart_data: dict,
    topic: str,
    language: str,
    question: str = "",
) -> Iterator[str]:
    """Yield the reading text as it is generated.

    Raises ReadingRefused if the model declines, and anthropic.APIError
    subclasses for authentication, rate-limit and network problems.
    """
    user_message = build_user_message(chart_data, topic, language, question)
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        output_config={"effort": EFFORT},
        # If a safety classifier declines, the API retries on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        # The system prompt (instructions + rules) is identical for every
        # reading, so it is cached: repeat readings pay ~10% for that part.
        system=[{
            "type": "text",
            "text": build_system_prompt(),
            "cache_control": {"type": "ephemeral"},
        }],
        messages=[{"role": "user", "content": user_message}],
    ) as stream:
        yield from stream.text_stream
        final = stream.get_final_message()

    if final.stop_reason == "refusal":
        raise ReadingRefused("The AI declined to write this reading. Try a different topic or question.")
    if final.stop_reason == "max_tokens":
        yield CUT_OFF_NOTE


CUT_OFF_NOTE = "\n\n*(The reading was cut off because it reached the length limit.)*"


def _stream_groq(client: groq.Groq, model: str, messages: list[dict], max_tokens: int,
                 reasoning_effort: str = "medium") -> Iterator[str]:
    extra = {}
    if model.startswith("openai/gpt-oss"):
        # These models reason first; keep that out of the reply.
        extra = {"include_reasoning": False, "reasoning_effort": reasoning_effort}
    stream = client.chat.completions.create(
        model=model, messages=messages, max_completion_tokens=max_tokens, stream=True, **extra,
    )
    finish_reason = None
    for chunk in stream:
        if not chunk.choices:
            continue
        choice = chunk.choices[0]
        if choice.delta and choice.delta.content:
            yield choice.delta.content
        finish_reason = choice.finish_reason or finish_reason
    if finish_reason == "length":
        yield CUT_OFF_NOTE


def stream_groq_reading(
    client: groq.Groq,
    chart_data: dict,
    topic: str,
    language: str,
    question: str = "",
    model: str = GROQ_DEFAULT_MODEL,
) -> Iterator[str]:
    """Same reading through Groq's free-tier open models.

    Raises groq.APIError subclasses for authentication, rate-limit and network problems.
    """
    return _stream_groq(client, model, [
        {"role": "system", "content": build_system_prompt()},
        {"role": "user", "content": build_user_message(chart_data, topic, language, question)},
    ], GROQ_MAX_TOKENS)


def stream_gemini_reading(
    client: genai.Client,
    chart_data: dict,
    topic: str,
    language: str,
    question: str = "",
    model: str = GEMINI_DEFAULT_MODEL,
) -> Iterator[str]:
    """Step 1 through Google Gemini, with the same prompt as the other providers.

    Raises google.genai.errors.APIError (ServerError when busy, ClientError 429 at the daily limit).
    """
    stream = client.models.generate_content_stream(
        model=model,
        contents=build_user_message(chart_data, topic, language, question),
        config=genai_types.GenerateContentConfig(
            system_instruction=build_system_prompt(), max_output_tokens=GEMINI_MAX_TOKENS,
        ),
    )
    finish_reason = None
    for chunk in stream:
        if chunk.text:
            yield chunk.text
        if chunk.candidates and chunk.candidates[0].finish_reason:
            finish_reason = chunk.candidates[0].finish_reason
    if finish_reason == genai_types.FinishReason.MAX_TOKENS:
        yield CUT_OFF_NOTE


SIMPLIFY_PROMPT = """You rewrite Vedic astrology readings for AstroSalute so that someone who knows \
nothing about astrology understands them easily. You get a detailed reading \
written by an astrologer for one person; rewrite it for that person.

How to rewrite:
- Keep the meaning. Do not add any new claim, planet, yoga, dosha, date or \
prediction, and do not drop a caution or a date range that the reading gives.
- Short sentences and everyday words, warm and friendly, addressed to "you". \
Write as if explaining to a friend over tea.
- Leave out the references in round brackets, such as "(10th lord Saturn in \
the 11th house)". But keep the names of the main planets behind each point \
(for example "Mars, the planet of courage, ..."), so the reading stays tied to \
the chart and does not become general advice. Keep at most a few other \
astrology words, and explain each in a few plain words the first time (for \
example "Lagna, your rising sign").
- If the reading answers a question the person asked, start with that answer \
in one or two clear sentences.
- Keep it short: 250 to 400 words in all. Merge related parts into at most \
5 short headings, each with 2 or 3 short sentences or bullet points. Keep the \
most useful points and skip repeated or minor details.
- Write dates as month and year, for example "January 2020 to February 2028", \
never as 2020-01-24.
- Do not rate planets as strong, medium or weak, and do not use words like \
"exalted" or "debilitated"; say what it means instead, for example "this \
side of life comes to you easily" or "this needs more patience".
- Write every heading in the same language as the rest of the reading.
- After the headings, add the heading "{action_heading}" with 3 to 5 simple, \
free, practical suggestions that follow from the reading (habits, ways of \
working, a mantra, meditation, service, charity). Never suggest buying a \
gemstone, a puja or anything paid.
- The very last line, after "{action_heading}", says the reading is guidance \
to reflect on, not a prediction to rely on.
- Never predict death, lifespan, accidents, serious illness, infertility, \
divorce or separation, and do not use fear, even if the original does.
- {language}
- Reply with the rewritten reading only, with no note about the rewriting.
"""


# The suggestions heading, in the reading's own language.
ACTION_HEADINGS = {"English": "What you can do", "Hindi": "आप क्या कर सकते हैं"}


def build_simplify_messages(detailed: str, language: str) -> list[dict]:
    if language not in LANGUAGES:
        raise ValueError(f"Unknown language: {language}")
    system = SIMPLIFY_PROMPT.format(language=LANGUAGES[language], action_heading=ACTION_HEADINGS[language])
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"<detailed_reading>\n{detailed.strip()}\n</detailed_reading>"},
    ]


def stream_groq_simple(
    client: groq.Groq,
    detailed: str,
    language: str,
    model: str = GROQ_SIMPLIFY_MODEL,
) -> Iterator[str]:
    """Step 2: rewrite a detailed reading in plain words, on a separate model's limit."""
    return _stream_groq(client, model, build_simplify_messages(detailed, language),
                        GROQ_SIMPLIFY_MAX_TOKENS)
