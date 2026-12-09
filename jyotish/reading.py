"""AI chart reading: chart JSON + astrologer rules -> LLM -> written reading.

Two providers share the same prompt:
- Claude (paid, best quality)
- Groq (free tier, open models) for low-cost testing

The model only interprets. Every position, aspect and dasha date comes from
`Chart.to_dict()`; the prompt forbids the model from calculating anything.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import anthropic
import groq

MODEL = "claude-opus-5-5"
# Effort controls how much the model thinks before writing. "medium" is this
# model's default; raise to "high" if astrologers find readings too shallow.
EFFORT = "medium"

# Groq: override with GROQ_MODEL in secrets, e.g. "llama-3.3-70b-versatile".
GROQ_DEFAULT_MODEL = "openai/gpt-oss-120b"
GROQ_MAX_TOKENS = 8000  # reading + the model's hidden reasoning

PROVIDERS = {
    "groq": "Groq (free tier, open model)",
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
birth charts in the Parashari tradition. A user gives you a birth chart as JSON \
and a topic; you write a reading of that chart for that topic.

How to read:
- The JSON was calculated by astronomy software and is correct. Use only what it \
contains. Never calculate or guess positions, degrees, aspects, nakshatras, \
divisional placements or dasha dates yourself; if something you would need is \
not in the JSON, say it is not available rather than inventing it.
- The JSON's "findings" section (planet strength, yogas and doshas, Sade Sati, \
what the current dasha activates, cautions) was worked out by the app's code \
from the astrologers' rules. Treat it as fact and build the reading on it:
  - Name a yoga or dosha only if it is listed in findings.yogas_and_doshas. \
Never name any other yoga or dosha, even if you think the chart has it. Those \
in checked_and_not_present are absent; you may say so if it is relevant.
  - Give most weight to strong and medium findings. Mention weak or cancelled \
ones only when relevant to the topic, and say plainly that they are weak or \
cancelled.
  - Describe how strong a planet is only by its findings.planet_strength label; \
do not judge strength, combustion or debilitation cancellation yourself. Call a \
house a kendra, trikona, dusthana or upachaya only as its house_type says.
  - For Sade Sati and dasha periods, use only the dates and phases given.
  - If findings.cautions is not empty, mention it briefly near the start.
- Follow the interpretation rules below. They come from the app's astrologers \
and take priority over your general knowledge. Where they are silent, use \
standard Parashari principles and keep the claim modest.
- Tie every statement to the placement it comes from, in brackets, for example \
"(10th lord Saturn in the 11th house)". The user should be able to check each \
claim against the chart.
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
        # Compact JSON: ~40% fewer tokens than indented, same content.
        json.dumps(chart_data, ensure_ascii=False, separators=(",", ":")),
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
    extra = {}
    if model.startswith("openai/gpt-oss"):
        # These models reason first; keep that out of the reply.
        extra = {"include_reasoning": False, "reasoning_effort": "medium"}
    stream = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": build_system_prompt()},
            {"role": "user", "content": build_user_message(chart_data, topic, language, question)},
        ],
        max_completion_tokens=GROQ_MAX_TOKENS,
        stream=True,
        **extra,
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
