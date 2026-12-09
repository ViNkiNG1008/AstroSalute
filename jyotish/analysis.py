"""Rule-based chart analysis: yogas, doshas, Sade Sati, planet strength, dasha activation.

The AI must not work any of this out itself. This module applies the rules in
plain code and the AI only explains what it finds. Each rule is a small
function, so astrologers can review it (see rules/computed_rules.md), and the
numbers below can be tuned without touching the logic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from itertools import combinations

import swisseph as swe

from jyotish.chart import (
    AYANAMSAS, EXALTATION, SIGN_LORDS, SIGNS, Chart, PlanetPosition, aspected_houses, format_dms,
)

SEVEN = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn")
KENDRAS = (1, 4, 7, 10)
TRIKONAS = (1, 5, 9)
DUSTHANAS = (6, 8, 12)
UPACHAYAS = (3, 6, 10, 11)


def house_types(house: int) -> list[str]:
    groups = (("kendra", KENDRAS), ("trikona", TRIKONAS), ("dusthana", DUSTHANAS), ("upachaya", UPACHAYAS))
    return [name for name, houses in groups if house in houses] or ["none of kendra/trikona/dusthana/upachaya"]

HOUSE_TOPICS = {
    1: "self, body and personality",
    2: "family, savings and speech",
    3: "courage, effort, siblings and communication",
    4: "home, mother, property and peace of mind",
    5: "children, education, creativity and intelligence",
    6: "daily work, service, competition and debts",
    7: "marriage, partnerships and business",
    8: "sudden change, research and inheritance",
    9: "fortune, father, teachers and higher learning",
    10: "career, status and reputation",
    11: "income, gains and friends",
    12: "expenses, foreign lands, rest and spirituality",
}

# ----------------------------------------------------------------- tunable numbers
# Degrees from the Sun within which a planet is combust (retrograde values where they differ).
COMBUSTION_ORBS = {"Moon": 12, "Mars": 17, "Mercury": 14, "Jupiter": 11, "Venus": 10, "Saturn": 15}
COMBUSTION_ORBS_RETROGRADE = {"Mercury": 12, "Venus": 8}

STRENGTH_POINTS = {
    "exalted": 3,
    "own sign": 2,
    "debilitated": -3,
    "debilitation cancelled": 2,     # added on top of "debilitated"
    "kendra or trikona": 1,
    "dusthana": -2,
    "combust": -2,
    "combust (Mercury)": -1,         # Mercury is less harmed by combustion in many traditions
    "D9 exalted or own sign": 1,
    "D9 debilitated": -1,
    "vargottama": 1,
    "with or aspected by Jupiter": 1,
    "with or aspected by Saturn": -1,
}
STRONG_FROM = 3   # score >= 3 -> strong
WEAK_BELOW = 0    # score < 0  -> weak; otherwise medium

MANGAL_DOSHA_HOUSES = (1, 4, 7, 8, 12)
LAGNA_EDGE_DEGREES = 2.0  # Lagna this close to a sign edge -> birth-time warning
MOON_EDGE_DEGREES = 0.5

MAHAPURUSHA = {"Mars": "Ruchaka", "Mercury": "Bhadra", "Jupiter": "Hamsa", "Venus": "Malavya", "Saturn": "Sasa"}
MAHAPURUSHA_MEANING = {
    "Mars": "Courage, energy and leadership; good for action-oriented work.",
    "Mercury": "Sharp intelligence and skill with words, numbers and business.",
    "Jupiter": "Wisdom, good values and respect; a natural teacher or adviser.",
    "Venus": "Charm, artistic taste and a comfortable, pleasant life.",
    "Saturn": "Discipline, endurance and authority earned through steady hard work.",
}
VIPARITA = {6: "Harsha", 8: "Sarala", 12: "Vimala"}

HARMONIOUS = (1, 4, 5, 7, 9, 10)
FRICTION = (2, 6, 8, 12)

_ORDER = {"strong": 0, "medium": 1, "weak": 2, "cancelled": 3}


# ----------------------------------------------------------------- small helpers

def nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def house_from(base: int, target: int) -> int:
    """Position of `target` counted from `base` (base itself = 1)."""
    return (target - base) % 12 + 1


def separation(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def influenced_by(chart: Chart, target: PlanetPosition, by: str) -> bool:
    """True if planet `by` sits with `target` or aspects its house."""
    if target.name == by:
        return False
    other = chart.planet(by)
    return other.house == target.house or target.house in aspected_houses(by, other.house)


def is_combust(chart: Chart, p: PlanetPosition) -> bool:
    if p.name not in COMBUSTION_ORBS:
        return False
    orb = COMBUSTION_ORBS_RETROGRADE.get(p.name, COMBUSTION_ORBS[p.name]) if p.retrograde else COMBUSTION_ORBS[p.name]
    return separation(p.longitude, chart.planet("Sun").longitude) <= orb


def connection(chart: Chart, a: str, b: str) -> str | None:
    """How two planets are linked: together, sign exchange, or mutual aspect."""
    pa, pb = chart.planet(a), chart.planet(b)
    if pa.house == pb.house:
        return f"together in the {nth(pa.house)} house"
    if SIGN_LORDS[pa.sign_index] == b and SIGN_LORDS[pb.sign_index] == a:
        return "in each other's signs (exchange)"
    if pb.house in aspected_houses(a, pa.house) and pa.house in aspected_houses(b, pb.house):
        return "aspecting each other"
    return None


def combined(*labels: str) -> str:
    if "weak" in labels:
        return "weak"
    return "strong" if all(label == "strong" for label in labels) else "medium"


def step_down(label: str) -> str:
    return {"strong": "medium", "medium": "weak"}.get(label, label)


def strength_note(s: dict[str, "PlanetStrength"], *planets: str) -> str:
    return "Strength: " + ", ".join(f"{p} {s[p].label}" for p in planets)


def houses_text(houses: list[int]) -> str:
    return " and ".join(nth(h) for h in houses)


# ----------------------------------------------------------------- data classes

@dataclass
class PlanetStrength:
    name: str
    score: int
    label: str  # strong / medium / weak
    reasons: list[str]
    combust: bool = False
    house: int = 0

    def to_dict(self) -> dict:
        # The AI gets the reasons in words; the points arithmetic stays in the app's table.
        factors = [r.split(" ", 1)[1] if r[:1] in "+-" else r for r in self.reasons]
        return {"label": self.label, "house": self.house, "house_type": house_types(self.house),
                "factors": factors}


@dataclass
class Finding:
    name: str
    kind: str       # "yoga" or "dosha"
    strength: str   # strong / medium / weak / cancelled
    meaning: str
    reasons: list[str]
    note: str = ""

    @property
    def highlight(self) -> bool:
        return self.strength in ("strong", "medium")

    def to_dict(self) -> dict:
        row = {"name": self.name, "type": self.kind, "strength": self.strength,
               "meaning": self.meaning, "why": self.reasons}
        if self.note:
            row["note"] = self.note
        return row


@dataclass
class Analysis:
    strengths: dict[str, PlanetStrength]
    findings: list[Finding]
    not_present: list[str]
    sade_sati: dict
    dasha: dict | None
    cautions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "how_worked_out": "Calculated by the app's code from the astrologers' rules. Treat as fact.",
            "planet_strength": {name: s.to_dict() for name, s in self.strengths.items()},
            "yogas_and_doshas": [f.to_dict() for f in self.findings],
            "checked_and_not_present": self.not_present,
            "sade_sati": self.sade_sati,
            "current_dasha_activates": self.dasha,
            "cautions": self.cautions,
        }


# ----------------------------------------------------------------- planet strength

def neecha_bhanga(chart: Chart, p: PlanetPosition) -> list[str]:
    """Reasons a debilitated planet's debilitation is cancelled (empty list = not cancelled).

    Rule used: the lord of the sign the planet sits in, or the lord of its
    exaltation sign, is in a kendra from the Lagna or from the Moon.
    """
    if p.dignity != "debilitated":
        return []
    reasons = []
    moon_house = chart.planet("Moon").house
    roles = (("lord of the sign it sits in", SIGN_LORDS[p.sign_index]),
             ("lord of its exaltation sign", SIGN_LORDS[EXALTATION[p.name]]))
    for role, lord in roles:
        if lord == p.name:
            continue
        lp = chart.planet(lord)
        if lp.house in KENDRAS:
            reasons.append(f"{lord} ({role}) is in a kendra from the Lagna ({nth(lp.house)} house)")
        elif lord != "Moon" and house_from(moon_house, lp.house) in KENDRAS:
            reasons.append(f"{lord} ({role}) is in a kendra from the Moon")
    return reasons


def planet_strength(chart: Chart, p: PlanetPosition, d9_dignity: str | None, vargottama: bool) -> PlanetStrength:
    pts = STRENGTH_POINTS
    parts: list[tuple[int, str]] = []
    if p.dignity in ("exalted", "own sign", "debilitated"):
        parts.append((pts[p.dignity], p.dignity))
    if p.dignity == "debilitated" and neecha_bhanga(chart, p):
        parts.append((pts["debilitation cancelled"], "debilitation cancelled (neecha bhanga)"))
    if p.house in KENDRAS or p.house in TRIKONAS:
        kinds = " and ".join(t for t in house_types(p.house) if t in ("kendra", "trikona"))
        parts.append((pts["kendra or trikona"], f"in the {nth(p.house)} house ({kinds})"))
    elif p.house in DUSTHANAS:
        parts.append((pts["dusthana"], f"in the {nth(p.house)} house (dusthana)"))
    combust = is_combust(chart, p)
    if combust:
        key = "combust (Mercury)" if p.name == "Mercury" else "combust"
        parts.append((pts[key], "combust (too close to the Sun)"))
    if d9_dignity in ("exalted", "own sign"):
        parts.append((pts["D9 exalted or own sign"], f"{d9_dignity} in D9"))
    elif d9_dignity == "debilitated":
        parts.append((pts["D9 debilitated"], "debilitated in D9"))
    if vargottama:
        parts.append((pts["vargottama"], "vargottama (same sign in D1 and D9)"))
    if influenced_by(chart, p, "Jupiter"):
        parts.append((pts["with or aspected by Jupiter"], "with or aspected by Jupiter"))
    if influenced_by(chart, p, "Saturn"):
        parts.append((pts["with or aspected by Saturn"], "with or aspected by Saturn"))

    score = sum(points for points, _ in parts)
    label = "strong" if score >= STRONG_FROM else ("weak" if score < WEAK_BELOW else "medium")
    reasons = [f"{points:+d} {text}" for points, text in parts] or ["no special factors"]
    return PlanetStrength(p.name, score, label, reasons, combust, p.house)


def all_strengths(chart: Chart) -> dict[str, PlanetStrength]:
    d9 = chart.varga(9)
    return {
        p.name: planet_strength(chart, p, placed.dignity, placed.vargottama)
        for p, placed in zip(chart.planets, d9.placements)
    }


# ----------------------------------------------------------------- yogas

def gaja_kesari(chart: Chart, s: dict[str, PlanetStrength]) -> Finding | None:
    moon, jupiter = chart.planet("Moon"), chart.planet("Jupiter")
    distance = house_from(moon.house, jupiter.house)
    if distance not in KENDRAS:
        return None
    where = "with the Moon" if distance == 1 else f"{nth(distance)} from the Moon"
    return Finding(
        "Gaja Kesari yoga", "yoga", combined(s["Jupiter"].label, s["Moon"].label),
        "Wisdom, a good name and the ability to bounce back from setbacks; people respect your judgement.",
        [f"Jupiter is {where} (a kendra from the Moon)", strength_note(s, "Jupiter", "Moon")],
    )


def budha_aditya(chart: Chart, s: dict[str, PlanetStrength]) -> Finding | None:
    sun, mercury = chart.planet("Sun"), chart.planet("Mercury")
    if sun.house != mercury.house:
        return None
    reasons = [f"Sun and Mercury are together in the {nth(sun.house)} house"]
    if s["Mercury"].combust:
        strength = "weak"
        reasons.append("Mercury is combust (very close to the Sun), which weakens this yoga")
    else:
        strength = combined(s["Sun"].label, s["Mercury"].label)
        reasons.append(strength_note(s, "Sun", "Mercury"))
    return Finding(
        "Budha-Aditya yoga", "yoga", strength,
        "Sharp intelligence, good communication and a quick ability to learn.",
        reasons, note="Very common, because Mercury always stays close to the Sun.",
    )


def mahapurusha(chart: Chart, s: dict[str, PlanetStrength]) -> list[Finding]:
    found = []
    for planet, yoga in MAHAPURUSHA.items():
        p = chart.planet(planet)
        if p.dignity in ("exalted", "own sign") and p.house in KENDRAS:
            found.append(Finding(
                f"{yoga} yoga (Pancha Mahapurusha)", "yoga", s[planet].label, MAHAPURUSHA_MEANING[planet],
                [f"{planet} is {p.dignity} in {SIGNS[p.sign_index][0]}, in the {nth(p.house)} house (a kendra)"],
            ))
    return found


def raj_yogas(chart: Chart, s: dict[str, PlanetStrength]) -> list[Finding]:
    found = []
    for a, b in combinations(SEVEN, 2):
        ruled_a, ruled_b = chart.houses_ruled_by(a), chart.houses_ruled_by(b)
        roles = None
        for k_lord, k_houses, t_lord, t_houses in ((a, ruled_a, b, ruled_b), (b, ruled_b, a, ruled_a)):
            kendras = [h for h in k_houses if h in KENDRAS]
            trikonas = [h for h in t_houses if h in TRIKONAS]
            if kendras and trikonas:
                roles = (k_lord, kendras, t_lord, trikonas)
                break
        if not roles:
            continue
        link = connection(chart, a, b)
        if not link:
            continue
        k_lord, kendras, t_lord, trikonas = roles
        reasons = [f"{k_lord} (lord of the {houses_text(kendras)}, a kendra) and {t_lord} "
                   f"(lord of the {houses_text(trikonas)}, a trikona) are {link}", strength_note(s, a, b)]
        strength = combined(s[a].label, s[b].label)
        for planet in (a, b):
            p = chart.planet(planet)
            bad = [h for h in chart.houses_ruled_by(planet) if h in DUSTHANAS]
            if p.house in DUSTHANAS:
                strength = "weak"
                reasons.append(f"{planet} sits in the {nth(p.house)} house (dusthana), which weakens it")
            elif bad and 1 not in chart.houses_ruled_by(planet):
                strength = step_down(strength)
                reasons.append(f"{planet} also rules the {houses_text(bad)}, which mixes the results")
        found.append(Finding(
            f"Raj yoga ({a} + {b})", "yoga", strength,
            f"Rise in status and success through effort, especially in the dasha periods of {a} and {b}.",
            reasons,
        ))
    return found


def yogakaraka(chart: Chart, s: dict[str, PlanetStrength]) -> list[Finding]:
    found = []
    for planet in SEVEN:
        ruled = chart.houses_ruled_by(planet)
        kendras = [h for h in ruled if h in (4, 7, 10)]
        trikonas = [h for h in ruled if h in (5, 9)]
        if kendras and trikonas:
            found.append(Finding(
                f"Yogakaraka planet: {planet}", "yoga", s[planet].label,
                f"{planet} is the most helpful planet for this Lagna; its dasha periods tend to bring progress.",
                [f"{planet} rules both the {houses_text(kendras)} (kendra) and the {houses_text(trikonas)} (trikona)",
                 strength_note(s, planet)],
            ))
    return found


def dhana_yogas(chart: Chart, s: dict[str, PlanetStrength]) -> list[Finding]:
    found = []
    for a, b in combinations(SEVEN, 2):
        ruled_a, ruled_b = chart.houses_ruled_by(a), chart.houses_ruled_by(b)
        roles = None
        for w_lord, w_houses, f_lord, f_houses in ((a, ruled_a, b, ruled_b), (b, ruled_b, a, ruled_a)):
            wealth = [h for h in w_houses if h in (2, 11)]
            fortune = [h for h in f_houses if h in TRIKONAS]
            if wealth and fortune:
                roles = (w_lord, wealth, f_lord, fortune)
                break
        if not roles:
            continue
        link = connection(chart, a, b)
        if not link:
            continue
        w_lord, wealth, f_lord, fortune = roles
        strength = combined(s[a].label, s[b].label)
        reasons = [f"{w_lord} (lord of the {houses_text(wealth)}, wealth) and {f_lord} "
                   f"(lord of the {houses_text(fortune)}) are {link}", strength_note(s, a, b)]
        for planet in (a, b):
            if chart.planet(planet).house in DUSTHANAS:
                strength = "weak"
                reasons.append(f"{planet} sits in a dusthana, which weakens it")
        found.append(Finding(
            f"Dhana yoga ({a} + {b})", "yoga", strength,
            f"Potential to earn and build wealth, especially in the dasha periods of {a} and {b}.",
            reasons,
        ))
    return found


def viparita(chart: Chart) -> list[Finding]:
    found = []
    for planet in SEVEN:
        ruled = chart.houses_ruled_by(planet)
        dusthana_ruled = [h for h in ruled if h in DUSTHANAS]
        p = chart.planet(planet)
        if dusthana_ruled and p.house in DUSTHANAS and 1 not in ruled:
            names = "/".join(VIPARITA[h] for h in dusthana_ruled)
            found.append(Finding(
                f"Viparita Raj yoga ({names}, {planet})", "yoga", "medium",
                "An ability to turn difficulties into gains; problems often end up helping you.",
                [f"{planet}, lord of the {houses_text(dusthana_ruled)} (dusthana), sits in the {nth(p.house)} "
                 "house (also a dusthana)"],
                note=f"Shows mainly in {planet}'s dasha periods.",
            ))
    return found


def chandra_mangal(chart: Chart, s: dict[str, PlanetStrength]) -> Finding | None:
    moon, mars = chart.planet("Moon"), chart.planet("Mars")
    if moon.house != mars.house:
        return None
    return Finding(
        "Chandra-Mangal yoga", "yoga", combined(s["Moon"].label, s["Mars"].label),
        "Drive to earn and an enterprising nature, with strong emotions.",
        [f"Moon and Mars are together in the {nth(moon.house)} house", strength_note(s, "Moon", "Mars")],
    )


def kemadruma(chart: Chart) -> Finding | None:
    moon = chart.planet("Moon")
    others = [chart.planet(n) for n in SEVEN if n not in ("Sun", "Moon")]
    neighbours = {house_from(moon.house, p.house) for p in others}
    if neighbours & {1, 2, 12}:
        return None
    cancellations = [f"{p.name} is in a kendra from the Moon" for p in others
                     if house_from(moon.house, p.house) in KENDRAS]
    if influenced_by(chart, moon, "Jupiter"):
        cancellations.append("Jupiter aspects the Moon")
    reasons = ["No planet (other than the Sun, Rahu and Ketu) is with the Moon or in the 2nd or 12th from it"]
    return Finding(
        "Kemadruma yoga", "yoga", "cancelled" if cancellations else "medium",
        "Times of feeling alone or emotionally unsupported, which build self-reliance.",
        reasons + [f"Cancelled: {c}" for c in cancellations],
        note="Easily cancelled, and not a reason for worry.",
    )


def neecha_bhanga_yogas(chart: Chart) -> list[Finding]:
    found = []
    for planet in SEVEN:
        reasons = neecha_bhanga(chart, chart.planet(planet))
        if reasons:
            found.append(Finding(
                f"Neecha Bhanga Raj yoga ({planet})", "yoga", "medium",
                f"{planet}'s weakness is cancelled: early struggles in its areas can turn into strength later.",
                [f"{planet} is debilitated in {SIGNS[chart.planet(planet).sign_index][0]}", *reasons],
            ))
    return found


# ----------------------------------------------------------------- doshas

def mangal_dosha(chart: Chart) -> Finding | None:
    mars, moon = chart.planet("Mars"), chart.planet("Moon")
    if mars.house not in MANGAL_DOSHA_HOUSES:
        return None
    cancellations = []
    if mars.dignity in ("exalted", "own sign"):
        cancellations.append(f"Mars is {mars.dignity} in {SIGNS[mars.sign_index][0]}")
    if influenced_by(chart, mars, "Jupiter"):
        cancellations.append("Jupiter is with Mars or aspects it")
    from_moon = house_from(moon.house, mars.house)
    reasons = [f"Mars is in the {nth(mars.house)} house from the Lagna"]
    reasons += [f"Cancelled: {c}" for c in cancellations]
    return Finding(
        "Mangal dosha", "dosha", "cancelled" if cancellations else "medium",
        "Mars energy strongly affects relationships; traditionally checked when matching charts for marriage.",
        reasons,
        note=(f"Very common (about 4 in 10 charts) and not a curse. Counted from the Lagna (houses 1, 4, 7, 8, 12). "
              f"From the Moon, Mars is {nth(from_moon)}."),
    )


# ----------------------------------------------------------------- Sade Sati

_SATURN_FLAGS = swe.FLG_MOSEPH | swe.FLG_SIDEREAL
SADE_SATI_PHASES = {
    -1: "rising phase (Saturn in the 12th from your Moon sign)",
    0: "peak phase (Saturn over your Moon sign)",
    1: "setting phase (Saturn in the 2nd from your Moon sign)",
}


def _saturn_sign(day: date) -> int:
    jd = swe.julday(day.year, day.month, day.day, 12.0)
    return int(swe.calc_ut(jd, swe.SATURN, _SATURN_FLAGS)[0][0] // 30) % 12


@lru_cache(maxsize=128)
def sade_sati_windows(moon_sign: int, ayanamsa_name: str, start: date, end: date) -> tuple[tuple[date, date], ...]:
    """Periods when Saturn is in the 12th, 1st or 2nd sign from the Moon sign.

    Retrograde back-and-forth at a sign edge is merged into one period, which
    is how Sade Sati dates are normally quoted.
    """
    swe.set_sid_mode(AYANAMSAS[ayanamsa_name])
    targets = {(moon_sign - 1) % 12, moon_sign, (moon_sign + 1) % 12}
    windows: list[list[date]] = []
    entered = None
    day = start
    while day <= end:
        inside = _saturn_sign(day) in targets
        if inside and entered is None:
            entered = day
        elif not inside and entered is not None:
            windows.append([entered, day - timedelta(days=1)])
            entered = None
        day += timedelta(days=1)
    if entered is not None:
        windows.append([entered, end])
    merged: list[list[date]] = []
    for w in windows:
        if merged and (w[0] - merged[-1][1]).days < 400:
            merged[-1][1] = w[1]
        else:
            merged.append(w)
    return tuple((a, b) for a, b in merged)


def sade_sati(chart: Chart, at: datetime) -> dict:
    moon_sign = chart.planet("Moon").sign_index
    today = at.date()
    search_end = today + timedelta(days=40 * 366)
    windows = sade_sati_windows(moon_sign, chart.ayanamsa_name, today - timedelta(days=3700), search_end)
    saturn_now = _saturn_sign(today)
    from_moon = (saturn_now - moon_sign) % 12 + 1
    result = {
        "moon_sign": SIGNS[moon_sign][0],
        "saturn_now": f"{SIGNS[saturn_now][0]} ({nth(from_moon)} from the Moon sign)",
        "in_sade_sati_now": False,
    }
    current = next((w for w in windows if w[0] <= today <= w[1]), None)
    if current:
        offset = {12: -1, 1: 0, 2: 1}[from_moon]
        result.update({
            "in_sade_sati_now": True,
            "phase": SADE_SATI_PHASES[offset],
            "current_period": {"from": current[0].isoformat(), "to": current[1].isoformat()},
        })
    upcoming = next((w for w in windows if w[0] > today), None)
    if upcoming:
        # A period still running when the search ends has no known end date.
        ends = upcoming[1].isoformat() if upcoming[1] < search_end else None
        result["next_period"] = {"from": upcoming[0].isoformat(), "to": ends}
    return result


# ----------------------------------------------------------------- dasha

def dasha_relation(maha_house: int, antar_house: int) -> str:
    d = house_from(maha_house, antar_house)
    if d in HARMONIOUS:
        return f"harmonious ({nth(d)} from each other)"
    if d in FRICTION:
        return f"friction, effort needed ({nth(d)} from each other)"
    return f"neutral ({nth(d)} from each other)"


def _dasha_lord(chart: Chart, lord: str, strengths: dict[str, PlanetStrength], start: datetime, end: datetime) -> dict:
    p = chart.planet(lord)
    ruled = chart.houses_ruled_by(lord)
    info = {
        "lord": lord, "from": start.date().isoformat(), "to": end.date().isoformat(),
        "placed_in_house": p.house, "rules_houses": ruled, "strength": strengths[lord].label,
    }
    topic_houses = sorted({p.house, *ruled})
    if lord in ("Rahu", "Ketu"):
        dispositor = SIGN_LORDS[p.sign_index]
        info["acts_like"] = f"{dispositor}, the lord of the sign it sits in"
        info["strength"] = strengths[dispositor].label
        topic_houses = sorted({p.house, *chart.houses_ruled_by(dispositor)})
    info["brings_up"] = [f"{nth(h)} house: {HOUSE_TOPICS[h]}" for h in topic_houses]
    return info


def dasha_activation(chart: Chart, strengths: dict[str, PlanetStrength], at: datetime) -> dict | None:
    current = chart.current_dasha(at)
    if not current:
        return None
    maha, antar = current
    antars = maha.sub_periods()
    index = next(i for i, a in enumerate(antars) if a.lord == antar.lord)
    if index + 1 < len(antars):
        nxt = antars[index + 1]
    else:
        later = [m for m in chart.mahadashas if m.start >= maha.end]
        nxt = later[0].sub_periods()[0] if later else None
    return {
        "mahadasha": _dasha_lord(chart, maha.lord, strengths, maha.start, maha.end),
        "antardasha": _dasha_lord(chart, antar.lord, strengths, antar.start, antar.end),
        "between_them": dasha_relation(chart.planet(maha.lord).house, chart.planet(antar.lord).house),
        "next_antardasha": {"lord": nxt.lord, "from": nxt.start.date().isoformat()} if nxt else None,
    }


# ----------------------------------------------------------------- cautions

def cautions(chart: Chart) -> list[str]:
    notes = []
    asc_degree = chart.ascendant % 30
    if asc_degree < LAGNA_EDGE_DEGREES or asc_degree > 30 - LAGNA_EDGE_DEGREES:
        notes.append(
            f"The Lagna is at {format_dms(asc_degree)}, close to the edge of its sign. If the birth time is off "
            "by about 10 minutes, the Lagna sign, the houses and some yogas could change."
        )
    moon_degree = chart.planet("Moon").degree_in_sign
    if moon_degree < MOON_EDGE_DEGREES or moon_degree > 30 - MOON_EDGE_DEGREES:
        notes.append(
            "The Moon is right at the edge of its sign. If the birth time is off by about an hour, the Moon sign "
            "(and so Sade Sati and Moon-based yogas) could change."
        )
    return notes


# ----------------------------------------------------------------- entry points

CHECKED = [
    "Gaja Kesari yoga", "Budha-Aditya yoga", "Pancha Mahapurusha yogas (Ruchaka, Bhadra, Hamsa, Malavya, Sasa)",
    "Raj yoga", "Yogakaraka planet", "Dhana yoga", "Viparita Raj yoga", "Chandra-Mangal yoga",
    "Kemadruma yoga", "Neecha Bhanga Raj yoga", "Mangal dosha",
]


def analyse(chart: Chart, at: datetime | None = None) -> Analysis:
    at = at or datetime.now(timezone.utc)
    s = all_strengths(chart)
    findings: list[Finding] = []
    for result in (
        gaja_kesari(chart, s), budha_aditya(chart, s), *mahapurusha(chart, s), *raj_yogas(chart, s),
        *yogakaraka(chart, s), *dhana_yogas(chart, s), *viparita(chart), chandra_mangal(chart, s),
        kemadruma(chart), *neecha_bhanga_yogas(chart), mangal_dosha(chart),
    ):
        if result:
            findings.append(result)
    findings.sort(key=lambda f: _ORDER[f.strength])

    def found(prefix: str) -> bool:
        key = prefix.split(" (")[0].replace(" yogas", "").replace(" yoga", "")
        if prefix.startswith("Pancha"):
            return any("Pancha Mahapurusha" in f.name for f in findings)
        return any(f.name.startswith(key) for f in findings)

    return Analysis(
        strengths=s,
        findings=findings,
        not_present=[name for name in CHECKED if not found(name)],
        sade_sati=sade_sati(chart, at),
        dasha=dasha_activation(chart, s, at),
        cautions=cautions(chart),
    )


def reading_data(chart: Chart, at: datetime | None = None) -> dict:
    """Everything the AI receives: the chart plus the worked-out findings."""
    data = chart.to_dict(at)
    data["findings"] = analyse(chart, at).to_dict()
    return data
