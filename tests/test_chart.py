"""Sanity checks for the chart engine. Run: python -m unittest discover tests"""

import unittest
from datetime import datetime, timedelta, timezone

from jyotish.chart import DASHA_YEARS, YEAR_DAYS, aspected_houses, compute_chart, varga_sign
from jyotish.location import local_to_utc, timezone_for

J2000 = datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc)
DELHI = (28.6139, 77.2090)


class ChartTests(unittest.TestCase):
    def test_sun_sidereal_position_at_j2000(self):
        # Tropical Sun ~280.37°, Lahiri ayanamsa ~23.85° -> sidereal ~256.5° (Sagittarius 16.5°).
        sun = compute_chart(J2000, *DELHI).planet("Sun")
        self.assertAlmostEqual(sun.longitude, 256.52, delta=0.1)
        self.assertEqual(sun.sign_index, 8)

    def test_lahiri_ayanamsa_value(self):
        chart = compute_chart(J2000, *DELHI)
        self.assertAlmostEqual(chart.ayanamsa_value, 23.85, delta=0.02)

    def test_ascendant_matches_sun_at_sunrise(self):
        # Sunrise in Delhi on 1 Jan 2000 was about 07:14 IST (01:44 UTC);
        # at sunrise the rising degree is the Sun's own degree.
        chart = compute_chart(datetime(2000, 1, 1, 1, 44, tzinfo=timezone.utc), *DELHI)
        sun = chart.planet("Sun")
        diff = (chart.ascendant - sun.longitude + 180) % 360 - 180
        self.assertLess(abs(diff), 3)
        self.assertEqual(sun.house, 1)

    def test_ketu_opposite_rahu(self):
        chart = compute_chart(J2000, *DELHI)
        rahu, ketu = chart.planet("Rahu"), chart.planet("Ketu")
        self.assertAlmostEqual((ketu.longitude - rahu.longitude) % 360, 180, places=6)
        self.assertEqual((ketu.house - rahu.house) % 12, 6)

    def test_whole_sign_houses(self):
        chart = compute_chart(J2000, *DELHI)
        for p in chart.planets:
            self.assertEqual(chart.house_sign(p.house), p.sign_index)

    def test_dasha_periods_are_contiguous_and_cover_birth(self):
        chart = compute_chart(J2000, *DELHI)
        mahas = chart.mahadashas
        self.assertTrue(mahas[0].contains(chart.birth_utc))
        for prev, nxt in zip(mahas, mahas[1:]):
            self.assertEqual(prev.end, nxt.start)
        total_years = (mahas[-1].end - mahas[0].start) / timedelta(days=YEAR_DAYS)
        self.assertAlmostEqual(total_years, sum(DASHA_YEARS.values()), places=6)
        antars = mahas[1].sub_periods()
        self.assertEqual(antars[0].lord, mahas[1].lord)
        self.assertLess(abs((antars[-1].end - mahas[1].end).total_seconds()), 1)

    def test_parashari_aspects(self):
        self.assertEqual(aspected_houses("Sun", 1), [7])
        self.assertEqual(aspected_houses("Saturn", 1), [3, 7, 10])
        self.assertEqual(aspected_houses("Jupiter", 10), [2, 4, 6])
        self.assertEqual(aspected_houses("Mars", 12), [3, 6, 7])
        self.assertEqual(aspected_houses("Rahu", 1), [])
        chart = compute_chart(J2000, *DELHI)
        for row in chart.houses():
            for name in row["aspected_by"]:
                p = chart.planet(name)
                self.assertIn(row["house"], aspected_houses(name, p.house))

    def test_to_dict_has_no_personal_label(self):
        data = compute_chart(J2000, *DELHI).to_dict()
        self.assertNotIn("name", data)
        self.assertEqual(len(data["planets"]), 9)
        self.assertEqual(len(data["houses"]), 12)


