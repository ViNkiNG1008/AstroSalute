"""Sidereal (Vedic) birth chart calculation using the Swiss Ephemeris.

All astronomy is done here, in code. The LLM (step 2) only ever reads the
output of `Chart.to_dict()`; it must never calculate positions itself.

Conventions used:
- Sidereal zodiac, Lahiri ayanamsa by default.
- Whole-sign houses (house 1 = the whole sign the ascendant falls in).
- Rahu = mean lunar node by default; Ketu is always exactly opposite Rahu.
- Vimshottari dasha from the Moon's nakshatra, 365.25-day years.
- Divisional charts D2, D4, D9, D10 by the standard Parashari rules
  (D2 is the Parashari Sun/Moon hora: planets fall only in Leo or Cancer).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import swisseph as swe

SIGNS = [
    ("Aries", "Mesha"),
    ("Taurus", "Vrishabha"),
    ("Gemini", "Mithuna"),
    ("Cancer", "Karka"),
    ("Leo", "Simha"),
    ("Virgo", "Kanya"),
    ("Libra", "Tula"),
    ("Scorpio", "Vrishchika"),
    ("Sagittarius", "Dhanu"),
    ("Capricorn", "Makara"),
    ("Aquarius", "Kumbha"),
    ("Pisces", "Meena"),
]

SIGN_LORDS = [
    "Mars", "Venus", "Mercury", "Moon", "Sun", "Mercury",
    "Venus", "Mars", "Jupiter", "Saturn", "Saturn", "Jupiter",
]

NAKSHATRAS = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni",
    "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
    "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana",
    "Dhanishta", "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada",
    "Revati",
]
NAKSHATRA_SPAN = 360.0 / 27  # 13°20'

# Vimshottari order; nakshatra i is ruled by DASHA_ORDER[i % 9].
DASHA_ORDER = ["Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury"]
DASHA_YEARS = {
    "Ketu": 7, "Venus": 20, "Sun": 6, "Moon": 10, "Mars": 7,
    "Rahu": 18, "Jupiter": 16, "Saturn": 19, "Mercury": 17,
}
YEAR_DAYS = 365.25

PLANET_IDS = [
    ("Sun", swe.SUN),
    ("Moon", swe.MOON),
    ("Mars", swe.MARS),
    ("Mercury", swe.MERCURY),
    ("Jupiter", swe.JUPITER),
    ("Venus", swe.VENUS),
    ("Saturn", swe.SATURN),
]

# Sign index (0 = Aries) of exaltation; debilitation is the opposite sign.
EXALTATION = {"Sun": 0, "Moon": 1, "Mars": 9, "Mercury": 5, "Jupiter": 3, "Venus": 11, "Saturn": 6}
OWN_SIGNS = {
    "Sun": {4}, "Moon": {3}, "Mars": {0, 7}, "Mercury": {2, 5},
    "Jupiter": {8, 11}, "Venus": {1, 6}, "Saturn": {9, 10},
}

# Parashari graha drishti: every planet aspects the 7th house from itself;
# Mars, Jupiter and Saturn also have special aspects. Rahu/Ketu aspects differ
# between schools, so none are applied to them here.
SPECIAL_ASPECTS = {"Mars": (4, 8), "Jupiter": (5, 9), "Saturn": (3, 10)}
NODES = ("Rahu", "Ketu")


def aspected_houses(planet: str, house: int) -> list[int]:
    """Houses a planet in `house` aspects (counting its own house as 1st)."""
    if planet in NODES:
        return []
    offsets = (7, *SPECIAL_ASPECTS.get(planet, ()))
    return sorted((house + offset - 2) % 12 + 1 for offset in offsets)


AYANAMSAS = {
    "Lahiri (Chitrapaksha)": swe.SIDM_LAHIRI,
    "Raman": swe.SIDM_RAMAN,
    "Krishnamurti (KP)": swe.SIDM_KRISHNAMURTI,
}
NODE_TYPES = {"Mean node": swe.MEAN_NODE, "True node": swe.TRUE_NODE}

# Moshier ephemeris is built into the library (no data files needed) and is
# accurate to about an arcsecond for the planets, which is far more than
# chart reading needs.
_CALC_FLAGS = swe.FLG_MOSEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED


def sign_label(sign_index: int) -> str:
    english, sanskrit = SIGNS[sign_index]
    return f"{english} ({sanskrit})"


def format_dms(degrees: float) -> str:
    """12.5761 -> 12°34'34\""""
    total_seconds = round(degrees * 3600)
    d, rem = divmod(total_seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{d}°{m:02d}'{s:02d}\""


def nakshatra_of(longitude: float) -> tuple[str, int, str]:
    """Return (nakshatra name, pada 1-4, nakshatra lord) for a sidereal longitude."""
    index = int(longitude // NAKSHATRA_SPAN) % 27
    pada = int((longitude % NAKSHATRA_SPAN) // (NAKSHATRA_SPAN / 4)) + 1
    return NAKSHATRAS[index], min(pada, 4), DASHA_ORDER[index % 9]


def dignity_of(planet: str, sign_index: int) -> str | None:
    if planet not in EXALTATION:
        return None  # no dignity rules applied to Rahu/Ketu here
    if sign_index == EXALTATION[planet]:
        return "exalted"
    if sign_index == (EXALTATION[planet] + 6) % 12:
        return "debilitated"
    if sign_index in OWN_SIGNS[planet]:
        return "own sign"
    return None


# Divisional charts (vargas) shown by the app: division -> (name, what it is read for).
VARGAS = {
    1: ("Rashi", "the whole life; the main chart"),
    2: ("Hora", "wealth and resources"),
    4: ("Chaturthamsa", "home, property, vehicles and fixed assets"),
    9: ("Navamsa", "marriage and spouse, dharma, and the inner strength of each planet"),
    10: ("Dasamsa", "career, profession and status"),
}


def varga_sign(longitude: float, division: int) -> int:
    """Sign index (0 = Aries) of a sidereal longitude in a divisional chart (Parashari rules)."""
    sign = int(longitude // 30) % 12
    degree = longitude % 30
    odd_sign = sign % 2 == 0  # Aries (index 0) is the 1st sign, an odd sign
    if division == 1:
        return sign
    if division == 2:
        # Hora: odd signs -> Leo (Sun) then Cancer (Moon); even signs -> Cancer then Leo.
        return 4 if (degree < 15) == odd_sign else 3
    if division == 4:
        # Chaturthamsa: 7°30' parts go to the sign itself, then the 4th, 7th and 10th from it.
        return (sign + 3 * int(degree // 7.5)) % 12
    if division == 9:
        # Navamsa: 3°20' parts counted continuously from Aries (movable signs start
        # from themselves, fixed from the 9th, dual from the 5th; same result).
        return int(longitude // (30 / 9)) % 12
    if division == 10:
        # Dasamsa: 3° parts; odd signs start from themselves, even signs from the 9th.
        start = sign if odd_sign else (sign + 8) % 12
        return (start + int(degree // 3)) % 12
    raise ValueError(f"Divisional chart D{division} is not supported")


@dataclass
class VargaPlacement:
    name: str
    sign_index: int
    house: int
    retrograde: bool
    dignity: str | None
    vargottama: bool  # same sign as in D1


@dataclass
class VargaChart:
    division: int
    ascendant_sign: int
    placements: list[VargaPlacement]

    @property
    def name(self) -> str:
        return VARGAS[self.division][0]

    @property
    def used_for(self) -> str:
        return VARGAS[self.division][1]

    def to_dict(self) -> dict:
        planets = []
        for p in self.placements:
            row = {"name": p.name, "sign": sign_label(p.sign_index), "house": p.house, "dignity": p.dignity}
            if self.division == 9:
                row["vargottama"] = p.vargottama
            planets.append(row)
        return {
            "name": self.name,
            "used_for": self.used_for,
            "ascendant": sign_label(self.ascendant_sign),
            "planets": planets,
        }


@dataclass
class PlanetPosition:
    name: str
    longitude: float  # sidereal, 0-360
    speed: float  # degrees per day; negative = retrograde
    house: int  # whole-sign house, 1-12

    @property
    def sign_index(self) -> int:
        return int(self.longitude // 30) % 12

    @property
    def degree_in_sign(self) -> float:
        return self.longitude % 30

    @property
    def retrograde(self) -> bool:
        # Rahu/Ketu always move backwards; that is not called "retrograde" in a reading.
        return self.speed < 0 and self.name not in ("Rahu", "Ketu")

    @property
    def nakshatra(self) -> tuple[str, int, str]:
        return nakshatra_of(self.longitude)

    @property
    def dignity(self) -> str | None:
        return dignity_of(self.name, self.sign_index)


@dataclass
class DashaPeriod:
    lord: str
    start: datetime
    end: datetime

    def contains(self, moment: datetime) -> bool:
        return self.start <= moment < self.end

    def sub_periods(self) -> list["DashaPeriod"]:
        """Antardashas: same Vimshottari order, starting from this period's lord."""
        total_days = (self.end - self.start).total_seconds() / 86400
        first = DASHA_ORDER.index(self.lord)
        periods, cursor = [], self.start
        for k in range(9):
            lord = DASHA_ORDER[(first + k) % 9]
            length = timedelta(days=total_days * DASHA_YEARS[lord] / 120)
            periods.append(DashaPeriod(lord, cursor, cursor + length))
            cursor += length
        return periods

    def to_dict(self) -> dict:
        return {"lord": self.lord, "start": self.start.date().isoformat(), "end": self.end.date().isoformat()}


@dataclass
class Chart:
    birth_utc: datetime
    latitude: float
    longitude: float
    ayanamsa_name: str
    ayanamsa_value: float
    node_type: str
    ascendant: float  # sidereal longitude
    planets: list[PlanetPosition]
    mahadashas: list[DashaPeriod]

    @property
    def ascendant_sign(self) -> int:
        return int(self.ascendant // 30) % 12

    def planet(self, name: str) -> PlanetPosition:
        return next(p for p in self.planets if p.name == name)

    def house_sign(self, house: int) -> int:
        return (self.ascendant_sign + house - 1) % 12

    def houses_ruled_by(self, planet: str) -> list[int]:
        return [h for h in range(1, 13) if SIGN_LORDS[self.house_sign(h)] == planet]

    def houses(self) -> list[dict]:
        rows = []
        for h in range(1, 13):
            sign = self.house_sign(h)
            lord = SIGN_LORDS[sign]
            rows.append({
                "house": h,
                "sign": sign_label(sign),
                "lord": lord,
                "lord_in_house": self.planet(lord).house,
                "occupants": [p.name for p in self.planets if p.house == h],
                "aspected_by": [p.name for p in self.planets if h in aspected_houses(p.name, p.house)],
            })
        return rows

    @property
    def paksha(self) -> str:
        elongation = (self.planet("Moon").longitude - self.planet("Sun").longitude) % 360
        return "Shukla paksha (waxing Moon)" if elongation < 180 else "Krishna paksha (waning Moon)"

    def varga(self, division: int) -> VargaChart:
        asc = varga_sign(self.ascendant, division)
        placements = []
        for p in self.planets:
            sign = varga_sign(p.longitude, division)
            placements.append(VargaPlacement(
                name=p.name,
                sign_index=sign,
                house=(sign - asc) % 12 + 1,
                retrograde=p.retrograde,
                dignity=dignity_of(p.name, sign),
                vargottama=sign == p.sign_index,
            ))
        return VargaChart(division, asc, placements)

    def current_dasha(self, at: datetime | None = None) -> tuple[DashaPeriod, DashaPeriod] | None:
        at = at or datetime.now(timezone.utc)
        for maha in self.mahadashas:
            if maha.contains(at):
                antar = next(a for a in maha.sub_periods() if a.contains(at))
                return maha, antar
        return None

    def to_dict(self, at: datetime | None = None) -> dict:
        """Structured chart for the LLM. Contains no name or other personal label."""
        asc_nak, asc_pada, _ = nakshatra_of(self.ascendant)
        current = self.current_dasha(at)
        return {
            "system": "Vedic (sidereal zodiac), whole-sign houses",
            "ayanamsa": {"name": self.ayanamsa_name, "degrees": round(self.ayanamsa_value, 4)},
            "rahu_ketu": self.node_type,
            "aspects_method": "Parashari graha drishti (7th for all; Mars 4/8, Jupiter 5/9, Saturn 3/10); "
                              "none applied for Rahu/Ketu",
            "moon_phase": self.paksha,
            "birth": {
                "utc": self.birth_utc.isoformat(),
                "latitude": round(self.latitude, 4),
                "longitude": round(self.longitude, 4),
            },
            "ascendant": {
                "sign": sign_label(self.ascendant_sign),
                "degree_in_sign": format_dms(self.ascendant % 30),
                "nakshatra": asc_nak,
                "pada": asc_pada,
            },
            "planets": [
                {
                    "name": p.name,
                    "sign": sign_label(p.sign_index),
                    "degree_in_sign": format_dms(p.degree_in_sign),
                    "house": p.house,
                    "nakshatra": p.nakshatra[0],
                    "pada": p.nakshatra[1],
                    "nakshatra_lord": p.nakshatra[2],
                    "retrograde": p.retrograde,
                    "dignity": p.dignity,
                    "lord_of_houses": self.houses_ruled_by(p.name),
                    "aspects_houses": aspected_houses(p.name, p.house),
                }
                for p in self.planets
            ],
            "houses": self.houses(),
            "divisional_charts": {
                f"D{n}": self.varga(n).to_dict() for n in VARGAS if n != 1
            },
            "vimshottari_dasha": {
                "current_mahadasha": current[0].to_dict() if current else None,
                "current_antardasha": current[1].to_dict() if current else None,
                "mahadashas": [m.to_dict() for m in self.mahadashas],
            },
        }


def _julian_day(moment_utc: datetime) -> float:
    hour = moment_utc.hour + moment_utc.minute / 60 + moment_utc.second / 3600
    return swe.julday(moment_utc.year, moment_utc.month, moment_utc.day, hour)


def _vimshottari(moon_longitude: float, birth_utc: datetime) -> list[DashaPeriod]:
    index = int(moon_longitude // NAKSHATRA_SPAN) % 27
    first_lord = DASHA_ORDER[index % 9]
    elapsed_fraction = (moon_longitude % NAKSHATRA_SPAN) / NAKSHATRA_SPAN
    # The first mahadasha began before birth; only its balance remains at birth.
    cursor = birth_utc - timedelta(days=DASHA_YEARS[first_lord] * elapsed_fraction * YEAR_DAYS)
    first = DASHA_ORDER.index(first_lord)
    periods = []
    for k in range(9):
        lord = DASHA_ORDER[(first + k) % 9]
        end = cursor + timedelta(days=DASHA_YEARS[lord] * YEAR_DAYS)
        periods.append(DashaPeriod(lord, cursor, end))
        cursor = end
    return periods


def compute_chart(
    birth_utc: datetime,
    latitude: float,
    longitude: float,
    ayanamsa: str = "Lahiri (Chitrapaksha)",
    node_type: str = "Mean node",
) -> Chart:
    """Calculate a sidereal chart. `birth_utc` must be timezone-aware."""
    if birth_utc.tzinfo is None:
        raise ValueError("birth_utc must be timezone-aware")
    birth_utc = birth_utc.astimezone(timezone.utc)

    swe.set_sid_mode(AYANAMSAS[ayanamsa])
    jd = _julian_day(birth_utc)

    _, ascmc = swe.houses_ex(jd, latitude, longitude, b"W", swe.FLG_SIDEREAL)
    ascendant = ascmc[0] % 360
    asc_sign = int(ascendant // 30)

    def house_of(lon: float) -> int:
        return (int(lon // 30) - asc_sign) % 12 + 1

    raw: list[tuple[str, float, float]] = []
    for name, planet_id in PLANET_IDS:
        xx, _ = swe.calc_ut(jd, planet_id, _CALC_FLAGS)
        raw.append((name, xx[0] % 360, xx[3]))
    node, _ = swe.calc_ut(jd, NODE_TYPES[node_type], _CALC_FLAGS)
    raw.append(("Rahu", node[0] % 360, node[3]))
    raw.append(("Ketu", (node[0] + 180) % 360, node[3]))

    planets = [PlanetPosition(name, lon, speed, house_of(lon)) for name, lon, speed in raw]
    moon = next(p for p in planets if p.name == "Moon")

    return Chart(
        birth_utc=birth_utc,
        latitude=latitude,
        longitude=longitude,
        ayanamsa_name=ayanamsa,
        ayanamsa_value=swe.get_ayanamsa_ut(jd),
        node_type=node_type,
        ascendant=ascendant,
        planets=planets,
        mahadashas=_vimshottari(moon.longitude, birth_utc),
    )
