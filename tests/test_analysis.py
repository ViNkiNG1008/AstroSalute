"""Checks for the rule engine (yogas, doshas, strength, Sade Sati, dasha).

Most tests build a chart by hand, placing each planet in a chosen sign, so
every rule can be checked in isolation. Run: python -m unittest discover tests
"""

import json
import unittest
from datetime import date, datetime, timezone

from jyotish.analysis import analyse, dasha_relation, house_from, nth, reading_data
from jyotish.chart import Chart, PlanetPosition, _vimshottari, compute_chart

BIRTH = datetime(1990, 1, 1, 6, 30, tzinfo=timezone.utc)
TODAY = datetime(2026, 12, 9, tzinfo=timezone.utc)

# Sign index (0 = Aries) and degree for each planet unless a test overrides it.
DEFAULTS = {
    "Sun": (9, 10), "Moon": (6, 15), "Mars": (5, 5), "Mercury": (10, 20), "Jupiter": (1, 20),
    "Venus": (11, 3), "Saturn": (4, 25), "Rahu": (2, 10), "Ketu": (8, 10),
}
ARIES, TAURUS, GEMINI, CANCER, LEO, VIRGO, LIBRA, SCORPIO, SAGITTARIUS, CAPRICORN, AQUARIUS, PISCES = range(12)


def make_chart(lagna: int, lagna_degree: float = 15, **placed) -> Chart:
    positions = {**DEFAULTS, **placed}
    planets = []
    for name, (sign, degree) in positions.items():
        longitude = sign * 30 + degree
        speed = -0.05 if name in ("Rahu", "Ketu") else 1.0
        planets.append(PlanetPosition(name, longitude, speed, (sign - lagna) % 12 + 1))
    moon = next(p for p in planets if p.name == "Moon")
    return Chart(BIRTH, 25.3, 83.0, "Lahiri (Chitrapaksha)", 23.7, "Mean node",
                 lagna * 30 + lagna_degree, planets, _vimshottari(moon.longitude, BIRTH))


def names(chart: Chart) -> dict[str, str]:
    """Finding name -> strength."""
    return {f.name: f.strength for f in analyse(chart, TODAY).findings}


class HelperTests(unittest.TestCase):
    def test_house_types(self):
        from jyotish.analysis import house_types
        self.assertEqual(house_types(1), ["kendra", "trikona"])
        self.assertEqual(house_types(3), ["upachaya"])
        self.assertEqual(house_types(6), ["dusthana", "upachaya"])
        self.assertEqual(house_types(10), ["kendra", "upachaya"])

    def test_counting(self):
        self.assertEqual(house_from(1, 1), 1)
        self.assertEqual(house_from(10, 1), 4)
        self.assertEqual([nth(n) for n in (1, 2, 3, 4, 11, 12)], ["1st", "2nd", "3rd", "4th", "11th", "12th"])

    def test_dasha_relation(self):
        self.assertTrue(dasha_relation(1, 5).startswith("harmonious"))
        self.assertTrue(dasha_relation(1, 8).startswith("friction"))
        self.assertTrue(dasha_relation(3, 2).startswith("friction"))  # 12th from each other
        self.assertTrue(dasha_relation(1, 3).startswith("neutral"))


class YogaTests(unittest.TestCase):
    def test_gaja_kesari(self):
        self.assertIn("Gaja Kesari yoga", names(make_chart(ARIES, Moon=(ARIES, 5), Jupiter=(CANCER, 20))))
        self.assertNotIn("Gaja Kesari yoga", names(make_chart(ARIES, Moon=(ARIES, 5), Jupiter=(GEMINI, 20))))

    def test_hamsa_needs_kendra(self):
        # Jupiter exalted in Cancer: in the 1st for Cancer lagna, the 12th for Leo lagna.
        found = names(make_chart(CANCER, Jupiter=(CANCER, 5)))
        self.assertEqual(found.get("Hamsa yoga (Pancha Mahapurusha)"), "strong")
        self.assertNotIn("Hamsa yoga (Pancha Mahapurusha)", names(make_chart(LEO, Jupiter=(CANCER, 5))))

    def test_yogakaraka(self):
        # Taurus lagna: Saturn rules the 9th and 10th.
        self.assertIn("Yogakaraka planet: Saturn", names(make_chart(TAURUS)))
        self.assertFalse(any(n.startswith("Yogakaraka") for n in names(make_chart(ARIES))))

    def test_raj_yoga_kendra_and_trikona_lords_together(self):
        # Aries lagna: Saturn rules the 10th, Jupiter the 9th; both in Sagittarius (9th house).
        found = names(make_chart(ARIES, Jupiter=(SAGITTARIUS, 10), Saturn=(SAGITTARIUS, 20)))
        self.assertTrue(any(n.startswith("Raj yoga") and "Jupiter" in n and "Saturn" in n for n in found))

    def test_budha_aditya_weak_when_mercury_combust(self):
        found = names(make_chart(ARIES, Sun=(LEO, 10), Mercury=(LEO, 15)))
        self.assertEqual(found["Budha-Aditya yoga"], "weak")
        found = names(make_chart(ARIES, Sun=(LEO, 1), Mercury=(LEO, 28)))
        self.assertNotEqual(found["Budha-Aditya yoga"], "weak")

    def test_kemadruma_and_its_cancellation(self):
        alone = dict(Moon=(ARIES, 10), Sun=(LEO, 5), Mars=(GEMINI, 5), Mercury=(VIRGO, 5),
                     Venus=(VIRGO, 15), Jupiter=(GEMINI, 20), Saturn=(LEO, 25))
        self.assertEqual(names(make_chart(ARIES, **alone)).get("Kemadruma yoga"), "medium")
        # Mars in Cancer is in a kendra from the Moon, which cancels it.
        self.assertEqual(names(make_chart(ARIES, **{**alone, "Mars": (CANCER, 5)})).get("Kemadruma yoga"),
                         "cancelled")
        # Venus next to the Moon: no Kemadruma at all.
        self.assertNotIn("Kemadruma yoga", names(make_chart(ARIES, **{**alone, "Venus": (TAURUS, 5)})))

    def test_neecha_bhanga(self):
        # Saturn debilitated in Aries; its sign lord Mars is in the 10th (a kendra) -> cancelled.
        chart = make_chart(CANCER, Saturn=(ARIES, 10), Mars=(ARIES, 20))
        self.assertIn("Neecha Bhanga Raj yoga (Saturn)", names(chart))
        # Mars and Venus (lord of Libra, Saturn's exaltation) both away from kendras.
        chart = make_chart(CANCER, Saturn=(ARIES, 10), Mars=(LEO, 20), Venus=(LEO, 5), Moon=(CANCER, 5))
        self.assertNotIn("Neecha Bhanga Raj yoga (Saturn)", names(chart))


