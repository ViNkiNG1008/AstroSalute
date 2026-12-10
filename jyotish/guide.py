"""Plain-language help for reading a chart: glossary, "how to read" guide and a house explainer.

Everything here is fixed text and rules, no AI, so it is free and instant.
Astrologers can edit the wording in this file.
"""

from __future__ import annotations

import re
from datetime import date

from jyotish.analysis import DUSTHANAS, HOUSE_TOPICS, Analysis, nth
from jyotish.chart import SIGNS, Chart, format_dms, nakshatra_of, sign_label
from jyotish.render import ABBREVIATIONS, lesson_svg

HOUSE_SHORT = {
    1: "Self", 2: "Wealth", 3: "Courage", 4: "Home", 5: "Children", 6: "Work",
    7: "Partner", 8: "Change", 9: "Luck", 10: "Career", 11: "Gains", 12: "Expenses",
}

# How a house's matters show up when its lord sits there.
HOUSE_LINK = {
    1: "your own self and efforts", 2: "family and money", 3: "effort, courage and communication",
    4: "home and family life", 5: "learning, children and creativity", 6: "work, service and competition",
    7: "partners and other people", 8: "sudden changes and hidden matters", 9: "luck, teachers and higher learning",
    10: "career and status", 11: "gains, income and friends", 12: "foreign places, spending and spiritual life",
}

SIGN_NATURE = [
    "bold, quick to act and pioneering",            # Aries
    "steady, patient and comfort-loving",           # Taurus
    "curious, talkative and adaptable",             # Gemini
    "caring, emotional and protective",             # Cancer
    "proud, warm and generous",                     # Leo
    "careful, practical and detail-minded",         # Virgo
    "balanced, fair and sociable",                  # Libra
    "intense, private and determined",              # Scorpio
    "optimistic, free-spirited and principled",     # Sagittarius
    "ambitious, disciplined and practical",         # Capricorn
    "independent, humane and unconventional",       # Aquarius
    "gentle, imaginative and spiritual",            # Pisces
]

# "︎" asks for the plain text symbol, not a coloured emoji.
SIGN_GLYPHS = [g + "︎" for g in "♈♉♊♋♌♍♎♏♐♑♒♓"]

NAKSHATRA_NATURE = {
    "Ashwini": "quick, energetic and a natural healer",
    "Bharani": "intense, responsible and creative",
    "Krittika": "sharp, determined and honest",
    "Rohini": "charming, artistic and steady",
    "Mrigashira": "curious, searching and gentle",
    "Ardra": "deep-thinking and able to transform",
    "Punarvasu": "optimistic and quick to bounce back",
    "Pushya": "nurturing, wise and dependable",
    "Ashlesha": "perceptive, strategic and intuitive",
    "Magha": "dignified, proud of family and roots",
    "Purva Phalguni": "warm, fun-loving and creative",
    "Uttara Phalguni": "generous, reliable and a good partner",
    "Hasta": "skilful, clever and good with the hands",
    "Chitra": "stylish, creative and a builder",
    "Swati": "independent, flexible and balanced",
    "Vishakha": "goal-driven and determined",
    "Anuradha": "loyal, devoted and organised",
    "Jyeshtha": "protective, responsible and a leader",
    "Mula": "truth-seeking, getting to the root of things",
    "Purva Ashadha": "confident, persuasive and hopeful",
    "Uttara Ashadha": "principled, with lasting success",
    "Shravana": "a good listener and lifelong learner",
    "Dhanishta": "ambitious, rhythmic and generous",
    "Shatabhisha": "independent, a healer and researcher",
    "Purva Bhadrapada": "intense, idealistic and deep",
    "Uttara Bhadrapada": "calm, wise and self-controlled",
    "Revati": "gentle, kind and a guide to others",
}

PLANET_NATURE = {
    "Sun": "confidence, authority and the father",
    "Moon": "the mind, emotions and the mother",
    "Mars": "energy, courage and drive",
    "Mercury": "intelligence, speech and business sense",
    "Jupiter": "wisdom, growth, teachers and children",
    "Venus": "love, comfort, art and beauty",
    "Saturn": "discipline, hard work and patience",
    "Rahu": "ambition, foreign links and the unconventional",
    "Ketu": "detachment, spirituality and research",
}

