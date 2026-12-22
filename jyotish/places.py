"""Built-in place search: instant, offline, no usage limits.

The list (jyotish/data/places.tsv.gz) holds Indian towns and cities and the
world's larger cities, from GeoNames (CC BY 4.0). It is built by
scripts/build_places.py. Places not in it are found through OpenStreetMap
(jyotish.location.search_places) instead.
"""

from __future__ import annotations

import csv
import gzip
import io
import re
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from jyotish.location import Place

PLACES_FILE = Path(__file__).resolve().parent / "data" / "places.tsv.gz"
COLUMNS = ["name", "district", "state", "country", "latitude", "longitude", "population", "terms", "district_town"]
# District towns often have no population in GeoNames (e.g. Ballia, Uttar Pradesh). For ranking they
# count as at least this big, so "Ballia" lists the UP district town before a smaller namesake.
DISTRICT_TOWN_RANK = 100_000
MIN_QUERY = 2

# How a search term matched: whole name, start of the name, start of a later word.
EXACT, PREFIX, WORD = 0, 1, 2

_LATIN_ACCENTS = re.compile(r"[̀-ͯ]")
_NOT_LETTER = re.compile(r"[^\wऀ-ॿ]+")


def normalize(text: str) -> str:
    """Lower case, no accents or punctuation: 'Vārānasi,' -> 'varanasi'. Keeps Hindi (Devanagari) as typed."""
    text = _LATIN_ACCENTS.sub("", unicodedata.normalize("NFKD", text)).lower()
    return _NOT_LETTER.sub(" ", text.replace("_", " ")).strip()


@dataclass(frozen=True)
class Entry:
    name: str
    district: str
    state: str
    country: str
    latitude: float
    longitude: float
    population: int
    district_town: bool = False

    @property
    def rank_size(self) -> int:
        return max(self.population, DISTRICT_TOWN_RANK) if self.district_town else self.population

    @property
    def label(self) -> str:
        district = f"{self.district} district" if self.district else ""
        state = "" if normalize(self.state) == normalize(self.name) else self.state  # not "Delhi, Delhi"
        return ", ".join(part for part in (self.name, district, state, self.country) if part)

    def place(self) -> Place:
        return Place(self.label, self.latitude, self.longitude)


@dataclass(frozen=True)
class _Index:
    entries: list[Entry]
    keys: list[str]           # sorted search keys
    hits: list[tuple[int, int]]  # for each key: (entry number, EXACT/PREFIX or WORD)
    areas: list[str]          # normalized "district state country" per entry, for "Town, State" queries


@lru_cache(maxsize=1)
def _index(path: Path = PLACES_FILE) -> _Index:
    with gzip.open(path, "rb") as raw:
        rows = list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"), delimiter="\t",
                                   quoting=csv.QUOTE_NONE, escapechar="\\"))
    entries, pairs, areas = [], [], []
    for number, row in enumerate(rows):
        entries.append(Entry(row["name"], row["district"], row["state"], row["country"],
                             float(row["latitude"]), float(row["longitude"]), int(row["population"]),
                             row.get("district_town") == "1"))
        areas.append(normalize(f'{row["district"]} {row["state"]} {row["country"]}'))
        for term in row["terms"].split("|"):
            pairs.append((term, number, PREFIX))
            words = term.split(" ")
            for i in range(1, len(words)):  # "navi mumbai" is also found by "mumbai"
                pairs.append((" ".join(words[i:]), number, WORD))
            if len(words) > 1:  # "Bara Banki" is also found by "barabanki"
                pairs.append(("".join(words), number, PREFIX))
    pairs.sort()
    return _Index(entries, [p[0] for p in pairs], [(p[1], p[2]) for p in pairs], areas)


def search(query: str, limit: int = 8) -> list[Place]:
    """Places whose name starts with the query, best first.

    "Varanasi" or "vara" finds Varanasi; "Banaras" and "वाराणसी" do too.
    Text after a comma narrows by district, state or country: "Aurangabad, Bihar".
    Without a comma, trailing words that name the area work too: "Ballia Uttar Pradesh", "Ballia UP".
    Spaces inside a name do not matter: "Barabanki" finds "Bara Banki", "Ram Nagar" finds "Ramnagar".
    """
    name_part, *area_parts = query.split(",")
    name = normalize(name_part)
    areas = [a for a in (normalize(p) for p in area_parts) if a]
    if len(name) < MIN_QUERY:
        return []
    found = _find(name, areas, limit) or (" " in name and _find(name.replace(" ", ""), areas, limit))
    if found or areas:
        return found or []  # "Ram Nagar" also finds "Ramnagar"
    # No place has the whole text as its name: read the last words as the area, longest name first.
    words = name.split(" ")
    for cut in range(len(words) - 1, 0, -1):
        town, area = " ".join(words[:cut]), " ".join(words[cut:])
        if len(town) >= MIN_QUERY:
            found = _find(town, [area], limit)
            if found:
                return found
    return []


def _find(name: str, areas: list[str], limit: int) -> list[Place]:
    index = _index()
    best: dict[int, int] = {}  # entry number -> best match kind
    i = bisect_left(index.keys, name)
    while i < len(index.keys) and index.keys[i].startswith(name):
        number, kind = index.hits[i]
        if kind == PREFIX and index.keys[i] == name:
            kind = EXACT
        if areas and not all(_area_matches(index.areas[number], a) for a in areas):
            i += 1
            continue
        best[number] = min(kind, best.get(number, WORD))
        i += 1

    def rank(number: int):
        entry = index.entries[number]
        return best[number], entry.country != "India", -entry.rank_size

    return [index.entries[n].place() for n in sorted(best, key=rank)[:limit]]


# Short forms people often type after the town: "Varanasi, UP".
AREA_SHORT_FORMS = {
    "up": "uttar pradesh", "mp": "madhya pradesh", "ap": "andhra pradesh", "hp": "himachal pradesh",
    "wb": "west bengal", "tn": "tamil nadu", "jk": "jammu and kashmir", "j k": "jammu and kashmir",
    "mh": "maharashtra", "usa": "united states", "us": "united states", "uae": "united arab emirates",
}


def _area_matches(area: str, wanted: str) -> bool:
    """'uttar' or 'up' matches 'varanasi uttar pradesh india': each word must start a word of the area."""
    wanted = AREA_SHORT_FORMS.get(wanted, wanted)
    return f" {wanted}" in f" {area}"