class DoshaTests(unittest.TestCase):
    def test_mangal_dosha_present(self):
        # Aries lagna, Mars in Libra (7th); Jupiter in Taurus does not aspect Libra.
        chart = make_chart(ARIES, Mars=(LIBRA, 10), Jupiter=(TAURUS, 5))
        self.assertEqual(names(chart).get("Mangal dosha"), "medium")

    def test_mangal_dosha_cancelled_in_own_sign(self):
        chart = make_chart(LIBRA, Mars=(ARIES, 10), Jupiter=(TAURUS, 5))
        self.assertEqual(names(chart).get("Mangal dosha"), "cancelled")

    def test_no_mangal_dosha_in_other_houses(self):
        analysis = analyse(make_chart(ARIES, Mars=(GEMINI, 10)), TODAY)
        self.assertNotIn("Mangal dosha", {f.name for f in analysis.findings})
        self.assertIn("Mangal dosha", analysis.not_present)


class StrengthTests(unittest.TestCase):
    def test_exalted_in_kendra_is_strong_and_debilitated_is_weak(self):
        s = analyse(make_chart(CANCER, Jupiter=(CANCER, 5)), TODAY).strengths
        self.assertEqual(s["Jupiter"].label, "strong")
        s = analyse(make_chart(LEO, Jupiter=(CAPRICORN, 5), Mars=(GEMINI, 5), Saturn=(GEMINI, 1)), TODAY).strengths
        self.assertEqual(s["Jupiter"].label, "weak")

    def test_combustion(self):
        s = analyse(make_chart(ARIES, Sun=(LEO, 10), Venus=(LEO, 15)), TODAY).strengths
        self.assertTrue(s["Venus"].combust)
        s = analyse(make_chart(ARIES, Sun=(LEO, 10), Venus=(LEO, 25)), TODAY).strengths
        self.assertFalse(s["Venus"].combust)


class TimingTests(unittest.TestCase):
    def test_sade_sati_dates_for_aquarius_moon(self):
        # Published dates (Lahiri): Saturn entered Capricorn on 24 Jan 2020 and finally
        # leaves Pisces in Feb 2028, so an Aquarius Moon is in the setting phase in Dec 2026.
        info = analyse(make_chart(ARIES, Moon=(AQUARIUS, 10)), TODAY).sade_sati
        self.assertTrue(info["in_sade_sati_now"])
        self.assertTrue(info["phase"].startswith("setting"))
        start = date.fromisoformat(info["current_period"]["from"])
        end = date.fromisoformat(info["current_period"]["to"])
        self.assertLess(abs((start - date(2020, 1, 24)).days), 5)
        self.assertEqual((end.year, end.month), (2028, 2))

    def test_no_sade_sati_for_far_moon_sign(self):
        info = analyse(make_chart(ARIES, Moon=(LEO, 10)), TODAY).sade_sati
        self.assertFalse(info["in_sade_sati_now"])
        self.assertIn("next_period", info)

    def test_dasha_activation(self):
        dasha = analyse(make_chart(ARIES), TODAY).dasha
        self.assertIsNotNone(dasha)
        maha = dasha["mahadasha"]
        self.assertTrue(maha["brings_up"])
        self.assertLessEqual(maha["from"], "2026-12-09")
        self.assertGreater(maha["to"], "2026-12-09")

    def test_lagna_near_sign_edge_gives_caution(self):
        self.assertTrue(analyse(make_chart(ARIES, lagna_degree=29.5), TODAY).cautions)
        self.assertFalse(analyse(make_chart(ARIES, lagna_degree=15), TODAY).cautions)


class RealChartTests(unittest.TestCase):
    def test_reading_data_is_complete_json(self):
        chart = compute_chart(BIRTH, 25.3176, 82.9739)
        data = reading_data(chart, TODAY)
        json.dumps(data)  # must serialise
        findings = data["findings"]
        self.assertEqual(set(findings["planet_strength"]), {p.name for p in chart.planets})
        for row in findings["yogas_and_doshas"]:
            self.assertIn(row["strength"], ("strong", "medium", "weak", "cancelled"))
        found = {row["name"] for row in findings["yogas_and_doshas"]}
        self.assertFalse(found & set(findings["checked_and_not_present"]))


if __name__ == "__main__":
    unittest.main()