DIGNITY_TEXT = {
    "exalted": "is exalted here (at its very best)",
    "own sign": "is in its own sign (comfortable and strong)",
    "debilitated": "is debilitated here (its results need more effort)",
}

STRENGTH_TEXT = {
    "strong": "works well for you and gives its results easily",
    "medium": "gives steady, middle-of-the-road results",
    "weak": "asks for more effort, and its results may come later",
}

BENEFICS = {"Jupiter", "Venus", "Mercury"}  # plus a waxing Moon
MALEFICS = {"Saturn", "Mars", "Sun"}        # plus a waning Moon (mildly)

# Short explanations shown as "?" hints and in the glossary.
GLOSSARY = {
    "Lagna (ascendant)": "The sign rising on the eastern horizon at the moment of birth. It becomes your 1st house "
                         "and shapes your body, personality and approach to life.",
    "Rashi (Moon sign)": "The sign the Moon was in at birth. In Vedic astrology it describes your mind and emotions, "
                         "and is used for Sade Sati and daily horoscopes.",
    "House (bhava)": "One of the 12 areas of life, such as self, money, home, marriage or career. "
                     "House 1 starts at the Lagna.",
    "Sign (rashi)": "One of the 12 zodiac signs, Aries to Pisces. A planet's sign colours how it behaves.",
    "Nakshatra": "One of 27 star groups. It gives finer detail than the sign, especially for the Moon.",
    "Pada": "A quarter of a nakshatra (1 to 4); finer detail still.",
    "Nakshatra lord": "The planet that rules the nakshatra. The Moon's nakshatra lord starts the dasha sequence.",
    "Lord": "The planet that rules a sign. The lord of a house carries that house's matters to wherever it sits.",
    "Retrograde (R)": "The planet appears to move backwards from Earth. Its results feel more inward, "
                      "or come back for a second round later in life.",
    "Dignity": "How comfortable a planet is in its sign. Exalted = at its best, own sign = strong and at home, "
               "debilitated = needs more effort.",
    "Combust": "Too close to the Sun, which outshines the planet and weakens it.",
    "Strength": "Worked out by the app from dignity, house, combustion, D9 and aspects. "
                "Strong = gives results easily; weak = needs more effort.",
    "Aspect (drishti)": "A planet's influence on another house. Every planet looks at the 7th house from itself; "
                        "Mars also the 4th and 8th, Jupiter the 5th and 9th, Saturn the 3rd and 10th.",
    "Kendra": "Houses 1, 4, 7 and 10, the pillars of the chart. Planets here are prominent and active.",
    "Trikona": "Houses 1, 5 and 9, the houses of fortune and dharma. Planets here bring blessings.",
    "Dusthana": "Houses 6, 8 and 12, the houses of struggle, change and loss. Planets here meet obstacles.",
    "Upachaya": "Houses 3, 6, 10 and 11, houses that improve with time and effort.",
    "Divisional chart (D2, D4, D9, D10)": "A zoomed-in chart for one area of life: D2 wealth, D4 property, "
                                          "D9 marriage and inner strength, D10 career. D1 is the main chart.",
    "Vargottama": "A planet in the same sign in D1 and D9. A strong, reliable placement.",
    "Dasha": "The Vimshottari planet period you are living in. The mahadasha is the main period (6 to 20 years); "
             "the antardasha is the sub-period inside it.",
    "Yoga": "A special combination of planets that brings a particular result, such as Raj yoga for status "
            "or Dhana yoga for wealth.",
    "Yogakaraka": "A planet that rules both a kendra and a trikona for your Lagna, so it is the most helpful planet.",
    "Dosha": "A combination traditionally seen as a challenge, such as Mangal dosha. Most are common and many "
             "are cancelled by other factors.",
    "Sade Sati": "The roughly 7.5 years when Saturn passes the sign before, on and after your Moon sign. "
                 "A time of effort, responsibility and growing up, not of disaster.",
    "Ayanamsa": "The correction between the Western (tropical) zodiac and the Vedic (sidereal) zodiac. "
                "Lahiri is the standard in India.",
}

