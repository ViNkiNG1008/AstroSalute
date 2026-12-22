"""Build jyotish/data/places.tsv.gz, the app's built-in place list, from GeoNames.

GeoNames data is free under CC BY 4.0 (credit: "Place data from GeoNames").
Download these files from https://download.geonames.org/export/dump/
into one folder, unzip cities500.zip and IN.zip there, then run:

    python scripts/build_places.py <folder>

Files: cities500.txt, IN.txt, admin1CodesASCII.txt, admin2Codes.txt, countryInfo.txt

What goes in:
- every Indian town or city in cities500 (about 7,300), with district and state,
  and its other spellings (Banaras, Bombay, Hindi names) for search;
- from IN.txt (all of India), every district town and administrative town that
  cities500 leaves out because GeoNames has no population for it
  (for example Ballia, Uttar Pradesh). These are marked district_town so the
  search ranks them high;
- every other place in the world with at least WORLD_MIN_POPULATION people,
  plus capitals.
Villages are left to the OpenStreetMap search in the app.
"""

from __future__ import annotations

import csv
import gzip
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jyotish.places import COLUMNS, PLACES_FILE, normalize  # noqa: E402

WORLD_MIN_POPULATION = 15000
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# Proper spellings start with a capital letter; GeoNames also lists lowercase
# machine transliterations ("kllw", "faranasy") that would only add noise.
LATIN_NAME = re.compile(r"^[A-Z][A-Za-zÀ-ɏ' .-]+$")


def read_tsv(path: Path):
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if row and not row[0].startswith("#"):
                yield row


ADMIN_TOWNS = {"PPLA", "PPLA2", "PPLA3", "PPLA4"}  # capitals of states, districts and sub-districts


def plain_district(name: str) -> str:
    """'District Pilibhit' / 'Barmer District' / 'Pune Division' -> 'Pilibhit' / 'Barmer' / 'Pune'."""
    name = re.sub(r"\s+(district|division)$", "", name, flags=re.IGNORECASE)
    return re.sub(r"^district\s+", "", name, flags=re.IGNORECASE)


def main(folder: Path) -> None:
    countries = {r[0]: r[4] for r in read_tsv(folder / "countryInfo.txt")}
    admin1 = {r[0]: r[2] for r in read_tsv(folder / "admin1CodesASCII.txt")}
    admin2 = {r[0]: plain_district(r[2]) for r in read_tsv(folder / "admin2Codes.txt") if r[0].startswith("IN.")}

    def make_row(r, district_town=False):
        name, ascii_name, alternates = r[1], r[2], r[3]
        lat, lon, country, a1, a2, population = r[4], r[5], r[8], r[10], r[11], int(r[14] or 0)
        india = country == "IN"
        display = ascii_name or name
        terms = {normalize(display), normalize(name)}
        if india:
            for alt in alternates.split(","):
                alt = alt.strip()
                if alt and (LATIN_NAME.match(alt) or DEVANAGARI.search(alt)):
                    terms.add(normalize(alt))
        terms.discard("")
        state = admin1.get(f"{country}.{a1}", "")
        district = admin2.get(f"IN.{a1}.{a2}", "") if india else ""
        if normalize(district) == normalize(display):
            district = ""  # "Varanasi, Varanasi district" says nothing new
        return [
            display, district, state, countries.get(country, country),
            f"{float(lat):.4f}", f"{float(lon):.4f}", str(population), "|".join(sorted(terms)),
            "1" if district_town else "",
        ]

    rows, have = [], set()  # have: (state code, district code, name) already in the list
    for r in read_tsv(folder / "cities500.txt"):
        india = r[8] == "IN"
        if not india and int(r[14] or 0) < WORLD_MIN_POPULATION and r[7] != "PPLC":
            continue
        is_district_town = india and normalize(admin2.get(f"IN.{r[10]}.{r[11]}", "")) == normalize(r[2])
        rows.append(make_row(r, is_district_town or r[7] in ADMIN_TOWNS))
        if india:
            have.add((r[10], r[11], normalize(r[2])))

    # District and administrative towns that cities500 leaves out (no population in GeoNames).
    # Where a district has several places with its own name, keep the best one.
    extra: dict[tuple, list] = {}
    for r in read_tsv(folder / "IN.txt"):
        if r[6] != "P" or r[7] in ("PPLQ", "PPLX", "PPLH", "PPLW"):
            continue
        key = (r[10], r[11], normalize(r[2]))
        if key in have:
            continue
        named_like_district = normalize(admin2.get(f"IN.{r[10]}.{r[11]}", "")) == normalize(r[2])
        if not (named_like_district or r[7] in ADMIN_TOWNS):
            continue
        score = (r[7] in ADMIN_TOWNS, int(r[14] or 0))
        if key not in extra or score > extra[key][0]:
            extra[key] = (score, r)
    for _, r in extra.values():
        rows.append(make_row(r, district_town=True))
    print(f"Added {len(extra)} district and administrative towns from IN.txt")

    rows.sort(key=lambda row: (row[3] != "India", -int(row[6]), row[0]))
    PLACES_FILE.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 so rebuilding the same data gives a byte-identical file.
    with gzip.GzipFile(PLACES_FILE, "wb", mtime=0) as raw:
        with open_text(raw) as f:
            writer = csv.writer(f, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, escapechar="\\")
            writer.writerow(COLUMNS)
            writer.writerows(rows)
    india = sum(row[3] == "India" for row in rows)
    print(f"Wrote {len(rows)} places ({india} in India) to {PLACES_FILE} "
          f"({PLACES_FILE.stat().st_size / 1e6:.1f} MB)")


def open_text(raw):
    import io
    return io.TextIOWrapper(raw, encoding="utf-8", newline="")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