ARIES, TAURUS, GEMINI, CANCER, LEO, LIBRA, CAPRICORN, PISCES = 0, 1, 2, 3, 4, 6, 9, 11


def lon(sign: int, degree: float) -> float:
    return sign * 30 + degree


class VargaTests(unittest.TestCase):
    def test_d2_hora(self):
        self.assertEqual(varga_sign(lon(ARIES, 10), 2), LEO)  # odd sign, first half -> Sun
        self.assertEqual(varga_sign(lon(ARIES, 20), 2), CANCER)
        self.assertEqual(varga_sign(lon(TAURUS, 10), 2), CANCER)  # even sign, first half -> Moon
        self.assertEqual(varga_sign(lon(TAURUS, 20), 2), LEO)

    def test_d4_chaturthamsa(self):
        self.assertEqual(varga_sign(lon(ARIES, 5), 4), ARIES)
        self.assertEqual(varga_sign(lon(ARIES, 8), 4), CANCER)  # 4th from Aries
        self.assertEqual(varga_sign(lon(ARIES, 29), 4), CAPRICORN)  # 10th from Aries
        self.assertEqual(varga_sign(lon(TAURUS, 16), 4), (TAURUS + 6) % 12)  # 7th from Taurus

    def test_d9_navamsa(self):
        self.assertEqual(varga_sign(lon(ARIES, 1), 9), ARIES)  # movable: starts from itself
        self.assertEqual(varga_sign(lon(ARIES, 4), 9), TAURUS)
        self.assertEqual(varga_sign(lon(TAURUS, 1), 9), CAPRICORN)  # fixed: starts from 9th
        self.assertEqual(varga_sign(lon(GEMINI, 1), 9), LIBRA)  # dual: starts from 5th
        self.assertEqual(varga_sign(lon(PISCES, 29), 9), PISCES)  # last navamsa = vargottama

    def test_d10_dasamsa(self):
        self.assertEqual(varga_sign(lon(ARIES, 1), 10), ARIES)  # odd: starts from itself
        self.assertEqual(varga_sign(lon(ARIES, 29), 10), CAPRICORN)
        self.assertEqual(varga_sign(lon(TAURUS, 1), 10), CAPRICORN)  # even: starts from 9th
        self.assertEqual(varga_sign(lon(TAURUS, 29), 10), LIBRA)

    def test_d1_varga_matches_main_chart(self):
        chart = compute_chart(J2000, *DELHI)
        d1 = chart.varga(1)
        self.assertEqual(d1.ascendant_sign, chart.ascendant_sign)
        for placed, planet in zip(d1.placements, chart.planets):
            self.assertEqual((placed.sign_index, placed.house), (planet.sign_index, planet.house))

    def test_varga_houses_count_from_varga_lagna(self):
        d9 = compute_chart(J2000, *DELHI).varga(9)
        for p in d9.placements:
            self.assertEqual((d9.ascendant_sign + p.house - 1) % 12, p.sign_index)

    def test_json_includes_divisional_charts(self):
        data = compute_chart(J2000, *DELHI).to_dict()
        self.assertEqual(set(data["divisional_charts"]), {"D2", "D4", "D9", "D10"})
        self.assertIn("vargottama", data["divisional_charts"]["D9"]["planets"][0])


class LocationTests(unittest.TestCase):
    def test_india_timezone_and_conversion(self):
        self.assertEqual(timezone_for(*DELHI), "Asia/Kolkata")
        utc = local_to_utc(datetime(1990, 5, 15, 10, 30), "Asia/Kolkata")
        self.assertEqual(utc, datetime(1990, 5, 15, 5, 0, tzinfo=timezone.utc))

    def test_india_wartime_offset(self):
        # India used UTC+6:30 during 1942-1945.
        utc = local_to_utc(datetime(1943, 6, 1, 12, 0), "Asia/Kolkata")
        self.assertEqual(utc, datetime(1943, 6, 1, 5, 30, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