# "?" hints on the chart tables' column headers.
COLUMN_HELP = {
    "Sign": GLOSSARY["Sign (rashi)"],
    "Degree": "How far into the sign the planet is (0° to 30°). Near 0° or 30° means close to the edge.",
    "House": GLOSSARY["House (bhava)"],
    "Nakshatra": GLOSSARY["Nakshatra"],
    "Pada": GLOSSARY["Pada"],
    "Nakshatra lord": GLOSSARY["Nakshatra lord"],
    "Retrograde": GLOSSARY["Retrograde (R)"],
    "Dignity": GLOSSARY["Dignity"],
    "Lord of houses": "The houses whose signs this planet rules. It carries their matters to the house it sits in.",
    "Strength": GLOSSARY["Strength"],
    "Lord": GLOSSARY["Lord"],
    "Lord placed in house": "Where the lord of this house sits. That house's matters get linked with this one.",
    "Planets in house": "Planets sitting in this house. An empty house is normal; it is read through its lord.",
    "D1": "The main birth chart (rashi). Shows sign (house).",
    "D2": "Hora chart, for wealth. Shows sign (house).",
    "D4": "Chaturthamsa chart, for home and property. Shows sign (house).",
    "D9": "Navamsa chart, for marriage and the inner strength of planets. Shows sign (house).",
    "D10": "Dasamsa chart, for career. Shows sign (house).",
    "D9 dignity": "How comfortable the planet is in the D9. Strong in D9 means its D1 promise is reliable.",
    "Vargottama": GLOSSARY["Vargottama"],
    "Mahadasha": GLOSSARY["Dasha"],
    "Antardasha": GLOSSARY["Dasha"],
}

HOW_TO_READ = f"""
**The diamond is fixed; the signs move.** In this North Indian style, the houses always sit in the same place:
**house 1 is the top middle diamond** (marked *Asc*, your Lagna), and the houses count **anticlockwise**
from there, as in the small map. The 12 areas of life are:

{chr(10).join(f"- **{n}.** {HOUSE_TOPICS[n]}" for n in range(1, 13))}

**Small grey numbers are signs:** {", ".join(f"{i + 1} = {s[0]}" for i, s in enumerate(SIGNS))}.

**Planet letters:** {", ".join(f"{a} = {p}" for p, a in ABBREVIATIONS.items())}. **(R)** means retrograde.

**The tabs** show the main chart (D1) and zoomed-in charts for one area of life: D2 wealth, D4 property,
D9 marriage and inner strength, D10 career.

**To read a house:** look at its sign, the planets sitting in it, and where its lord sits.
The *Explore your chart* section below does this for you, house by house.
"""


# Each planet's traditional Jyotish colour, brightened to stand out on the plum background.
PLANET_COLORS = {
    "Sun": "#FF9A5A",      # copper / saffron
    "Moon": "#C9DCFF",     # pearl white-blue
    "Mars": "#FF6B6B",     # red
    "Mercury": "#6EDB8F",  # green
    "Jupiter": "#FFD54F",  # yellow
    "Venus": "#FF9FD2",    # white-pink
    "Saturn": "#82A8FF",   # dark blue
    "Rahu": "#B4BCCB",     # smoky grey
    "Ketu": "#D9B48A",     # smoky brown
}
# Hindi names (Devanagari), longest first so "चंद्रमा" wins over "चंद्र".
PLANET_NAMES_HINDI = {
    "Sun": ["सूर्य", "सूरज"],
    "Moon": ["चंद्रमा", "चन्द्रमा", "चंद्र", "चन्द्र"],
    "Mars": ["मंगल"],
    "Mercury": ["बुध"],
    "Jupiter": ["बृहस्पति", "गुरु"],
    "Venus": ["शुक्र"],
    "Saturn": ["शनि"],
    "Rahu": ["राहु"],
    "Ketu": ["केतु"],
}
_NAME_TO_PLANET = {name: planet for planet in PLANET_COLORS for name in [planet, *PLANET_NAMES_HINDI[planet]]}
# Whole words only: "Sunday" and "शनिवार" (Saturday) are left alone; "Jupiter's" is coloured.
_PLANET_PATTERN = re.compile(
    r"(?<![\wऀ-ॿ])("
    + "|".join(sorted(map(re.escape, _NAME_TO_PLANET), key=len, reverse=True))
    + r")(?![\wऀ-ॿ])"
)


