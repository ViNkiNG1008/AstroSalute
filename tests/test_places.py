"""Built-in place search over jyotish/data/places.tsv.gz (offline, no network)."""

import unittest

from jyotish import places
from jyotish.places import normalize, search


def names(query, n=3):
    return [p.name for p in search(query)[:n]]


class NormalizeTests(unittest.TestCase):
    def test_accents_case_and_punctuation(self):
        self.assertEqual(normalize("  Vārānasi, U.P. "), "varanasi u p")
        self.assertEqual(normalize("Mothīhāri"), "mothihari")

    def test_hindi_is_kept_whole(self):
        # Hindi vowel signs must survive (only Latin accents are removed).
        self.assertEqual(normalize("वाराणसी"), "वाराणसी")


class SearchTests(unittest.TestCase):
    def test_file_is_small_and_covers_india_and_world(self):
        self.assertLess(places.PLACES_FILE.stat().st_size, 3_000_000)
        countries = {e.country for e in places._index().entries}
        self.assertIn("India", countries)
        self.assertIn("United Kingdom", countries)
        self.assertGreater(sum(e.country == "India" for e in places._index().entries), 7000)

    def test_full_name_partial_name_and_other_spellings(self):
        for query in ("Varanasi", "vara", "Banaras", "Benares", "वाराणसी", "Kashi"):
            self.assertEqual(names(query, 1), ["Varanasi, Uttar Pradesh, India"], query)
        self.assertEqual(names("Bombay", 1), ["Mumbai, Maharashtra, India"])

    def test_coordinates_are_right(self):
        varanasi = search("Varanasi")[0]
        self.assertAlmostEqual(varanasi.latitude, 25.32, places=1)
        self.assertAlmostEqual(varanasi.longitude, 83.01, places=1)

    def test_district_shown_for_small_towns(self):
        self.assertEqual(names("Maner", 1), ["Maner, Patna district, Bihar, India"])
        self.assertNotIn("Delhi, Delhi", names("Delhi", 1)[0])

    def test_same_name_in_two_states_and_narrowing_by_state(self):
        both = names("Aurangabad", 5)
        self.assertIn("Aurangabad, Maharashtra, India", both)
        self.assertIn("Aurangabad, Bihar, India", both)
        self.assertEqual(names("Aurangabad, Bihar"), ["Aurangabad, Bihar, India"])
        self.assertEqual(names("Varanasi, UP", 1), ["Varanasi, Uttar Pradesh, India"])

    def test_exact_name_first_and_later_words_match(self):
        self.assertEqual(names("London", 1), ["London, England, United Kingdom"])
        self.assertIn("Navi Mumbai, Thane district, Maharashtra, India", names("mumbai", 5))

    def test_india_first_for_short_queries(self):
        self.assertTrue(all(name.endswith("India") for name in names("Lon")))

    def test_district_towns_without_population_are_included_and_ranked_first(self):
        # GeoNames has no population for Ballia (UP), so it was once missing from the list.
        self.assertEqual(names("Ballia", 2), ["Ballia, Uttar Pradesh, India",
                                              "Ballia, Begusarai district, Bihar, India"])
        ballia = search("Ballia")[0]
        self.assertAlmostEqual(ballia.latitude, 25.76, places=1)
        self.assertAlmostEqual(ballia.longitude, 84.15, places=1)
        self.assertEqual(names("बलिया", 1), ["Ballia, Uttar Pradesh, India"])
        for town in ("Kurukshetra", "Bara Banki"):
            self.assertTrue(names(town, 1)[0].startswith(town), town)

    def test_state_typed_without_a_comma(self):
        for query in ("Ballia Uttar Pradesh", "ballia up", "Ballia UP", "Ballia, UP", "Ballia Utt"):
            self.assertEqual(names(query, 1), ["Ballia, Uttar Pradesh, India"], query)
        self.assertEqual(names("Ballia Bihar", 1), ["Ballia, Begusarai district, Bihar, India"])
        self.assertEqual(names("Patna Bihar", 1), ["Patna, Bihar, India"])
        self.assertEqual(names("Navi Mumbai", 1), ["Navi Mumbai, Thane district, Maharashtra, India"])

    def test_spaces_inside_a_name_do_not_matter(self):
        self.assertEqual(names("Barabanki", 1), ["Bara Banki, Uttar Pradesh, India"])
        self.assertTrue(names("Ram Nagar", 1)[0].startswith("Ramnagar"))

    def test_too_short_or_unknown_gives_nothing(self):
        self.assertEqual(search("v"), [])
        self.assertEqual(search(""), [])
        self.assertEqual(search("Qqqxyz"), [])


if __name__ == "__main__":
    unittest.main()