def color_planets(text: str) -> str:
    """Colour every planet name in a reading, using Streamlit's safe :color[...] markdown (no raw HTML)."""
    def paint(match: re.Match) -> str:
        name = match.group(1)
        return f':color[{name}]{{foreground="{PLANET_COLORS[_NAME_TO_PLANET[name]]}"}}'
    return _PLANET_PATTERN.sub(paint, text)


def big_three_html(chart: Chart) -> str:
    """Three summary cards: Lagna, Moon sign and birth nakshatra, each with a one-line meaning."""
    asc, moon = chart.ascendant_sign, chart.planet("Moon")
    asc_nak, asc_pada, _ = nakshatra_of(chart.ascendant)
    moon_nak, moon_pada, moon_nak_lord = moon.nakshatra
    cards = [
        ("Lagna · rising sign", SIGN_GLYPHS[asc], SIGNS[asc][0],
         f"{SIGNS[asc][1]} · {format_dms(chart.ascendant % 30)} · {asc_nak} pada {asc_pada}",
         f"You meet the world in {_with_article(SIGN_NATURE[asc])} way."),
        ("Moon sign · your mind", SIGN_GLYPHS[moon.sign_index], SIGNS[moon.sign_index][0],
         f"{SIGNS[moon.sign_index][1]} · {format_dms(moon.degree_in_sign)} · in your {nth(moon.house)} house",
         f"Emotionally you are {SIGN_NATURE[moon.sign_index]}."),
        ("Birth star · nakshatra", "★", moon_nak, f"pada {moon_pada} · ruled by {moon_nak_lord}",
         f"Often {NAKSHATRA_NATURE[moon_nak]}."),
    ]
    return '<div class="as-big3">' + "".join(
        f'<div><div class="label">{label}</div>'
        f'<div class="main"><span class="glyph">{glyph}</span>{name}</div>'
        f'<div class="small">{small}</div><div class="meaning">{meaning}</div></div>'
        for label, glyph, name, small, meaning in cards
    ) + "</div>"


def _with_article(phrase: str) -> str:
    """'proud, warm…' -> 'a proud, warm…'; 'independent…' -> 'an independent…'."""
    return ("an " if phrase[:1] in "aeiou" else "a ") + phrase


def _house_number(topic: str) -> int:
    """'10th house: career…' -> 10"""
    return int("".join(ch for ch in topic.split(" ", 1)[0] if ch.isdigit()))


def lesson_cards(chart: Chart, analysis: Analysis) -> list[dict]:
    """The animated "How to read" lesson, built from the person's own chart.

    Each card has a title, a short markdown body and an animated chart (SVG).
    """
    d1 = chart.varga(1)
    asc = chart.ascendant_sign
    cards = []

    cards.append({
        "title": "This is your birth chart",
        "body": "This diamond is a map of the sky at the moment you were born. Each box is a **house**, one area "
                "of your life. In a few short cards you will learn to read it.",
        "svg": lesson_svg(d1, draw=True, signs="hidden", planets="hidden"),
    })
    nature = SIGN_NATURE[asc]
    asc_nak = chart.to_dict()["ascendant"]
    cards.append({
        "title": "House 1 is you",
        "body": f"The glowing diamond at the top is **house 1**, your **Lagna** (ascendant): the sign rising in the "
                f"east when you were born. Yours is **{sign_label(asc)}** ({asc_nak['nakshatra']} nakshatra), "
                f"which gives {'an' if nature[0] in 'aeiou' else 'a'} {nature} nature. In this style of chart, "
                "house 1 is always at the top.",
        "svg": lesson_svg(d1, glow=(1,), signs="hidden", planets="hidden", numbers="pop", labels={1: "You"}),
    })
    cards.append({
        "title": "12 houses, counted anticlockwise",
        "body": "From house 1, the houses count **anticlockwise**: 2 at the top left, 4 on the left, 7 at the "
                "bottom, 10 on the right. Each house is an area of life:\n\n"
                + " · ".join(f"**{n}** {HOUSE_SHORT[n]}" for n in range(1, 13)),
        "svg": lesson_svg(d1, numbers="pop", labels=HOUSE_SHORT, signs="hidden", planets="hidden"),
    })
    next_sign = (asc + 1) % 12
    cards.append({
        "title": "Each house has a sign",
        "body": "The small grey numbers are **signs**: "
                + ", ".join(f"{i + 1} = {s[0]}" for i, s in enumerate(SIGNS))
                + f". Your house 1 shows **{asc + 1}** = {SIGNS[asc][0]}, so house 2 is **{next_sign + 1}** = "
                  f"{SIGNS[next_sign][0]}, and so on around the chart. The houses never move; the signs depend on "
                  "your birth time.",
        "svg": lesson_svg(d1, glow=(1,), signs="fade", planets="hidden"),
    })
    planet_lines = []
    for p in chart.planets:
        retro = ", retrograde (R)" if p.retrograde else ""
        planet_lines.append(f"- **{ABBREVIATIONS[p.name]}** = {p.name}, in your {nth(p.house)} house "
                            f"({HOUSE_SHORT[p.house].lower()}){retro}")
    cards.append({
        "title": "Planets sit in houses",
        "body": "Each two-letter code is a **planet**, sitting in the house of life it affects most. "
                "*Asc* marks your Lagna.\n\n" + "\n".join(planet_lines),
        "svg": lesson_svg(d1, planets="pop"),
    })

    rows = chart.houses()
    example = next((h for h in (10, 7, 1, 4) if rows[h - 1]["lord_in_house"] != h), None)
    if example:
        row = rows[example - 1]
        lord, lord_house = row["lord"], row["lord_in_house"]
        cards.append({
            "title": "Every house has a lord",
            "body": f"Each sign is ruled by a planet, its **lord**. Your {nth(example)} house "
                    f"({HOUSE_SHORT[example].lower()}) has {SIGNS[chart.house_sign(example)][0]}, ruled by "
                    f"**{lord}**. The arrow shows {lord} sitting in your **{nth(lord_house)} house**, so your "
                    f"{HOUSE_SHORT[example].lower()} is linked with {HOUSE_LINK[lord_house]}.\n\n"
                    "Astrologers read every house this way: **its sign, the planets in it, and where its lord "
                    "sits**. *Explore your chart* on the charts page does this for all 12 houses.",
            "svg": lesson_svg(d1, glow=(example, lord_house), arrow=(example, lord_house), planets="faint",
                              signs="faint"),
        })

    if analysis.dasha:
        maha, antar = analysis.dasha["mahadasha"], analysis.dasha["antardasha"]
        houses = sorted({_house_number(t) for t in maha["brings_up"] + antar["brings_up"]})
        topics = sorted({t.split(": ", 1)[1] for t in maha["brings_up"] + antar["brings_up"]})
        until = date.fromisoformat(maha["to"])
        antar_until = date.fromisoformat(antar["to"])
        cards.append({
            "title": "What is active right now",
            "body": f"Life unfolds in planet periods called **dashas**. You are in the **{maha['lord']} "
                    f"mahadasha** (until {until:%b %Y}) and the **{antar['lord']} antardasha** "
                    f"(until {antar_until:%b %Y}). The glowing houses are the ones these periods bring into "
                    f"focus: {'; '.join(topics)}.\n\n"
                    "**That's the basics!** Next, the AI reads your whole chart together.",
            "svg": lesson_svg(d1, glow=tuple(houses), planets="faint", signs="faint"),
        })
    else:
        cards[-1]["body"] += "\n\n**That's the basics!** Next, the AI reads your whole chart together."
    return cards


def explain_house(chart: Chart, analysis: Analysis, house: int) -> str:
    """A short, personal explanation of one house, from fixed rules (no AI)."""
    row = chart.houses()[house - 1]
    sign = chart.house_sign(house)
    waxing = chart.paksha.startswith("Shukla")
    benefics = BENEFICS | ({"Moon"} if waxing else set())
    malefics = MALEFICS | (set() if waxing else {"Moon"})

    parts = [f"##### {nth(house)} house · {HOUSE_TOPICS[house][:1].upper() + HOUSE_TOPICS[house][1:]}"]
    if house == 1:
        parts.append("This is your **Lagna** (ascendant), the sign rising at your birth. It shapes your body, "
                     "personality and the way you meet the world.")
    nature = SIGN_NATURE[sign]
    article = "an" if nature[0] in "aeiou" else "a"
    parts.append(f"**Sign:** {sign_label(sign)}, so you approach this area in {article} {nature} way.")

    lord, lord_house = row["lord"], row["lord_in_house"]
    if lord_house == house:
        lord_text = f"**Lord:** {lord} sits in this same house, which makes this area a strong theme in your life."
    else:
        lord_text = (f"**Lord:** {lord} sits in your {nth(lord_house)} house ({HOUSE_TOPICS[lord_house]}), "
                     f"so this area of life is linked with {HOUSE_LINK[lord_house]}.")
        if lord_house in DUSTHANAS and house not in DUSTHANAS:
            lord_text += " A lord in the 6th, 8th or 12th house can bring delays or extra effort here."
    parts.append(f"{lord_text} {lord} {STRENGTH_TEXT[analysis.strengths[lord].label]}.")

    if row["occupants"]:
        lines = ["**Planets here:**"]
        for name in row["occupants"]:
            p = chart.planet(name)
            facts = [f"**{name}** brings {PLANET_NATURE[name]} here."]
            if p.dignity:
                facts.append(f"It {DIGNITY_TEXT[p.dignity]}.")
            if p.retrograde:
                facts.append("It is retrograde, so its results feel more inward or return later.")
            facts.append(f"It {STRENGTH_TEXT[analysis.strengths[name].label]}.")
            lines.append("- " + " ".join(facts))
        parts.append("\n".join(lines))
    else:
        parts.append("**Planets here:** none. An empty house is normal; it is read through its sign and lord.")

    helping = [p for p in row["aspected_by"] if p in benefics]
    pushing = [p for p in row["aspected_by"] if p in malefics]
    if helping or pushing:
        aspect_text = "**Aspects:**"
        if helping:
            aspect_text += f" {' and '.join(helping)} {'look' if len(helping) > 1 else 'looks'} at this house, " \
                           "which protects and supports it."
        if pushing:
            aspect_text += (f" {' and '.join(pushing)} {'look' if len(pushing) > 1 else 'looks'} at "
                            f"{'it too' if helping else 'this house'}, adding pressure that pushes you to work "
                            "harder here.")
        parts.append(aspect_text)

    if analysis.dasha:
        for role in ("mahadasha", "antardasha"):
            period = analysis.dasha[role]
            if any(topic.startswith(f"{nth(house)} house:") for topic in period["brings_up"]):
                parts.append(f"**Right now:** your {period['lord']} {role} (until {period['to']}) "
                             "brings this house into focus.")

    if house == 7:
        mangal = next((f for f in analysis.findings if f.name == "Mangal dosha"), None)
        if mangal:
            state = "present but cancelled" if mangal.strength == "cancelled" else "present"
            parts.append(f"**Mangal dosha:** {state}. It is very common and not a curse; see *Yogas and doshas* above.")

    parts.append("_A simple explanation from fixed rules. The AI reading weighs the whole chart together._")
    return "\n\n".join(parts)
